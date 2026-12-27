"""CI-only HTTP smoke check against a fresh local Docker Compose project."""
import argparse
import json
from pathlib import Path
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"


def get_json(path: str, payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(BASE + path, data=body, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def check_service() -> None:
    health = get_json("/health")
    assert health["status"] == "ok"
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
    draft = get_json(f"/v1/cases/{case['id']}/draft", {})
    assert draft["model_mode"] == "demo"
    assert draft["engine"] == "langgraph"
    assert draft["clinical_recommendations"] == []
    assert set(e["id"] for e in draft["evidence"]) == {"DOC-01", "DOC-03"}
    evaluation = get_json("/v1/evaluation/offline", {})
    assert evaluation["total"] == evaluation["passed"] == 50
    state_file.write_text(json.dumps({"case_id": case["id"], "draft": draft}), encoding="utf-8")
    print("Container health, offline workflow and 50 evaluation scenarios passed.")


def verify(state_file: Path) -> None:
    check_service()
    state = json.loads(state_file.read_text(encoding="utf-8"))
    case = get_json(f"/v1/cases/{state['case_id']}")
    assert case["fixture"] == "demo-intake"
    assert get_json(f"/v1/cases/{case['id']}/draft") == state["draft"]
    print("Container recreated; SQLite case and draft persisted.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["create", "verify"])
    parser.add_argument("state_file", type=Path)
    args = parser.parse_args()
    (create if args.phase == "create" else verify)(args.state_file)
