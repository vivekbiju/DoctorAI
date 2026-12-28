"""Run PostgreSQL integration tests only against an explicitly provisioned test server."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.accounts import Accounts, AccountError
from app.database import configured_repositories
from app.main import create_app
from app.migrate_database import backup_sqlite, migrate
from app.models import Fixture, Decision
from app.postgres import PostgresConfig, PostgresDatabase, PostgresAccounts, PostgresCaseStore
from app.store import SQLiteCaseStore, CaseAlreadyReviewed
from app.workflow import Workflow, DemoSelector

PASSWORD = "synthetic-test-passphrase-pg"
HEADER = {"X-DoctorAI-Request": "1"}


class DatabaseConfigTests(unittest.TestCase):
    def test_default_sqlite_and_explicit_config_no_fallback(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"data.db"
            with patch.dict(os.environ, {"DOCTORAI_DATABASE_BACKEND":"sqlite"}):
                backend, store, accounts = configured_repositories(path)
                self.assertEqual(backend, "sqlite")
                self.assertIsInstance(store, SQLiteCaseStore)
                self.assertIsInstance(accounts, Accounts)
            with patch.dict(os.environ, {"DOCTORAI_DATABASE_BACKEND":"invalid"}):
                with self.assertRaises(RuntimeError):
                    configured_repositories(path)
            with patch.dict(os.environ, {"DOCTORAI_DATABASE_BACKEND":"postgres","DOCTORAI_POSTGRES_PASSWORD":""}):
                with self.assertRaisesRegex(RuntimeError,"PASSWORD"):
                    configured_repositories(Path(tmp)/"not-created.db")
                self.assertFalse((Path(tmp)/"not-created.db").exists())
                self.assertEqual(configured_repositories(path, explicit_sqlite=True)[0], "sqlite")

    def test_backup_does_not_overwrite_source_or_existing_backup(self):
        with TemporaryDirectory() as tmp:
            source, backup = Path(tmp)/"source.db", Path(tmp)/"backup.db"
            store = SQLiteCaseStore(source)
            case = store.create(Fixture.INTAKE)
            backup_sqlite(source, backup)
            before = backup.read_bytes()
            self.assertEqual(SQLiteCaseStore(backup).get(case.id), case)
            with self.assertRaises(FileExistsError):
                backup_sqlite(source, backup)
            self.assertEqual(backup.read_bytes(), before)
            self.assertEqual(store.get(case.id), case)
            with self.assertRaises(RuntimeError):
                backup_sqlite(Path(tmp)/"missing.db", Path(tmp)/"other.db")


@unittest.skipUnless(os.environ.get("DOCTORAI_TEST_POSTGRES") == "1", "Explicit PostgreSQL test service not configured")
class PostgresIntegration(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql
        self.psycopg, self.sql = psycopg, sql
        self.host = os.environ.get("DOCTORAI_TEST_POSTGRES_HOST", "127.0.0.1")
        self.port = int(os.environ.get("DOCTORAI_TEST_POSTGRES_PORT", "5432"))
        self.user = os.environ.get("DOCTORAI_TEST_POSTGRES_USER", "postgres")
        self.password = os.environ["DOCTORAI_TEST_POSTGRES_PASSWORD"]
        self.name = "doctorai_test_" + uuid4().hex
        # Only a uniquely generated test database is ever created or removed.
        with self.maintenance() as con:
            con.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.name)))
        self.addCleanup(self.drop)
        self.config = PostgresConfig(self.host,self.port,self.name,self.user,self.password)
        self.db = PostgresDatabase(self.config)
        self.db.initialize()

    def maintenance(self):
        return self.psycopg.connect(host=self.host,port=self.port,dbname="postgres",user=self.user,password=self.password,autocommit=True)

    def drop(self):
        with self.maintenance() as con:
            con.execute(self.sql.SQL("DROP DATABASE {}").format(self.sql.Identifier(self.name)))

    def test_postgres_api_auth_and_persistence(self):
        accounts = PostgresAccounts(self.db)
        accounts.create("pgadmin", PASSWORD, "admin")
        with self.assertRaises(AccountError):
            accounts.create("pgadmin", PASSWORD, "admin")
        app = create_app(workflow=Workflow(DemoSelector()), postgres_config=self.config)
        with TestClient(app, base_url="http://127.0.0.1") as c:
            self.assertEqual(c.get("/health").json()["storage"], "postgres")
            self.assertEqual(c.get("/v1/cases").status_code, 401)
            login = c.post("/v1/auth/login", headers=HEADER, json={"username":"pgadmin","password":PASSWORD})
            self.assertEqual(login.status_code, 200, login.text)
            headers = {**HEADER, "X-DoctorAI-CSRF":login.json()["csrf"]}
            response = c.post("/v1/cases", headers=headers, json={"fixture":"demo-intake"})
            self.assertEqual(response.status_code, 201, response.text)
            case = response.json()
            path = f"/v1/cases/{case['id']}/draft"
            result = c.post(path, headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            draft = result.json()
            self.assertEqual(c.get("/v1/observability").json()["system"]["storage"], "postgres")
            self.assertEqual(c.post("/v1/admin/users", headers=headers, json={"username":"pgreviewer","password":PASSWORD,"role":"reviewer"}).status_code,201)
            reviewer = accounts.login("pgreviewer", PASSWORD)
            self.assertIsNotNone(reviewer)
            self.assertEqual(c.post("/v1/admin/users/pgreviewer/status", headers=headers, json={"active":False}).status_code,200)
            self.assertIsNone(accounts.session(reviewer[0]))
            self.assertIsNone(accounts.login("pgreviewer", PASSWORD))
        with TestClient(create_app(workflow=Workflow(DemoSelector()), postgres_config=self.config, auth_required=False)) as c:
            self.assertEqual(c.get(path).json(), draft)

    def test_postgres_competing_reviews_are_atomic(self):
        store = PostgresCaseStore(self.db)
        case = store.create(Fixture.INTAKE)
        def review(decision):
            try:
                store.review(case.id, decision)
                return "ok"
            except CaseAlreadyReviewed:
                return "blocked"
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(review, [Decision.ACCEPT, Decision.REJECT]))
        self.assertCountEqual(outcomes, ["ok","blocked"])
        self.assertEqual(len(store.get(case.id).events), 2)

    def test_sqlite_migration_preserves_all_records_and_rejects_repeat(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"source.db"
            backup = Path(tmp)/"backup.db"
            sqlite = SQLiteCaseStore(path)
            accounts = Accounts(path)
            accounts.create("migrated", PASSWORD,"admin")
            accounts.create("disabled", PASSWORD,"reviewer")
            accounts.set_active("disabled",False,"account:migrated")
            old_token, _ = accounts.login("migrated",PASSWORD)
            case = sqlite.create(Fixture.REPORT,"account:migrated")
            report = sqlite.create_report(case.id)
            for item in report.observations:
                report = sqlite.verify_observation(case.id,item.id,"verify")
            draft = Workflow(DemoSelector()).run(Fixture.REPORT, report=report)
            sqlite.save_draft(case.id,draft)
            sqlite.review(case.id,Decision.ACCEPT,"account:migrated")
            interview = sqlite.create_interview()
            counts = migrate(path,backup,self.db)
            self.assertEqual(counts["users"],2)
            self.assertEqual(counts["cases"],2)
            target, target_accounts = PostgresCaseStore(self.db), PostgresAccounts(self.db)
            self.assertEqual(target.get(case.id),sqlite.get(case.id))
            self.assertEqual(target.get_draft(case.id),draft)
            self.assertEqual(target.get_report_pdf(case.id),sqlite.get_report_pdf(case.id))
            self.assertEqual(target.get_report(case.id),report)
            self.assertEqual(target.get_interview(interview.case_id),interview)
            self.assertEqual(target_accounts.users(),accounts.users())
            self.assertIsNone(target_accounts.session(old_token))
            self.assertIsNone(target_accounts.login("disabled",PASSWORD))
            self.assertIsNotNone(target_accounts.login("migrated",PASSWORD))
            self.assertIsNotNone(accounts.session(old_token))
            target_accounts.create("newuser", PASSWORD,"reviewer")
            new_case = target.create(Fixture.INTAKE)
            self.assertGreater(new_case.events[0].id, max(e.id for c in sqlite.list() for e in c.events))
            with self.assertRaisesRegex(RuntimeError,"not empty"):
                migrate(path,Path(tmp)/"second-backup.db",self.db)
            self.assertEqual(len(target.list()),3)
