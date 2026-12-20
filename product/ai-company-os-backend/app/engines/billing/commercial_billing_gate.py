"""Faz 10B: Commercial SaaS Plan Catalog, Invoice Reconciliation & Payment Provider Hold Gate.

Operating invariants (H01 decision 2026-12-19):
  - Free local mode (`FREE_LOCAL`) is active by default (`commercial_charging_allowed=False`).
  - Paid plans (`STARTER_PILOT`, `PRO_TEAM`, `ENTERPRISE`), upgrade/downgrade previews,
    and deterministic invoice drafts are ready behind a fail-closed payment gate.
  - Real payment provider charging (`StripeBillingHoldStub.charge_invoice`) fails closed with
    `COMMERCIAL_BILLING_HOLD` until H01 explicitly activates live commercial billing.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any


class BillingGateError(ValueError):
    def __init__(self, code: str, decision: str = "HOLD") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


@dataclass(frozen=True)
class SubscriptionPlan:
    plan_id: str
    display_name: str
    monthly_price_minor_usd: int
    max_projects: int
    max_concurrent_runs: int
    monthly_ai_budget_micro_usd: int
    cloud_llm_included: bool
    is_free_tier: bool


PLAN_CATALOG: dict[str, SubscriptionPlan] = {
    "FREE_LOCAL": SubscriptionPlan(
        plan_id="FREE_LOCAL",
        display_name="Free Local Pilot (Ollama)",
        monthly_price_minor_usd=0,
        max_projects=3,
        max_concurrent_runs=2,
        monthly_ai_budget_micro_usd=0,
        cloud_llm_included=False,
        is_free_tier=True,
    ),
    "STARTER_PILOT": SubscriptionPlan(
        plan_id="STARTER_PILOT",
        display_name="Starter Pilot",
        monthly_price_minor_usd=4900,
        max_projects=10,
        max_concurrent_runs=5,
        monthly_ai_budget_micro_usd=25_000_000,
        cloud_llm_included=True,
        is_free_tier=False,
    ),
    "PRO_TEAM": SubscriptionPlan(
        plan_id="PRO_TEAM",
        display_name="Pro Team",
        monthly_price_minor_usd=19900,
        max_projects=50,
        max_concurrent_runs=20,
        monthly_ai_budget_micro_usd=150_000_000,
        cloud_llm_included=True,
        is_free_tier=False,
    ),
    "ENTERPRISE": SubscriptionPlan(
        plan_id="ENTERPRISE",
        display_name="Enterprise",
        monthly_price_minor_usd=99900,
        max_projects=500,
        max_concurrent_runs=100,
        monthly_ai_budget_micro_usd=1_000_000_000,
        cloud_llm_included=True,
        is_free_tier=False,
    ),
}


def preview_plan_change(
    *,
    current_plan_id: str,
    target_plan_id: str,
    active_projects: int,
) -> dict[str, Any]:
    if current_plan_id not in PLAN_CATALOG or target_plan_id not in PLAN_CATALOG:
        raise BillingGateError("BILLING_PLAN_UNKNOWN", decision="DENY")
    if type(active_projects) is not int or active_projects < 0:
        raise BillingGateError("BILLING_ACTIVE_PROJECTS_INVALID", decision="DENY")
    cur = PLAN_CATALOG[current_plan_id]
    tgt = PLAN_CATALOG[target_plan_id]
    if active_projects > tgt.max_projects:
        raise BillingGateError("BILLING_DOWNGRADE_PROJECT_LIMIT_EXCEEDED", decision="DENY")
    direction = (
        "UNCHANGED"
        if cur.plan_id == tgt.plan_id
        else ("UPGRADE" if tgt.monthly_price_minor_usd >= cur.monthly_price_minor_usd else "DOWNGRADE")
    )
    return {
        "from_plan": cur.plan_id,
        "to_plan": tgt.plan_id,
        "direction": direction,
        "price_delta_minor_usd": tgt.monthly_price_minor_usd - cur.monthly_price_minor_usd,
        "requires_paid_billing_gate": not tgt.is_free_tier,
        "commercial_charging_allowed": False,
    }


def build_invoice_draft(
    *,
    tenant_id: str,
    billing_period: str,
    plan_id: str,
    overage_minor_usd: int = 0,
) -> dict[str, Any]:
    if not tenant_id or not billing_period or plan_id not in PLAN_CATALOG:
        raise BillingGateError("BILLING_INVOICE_INPUT_INVALID", decision="DENY")
    if type(overage_minor_usd) is not int or overage_minor_usd < 0:
        raise BillingGateError("BILLING_OVERAGE_INVALID", decision="DENY")
    plan = PLAN_CATALOG[plan_id]
    total_minor = plan.monthly_price_minor_usd + overage_minor_usd
    body = {
        "tenant_id": tenant_id,
        "billing_period": billing_period,
        "plan_id": plan.plan_id,
        "base_minor_usd": plan.monthly_price_minor_usd,
        "overage_minor_usd": overage_minor_usd,
        "total_minor_usd": total_minor,
        "currency": "USD",
        "status": "DRAFT_FREE_NO_CHARGE" if total_minor == 0 else "DRAFT_HOLD_AWAITING_BILLING_GATE",
        "commercial_charging_allowed": False,
    }
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    body["invoice_digest"] = "sha256:" + hashlib.sha256(raw).hexdigest()
    return body


class StripeBillingHoldStub:
    """Payment provider adapter contract; fail-closed until H01 authorizes commercial charging."""

    provider_name = "STRIPE"

    def charge_invoice(self, invoice_draft: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(invoice_draft, dict) or "invoice_digest" not in invoice_draft:
            raise BillingGateError("BILLING_INVOICE_INVALID", decision="DENY")
        if invoice_draft.get("total_minor_usd") == 0:
            return {
                "provider": self.provider_name,
                "status": "FREE_TIER_ZERO_CHARGE",
                "charged_minor_usd": 0,
                "commercial_charging_allowed": False,
                "invoice_digest": invoice_draft["invoice_digest"],
            }
        raise BillingGateError("COMMERCIAL_BILLING_HOLD:STRIPE_NOT_AUTHORIZED", decision="HOLD")

    def prepare_payment_intent(self, invoice_draft: dict[str, Any]) -> dict[str, Any]:
        """Prepare a deterministic, idempotent payment intent payload without charging."""
        if not isinstance(invoice_draft, dict) or "invoice_digest" not in invoice_draft:
            raise BillingGateError("BILLING_INVOICE_INVALID", decision="DENY")
        idem = "pi-" + hashlib.sha256(invoice_draft["invoice_digest"].encode("ascii")).hexdigest()[:32]
        return {
            "provider": self.provider_name,
            "idempotency_key": idem,
            "tenant_id": invoice_draft["tenant_id"],
            "amount_minor_usd": invoice_draft["total_minor_usd"],
            "currency": invoice_draft["currency"],
            "status": "PREPARED_HOLD" if invoice_draft["total_minor_usd"] > 0 else "ZERO_CHARGE_READY",
            "commercial_charging_allowed": False,
        }


class UsageMeteringLedger:
    """Multi-tenant usage & cost metering ledger bound to subscription plan ceilings."""

    def __init__(self) -> None:
        self._plans: dict[str, str] = {}
        self._usage: dict[str, dict[str, int]] = {}

    def assign_plan(self, *, tenant_id: str, plan_id: str) -> dict[str, Any]:
        if plan_id not in PLAN_CATALOG:
            raise BillingGateError("BILLING_PLAN_UNKNOWN", decision="DENY")
        self._plans[tenant_id] = plan_id
        self._usage.setdefault(tenant_id, {"runs": 0, "tokens": 0, "cost_micro_usd": 0})
        return {"tenant_id": tenant_id, "plan_id": plan_id}

    def record_usage(self, *, tenant_id: str, tokens: int, cost_micro_usd: int) -> dict[str, int]:
        if tokens < 0 or cost_micro_usd < 0:
            raise BillingGateError("BILLING_USAGE_INVALID", decision="DENY")
        bucket = self._usage.setdefault(tenant_id, {"runs": 0, "tokens": 0, "cost_micro_usd": 0})
        bucket["runs"] += 1
        bucket["tokens"] += int(tokens)
        bucket["cost_micro_usd"] += int(cost_micro_usd)
        return dict(bucket)

    def get_tenant_summary(self, *, tenant_id: str, billing_period: str) -> dict[str, Any]:
        plan_id = self._plans.get(tenant_id, "FREE_LOCAL")
        usage = dict(self._usage.get(tenant_id, {"runs": 0, "tokens": 0, "cost_micro_usd": 0}))
        plan = PLAN_CATALOG[plan_id]
        overage_micro = max(0, usage["cost_micro_usd"] - plan.monthly_ai_budget_micro_usd) if not plan.is_free_tier else 0
        overage_minor = overage_micro // 10_000
        invoice = build_invoice_draft(
            tenant_id=tenant_id, billing_period=billing_period, plan_id=plan_id, overage_minor_usd=overage_minor
        )
        return {"tenant_id": tenant_id, "plan_id": plan_id, "usage": usage, "invoice_draft": invoice}
