"""Optional offline screenshots. Uses a fresh temporary DB, never the user's data.

Requires playwright and a locally installed Chromium (or Playwright Chromium).
Run from repo root: python -m scripts.capture_portfolio
"""
import os
from pathlib import Path
import secrets
import socket
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep

import uvicorn
from playwright.sync_api import sync_playwright, expect
from app.accounts import Accounts
from app.main import create_app
from app.models import Fixture, Decision
from app.store import SQLiteCaseStore
from app.workflow import DemoSelector, Workflow


def main():
    output = Path(__file__).resolve().parents[1]/"docs"/"screenshots"
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"demo.db"
        store, workflow = SQLiteCaseStore(path), Workflow(DemoSelector())
        password = secrets.token_urlsafe(24)
        Accounts(path).create("demo-admin", password, "admin")
        accepted = store.create(Fixture.INTAKE, "account:demo-admin")
        store.save_draft(accepted.id, workflow.run(Fixture.INTAKE))
        store.review(accepted.id, Decision.ACCEPT, "account:demo-admin")
        rejected = store.create(Fixture.INTAKE)
        store.review(rejected.id, Decision.REJECT)
        case = store.create(Fixture.INTAKE)
        store.save_draft(case.id, workflow.run(Fixture.INTAKE))
        report_case = store.create(Fixture.REPORT)
        report = store.create_report(report_case.id)
        for item in report.observations:
            report = store.verify_observation(report_case.id,item.id,"verify")
        store.save_draft(report_case.id, workflow.run(Fixture.REPORT,report=report))
        app = create_app(path, workflow)
        # Explicit demo workflow and temporary database; ensure the benchmark
        # config does not expose even the presence of a real key.
        for key in ("GEMINI_API_KEY","OPENAI_API_KEY"):
            os.environ[key] = ""
        os.environ["DOCTORAI_ENABLE_BENCHMARK"] = "0"
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started: break
                sleep(0.05)
            else: raise RuntimeError("Local screenshot app failed to start.")
            base = f"http://127.0.0.1:{port}"
            with sync_playwright() as p:
                executable = os.environ.get("DOCTORAI_CHROMIUM")
                browser = p.chromium.launch(executable_path=executable, headless=True, args=["--no-sandbox"])
                page = browser.new_page(viewport={"width":1440,"height":1000}, device_scale_factor=1)
                page.goto(base+"/login")
                page.locator("#username").fill("demo-admin")
                page.locator("#password").fill(password)
                page.locator("#sign-in").click()
                page.wait_for_url(base+"/")
                page.goto(base+"/?case="+str(case.id))
                page.wait_for_selector("#detail:visible")
                page.wait_for_selector(".account-box")
                expect(page.locator("#draft-mode")).to_contain_text("Deterministic demo", timeout=15000)
                page.screenshot(path=str(output/"review-workspace.jpg"),type="jpeg",quality=78,full_page=True)
                page.goto(base+"/?case="+str(report_case.id))
                page.wait_for_selector("#report-output:visible")
                expect(page.locator("#verification-summary")).to_contain_text("3/3 fields verified", timeout=15000)
                page.screenshot(path=str(output/"document-review.jpg"),type="jpeg",quality=78,full_page=True)
                page.goto(base+"/benchmark")
                page.locator("#offline-run").click()
                page.wait_for_selector("#offline-results:visible")
                page.screenshot(path=str(output/"offline-evaluation.jpg"),type="jpeg",quality=78,full_page=True)
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            sock.close()
    print("Captured offline synthetic portfolio screenshots.")


if __name__ == "__main__":
    main()
