"""CI-only HTTP smoke check against a fresh local Docker Compose project."""
import argparse
import json
import os
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import Request, build_opener, HTTPCookieProcessor, urlopen
from urllib.error import HTTPError

BASE = "http://127.0.0.1:8000"
OPENER = build_opener(HTTPCookieProcessor(CookieJar()))
CSRF = ""


def get_json(path: str, payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(BASE + path, data=body, headers={"Content-Type": "application/json", "X-DoctorAI-Request":"1", "X-DoctorAI-CSRF": CSRF})
    with OPENER.open(request, timeout=30) as response:
        return json.load(response)


def check_service() -> None:
    global CSRF
    try:
        urlopen(BASE + "/v1/cases", timeout=5)
        raise AssertionError("Unauthenticated case access was allowed.")
    except HTTPError as exc:
        assert exc.code == 401
    account = get_json("/v1/auth/login", {"username":"ci-admin", "password":os.environ["DOCTORAI_CI_PASSWORD"]})
    assert account["role"] == "admin"
    CSRF = account["csrf"]
    health = get_json("/health")
    assert health["status"] == "ok"
    assert health["storage"] == os.environ.get("DOCTORAI_CI_STORAGE", "sqlite")
    assert health["clinical_use"] is False
    assert health["model_mode"] == "demo"
    assert health["workflow_engine"] == "langgraph"
    config = get_json("/v1/benchmark/config")
    assert config["enabled"] is False
    assert all(provider["configured"] is False for provider in config["providers"])


def create(state_file: Path) -> None:
    check_service()
    case = get_json("/v1/cases", {"fixture": "demo-intake"})
    assert case["fixture"] == "demo-intake"
    assert case["events"][0]["actor"] == "account:ci-admin"
    draft = get_json(f"/v1/cases/{case['id']}/draft", {})
    assert draft["model_mode"] == "demo"
    assert draft["engine"] == "langgraph"
    assert draft["clinical_recommendations"] == []
    assert set(e["id"] for e in draft["evidence"]) == {"DOC-01", "DOC-03"}
    evaluation = get_json("/v1/evaluation/offline", {})
    assert evaluation["total"] == evaluation["passed"] == 50
    metrics = get_json("/v1/observability")
    assert metrics["providers"]["attempts"] == 0
    assert metrics["providers"]["estimated_usd"] is None
    assert any(r["route"] == "/v1/cases/{case_id}/draft" for r in metrics["api"]["routes"])
    assert case["id"] not in json.dumps(metrics)
    assert get_json("/v1/observability")["api"]["requests"] == metrics["api"]["requests"]
    state_file.write_text(json.dumps({"case_id": case["id"], "draft": draft, "metrics_started_at": metrics["started_at"]}), encoding="utf-8")
    print("Container health, offline workflow and 50 evaluation scenarios passed.")


def verify(state_file: Path) -> None:
    check_service()
    state = json.loads(state_file.read_text(encoding="utf-8"))
    case = get_json(f"/v1/cases/{state['case_id']}")
    assert case["fixture"] == "demo-intake"
    assert get_json(f"/v1/cases/{case['id']}/draft") == state["draft"]
    metrics = get_json("/v1/observability")
    assert metrics["started_at"] != state["metrics_started_at"]
    assert metrics["providers"]["attempts"] == 0
    print("Application recreated; case and draft persisted; process metrics reset.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["create", "verify"])
    parser.add_argument("state_file", type=Path)
    args = parser.parse_args()
    (create if args.phase == "create" else verify)(args.state_file)
