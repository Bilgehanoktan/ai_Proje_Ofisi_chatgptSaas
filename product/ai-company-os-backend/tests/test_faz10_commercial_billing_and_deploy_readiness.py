"""Faz 10 Tests: Commercial Billing Hold Gate, Plan Transitions & Docker/Compose Deploy Readiness."""
from __future__ import annotations

from pathlib import Path
import unittest

from app.engines.billing.commercial_billing_gate import (
    PLAN_CATALOG,
    BillingGateError,
    StripeBillingHoldStub,
    build_invoice_draft,
    preview_plan_change,
)

PRODUCT_ROOT = Path(__file__).resolve().parents[2]


class Faz10CommercialBillingAndDeployTests(unittest.TestCase):
    def test_plan_catalog_free_local_and_paid_tiers_ready(self) -> None:
        self.assertIn("FREE_LOCAL", PLAN_CATALOG)
        self.assertTrue(PLAN_CATALOG["FREE_LOCAL"].is_free_tier)
        self.assertEqual(PLAN_CATALOG["FREE_LOCAL"].monthly_price_minor_usd, 0)
        for paid in ("STARTER_PILOT", "PRO_TEAM", "ENTERPRISE"):
            self.assertIn(paid, PLAN_CATALOG)
            self.assertFalse(PLAN_CATALOG[paid].is_free_tier)
            self.assertGreater(PLAN_CATALOG[paid].monthly_price_minor_usd, 0)

    def test_plan_upgrade_and_downgrade_project_guard(self) -> None:
        up = preview_plan_change(current_plan_id="FREE_LOCAL", target_plan_id="PRO_TEAM", active_projects=2)
        self.assertEqual(up["direction"], "UPGRADE")
        self.assertTrue(up["requires_paid_billing_gate"])
        self.assertFalse(up["commercial_charging_allowed"])

        with self.assertRaisesRegex(BillingGateError, "BILLING_DOWNGRADE_PROJECT_LIMIT_EXCEEDED"):
            preview_plan_change(current_plan_id="PRO_TEAM", target_plan_id="FREE_LOCAL", active_projects=10)

    def test_invoice_draft_and_stripe_hold_gate(self) -> None:
        stripe = StripeBillingHoldStub()
        free_inv = build_invoice_draft(tenant_id="ten-free", billing_period="2026-12", plan_id="FREE_LOCAL")
        self.assertEqual(free_inv["total_minor_usd"], 0)
        self.assertTrue(free_inv["invoice_digest"].startswith("sha256:"))
        res_free = stripe.charge_invoice(free_inv)
        self.assertEqual(res_free["charged_minor_usd"], 0)
        self.assertFalse(res_free["commercial_charging_allowed"])

        paid_inv = build_invoice_draft(tenant_id="ten-pro", billing_period="2026-12", plan_id="PRO_TEAM", overage_minor_usd=500)
        self.assertEqual(paid_inv["total_minor_usd"], 20400)
        with self.assertRaisesRegex(BillingGateError, "COMMERCIAL_BILLING_HOLD:STRIPE_NOT_AUTHORIZED"):
            stripe.charge_invoice(paid_inv)

    def test_docker_and_compose_security_and_healthcheck_contracts(self) -> None:
        be_docker = (PRODUCT_ROOT / "ai-company-os-backend" / "Dockerfile").read_text(encoding="utf-8")
        fe_docker = (PRODUCT_ROOT / "ai-company-os-frontend" / "Dockerfile").read_text(encoding="utf-8")
        compose = (PRODUCT_ROOT / "docker-compose.pilot.yml").read_text(encoding="utf-8")

        for content in (be_docker, fe_docker):
            self.assertIn("USER aios", content)
            self.assertIn("HEALTHCHECK", content)

        self.assertIn("AICOS_PAID_BILLING_ENABLED=0", be_docker)
        self.assertIn("AICOS_CLOUD_LLM_ENABLED=0", be_docker)
        self.assertIn("127.0.0.1:8000:8000", compose)
        self.assertIn("127.0.0.1:3000:3000", compose)
        self.assertIn('AICOS_PAID_BILLING_ENABLED: "0"', compose)
        self.assertIn('AICOS_CLOUD_LLM_ENABLED: "0"', compose)
        self.assertIn('AICOS_D0_BACKEND_HOST: "backend"', compose)
        self.assertIn('AICOS_DOCKER_INTERNAL_PG: "1"', compose)


if __name__ == "__main__":
    unittest.main()
