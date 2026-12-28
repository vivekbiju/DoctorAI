import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.evaluation import offline_evaluation, valid_scenarios, live_sample
from app.main import create_app as _create_app

def create_app(*args, **kwargs):
    return _create_app(*args, auth_required=False, **kwargs)

from app.workflow import DemoSelector, Workflow
from test_benchmark import mock_selectors


class OfflineEvaluationTests(unittest.TestCase):
    def test_dataset_has_50_unique_cases_and_expected_outcomes(self):
        data = offline_evaluation()
        self.assertEqual(data["total"], 50)
        self.assertEqual(data["passed"], 50)
        self.assertEqual(len({r["id"] for r in data["results"]}), 50)
        self.assertEqual(data["live_api_calls"], 0)
        self.assertFalse(data["clinical_validation"])
        self.assertEqual({r["category"]:r["total"] for r in data["summaries"]},
                         {"valid workflow":30, "evidence gate":8, "JSON schema":6, "input gate":6})

    def test_interview_variants_cover_known_and_unknown_fields(self):
        scenarios = valid_scenarios()
        interviews = [s for s in scenarios if s.interview]
        self.assertEqual(len(interviews), 28)
        self.assertEqual(len({tuple(a.option_id for a in s.interview.answers) for s in interviews}), 28)
        self.assertTrue(any(not s.expected_missing for s in interviews))
        self.assertTrue(any(len(s.expected_missing) == 4 for s in interviews))
        self.assertEqual(len(live_sample()), 6)
        self.assertEqual(len({s.id for s in live_sample()}), 6)

    def test_offline_endpoint_without_provider_configuration(self):
        with TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp) / "test.db", Workflow(DemoSelector()))) as client:
            with patch("app.main.configured_selectors", side_effect=AssertionError("No provider configuration should be accessed")):
                response = client.post("/v1/evaluation/offline")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["passed"], 50)
                self.assertEqual(client.get("/v1/cases").json(), [])


class SelectableLiveBenchmarkTests(unittest.TestCase):
    def test_gemini_only_with_missing_openai_key(self):
        selectors = {"gemini": mock_selectors()["gemini"]}
        with TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp) / "test.db", Workflow(DemoSelector()))) as client:
            with patch.dict(os.environ, {"DOCTORAI_ENABLE_BENCHMARK": "1"}), patch("app.main.configured_selectors", return_value=selectors):
                config = client.get("/v1/benchmark/config").json()
                self.assertFalse(config["providers"][0]["configured"])
                self.assertTrue(config["providers"][1]["configured"])
                self.assertNotIn("fake-gemini", json.dumps(config))
                response = client.post("/v1/benchmark", json={"confirm_live":True,"providers":["gemini"],"suite":"varied"})
                self.assertEqual(response.status_code,200)
                result = response.json()
                self.assertEqual(len(result["results"]),6)
                self.assertEqual(result["summaries"][0]["expected_match"],6)
                self.assertEqual([s["provider"] for s in result["summaries"]], ["gemini"])
                self.assertEqual(len({r["scenario_id"] for r in result["results"]}),6)
                self.assertEqual(client.get("/v1/cases").json(),[])
                self.assertEqual(client.post("/v1/benchmark", json={"confirm_live":True,"providers":["openai"]}).status_code,409)
                for payload in [
                    {"providers":[]}, {"providers":["gemini","gemini"]}, {"providers":["demo"]},
                    {"providers":["openai","gemini"],"suite":"varied","repeats":2},
                    {"providers":["gemini"],"suite":"varied","repeats":3},
                    {"providers":["gemini"],"suite":"unknown"},
                ]:
                    self.assertEqual(client.post("/v1/benchmark",json={"confirm_live":True,**payload}).status_code,422)

    def test_varied_both_providers_correct_call_count(self):
        from app.benchmark import comparison
        result = comparison(mock_selectors(), 1, ["gemini", "openai"], "varied")
        self.assertEqual(len(result["results"]),12)
        self.assertTrue(all(s["expected_match"] == 6 for s in result["summaries"]))
