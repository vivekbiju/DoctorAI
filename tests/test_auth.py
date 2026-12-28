import sqlite3
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.accounts import Accounts, AccountError, COOKIE, LoginLimiter
from app.main import create_app
from app.workflow import DemoSelector, Workflow

PASSWORD = "synthetic-test-passphrase-42"
HEADER = {"X-DoctorAI-Request": "1"}


class AuthTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.path = Path(tmp) / "test.db"
        self.app = create_app(self.path, Workflow(DemoSelector()))
        self.client = self.enterContext(TestClient(self.app, base_url="http://127.0.0.1"))
        self.accounts = Accounts(self.path)
        self.accounts.create("test-admin", PASSWORD, "admin")
        self.accounts.create("test-reviewer", PASSWORD, "reviewer")

    def login(self, username="test-admin"):
        r = self.client.post("/v1/auth/login", headers=HEADER, json={"username":username,"password":PASSWORD})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("HttpOnly", r.headers["set-cookie"])
        self.assertIn("SameSite=strict", r.headers["set-cookie"])
        self.assertNotIn(PASSWORD, r.text)
        self.csrf = {**HEADER,"X-DoctorAI-CSRF":r.json()["csrf"]}
        return r

    def test_public_health_protected_apis_and_pages(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/login").status_code, 200)
        for path in ("/v1/cases", "/v1/auth/me", "/v1/benchmark/config", "/v1/admin/users", "/v1/cases/00000000-0000-0000-0000-000000000000/report/pdf"):
            self.assertEqual(self.client.get(path).status_code, 401, path)
        self.assertEqual(self.client.post("/v1/evaluation/offline").status_code, 401)
        self.assertEqual(self.client.get("/",follow_redirects=False).status_code, 303)
        self.assertEqual(self.client.get("/docs",follow_redirects=False).status_code, 303)
        self.assertEqual(self.client.get("/openapi.json",follow_redirects=False).status_code, 303)

    def test_login_wrong_password_generic_validation_redacted(self):
        for name in ("test-admin","does-not-exist"):
            r = self.client.post("/v1/auth/login", headers=HEADER, json={"username":name,"password":"not-valid"})
            self.assertEqual(r.status_code,401)
            self.assertEqual(r.json()["detail"],"Invalid username or passphrase.")
        r = self.client.post("/v1/auth/login", headers=HEADER, json={"username":"test-admin","password":"x"*129})
        self.assertEqual(r.status_code,422)
        self.assertNotIn("x"*129,r.text)

    def test_csrf_and_admin_only(self):
        self.login("test-reviewer")
        self.assertEqual(self.client.post("/v1/cases",json={"fixture":"demo-intake"}).status_code,403)
        self.assertEqual(self.client.post("/v1/cases",headers={**self.csrf,"Origin":"https://wrong.invalid"},json={"fixture":"demo-intake"}).status_code,403)
        self.assertEqual(self.client.post("/v1/cases",headers={**HEADER,"X-DoctorAI-CSRF":"bad"},json={"fixture":"demo-intake"}).status_code,403)
        self.assertEqual(self.client.get("/v1/admin/users").status_code,403)
        self.assertEqual(self.client.post("/v1/admin/users",headers=self.csrf,json={"username":"bad-admin","password":PASSWORD,"role":"admin"}).status_code,403)
        self.assertEqual(self.client.get("/v1/benchmark/config").status_code,403)
        self.assertEqual(self.client.post("/v1/evaluation/offline",headers=self.csrf).status_code,403)
        case=self.client.post("/v1/cases",headers=self.csrf,json={"fixture":"demo-intake"})
        self.assertEqual(case.status_code,201)
        self.assertEqual(case.json()["events"][0]["actor"],"account:test-reviewer")
        review=self.client.post(f"/v1/cases/{case.json()['id']}/review",headers=self.csrf,json={"decision":"accept"})
        self.assertEqual(review.status_code,200)
        self.assertEqual(review.json()["events"][-1]["actor"],"account:test-reviewer")

    def test_admin_creates_account_and_audit_has_no_secrets(self):
        self.login()
        r=self.client.post("/v1/admin/users",headers=self.csrf,json={"username":"new-reviewer","password":PASSWORD,"role":"reviewer"})
        self.assertEqual(r.status_code,201)
        users=self.client.get("/v1/admin/users").json()
        self.assertEqual(len(users),3)
        self.assertNotIn(PASSWORD,str(users))
        self.assertTrue(all(set(u)=={"username","role","created_at","active"} for u in users))
        events=self.client.get("/v1/admin/audit").json()
        self.assertTrue(any(e["actor"]=="account:test-admin" and e["action"]=="account_created" for e in events))
        self.assertNotIn(PASSWORD,str(events))

    def test_tokens_are_hashed_expire_and_logout_revokes(self):
        self.login()
        token=self.client.cookies.get(COOKIE)
        with sqlite3.connect(self.path) as con:
            hashes=con.execute("SELECT token_hash FROM sessions").fetchall()
            self.assertNotIn(token,str(hashes))
            self.assertTrue(all(len(h[0])==64 for h in hashes))
        self.assertEqual(self.client.post("/v1/auth/logout",headers=self.csrf).status_code,200)
        self.assertIsNone(self.accounts.session(token))
        self.assertEqual(self.client.get("/v1/cases").status_code,401)
        self.login()
        token=self.client.cookies.get(COOKIE)
        with sqlite3.connect(self.path) as con:
            con.execute("UPDATE sessions SET expires_at=?", (int(time.time())-1,))
        self.assertIsNone(self.accounts.session(token))
        self.assertEqual(self.client.get("/v1/cases").status_code,401)

    def test_password_hashes_unique_and_persisted(self):
        with sqlite3.connect(self.path) as con:
            rows=con.execute("SELECT salt,password_hash FROM users").fetchall()
            self.assertNotEqual(rows[0][0],rows[1][0])
            self.assertNotEqual(rows[0][1],rows[1][1])
            self.assertNotIn(PASSWORD.encode(),[r[1] for r in rows])
        self.assertEqual(len(Accounts(self.path).users()),2)
        with self.assertRaises(AccountError):
            self.accounts.create("test-admin",PASSWORD,"admin")
        with self.assertRaises(AccountError):
            self.accounts.create("weak","short","reviewer")

    def test_login_requires_same_origin_custom_header_and_trusted_host(self):
        payload={"username":"test-admin","password":PASSWORD}
        self.assertEqual(self.client.post("/v1/auth/login",json=payload).status_code,403)
        self.assertEqual(self.client.post("/v1/auth/login",headers={**HEADER,"Origin":"https://evil.invalid"},json=payload).status_code,403)
        self.assertEqual(self.client.get("/health",headers={"Host":"evil.invalid"}).status_code,400)
        self.assertEqual(self.client.post("/v1/auth/login",headers={**HEADER,"Origin":"http://127.0.0.1"},json=payload).status_code,200)

    def test_interview_from_docker_mapped_port(self):
        with TestClient(self.app, base_url="http://127.0.0.1:8001") as client:
            origin = {"Origin": "http://127.0.0.1:8001"}
            login = client.post("/v1/auth/login", headers={**HEADER, **origin},
                                json={"username":"test-admin","password":PASSWORD})
            self.assertEqual(login.status_code, 200, login.text)
            headers = {**HEADER, **origin, "X-DoctorAI-CSRF":login.json()["csrf"]}
            self.assertEqual(client.post("/v1/interviews", json={}, headers=origin).status_code, 403)
            self.assertEqual(client.post("/v1/interviews", json={}, headers={**headers, "Origin":"http://127.0.0.1:8000"}).status_code, 403)
            self.assertEqual(client.post("/v1/interviews", json={}, headers={**headers, "X-DoctorAI-CSRF":"wrong"}).status_code, 403)
            result = client.post("/v1/interviews", json={}, headers=headers)
            self.assertEqual(result.status_code, 201, result.text)
            interview = result.json()
            question = interview["next_question"]
            reply = client.post(f"/v1/cases/{interview['case_id']}/interview/reply",
                                json={"question_id":question["id"],"option_id":question["choices"][0]["id"]}, headers=headers)
            self.assertEqual(reply.status_code, 200, reply.text)

    def test_auth_assets_are_versioned_and_not_cached(self):
        self.login()
        for path, script in (("/", "dashboard.js"), ("/intake", "intake.js"),
                             ("/benchmark", "benchmark.js"), ("/admin", "admin.js"),
                             ("/login", "login.js"), ("/account", "account.js"), ("/observability", "observability.js")):
            page = self.client.get(path)
            self.assertEqual(page.status_code, 200)
            self.assertIn(f"/assets/{script}?v=0.16.0", page.text)
            self.assertEqual(page.headers["cache-control"], "no-store")
            asset = self.client.get(f"/assets/{script}?v=0.16.0")
            self.assertEqual(asset.status_code, 200)
            self.assertEqual(asset.headers["cache-control"], "no-store")
        self.assertIn("window.doctorFetch", self.client.get("/assets/intake.js?v=0.16.0").text)
        self.assertEqual(self.client.get("/assets/auth.js?v=0.16.0").headers["cache-control"], "no-store")

    def test_reviewer_lifecycle_revokes_sessions_and_preserves_history(self):
        self.login()
        admin_headers = self.csrf
        with TestClient(self.app, base_url="http://127.0.0.1") as reviewer:
            payload = {"username":"test-reviewer","password":PASSWORD}
            signed = reviewer.post("/v1/auth/login", headers=HEADER, json=payload)
            self.assertEqual(signed.status_code, 200)
            token = reviewer.cookies.get(COOKIE)
            headers = {**HEADER, "X-DoctorAI-CSRF":signed.json()["csrf"]}
            case = reviewer.post("/v1/cases", headers=headers, json={"fixture":"demo-intake"})
            self.assertEqual(case.status_code, 201)
            prefix = "/v1/admin/users/test-reviewer"
            for suffix, body in (("/status", {"active":False}), ("/revoke", {}), ("/password", {"new_password":"another-synthetic-passphrase"})):
                self.assertEqual(reviewer.post(prefix+suffix, headers=headers, json=body).status_code, 403)
                self.assertEqual(self.client.post(prefix+suffix, json=body).status_code, 403)
            result = self.client.post(prefix+"/status", headers=admin_headers, json={"active":False})
            self.assertEqual(result.status_code, 200)
            self.assertFalse(result.json()["active"])
            self.assertIsNone(self.accounts.session(token))
            self.assertEqual(reviewer.get("/v1/cases").status_code, 401)
            self.assertEqual(reviewer.post("/v1/auth/login", headers=HEADER, json=payload).status_code, 401)
            self.assertEqual(self.client.get("/v1/cases/"+case.json()["id"]).status_code, 200)
            self.assertEqual(self.client.post(prefix+"/status", headers=admin_headers, json={"active":True}).status_code, 200)
            self.assertEqual(reviewer.post("/v1/auth/login", headers=HEADER, json=payload).status_code, 200)
            self.assertEqual(self.client.post(prefix+"/revoke", headers=admin_headers).json()["revoked"], 1)
            self.assertEqual(reviewer.get("/v1/auth/me").status_code, 401)
            self.assertEqual(reviewer.post("/v1/auth/login", headers=HEADER, json=payload).status_code, 200)
            replacement = "replacement-synthetic-passphrase"
            reset = self.client.post(prefix+"/password", headers=admin_headers, json={"new_password":replacement})
            self.assertEqual(reset.status_code, 200)
            self.assertEqual(reviewer.get("/v1/auth/me").status_code, 401)
            self.assertEqual(reviewer.post("/v1/auth/login", headers=HEADER, json=payload).status_code, 401)
            self.assertEqual(reviewer.post("/v1/auth/login", headers=HEADER, json={**payload,"password":replacement}).status_code, 200)
            events = self.client.get("/v1/admin/audit").json()
            for action in ("account_deactivated","account_reactivated","sessions_revoked","password_reset"):
                self.assertTrue(any(e["action"]==action and e["target"]=="test-reviewer" and e["actor"]=="account:test-admin" for e in events))
            self.assertNotIn(replacement, str(events))
            self.assertNotIn(PASSWORD, str(events))
        for suffix, body in (("/status", {"active":False}), ("/revoke", {}), ("/password", {"new_password":"another-synthetic-passphrase"})):
            self.assertEqual(self.client.post("/v1/admin/users/test-admin"+suffix, headers=admin_headers, json=body).status_code, 400)
        self.assertEqual(self.client.get("/v1/auth/me").status_code, 200)

    def test_self_password_change_requires_current_secret_and_revokes_all_sessions(self):
        self.login("test-reviewer")
        initial = self.client.cookies.get(COOKIE)
        second, _ = self.accounts.login("test-reviewer", PASSWORD)
        replacement = "self-change-synthetic-passphrase"
        path = "/v1/auth/password"
        self.assertEqual(self.client.post(path, headers=self.csrf, json={"current_password":"bad","new_password":replacement}).status_code, 400)
        self.assertEqual(self.client.post(path, json={"current_password":PASSWORD,"new_password":replacement}).status_code, 403)
        result = self.client.post(path, headers=self.csrf, json={"current_password":PASSWORD,"new_password":replacement})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIsNone(self.accounts.session(initial))
        self.assertIsNone(self.accounts.session(second))
        self.assertEqual(self.client.get("/v1/auth/me").status_code, 401)
        self.assertIsNone(self.accounts.login("test-reviewer", PASSWORD))
        self.assertIsNotNone(self.accounts.login("test-reviewer", replacement))
        self.assertTrue(any(e["action"]=="password_changed" and e["actor"]=="account:test-reviewer" for e in self.accounts.events()))
        self.assertNotIn(replacement,str(self.accounts.events()))

    def test_legacy_account_migration_is_idempotent(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.db"
            with sqlite3.connect(path) as con:
                con.execute("""CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                    role TEXT NOT NULL, password_hash BLOB NOT NULL, salt BLOB NOT NULL, created_at TEXT NOT NULL)""")
                con.execute("INSERT INTO users VALUES (1,'legacy','reviewer',?,?, 'old')", (b"hash", b"salt"))
            accounts = Accounts(path)
            self.assertTrue(accounts.users()[0]["active"])
            accounts.set_active("legacy", False, "account:test-admin")
            self.assertFalse(Accounts(path).users()[0]["active"])

    def test_bounded_throttle(self):
        limiter=LoginLimiter(limit=2,window=60)
        self.assertTrue(limiter.allow())
        self.assertTrue(limiter.allow())
        self.assertFalse(limiter.allow())
