import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


class TestDoctorAI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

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

    def test_unknown_case(self):
        self.assertEqual(self.client.get(f"/v1/cases/{uuid4()}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
