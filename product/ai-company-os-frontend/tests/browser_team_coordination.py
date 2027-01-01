"""Exercise built Next UI + local TestClient routes. No company session or model outside this process."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit
import unittest  # keeps the isolated company service from loading a persisted roster

from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

FRONT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FRONT.parent / "ai-company-os-backend"))

from app.api.ceo_command_router import reset_ceo_service_for_tests, router
from app.api.company_session import CompanySession, company_session
from app.api.multi_floor_office_router import reset_world_service_for_tests


def exercise(port):
    reset_world_service_for_tests()
    ceo = reset_ceo_service_for_tests()
    session = CompanySession(ceo, "human-ceo-h01", 4, 256, t1_dispatch_authorized=True)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[company_session] = lambda: session
    client = TestClient(app)
    origin = f"http://127.0.0.1:{port}"
    seen, errors = [], []

    def serve(route):
        req = route.request
        path = urlsplit(req.url).path
        if not req.url.startswith(origin + "/"):
            return route.abort()
        if not path.startswith("/api/"):
            return route.continue_()
        if path not in {"/api/ceo/ai-ceo/" + suffix for suffix in ("policy", "briefing", "plan", "execute")}:
            return route.fulfill(status=401, json={"outcome": "NO_FIXTURE"})
        if req.method == "GET":
            result = client.get(path.replace("/api/ceo/", "/api/v1/ceo/"))
        elif req.method == "POST" and path.endswith(("/plan", "/execute")):
            body = req.post_data_json
            seen.append((path, body.get("routing")))
            result = client.post(path.replace("/api/ceo/", "/api/v1/ceo/"), json={**body, "mode":"mock"})
        else:
            return route.abort()
        return route.fulfill(status=result.status_code, json=result.json())

    with sync_playwright() as pw:
        args = {"channel": "chrome"} if os.name == "nt" else {}
        browser = pw.chromium.launch(headless=True, **args)
        try:
            page = browser.new_page(viewport={"width":1280,"height":880}, service_workers="block")
            page.set_default_timeout(8000)
            page.on("pageerror", lambda e: errors.append(type(e).__name__))
            page.route("**/*", serve)
            page.goto(origin, wait_until="networkidle")
            goal = page.get_by_test_id("ai-ceo-goal-input")
            expect(goal).to_be_visible()
            page.locator('details.legacy-drawer summary').filter(has_text="Manuel Görev").first.click()
            page.locator("#pilot-goal").fill("API ve pazar araştırması")
            page.get_by_role("button", name="CEO ile ekip planla").click()
            expect(goal).to_have_value("API ve pazar araştırması")
            assert not seen
            panel = page.get_by_role("group", name="Görev dağılımı")
            mode = panel.locator("select").first
            mode.select_option("specialist")
            execute = page.get_by_test_id("ai-ceo-execute-btn")
            expect(execute).to_be_disabled()
            panel.locator("select").nth(1).select_option("cat-engineering-core-systems")
            expect(execute).to_be_enabled()
            mode.select_option("auto")
            panel.locator("select").last.select_option("discussion")
            page.get_by_test_id("ai-ceo-plan-btn").click()
            plan = page.get_by_role("region", name="Planlanan görev akışı")
            expect(plan.get_by_text("Karşı görüş", exact=True)).to_be_visible()
            expect(plan.get_by_text("Devir değerlendirmesi", exact=True)).to_be_visible()
            assert not ceo.world.workflow_runs
            execute.click()
            history = page.get_by_role("region", name="Ekip görüşmeleri")
            expect(history).to_contain_text("Sentetik test")
            history.get_by_text("Yanıt", exact=True).click()
            expect(history.locator("details[open] p")).to_contain_text("[MOCK:")
            assert len(seen)==2 and seen[0][1]==seen[1][1] and seen[0][1]["target"]==""
            assert len(ceo.world.workflow_runs)==1 and ceo.world.workflow_runs[0]["any_mock_used"]
            page.set_viewport_size({"width":390,"height":844})
            assert panel.evaluate("el => el.scrollWidth <= el.clientWidth+1")
            goal.fill("Güvenlik denetimi")
            expect(plan).to_have_count(0)
            page.get_by_test_id("ai-ceo-plan-btn").click()
            expect(plan.get_by_role("alert")).to_contain_text("bağımsız denetim")
            expect(execute).to_be_disabled()
            assert not errors, errors
            print("PASS guide, mode, plan, handoff, discussion, mock output, mobile controls, oversight hold")
        finally:
            browser.close()


if __name__ == "__main__":
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    server = subprocess.Popen(["node","node_modules/next/dist/bin/next","start","-H","127.0.0.1","-p",str(port)],
                              cwd=FRONT, env={**os.environ,"NEXT_TELEMETRY_DISABLED":"1"},
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError("Next build required")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.15):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Next startup timeout")
        exercise(port)
    finally:
        server.terminate()
        server.wait(timeout=10)
