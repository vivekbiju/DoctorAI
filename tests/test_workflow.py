import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Fixture
from app.workflow import DemoSelector, OpenAISelector, Selection, Workflow, WorkflowError


class BadSelector(DemoSelector):
    def select(self, facts, evidence):
        return Selection(evidence_ids=["UNKNOWN", "DOC-03"])


class TestWorkflow(unittest.TestCase):
    def test_both_fixture_drafts(self):
        workflow = Workflow(DemoSelector())
        for fixture in Fixture:
            with self.subTest(fixture=fixture):
                draft = workflow.run(fixture)
                self.assertEqual(draft.fixture, fixture)
                self.assertEqual(draft.steps, ["intake", "retrieve", "select", "verify"])
                self.assertEqual(draft.clinical_recommendations, ())
                self.assertEqual(draft.status, "review_required")
                self.assertEqual(len(draft.evidence), 2)
                self.assertEqual(draft.model_mode, "demo")

    def test_unrecognised_evidence_blocked(self):
        with self.assertRaises(WorkflowError):
            Workflow(BadSelector()).run(Fixture.REPORT)

    def test_openai_adapter_mock(self):
        def handle(request):
            self.assertEqual(request.url.host, "api.openai.com")
            payload = json.loads(request.content)
            self.assertFalse(payload["store"])
            self.assertEqual(payload["response_format"]["type"], "json_schema")
            return httpx.Response(200, json={"choices": [{"finish_reason":"stop","message":{"content":json.dumps({"evidence_ids":["DOC-02","DOC-03"]})}}]})
        selector = OpenAISelector("test-key-not-real", "test-model", httpx.MockTransport(handle))
        draft = Workflow(selector).run(Fixture.REPORT)
        self.assertEqual(draft.model_mode, "openai")
        self.assertEqual(draft.model_name, "test-model")

    def test_provider_failure_blocked(self):
        selector = OpenAISelector("test-key-not-real", "test-model", httpx.MockTransport(lambda r: httpx.Response(503)))
        with self.assertRaises(WorkflowError):
            Workflow(selector).run(Fixture.REPORT)

    def test_optional_graph(self):
        try:
            import langgraph.graph
        except ImportError:
            self.skipTest("Optional LangGraph package not installed")
        draft = Workflow(DemoSelector(), "langgraph").run(Fixture.REPORT)
        self.assertEqual(draft.engine, "langgraph")
        self.assertEqual(draft.steps, ["intake","retrieve","select","verify"])


class TestDraftAPI(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.path = Path(tmp) / "test.db"
        self.client = self.enterContext(TestClient(create_app(self.path, Workflow(DemoSelector()))))

    def test_draft_persists_and_is_idempotent(self):
        case = self.client.post("/v1/cases",json={"fixture":"demo-intake"}).json()
        path = f"/v1/cases/{case['id']}/draft"
        self.assertIsNone(self.client.get(path).json())
        result = self.client.post(path)
        self.assertEqual(result.status_code,200)
        draft = result.json()
        self.assertEqual(draft["clinical_recommendations"],[])
        self.assertEqual(self.client.post(path).json(),draft)
        with TestClient(create_app(self.path, Workflow(DemoSelector()))) as client:
            self.assertEqual(client.get(path).json(),draft)

    def test_reviewed_case_cannot_generate_new_draft(self):
        case = self.client.post("/v1/cases",json={"fixture":"demo-report"}).json()
        self.client.post(f"/v1/cases/{case['id']}/review",json={"decision":"accept"})
        self.assertEqual(self.client.post(f"/v1/cases/{case['id']}/draft").status_code,409)

    def test_report_draft_requires_all_verified_and_preserves_provenance(self):
        case = self.client.post("/v1/cases",json={"fixture":"demo-report"}).json()
        path = f"/v1/cases/{case['id']}"
        self.assertEqual(self.client.post(path+"/draft").status_code,409)
        report = self.client.post(path+"/report").json()
        self.assertEqual(self.client.post(path+"/draft").status_code,409)
        for item in report["observations"]:
            verified = self.client.post(path+"/report/observations/"+item["id"]+"/verify",json={"decision":"verify"}).json()
        response = self.client.post(path+"/draft")
        self.assertEqual(response.status_code,200)
        draft = response.json()
        self.assertEqual(draft["report_sha256"],report["sha256"])
        self.assertEqual(draft["verified_observations"],verified["observations"])
        self.assertEqual(draft["retrieval_method"],"tfidf-cosine-v1")
        self.assertEqual(draft["evidence"][0]["id"],"DOC-02")
        self.assertGreater(draft["evidence"][0]["score"],0)
        self.assertIn(verified["observations"][0]["source_text"]," ".join(draft["facts"]))

    def test_unsafe_output_is_not_persisted(self):
        with TestClient(create_app(self.path, Workflow(BadSelector()))) as client:
            case = client.post("/v1/cases",json={"fixture":"demo-intake"}).json()
            path = f"/v1/cases/{case['id']}/draft"
            self.assertEqual(client.post(path).status_code,422)
            self.assertIsNone(client.get(path).json())


if __name__ == "__main__":
    unittest.main()
