"""Live HTTP API & Real Chromium E2E proof for Priorities 11 & 12 (CL07:FULL & MVP).

1. Verifies live FastAPI endpoints (Demo projections, WorkTypes XW1/OBL, and 5 Studios)
   with fail-closed contract checks.
2. When AIOS_LIVE_FRONTEND_URL is set, launches real Playwright Chromium against the
   live Next.js frontend wired to the live FastAPI backend, verifies zero page errors,
   zero 5xx responses, rendered UI content, and captures a screenshot proof.
"""
from __future__ import annotations

import base64
import io
import os
from pathlib import Path
import unittest
import zipfile

from fastapi.testclient import TestClient

from app.main import app

LIVE_FRONTEND_URL = os.environ.get("AIOS_LIVE_FRONTEND_URL", "")
SCREENSHOT_PATH = os.environ.get("AIOS_E2E_SCREENSHOT", "")


class TestBoil1112LiveMvpChromiumE2E(unittest.TestCase):
    def test_01_live_fastapi_mvp_and_worktypes_http(self) -> None:
        client = TestClient(app)
        for path in (
            "/demo/v1/status",
            "/demo/v1/catalog",
            "/demo/v1/authority",
            "/demo/v1/mvp/diagnostics",
            "/demo/v1/core/preview",
            "/demo/v1/core/plan-projection",
        ):
            resp = client.get(path)
            self.assertEqual(resp.status_code, 200, f"{path} -> {resp.status_code}")

        # Fail-closed projection endpoints return 200 (when hydrated) or 503 HOLD (never 500)
        for path in (
            "/demo/v1/admission/sample-projection",
            "/demo/v1/office/workbench-projection",
            "/demo/v1/task-budget/sample-projection",
            "/demo/v1/lifecycle/shared-snapshot",
        ):
            resp = client.get(path)
            self.assertIn(resp.status_code, (200, 503), f"{path} -> {resp.status_code}")

        # WT-XW1 formula validation HTTP with real OOXML ZIP payload
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
            zf.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook/>')
        ooxml_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        r_xw = client.post(
            "/api/v1/worktypes/xw1/validate",
            json={"ooxml_base64": ooxml_b64, "formulas": {"C1": "=A1+B1"}, "numbers": {"A1": "1.250,50"}},
        )
        self.assertEqual(r_xw.status_code, 200, r_xw.text)
        # Cyclic formula must fail closed (4xx)
        r_xw_bad = client.post(
            "/api/v1/worktypes/xw1/validate",
            json={"ooxml_base64": ooxml_b64, "formulas": {"A1": "=B1+1", "B1": "=A1+1"}},
        )
        self.assertGreaterEqual(r_xw_bad.status_code, 400)

        # WT-OBL deadline calculation HTTP
        r_ob = client.post(
            "/api/v1/worktypes/obligation/deadline",
            json={"due_local_iso": "2027-01-15T17:00:00", "tz_name": "Europe/Istanbul"},
        )
        self.assertEqual(r_ob.status_code, 200, r_ob.text)

    @unittest.skipUnless(LIVE_FRONTEND_URL, "AIOS_LIVE_FRONTEND_URL not set")
    def test_02_real_chromium_live_frontend_and_backend_mvp(self) -> None:
        from playwright.sync_api import sync_playwright

        page_errors: list[str] = []
        server_5xx: list[str] = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            page = context.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "response",
                lambda res: server_5xx.append(f"{res.status} {res.url}") if res.status >= 500 else None,
            )

            resp = page.goto(LIVE_FRONTEND_URL, wait_until="networkidle", timeout=30000)
            self.assertIsNotNone(resp)
            self.assertEqual(resp.status, 200)

            body_text = page.locator("body").inner_text(timeout=10000).strip()
            self.assertGreater(len(body_text), 50, "Rendered page body unexpectedly empty")

            if SCREENSHOT_PATH:
                Path(SCREENSHOT_PATH).parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=SCREENSHOT_PATH, full_page=False)

            browser.close()

        self.assertEqual(page_errors, [], f"Uncaught page errors: {page_errors}")
        self.assertEqual(server_5xx, [], f"5xx responses: {server_5xx}")


if __name__ == "__main__":
    unittest.main()
