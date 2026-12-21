"""Headless UI check against an isolated synthetic account and local Next build."""
import os
import subprocess
import time
from playwright.sync_api import sync_playwright
from physical_r29 import ROOT
from browser_r29 import worker


def check(policy, client, run):
    origin = "http://127.0.0.1:33429"
    proc = subprocess.Popen(["node","node_modules/next/dist/bin/next","start","-H","127.0.0.1","-p","33429"],
        cwd=ROOT/"product/ai-company-os-frontend", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=dict(os.environ,AICOS_D0_BACKEND_PORT="38429",AICOS_D0_BACKEND_HOST="127.0.0.1",
                 NEXT_TELEMETRY_DISABLED="1"))
    try:
        with worker(policy), sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width":1440,"height":960})
            def guard(route):
                url=route.request.url
                if not url.startswith(origin+"/"):
                    return route.abort()
                if url.startswith((origin+"/api/ceo/",origin+"/api/office/")):
                    return route.continue_(headers={**route.request.headers,
                        "authorization":client.headers["Authorization"]})
                return route.continue_()
            page.route("**/*",guard)
            time.sleep(2)
            if proc.poll() is not None:
                raise RuntimeError("FRONTEND_UNAVAILABLE")
            page.goto(origin+"/")
            page.get_by_text("Görev geçmişi ve kullanım",exact=True).click()
            panel = page.get_by_test_id("company-operations")
            panel.wait_for(timeout=20000)
            assert page.get_by_test_id("ceo-blueprint-select").input_value()=="dynamic"
            assert run["workitem_id"] in panel.text_content()
            page.get_by_test_id("company-services").wait_for()
            print("CHECK Chromium history, dynamic selection, usage")
            panel.locator("details").filter(has=page.locator("input")).locator("summary").click()
            panel.locator("input").fill("fictional")
            panel.get_by_role("button",name="Ara",exact=True).click()
            panel.locator("small").first.wait_for(state="attached")
            assert run["workitem_id"] in panel.locator("small").first.text_content()
            page.goto(origin+"/office")
            page.get_by_test_id("office-3d-canvas").wait_for()
            page.get_by_test_id("office-3d-tower-btn").click()
            with page.expect_response(lambda r:"/api/office/projection" in r.url,timeout=15000) as event:
                page.wait_for_timeout(5500)
            assert event.value.status == 200
            print("CHECK Chromium memory, tower, event refresh")
            browser.close()
        if os.environ.get("AIOS_CHECK_ATELIER") == "1":
            from atelier_visual_regression import run as compare
            from tempfile import TemporaryDirectory
            from pathlib import Path
            refs = [ROOT.parents[1]/f"faz20_office_3d_{k}_e2e.png" for k in ("single_floor","tower")]
            with worker(policy), TemporaryDirectory() as tmp:
                if not compare(origin,refs,Path(tmp),client.headers["Authorization"]):
                    raise AssertionError("ATELIER_MISMATCH")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
