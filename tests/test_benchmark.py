import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.benchmark import comparison, estimate
from app.main import create_app as _create_app

def create_app(*args, **kwargs):
    return _create_app(*args, auth_required=False, **kwargs)

from app.models import Fixture
from app.workflow import DemoSelector, GeminiSelector, OpenAISelector, Workflow, WorkflowError, ProviderError


def gemini_response(request, ids=None):
    body = json.loads(request.content)
    allowed = body["generationConfig"]["responseJsonSchema"]["properties"]["evidence_ids"]["items"]["enum"]
    return httpx.Response(200, json={
        "responseId": "gemini-mock", "modelVersion": "gemini-3.5-flash-lite",
        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 10, "thoughtsTokenCount": 5},
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps({"evidence_ids": allowed if ids is None else ids})}]}}],
    })


def openai_response(request):
    body = json.loads(request.content)
    allowed = body["response_format"]["json_schema"]["schema"]["properties"]["evidence_ids"]["items"]["enum"]
    return httpx.Response(200, json={
        "id": "openai-mock", "model": "gpt-6-luna", "usage": {"prompt_tokens": 100, "completion_tokens": 10},
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"evidence_ids": allowed})}}],
    })


def mock_selectors(gemini=gemini_response):
    return {
        "openai": OpenAISelector("fake-openai", "gpt-6-luna", httpx.MockTransport(openai_response)),
        "gemini": GeminiSelector("fake-gemini", "gemini-3.5-flash-lite", httpx.MockTransport(gemini)),
    }


class GeminiTests(unittest.TestCase):
    def test_gemini_contract(self):
        def handler(req):
            self.assertEqual(req.url.host, "generativelanguage.googleapis.com")
            self.assertTrue(req.url.path.endswith("gemini-3.5-flash-lite:generateContent"))
            self.assertEqual(req.headers["x-goog-api-key"], "fake-key")
            self.assertNotIn("fake-key", str(req.url))
            config = json.loads(req.content)["generationConfig"]
            self.assertEqual(config["responseMimeType"], "application/json")
            self.assertEqual(config["thinkingConfig"]["thinkingLevel"], "MINIMAL")
            return gemini_response(req)
        selector = GeminiSelector("fake-key", "gemini-3.5-flash-lite", httpx.MockTransport(handler))
        draft = Workflow(selector).run(Fixture.INTAKE)
        self.assertEqual(draft.model_mode, "gemini")
        self.assertEqual(draft.inference.provider, "gemini")
        self.assertEqual(draft.inference.output_tokens, 15)
        self.assertEqual(draft.clinical_recommendations, ())
        self.assertAlmostEqual(estimate(selector.name, draft.inference), 0.0000675)

    def test_invalid_ids_blocked(self):
        selector = mock_selectors(lambda r: gemini_response(r, ["DOC-03", "UNRECOGNIZED"]))["gemini"]
        with self.assertRaises(WorkflowError):
            Workflow(selector).run(Fixture.INTAKE)

    def test_quota_sanitized(self):
        selector = mock_selectors(lambda _: httpx.Response(429, json={"error":"secret body"}))["gemini"]
        with self.assertRaises(ProviderError) as caught:
            Workflow(selector).run(Fixture.INTAKE)
        self.assertIn("quota", str(caught.exception))
        self.assertNotIn("secret body", str(caught.exception))

    def test_refusal_blocked(self):
        selector = mock_selectors(lambda _: httpx.Response(200, json={"promptFeedback":{"blockReason":"SAFETY"}}))["gemini"]
        with self.assertRaises(ProviderError):
            Workflow(selector).run(Fixture.INTAKE)

    def test_reject_invalid_model_path(self):
        with self.assertRaises(RuntimeError):
            GeminiSelector("fake-key", "../bad?key=evil")


class BenchmarkTests(unittest.TestCase):
    def test_balanced_run(self):
        result = comparison(mock_selectors(), 2)
        self.assertEqual(len(result["results"]), 8)
        for summary in result["summaries"]:
            self.assertEqual(summary["attempts"], 4)
            self.assertEqual(summary["gate_passed"], 4)
            self.assertEqual(summary["schema_valid"], 4)
            self.assertEqual(summary["cost_coverage"], 4)
        self.assertEqual(result["summaries"][1]["input_tokens"], 400)
        self.assertEqual(result["summaries"][1]["output_tokens"], 60)

    def test_failure_counted_not_zero_cost(self):
        result = comparison(mock_selectors(lambda _: httpx.Response(429)), 1)
        gemini = result["summaries"][1]
        self.assertEqual(gemini["attempts"], 2)
        self.assertEqual(gemini["gate_passed"], 0)
        self.assertIsNone(gemini["estimated_usd"])
        self.assertIsNone(gemini["input_tokens"])
        self.assertEqual(gemini["cost_coverage"], 0)

    def test_shape_and_gate_distinct(self):
        result = comparison(mock_selectors(lambda r: gemini_response(r, ["DOC-03"])), 1)
        gemini = result["summaries"][1]
        self.assertEqual(gemini["schema_valid"], 2)
        self.assertEqual(gemini["gate_passed"], 0)
        self.assertEqual(gemini["cost_coverage"], 2)

    def test_unknown_prices_not_guessed(self):
        result = comparison(mock_selectors(), 1)
        from app.workflow import InferenceTrace
        trace = InferenceTrace.model_validate(result["results"][0]["trace"])
        self.assertIsNone(estimate("arbitrary-model", trace))

    def test_benchmark_endpoint_gated_and_non_mutating(self):
        with TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp) / "test.db", Workflow(DemoSelector()))) as client:
            with patch("app.main.configured_selectors", return_value=mock_selectors()), patch.dict(os.environ, {"DOCTORAI_ENABLE_BENCHMARK":"0"}):
                self.assertEqual(client.get("/benchmark").status_code, 200)
                self.assertFalse(client.get("/v1/benchmark/config").json()["enabled"])
                self.assertEqual(client.post("/v1/benchmark",json={"confirm_live":True}).status_code,403)
            with patch("app.main.configured_selectors", return_value=mock_selectors()), patch.dict(os.environ, {"DOCTORAI_ENABLE_BENCHMARK":"1"}):
                cfg = client.get("/v1/benchmark/config").json()
                self.assertNotIn("fake-", json.dumps(cfg))
                for payload in [{"confirm_live":False}, {"confirm_live":True,"repeats":4}, {"confirm_live":True,"prompt":"real data"}]:
                    self.assertEqual(client.post("/v1/benchmark",json=payload).status_code,422)
                response = client.post("/v1/benchmark",json={"confirm_live":True,"repeats":1})
                self.assertEqual(response.status_code,200)
                self.assertEqual(len(response.json()["results"]),4)
                self.assertEqual(client.get("/v1/cases").json(), [])
