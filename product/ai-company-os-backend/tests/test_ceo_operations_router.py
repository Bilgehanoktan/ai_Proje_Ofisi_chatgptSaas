"""Unit tests for CEO Operations Router (live advisor, budget meter & safe controls)."""
from __future__ import annotations

import unittest
from fastapi.testclient import TestClient

from app.main import app


class CeoOperationsRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_get_operations_state_returns_advisor_budget_and_controls(self) -> None:
        res = self.client.get("/api/v1/ceo/operations/state")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["source"], "live_backend")
        self.assertFalse(body["auto_execute"])
        self.assertEqual(body["decision_owner"], "human-ceo-h01")
        self.assertIn("budget_meter", body)
        self.assertIn("controls", body)
        self.assertFalse(body["controls"]["outbound_send_allowed"])
        self.assertTrue(body["controls"]["live_egress_requires_h01"])

    def test_update_controls_validates_ssrf_and_persists_allowed_domains(self) -> None:
        bad = self.client.post(
            "/api/v1/ceo/operations/controls",
            json={"allowed_domains": ["localhost"]},
        )
        self.assertEqual(bad.status_code, 422)
        self.assertIn("SSRF_BLOCKED", bad.json()["reason"])

        bad_wild = self.client.post(
            "/api/v1/ceo/operations/controls",
            json={"allowed_domains": ["*.example.com"]},
        )
        self.assertEqual(bad_wild.status_code, 422)

        ok = self.client.post(
            "/api/v1/ceo/operations/controls",
            json={
                "egress_draft_enabled": True,
                "allowed_domains": ["tuik.gov.tr", "tcmb.gov.tr"],
                "alert_channel": "telegram",
                "cooldown_minutes": 15,
            },
        )
        self.assertEqual(ok.status_code, 200)
        data = ok.json()
        self.assertEqual(data["outcome"], "SAVED_DRAFT")
        self.assertEqual(data["controls"]["alert_channel"], "telegram")
        self.assertEqual(data["controls"]["cooldown_minutes"], 15)
        self.assertFalse(data["controls"]["outbound_send_allowed"])

    def test_proposal_snooze_toggle(self) -> None:
        r1 = self.client.post("/api/v1/ceo/operations/proposals/prop-test-1/snooze")
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()["snoozed"])

        r2 = self.client.post("/api/v1/ceo/operations/proposals/prop-test-1/snooze")
        self.assertEqual(r2.status_code, 200)
        self.assertFalse(r2.json()["snoozed"])


if __name__ == "__main__":
    unittest.main()
