"""Faz 16-17 Tests: Commercial Activation Status & Dry-Run Preflight Router."""
from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.main import app


class Faz1617CommercialActivationRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_commercial_status_exposes_free_active_and_paid_gates_hold(self) -> None:
        r = self.client.get("/api/v1/commercial/status")
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["operating_mode"], "FREE_LOCAL_ACTIVE")
        self.assertTrue(data["paid_infrastructure_ready"])
        self.assertFalse(data["spend_allowed"])
        self.assertFalse(data["external_egress"])
        self.assertFalse(data["commercial_charging_allowed"])
        self.assertEqual(len(data["plans"]), 4)
        gates = {g["gate_id"]: g for g in data["gates"]}
        self.assertEqual(gates["local_ollama_ai"]["status"], "ACTIVE")
        self.assertEqual(gates["cloud_llm_openai"]["status"], "HOLD")
        self.assertEqual(gates["cloud_llm_gemini"]["status"], "HOLD")
        self.assertEqual(gates["stripe_commercial_billing"]["status"], "HOLD")
        self.assertEqual(gates["production_deploy"]["status"], "HOLD")

    def test_commercial_preflight_free_and_paid_hold(self) -> None:
        r_free = self.client.post(
            "/api/v1/commercial/preflight",
            json={"tenant_id": "ten-pilot", "current_plan_id": "FREE_LOCAL", "target_plan_id": "FREE_LOCAL", "active_projects": 1},
        )
        self.assertEqual(r_free.status_code, 200, r_free.text)
        df = r_free.json()
        self.assertEqual(df["payment_gate_status"], "READY_FREE_NO_CHARGE")
        self.assertFalse(df["commercial_charging_allowed"])

        r_paid = self.client.post(
            "/api/v1/commercial/preflight",
            json={"tenant_id": "ten-pilot", "current_plan_id": "FREE_LOCAL", "target_plan_id": "PRO_TEAM", "active_projects": 2},
        )
        self.assertEqual(r_paid.status_code, 200, r_paid.text)
        dp = r_paid.json()
        self.assertEqual(dp["transition"]["direction"], "UPGRADE")
        self.assertEqual(dp["invoice_draft"]["total_minor_usd"], 19900)
        self.assertEqual(dp["payment_gate_status"], "HOLD_AWAITING_H01_ACTIVATION")
        self.assertEqual(dp["payment_gate_reason"], "COMMERCIAL_BILLING_HOLD:STRIPE_NOT_AUTHORIZED")
        self.assertFalse(dp["commercial_charging_allowed"])

        r_bad = self.client.post(
            "/api/v1/commercial/preflight",
            json={"tenant_id": "ten-pilot", "current_plan_id": "PRO_TEAM", "target_plan_id": "FREE_LOCAL", "active_projects": 20},
        )
        self.assertEqual(r_bad.status_code, 400)
        self.assertEqual(r_bad.json()["reason"], "BILLING_DOWNGRADE_PROJECT_LIMIT_EXCEEDED")


if __name__ == "__main__":
    unittest.main()
