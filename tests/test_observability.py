import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.accounts import Accounts
from app.main import create_app
from app.observability import Metrics
from app.workflow import DemoSelector, Workflow, ProviderResult, ProviderError, InferenceTrace, Selection


class MockLive:
    mode = "gemini"
    name = "gemini-3.5-flash-lite"

    def __init__(self, fail=False):
        self.calls = 0
        self.fail = fail

    def select(self, facts, evidence):
        self.calls += 1
        if self.fail:
            raise ProviderError("private-test-provider-error")
        return ProviderResult(selection=Selection(evidence_ids=[e.id for e in evidence]),
                              trace=InferenceTrace(provider="gemini", response_id="private-test-response-id",
                                  model=self.name, input_tokens=100, output_tokens=20, latency_ms=4))


class ObservabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.db = Path(tmp)/"test.db"

    def test_bounded_window_percentiles_and_missing_coverage(self):
        m = Metrics(request_limit=3, provider_limit=2)
        for n in range(1, 6):
            m.api("GET", "/v1/example", 500 if n == 5 else 200, n)
        m.inference("gemini", "draft", "selected", 1, None, "unknown")
        trace = InferenceTrace(provider="gemini", response_id="private", model="gemini-3.5-flash-lite", input_tokens=100, output_tokens=20, latency_ms=2)
        m.inference("gemini", "draft", "selected", 2, trace, trace.model)
        m.inference("gemini", "draft", "provider_error", 3, None, trace.model)
        data = m.snapshot()
        self.assertEqual(data["api"]["requests"], 3)
        self.assertEqual(data["api"]["total_since_start"], 5)
        self.assertEqual(data["api"]["p95_ms"], 5)
        self.assertEqual(data["api"]["mean_ms"], 4)
        self.assertEqual(data["api"]["server_errors"], 1)
        self.assertEqual(data["providers"]["attempts"], 2)
        self.assertEqual(data["providers"]["total_since_start"], 3)
        self.assertEqual(data["providers"]["input_tokens"], 100)
        self.assertEqual(data["providers"]["input_tokens_coverage"], 1)
        self.assertEqual(data["providers"]["failures"], 1)
        self.assertNotIn("private", json.dumps(data))

    def test_api_templates_and_logs_omit_secrets_and_metrics_polling(self):
        with TestClient(create_app(self.db, Workflow(DemoSelector()), auth_required=False)) as c, self.assertLogs("uvicorn.error", level="INFO") as logs:
            case = c.post("/v1/cases", json={"fixture":"demo-intake"}).json()
            c.get("/v1/cases/" + case["id"] + "?secret=private-query-marker")
            c.get("/v1/not-a-route-private-path-marker")
            c.post("/v1/cases", json={"fixture":"private-body-marker"})
            c.get("/health")
            first = c.get("/v1/observability").json()
            second = c.get("/v1/observability").json()
        self.assertEqual(first["api"]["requests"], 4)
        self.assertEqual(second["api"]["requests"], 4)
        self.assertEqual(first["api"]["client_errors"], 2)
        self.assertEqual(first["providers"]["attempts"], 0)
        self.assertIsNone(first["providers"]["estimated_usd"])
        self.assertTrue(any(r["route"] == "/v1/cases/{case_id}" for r in first["api"]["routes"]))
        text = json.dumps(first) + " ".join(logs.output)
        for secret in (case["id"], "private-query-marker", "private-path-marker", "private-body-marker"):
            self.assertNotIn(secret, text)

    def test_admin_only_metrics_and_public_health(self):
        app = create_app(self.db, Workflow(DemoSelector()))
        with TestClient(app, base_url="http://127.0.0.1") as c:
            Accounts(self.db).create("tester", "synthetic-test-password!", "reviewer")
            Accounts(self.db).create("testadmin", "synthetic-test-password!", "admin")
            self.assertEqual(c.get("/health").status_code, 200)
            self.assertEqual(c.get("/v1/observability").status_code, 401)
            self.assertEqual(c.get("/observability", follow_redirects=False).status_code, 303)
            headers = {"X-DoctorAI-Request":"1"}
            for username, expected in (("tester", 403), ("testadmin", 200)):
                self.assertEqual(c.post("/v1/auth/login", headers=headers, json={"username":username,"password":"synthetic-test-password!"}).status_code, 200)
                self.assertEqual(c.get("/v1/observability").status_code, expected)
                self.assertEqual(c.get("/observability", follow_redirects=False).status_code, 303 if expected == 403 else 200)
            self.assertNotIn("synthetic-test-password", c.get("/v1/observability").text)

    def test_live_draft_cached_draft_and_benchmark_attribution(self):
        selector = MockLive()
        with TestClient(create_app(self.db, Workflow(selector), auth_required=False)) as c:
            case = c.post("/v1/cases", json={"fixture":"demo-intake"}).json()
            path = f"/v1/cases/{case['id']}/draft"
            self.assertEqual(c.post(path).status_code, 200)
            self.assertEqual(c.post(path).status_code, 200)
            self.assertEqual(c.post("/v1/evaluation/offline").status_code, 200)
            self.assertEqual(selector.calls, 1)
            with patch.dict(os.environ, {"DOCTORAI_ENABLE_BENCHMARK":"1"}), patch("app.main.configured_selectors", return_value={"gemini":selector}):
                result = c.post("/v1/benchmark", json={"repeats":1,"providers":["gemini"],"confirm_live":True})
            self.assertEqual(result.status_code, 200, result.text)
            stats = c.get("/v1/observability").json()["providers"]
            self.assertEqual(stats["attempts"], 3)
            self.assertEqual(stats["input_tokens"], 300)
            self.assertEqual(stats["output_tokens"], 60)
            self.assertEqual(stats["estimated_usd_coverage"], 3)
            groups = {row["source"]:row for row in stats["groups"]}
            self.assertEqual(groups["draft"]["attempts"], 1)
            self.assertEqual(groups["benchmark"]["attempts"], 2)
            self.assertNotIn("private-test-response-id", json.dumps(stats))
        with TestClient(create_app(self.db, Workflow(DemoSelector()), auth_required=False)) as c:
            self.assertEqual(c.get("/v1/observability").json()["providers"]["attempts"], 0)
            self.assertEqual(c.get(path).status_code, 200)

    def test_failed_provider_no_token_or_cost_and_no_draft(self):
        with TestClient(create_app(self.db, Workflow(MockLive(fail=True)), auth_required=False)) as c:
            case = c.post("/v1/cases", json={"fixture":"demo-intake"}).json()
            path = f"/v1/cases/{case['id']}/draft"
            self.assertEqual(c.post(path).status_code, 502)
            self.assertIsNone(c.get(path).json())
            data = c.get("/v1/observability").json()
            self.assertEqual(data["api"]["server_errors"], 1)
            self.assertEqual(data["providers"]["failures"], 1)
            self.assertIsNone(data["providers"]["input_tokens"])
            self.assertIsNone(data["providers"]["estimated_usd"])
            self.assertNotIn("private-test-provider-error", json.dumps(data))
