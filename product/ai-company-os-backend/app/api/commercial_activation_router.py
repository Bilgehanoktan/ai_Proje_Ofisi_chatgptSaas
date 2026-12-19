"""Faz 16-17: Closed Pilot & Commercial Activation Gate Router (H01 Governed, Fail-Closed).

Exposes:
  - GET /api/v1/commercial/status: Current operating mode (FREE_LOCAL_ACTIVE), full plan catalog,
    and fail-closed activation gates for Cloud LLM (OpenAI/Gemini), Stripe Billing, and PROD deploy.
  - POST /api/v1/commercial/preflight: Dry-run plan transition preview, deterministic SHA-256 invoice
    draft, and payment gate check without performing any real charge or external egress.
"""
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.engines.billing.commercial_billing_gate import (
    PLAN_CATALOG,
    BillingGateError,
    StripeBillingHoldStub,
    build_invoice_draft,
    preview_plan_change,
)

router = APIRouter(prefix="/api/v1/commercial", tags=["commercial-activation"])
_NO_STORE = {"Cache-Control": "no-store"}


@router.get("/status")
def get_commercial_activation_status() -> JSONResponse:
    paid_env = os.environ.get("AICOS_PAID_BILLING_ENABLED", "0") == "1"
    cloud_env = os.environ.get("AICOS_CLOUD_LLM_ENABLED", "0") == "1"

    plans = [
        {
            "plan_id": p.plan_id,
            "display_name": p.display_name,
            "monthly_price_usd": p.monthly_price_minor_usd / 100.0,
            "monthly_price_minor_usd": p.monthly_price_minor_usd,
            "max_projects": p.max_projects,
            "max_concurrent_runs": p.max_concurrent_runs,
            "monthly_ai_budget_micro_usd": p.monthly_ai_budget_micro_usd,
            "cloud_llm_included": p.cloud_llm_included,
            "is_free_tier": p.is_free_tier,
        }
        for p in PLAN_CATALOG.values()
    ]

    gates = [
        {
            "gate_id": "local_ollama_ai",
            "label": "Yerel Ollama AI (qwen2.5-coder)",
            "status": "ACTIVE",
            "reason": "FREE_LOCAL_PILOT_ACTIVE",
            "spend_allowed": False,
        },
        {
            "gate_id": "cloud_llm_openai",
            "label": "Bulut LLM — OpenAI Adaptörü",
            "status": "HOLD",
            "reason": "EXTERNAL_PROVIDER_EGRESS_HOLD:OPENAI",
            "env_flag_enabled": cloud_env,
            "spend_allowed": False,
        },
        {
            "gate_id": "cloud_llm_gemini",
            "label": "Bulut LLM — Gemini Adaptörü",
            "status": "HOLD",
            "reason": "EXTERNAL_PROVIDER_EGRESS_HOLD:GOOGLE",
            "env_flag_enabled": cloud_env,
            "spend_allowed": False,
        },
        {
            "gate_id": "stripe_commercial_billing",
            "label": "Ticari Ödeme — Stripe Billing Kapısı",
            "status": "HOLD",
            "reason": "COMMERCIAL_BILLING_HOLD:STRIPE_NOT_AUTHORIZED",
            "env_flag_enabled": paid_env,
            "spend_allowed": False,
        },
        {
            "gate_id": "production_deploy",
            "label": "Üretim Dağıtımı (TLS + HSM/KMS + H01)",
            "status": "HOLD",
            "reason": "H01_EXPLICIT_PROD_RELEASE_REQUIRED",
            "spend_allowed": False,
        },
    ]

    return JSONResponse(
        {
            "schema_version": "commercial.activation.status.v1",
            "operating_mode": "FREE_LOCAL_ACTIVE",
            "paid_infrastructure_ready": True,
            "spend_allowed": False,
            "external_egress": False,
            "commercial_charging_allowed": False,
            "plans": plans,
            "gates": gates,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/preflight")
def run_commercial_preflight(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)

    tenant_id = str(body.get("tenant_id", "pilot-tenant-01")).strip()
    current_plan_id = str(body.get("current_plan_id", "FREE_LOCAL")).strip()
    target_plan_id = str(body.get("target_plan_id", "STARTER_PILOT")).strip()
    billing_period = str(body.get("billing_period", "2026-12")).strip()
    try:
        active_projects = int(body.get("active_projects", 1))
        overage_minor_usd = int(body.get("overage_minor_usd", 0))
    except (TypeError, ValueError):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_NUMERIC_INPUT"}, status_code=422, headers=_NO_STORE)

    try:
        transition = preview_plan_change(
            current_plan_id=current_plan_id,
            target_plan_id=target_plan_id,
            active_projects=active_projects,
        )
        invoice = build_invoice_draft(
            tenant_id=tenant_id,
            billing_period=billing_period,
            plan_id=target_plan_id,
            overage_minor_usd=overage_minor_usd,
        )
    except BillingGateError as exc:
        return JSONResponse(
            {"outcome": exc.decision, "reason": exc.code, "commercial_charging_allowed": False},
            status_code=400,
            headers=_NO_STORE,
        )

    stripe = StripeBillingHoldStub()
    try:
        charge_preview = stripe.charge_invoice(invoice)
        gate_status = "READY_FREE_NO_CHARGE"
        gate_reason = charge_preview["status"]
    except BillingGateError as exc:
        gate_status = "HOLD_AWAITING_H01_ACTIVATION"
        gate_reason = exc.code

    return JSONResponse(
        {
            "outcome": "PREFLIGHT_VERIFIED",
            "transition": transition,
            "invoice_draft": invoice,
            "payment_gate_status": gate_status,
            "payment_gate_reason": gate_reason,
            "spend_allowed": False,
            "external_egress": False,
            "commercial_charging_allowed": False,
        },
        status_code=200,
        headers=_NO_STORE,
    )
