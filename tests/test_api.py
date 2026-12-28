import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import create_app as _create_app

def create_app(*args, **kwargs):
    return _create_app(*args, auth_required=False, **kwargs)

from app.models import Decision, Fixture
from app.store import CaseAlreadyReviewed, SQLiteCaseStore


class TestDoctorAI(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db_path = Path(directory) / "test.db"
        self.client = self.enterContext(TestClient(create_app(self.db_path)))

    def create(self):
        response = self.client.post("/v1/cases", json={"fixture": "demo-report"})
        self.assertEqual(response.status_code, 201)
        return response.json()

    def test_dashboard(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Review workspace", response.text)
        self.assertEqual(self.client.get("/assets/dashboard.js").status_code, 200)
        self.assertEqual(self.client.get("/assets/styles.css").status_code, 200)

    def test_health(self):
        self.assertEqual(self.client.get("/health").json()["clinical_use"], False)

    def test_create_and_retrieve(self):
        case = self.create()
        self.assertTrue(case["synthetic"])
        self.assertTrue(case["review_required"])
        self.assertEqual(case["clinical_recommendations"], [])
        self.assertEqual(self.client.get(f"/v1/cases/{case['id']}").json(), case)

    def test_review_is_terminal(self):
        case = self.create()
        path = f"/v1/cases/{case['id']}/review"
        result = self.client.post(path, json={"decision": "accept"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["status"], "reviewed")
        self.assertFalse(result.json()["review_required"])
        self.assertEqual(self.client.post(path, json={"decision": "reject"}).status_code, 409)

    def test_reject(self):
        case = self.create()
        result = self.client.post(f"/v1/cases/{case['id']}/review", json={"decision": "reject"})
        self.assertEqual(result.json()["status"], "rejected")

    def test_reject_arbitrary_payloads(self):
        self.assertEqual(self.client.post("/v1/cases", json={"fixture": "real-patient"}).status_code, 422)
        self.assertEqual(self.client.post("/v1/cases", json={"fixture": "demo-intake", "patient_name": "example"}).status_code, 422)

    def test_persistent_case_and_events(self):
        case = self.create()
        path = f"/v1/cases/{case['id']}/review"
        result = self.client.post(path, json={"decision": "accept"}).json()
        with TestClient(create_app(self.db_path)) as new_client:
            retrieved = new_client.get(f"/v1/cases/{case['id']}").json()
            self.assertEqual(retrieved, result)
            self.assertEqual([e["event_type"] for e in retrieved["events"]], ["created", "accepted"])
            self.assertEqual([e["actor"] for e in retrieved["events"]], ["demo-system", "simulated-reviewer"])
            self.assertEqual(len(new_client.get("/v1/cases").json()), 1)

    def test_concurrent_reviews_only_one_succeeds(self):
        store = SQLiteCaseStore(self.db_path)
        case = store.create(Fixture.REPORT)
        def review(decision):
            try:
                store.review(case.id, decision)
                return True
            except CaseAlreadyReviewed:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(review, [Decision.ACCEPT, Decision.REJECT]))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(len(store.get(case.id).events), 2)

    def test_upgrade_existing_v1_database(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "old.db"
            store = SQLiteCaseStore(path)
            case = store.create(Fixture.REPORT)
            with sqlite3.connect(path) as conn:
                conn.execute("DROP TABLE case_drafts")
                conn.execute("DROP TABLE case_reports")
                conn.execute("DROP TABLE case_interviews")
                conn.execute("PRAGMA user_version=1")
            upgraded = SQLiteCaseStore(path)
            self.assertEqual(upgraded.get(case.id), case)
            self.assertIsNone(upgraded.get_draft(case.id))

    def test_unknown_case(self):
        self.assertEqual(self.client.get(f"/v1/cases/{uuid4()}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
