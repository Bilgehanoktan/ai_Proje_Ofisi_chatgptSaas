"""CEO Operations, Proactive Advisor, Live Budget Meter & Safe Controls Router.

Wires previously standalone operational engines into live FastAPI endpoints:
  - GET  /api/v1/ceo/operations/state
  - POST /api/v1/ceo/operations/controls
  - POST /api/v1/ceo/operations/proposals/{proposal_id}/snooze

Fail-closed invariants:
  - `outbound_send_allowed` is always False (H01 required).
  - `auto_execute` on advisor proposals is always False.
  - Domain allowlist rejects protocols, wildcards, localhost, and private/link-local IPs.
"""
from __future__ import annotations

from dataclasses import asdict
import ipaddress
import json
import os
import pathlib
import re
import sys
import threading
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.api.ceo_command_router import get_ceo_service
from app.core.contracts.production_readiness_gate import (
    ProductionReadinessGate,
    ReadinessGateError,
)
from app.core.orchestrator.proactive_advisor_loop import (
    AdvisorSignalSnapshot,
    ProactiveAdvisorLoop,
)
from app.core.orchestrator.scheduled_company_routines import (
    CompanyRoutineScheduler,
    RoutineSchedulerError,
)
from app.engines.budget_engine.live_usage_meter import LiveUsageMeter
from app.engines.integrations.comms_readonly_adapter import CommsAdapterError, ReadOnlyCommsAdapter
from app.engines.integrations.document_readonly_intake import ALLOWED_EXTENSIONS
from app.engines.integrations.h01_alert_notifier import (
    ALLOWED_CHANNELS,
    AlertMessage,
    AlertNotifierError,
    AlertSender,
    H01AlertNotifier,
    build_env_alert_sender,
)
from app.engines.knowledge_engine.artifact_archive import VersionedArtifactArchive
from app.engines.knowledge_engine.corporate_rag import CorporateRagIndex, RagAccessError
from app.engines.security.pii_and_injection_guard import scan_and_sanitize_untrusted_text
from app.engines.skill_engine.playbook_sandbox import (
    IsolatedPythonSandbox,
    PlaybookRegistry,
    PlaybookSandboxError,
)

router = APIRouter(prefix="/api/v1/ceo/operations", tags=["ceo-operations"])
_NO_STORE = {"Cache-Control": "no-store"}

_DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
_LOCK = threading.Lock()

_EVENT_FLAG_MAP = {
    "APPROVAL_PENDING": "approvalPending",
    "AGENT_ERROR": "agentError",
    "BUDGET_WARNING": "budgetWarn",
    "SECURITY_HOLD": "securityHold",
}


def _init_env_alert_sender() -> AlertSender | None:
    try:
        return build_env_alert_sender()
    except AlertNotifierError:
        return None


_ADVISOR = ProactiveAdvisorLoop()
_BUDGET_METER = LiveUsageMeter(tenant_id="default-ceo-tenant", hard_cap_micro_usd=20_000_000)
_NOTIFIER = H01AlertNotifier(
    default_channel="local_log",
    cooldown_seconds=300,
    live_dispatch_enabled=False,
    sender=_init_env_alert_sender(),
)
_ARCHIVE = VersionedArtifactArchive()
_COMMS = ReadOnlyCommsAdapter(tenant_id="default-ceo-tenant", agent_id="agent-comms-0", max_drafts_per_session=50)
_COMMS.prepare_email_reply_draft(
    recipient_label="Kurumsal Müşteri Adayı · Finans Ekibi",
    subject="Yıllık SaaS Teklif ve Güvenlik Özeti",
    body="H01 incelemesi için hazırlanmış yanıt taslağıdır. Fiyatlandırma ve KVKK/RLS güvenlik özetimiz ektedir; gönderim yalnızca H01 onayıyla yapılır.",
)
_COMMS.prepare_meeting_draft(
    attendee_label="Mühendislik & QA Liderleri",
    title="Haftalık QA + H01 Yayın İnceleme Toplantısı",
    agenda="Gündem: 1) Aktif direktif çıktıları 2) D-01..D-04 yetki ve PG/RLS kontrolü 3) Öncelikli riskler.",
)

_CONTROLS_STATE: dict[str, Any] = {
    "egress_draft_enabled": False,
    "allowed_domains": ["tuik.gov.tr", "tcmb.gov.tr", "resmigazete.gov.tr"],
    "alert_channel": "local_log",
    "cooldown_minutes": 5,
    "live_notify_draft": False,
    "events": {
        "approvalPending": True,
        "agentError": True,
        "budgetWarn": True,
        "securityHold": True,
    },
    "outbound_send_allowed": False,
    "live_egress_requires_h01": True,
}
_SNOOZED_PROPOSALS: set[str] = set()


def _ops_state_path() -> pathlib.Path | None:
    override = os.environ.get("AICOS_OPS_STATE_PATH")
    if override is not None:
        val = override.strip()
        return None if val.lower() in ("", "off", "none") else pathlib.Path(val)
    if "unittest" in sys.modules or "pytest" in sys.modules:
        return None
    repo_root = pathlib.Path(__file__).resolve().parents[4]
    return repo_root / ".local-runtime" / "ceo_operations_state.json"


def _rag_index_path() -> pathlib.Path | None:
    override = os.environ.get("AICOS_RAG_INDEX_PATH")
    if override is not None:
        val = override.strip()
        return None if val.lower() in ("", "off", "none") else pathlib.Path(val)
    if "unittest" in sys.modules or "pytest" in sys.modules:
        return None
    repo_root = pathlib.Path(__file__).resolve().parents[4]
    return repo_root / ".local-runtime" / "corporate_rag_index.json"


def _sanitize_rag_text(text: str) -> str:
    return scan_and_sanitize_untrusted_text(text, mask_pii=True).sanitized_text


_RAG = CorporateRagIndex(storage_path=_rag_index_path(), sanitizer_fn=_sanitize_rag_text)


def _routine_state_path() -> pathlib.Path | None:
    override = os.environ.get("AICOS_ROUTINES_STATE_PATH")
    if override is not None:
        val = override.strip()
        return None if val.lower() in ("", "off", "none") else pathlib.Path(val)
    if "unittest" in sys.modules or "pytest" in sys.modules:
        return None
    repo_root = pathlib.Path(__file__).resolve().parents[4]
    return repo_root / ".local-runtime" / "company_routines.json"


_ROUTINES = CompanyRoutineScheduler(storage_path=_routine_state_path())
_ROUTINES.seed_default_routines(tenant_id="default-ceo-tenant")


def _playbooks_state_path() -> pathlib.Path | None:
    override = os.environ.get("AICOS_PLAYBOOKS_STATE_PATH")
    if override is not None:
        val = override.strip()
        return None if val.lower() in ("", "off", "none") else pathlib.Path(val)
    if "unittest" in sys.modules or "pytest" in sys.modules:
        return None
    repo_root = pathlib.Path(__file__).resolve().parents[4]
    return repo_root / ".local-runtime" / "company_playbooks.json"


_SANDBOX = IsolatedPythonSandbox()
_PLAYBOOKS = PlaybookRegistry(storage_path=_playbooks_state_path(), sandbox=_SANDBOX)
_PLAYBOOKS.seed_default_playbooks(tenant_id="default-ceo-tenant")


def _readiness_state_path() -> pathlib.Path | None:
    override = os.environ.get("AICOS_READINESS_STATE_PATH")
    if override is not None:
        val = override.strip()
        return None if val.lower() in ("", "off", "none") else pathlib.Path(val)
    if "unittest" in sys.modules or "pytest" in sys.modules:
        return None
    repo_root = pathlib.Path(__file__).resolve().parents[4]
    return repo_root / ".local-runtime" / "production_readiness_gate.json"


_READINESS_GATE = ProductionReadinessGate(storage_path=_readiness_state_path())


def _load_ops_state() -> None:
    p = _ops_state_path()
    if p is None or not p.exists():
        return
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return
        saved_ctrl = data.get("controls")
        if isinstance(saved_ctrl, dict):
            for k in ("egress_draft_enabled", "allowed_domains", "alert_channel", "cooldown_minutes", "live_notify_draft"):
                if k in saved_ctrl:
                    _CONTROLS_STATE[k] = saved_ctrl[k]
            if isinstance(saved_ctrl.get("events"), dict):
                for ek in ("approvalPending", "agentError", "budgetWarn", "securityHold"):
                    if ek in saved_ctrl["events"] and type(saved_ctrl["events"][ek]) is bool:
                        _CONTROLS_STATE["events"][ek] = saved_ctrl["events"][ek]
            _CONTROLS_STATE["outbound_send_allowed"] = False
            _CONTROLS_STATE["live_egress_requires_h01"] = True
        saved_snoozed = data.get("snoozed_proposals")
        if isinstance(saved_snoozed, list):
            _SNOOZED_PROPOSALS.update(str(x) for x in saved_snoozed if isinstance(x, str))
    except Exception:
        pass


def _save_ops_state() -> None:
    p = _ops_state_path()
    if p is None:
        return
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "controls": _CONTROLS_STATE,
            "snoozed_proposals": sorted(_SNOOZED_PROPOSALS),
        }
        p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _sync_notifier_from_controls() -> None:
    chan = str(_CONTROLS_STATE.get("alert_channel", "local_log")).strip().lower()
    if chan in ALLOWED_CHANNELS:
        _NOTIFIER.default_channel = chan
    cm = int(_CONTROLS_STATE.get("cooldown_minutes", 5) or 5)
    _NOTIFIER.cooldown_seconds = max(60, min(7200, cm * 60))
    env_opt_in = os.environ.get("AICOS_H01_LIVE_ALERT_DISPATCH", "").strip() == "1"
    _NOTIFIER.live_dispatch_enabled = bool(env_opt_in and _CONTROLS_STATE.get("live_notify_draft", False))


_load_ops_state()
_sync_notifier_from_controls()


def _validate_domain(raw: str) -> str:
    cleaned = raw.strip().lower().rstrip(".")
    if not cleaned or "://" in cleaned or "/" in cleaned or "*" in cleaned or " " in cleaned:
        raise ValueError(f"INVALID_DOMAIN:{raw}")
    if cleaned in ("localhost", "127.0.0.1", "0.0.0.0", "metadata.google.internal"):
        raise ValueError(f"SSRF_BLOCKED_DOMAIN:{raw}")
    try:
        ip = ipaddress.ip_address(cleaned)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified:
            raise ValueError(f"SSRF_BLOCKED_IP:{raw}")
    except ValueError as exc:
        if str(exc).startswith("SSRF_BLOCKED"):
            raise
    if not _DOMAIN_RE.fullmatch(cleaned):
        raise ValueError(f"INVALID_DOMAIN_FORMAT:{raw}")
    return cleaned


def _build_state_payload() -> dict[str, Any]:
    summary = get_ceo_service().get_ceo_summary()
    pending_decisions = int(summary.get("pending_decisions_count", 0))
    active_agents = int(summary.get("active_office_agents", 0))
    total_tokens = int(summary.get("total_tokens_used", 0))
    meter_snap = _BUDGET_METER.finance_snapshot()

    snapshot = AdvisorSignalSnapshot(
        tenant_id="default-ceo-tenant",
        budget_used_ratio=float(meter_snap["used_ratio"]),
        pending_approvals=pending_decisions,
        errored_agents=int(summary.get("errored_agents_count", summary.get("errored_agents", 0)) or 0),
        stale_tasks_over_24h=int(summary.get("stale_tasks_over_24h", 0) or 0),
        open_role_gaps=max(0, 18 - active_agents) if active_agents < 18 else 0,
    )
    evaluated = _ADVISOR.to_learning_policy_records(_ADVISOR.evaluate(snapshot))
    for item in evaluated:
        item["snoozed"] = item["proposal_id"] in _SNOOZED_PROPOSALS

    return {
        "source": "live_backend",
        "advisor_proposals": evaluated,
        "snoozed_ids": sorted(_SNOOZED_PROPOSALS),
        "budget_meter": {
            **meter_snap,
            "ceo_total_tokens_used": total_tokens,
            "local_model_mode": "Yerel Ollama ($0)",
            "cloud_api_status": "HOLD",
        },
        "controls": {
            **_CONTROLS_STATE,
            "allowed_extensions": sorted(ALLOWED_EXTENSIONS),
            "alert_history_count": len(_NOTIFIER.history),
            "alert_sender_configured": _NOTIFIER._sender is not None,
            "alert_live_dispatch_enabled": _NOTIFIER.live_dispatch_enabled,
        },
        "archive_summary": {
            "h01_approval_required": True,
            "tracked_artifacts": len(_ARCHIVE._items),
            "items": _ARCHIVE.list_all_latest(tenant_id="default-ceo-tenant"),
        },
        "comms_drafts": {
            "send_allowed": False,
            "h01_approval_required": True,
            "count": len(_COMMS.drafts),
            "items": [
                {
                    "draft_id": d.draft_id,
                    "kind": d.kind,
                    "subject": d.subject,
                    "body_preview": d.body_preview,
                    "recipient_label": d.recipient_label,
                    "status": d.status,
                    "send_allowed": d.send_allowed,
                    "created_at_epoch": d.created_at_epoch,
                }
                for d in reversed(_COMMS.drafts)
            ],
        },
        "authority_guard": (
            lambda ev: {
                "guard_version": "D-01..D-04",
                "recovery_read_only": False,
                "quarantined_count": 0,
                "external_custody_verified": ev["external_custody_verified"],
                "production_grant": ev["production_grant"],
                "readiness_verdict": ev["verdict"],
                "owner_signoffs_approved": ev["owner_signoffs_approved"],
                "owner_signoffs_total": ev["owner_signoffs_total"],
                "witness_criteria_verified": ev["witness_criteria_verified"],
                "witness_criteria_total": ev["witness_criteria_total"],
                "pg_rls_schemas": 8,
                "pg_rls_tables": 53,
                "witness_status": "EXTERNAL_WITNESS_VERIFIED" if ev["external_custody_verified"] else "LOCAL_OFFLINE_GUARD_READY",
            }
        )(_READINESS_GATE.evaluate_gate()),
        "research_egress": {
            "egress_enabled": False,
            "qa_h01_review_required": True,
            "allowed_domains": list(_CONTROLS_STATE["allowed_domains"]),
            "audit_log_count": 0,
            "recent_entries": [],
        },
        "rag_summary": {
            "indexed_documents": sum(1 for (tid, _did) in _RAG._docs if tid == "default-ceo-tenant"),
            "retrieval_authorization_required": True,
            "tenant_isolated": True,
            "department_acl_enforced": True,
        },
        "routines_summary": _ROUTINES.summary(tenant_id="default-ceo-tenant"),
        "playbooks_summary": _PLAYBOOKS.summary(tenant_id="default-ceo-tenant"),
        "auto_execute": False,
        "decision_owner": "human-ceo-h01",
    }


@router.get("/state")
def get_operations_state() -> JSONResponse:
    with _LOCK:
        payload = _build_state_payload()
    return JSONResponse(payload, status_code=200, headers=_NO_STORE)


@router.post("/controls")
def update_operations_controls(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)

    with _LOCK:
        if "allowed_domains" in body:
            raw_domains = body["allowed_domains"]
            if not isinstance(raw_domains, list) or len(raw_domains) > 50:
                return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_DOMAIN_LIST"}, status_code=422, headers=_NO_STORE)
            validated: list[str] = []
            for d in raw_domains:
                if type(d) is not str:
                    return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_DOMAIN_TYPE"}, status_code=422, headers=_NO_STORE)
                try:
                    norm = _validate_domain(d)
                except ValueError as exc:
                    return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)
                if norm not in validated:
                    validated.append(norm)
            _CONTROLS_STATE["allowed_domains"] = validated

        if "egress_draft_enabled" in body:
            if type(body["egress_draft_enabled"]) is not bool:
                return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_EGRESS_FLAG"}, status_code=422, headers=_NO_STORE)
            _CONTROLS_STATE["egress_draft_enabled"] = body["egress_draft_enabled"]

        if "alert_channel" in body:
            chan = str(body["alert_channel"]).strip().lower()
            if chan not in ALLOWED_CHANNELS:
                return JSONResponse({"outcome": "REJECTED", "reason": f"INVALID_CHANNEL:{chan}"}, status_code=422, headers=_NO_STORE)
            _CONTROLS_STATE["alert_channel"] = chan

        if "cooldown_minutes" in body:
            cm = body["cooldown_minutes"]
            if type(cm) is not int or not (1 <= cm <= 120):
                return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_COOLDOWN"}, status_code=422, headers=_NO_STORE)
            _CONTROLS_STATE["cooldown_minutes"] = cm

        if "live_notify_draft" in body:
            if type(body["live_notify_draft"]) is not bool:
                return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_NOTIFY_FLAG"}, status_code=422, headers=_NO_STORE)
            _CONTROLS_STATE["live_notify_draft"] = body["live_notify_draft"]

        if "events" in body and isinstance(body["events"], dict):
            for key in ("approvalPending", "agentError", "budgetWarn", "securityHold"):
                if key in body["events"] and type(body["events"][key]) is bool:
                    _CONTROLS_STATE["events"][key] = body["events"][key]

        # Invariants never relax
        _CONTROLS_STATE["outbound_send_allowed"] = False
        _CONTROLS_STATE["live_egress_requires_h01"] = True
        _sync_notifier_from_controls()
        _save_ops_state()
        payload = _build_state_payload()

    return JSONResponse({"outcome": "SAVED_DRAFT", **payload}, status_code=200, headers=_NO_STORE)


@router.post("/proposals/{proposal_id}/snooze")
def toggle_proposal_snooze(proposal_id: str) -> JSONResponse:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{3,80}", proposal_id):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_PROPOSAL_ID"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        if proposal_id in _SNOOZED_PROPOSALS:
            _SNOOZED_PROPOSALS.remove(proposal_id)
            snoozed = False
        else:
            _SNOOZED_PROPOSALS.add(proposal_id)
            snoozed = True
        _save_ops_state()
        return JSONResponse(
            {"outcome": "UPDATED", "proposal_id": proposal_id, "snoozed": snoozed, "snoozed_ids": sorted(_SNOOZED_PROPOSALS)},
            status_code=200,
            headers=_NO_STORE,
        )


@router.get("/artifacts")
def list_archived_artifacts() -> JSONResponse:
    with _LOCK:
        items = _ARCHIVE.list_all_latest(tenant_id="default-ceo-tenant")
    return JSONResponse(
        {
            "source": "live_backend",
            "h01_approval_required": True,
            "count": len(items),
            "items": items,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/artifacts/export")
def export_archived_directive(
    directive_id: str,
    format: str = "md",
) -> JSONResponse:
    from app.engines.knowledge_engine.artifact_exporter import export_directive

    rec = get_ceo_service().get_directive(directive_id.strip())
    if rec is None:
        return JSONResponse(
            {"outcome": "NOT_FOUND", "reason": f"DIRECTIVE_NOT_FOUND:{directive_id}"},
            status_code=404,
            headers=_NO_STORE,
        )
    try:
        exported = export_directive(rec, format)
    except ValueError as exc:
        return JSONResponse(
            {"outcome": "REJECTED", "reason": str(exc)},
            status_code=422,
            headers=_NO_STORE,
        )
    return JSONResponse({"source": "live_backend", **exported}, status_code=200, headers=_NO_STORE)


@router.get("/scorecard")
def get_agent_scorecard() -> JSONResponse:
    return JSONResponse(
        {"source": "live_backend", **get_ceo_service().get_agent_scorecard()},
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/comms/drafts")
def create_comms_draft(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    kind = str(body.get("kind", "email_reply")).strip().lower()
    recipient = str(body.get("recipient_label", "")).strip()
    subject = str(body.get("subject", "")).strip()
    content = str(body.get("body", "")).strip()
    if kind not in ("email_reply", "calendar_invite"):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_DRAFT_KIND"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        try:
            draft = (
                _COMMS.prepare_email_reply_draft(recipient_label=recipient, subject=subject, body=content)
                if kind == "email_reply"
                else _COMMS.prepare_meeting_draft(attendee_label=recipient, title=subject, agenda=content)
            )
        except CommsAdapterError as exc:
            return JSONResponse({"outcome": exc.decision, "reason": exc.code}, status_code=422, headers=_NO_STORE)
        return JSONResponse(
            {
                "outcome": "DRAFT_CREATED",
                "send_allowed": False,
                "h01_approval_required": True,
                "draft": {
                    "draft_id": draft.draft_id,
                    "kind": draft.kind,
                    "subject": draft.subject,
                    "body_preview": draft.body_preview,
                    "recipient_label": draft.recipient_label,
                    "status": draft.status,
                    "send_allowed": draft.send_allowed,
                    "created_at_epoch": draft.created_at_epoch,
                },
            },
            status_code=201,
            headers=_NO_STORE,
        )


@router.post("/rag/index")
def index_corporate_rag_document(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        try:
            res = _RAG.index_document(
                tenant_id="default-ceo-tenant",
                department_slug=body.get("department_slug", ""),
                doc_id=body.get("doc_id", ""),
                title=body.get("title", ""),
                text=body.get("text", ""),
                source_path=str(body.get("source_path", "") or ""),
                metadata=body.get("metadata") if isinstance(body.get("metadata"), dict) else None,
            )
        except RagAccessError as exc:
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=422,
                headers=_NO_STORE,
            )
    return JSONResponse({"outcome": "INDEXED", **res}, status_code=201, headers=_NO_STORE)


@router.post("/rag/search")
def search_corporate_rag(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    allowed = body.get("allowed_departments", [])
    if not isinstance(allowed, list):
        return JSONResponse(
            {"outcome": "DENY", "reason": "RAG_INVALID_INPUT_DENY", "detail": "allowed_departments"},
            status_code=422,
            headers=_NO_STORE,
        )
    try:
        top_k = int(body.get("top_k", 5))
    except (TypeError, ValueError):
        top_k = 5
    with _LOCK:
        try:
            hits = _RAG.search(
                tenant_id="default-ceo-tenant",
                allowed_departments=allowed,
                query=body.get("query", ""),
                retrieval_authorized=body.get("retrieval_authorized", False) is True,
                top_k=top_k,
            )
        except RagAccessError as exc:
            status = 422 if exc.code == "RAG_INVALID_INPUT_DENY" else 403
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=status,
                headers=_NO_STORE,
            )
    return JSONResponse(
        {
            "outcome": "OK",
            "count": len(hits),
            "hits": [asdict(h) for h in hits],
            "formatted_context": CorporateRagIndex.format_context(hits),
            "untrusted_source": True,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/rag/documents")
def list_corporate_rag_documents(
    departments: str = "",
    retrieval_authorized: bool = False,
) -> JSONResponse:
    dept_list = [d.strip() for d in departments.split(",") if d.strip()]
    with _LOCK:
        try:
            docs = _RAG.list_documents(
                tenant_id="default-ceo-tenant",
                allowed_departments=dept_list,
                retrieval_authorized=retrieval_authorized is True,
            )
        except RagAccessError as exc:
            status = 422 if exc.code == "RAG_INVALID_INPUT_DENY" else 403
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=status,
                headers=_NO_STORE,
            )
    return JSONResponse(
        {"outcome": "OK", "count": len(docs), "documents": docs},
        status_code=200,
        headers=_NO_STORE,
    )


def _routine_live_context() -> dict[str, Any]:
    summary = get_ceo_service().get_ceo_summary()
    meter_snap = _BUDGET_METER.finance_snapshot()
    return {
        "pending_decisions_count": int(summary.get("pending_decisions_count", 0) or 0),
        "active_office_agents": int(summary.get("active_office_agents", 0) or 0),
        "errored_agents": int(summary.get("errored_agents_count", summary.get("errored_agents", 0)) or 0),
        "budget_used_ratio": float(meter_snap.get("used_ratio", 0.0) or 0.0),
        "indexed_rag_documents": sum(1 for (tid, _did) in _RAG._docs if tid == "default-ceo-tenant"),
    }


@router.get("/routines")
def list_company_routines(limit: int = 20) -> JSONResponse:
    with _LOCK:
        routines = _ROUTINES.list_routines(tenant_id="default-ceo-tenant")
        recent_runs = _ROUTINES.list_runs(tenant_id="default-ceo-tenant", limit=limit)
        summary = _ROUTINES.summary(tenant_id="default-ceo-tenant")
    return JSONResponse(
        {
            "source": "live_backend",
            "summary": summary,
            "routines": routines,
            "recent_runs": recent_runs,
            "auto_execute": False,
            "h01_approval_required": True,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/routines")
def create_company_routine(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        try:
            routine = _ROUTINES.create_routine(
                tenant_id="default-ceo-tenant",
                routine_id=body.get("routine_id", ""),
                title=body.get("title", ""),
                routine_kind=body.get("routine_kind", ""),
                department_slug=body.get("department_slug", ""),
                cadence=body.get("cadence", ""),
                interval_minutes=body.get("interval_minutes"),
                enabled=body.get("enabled", True),
                metadata=body.get("metadata") if isinstance(body.get("metadata"), dict) else None,
            )
        except RoutineSchedulerError as exc:
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=422,
                headers=_NO_STORE,
            )
    return JSONResponse(
        {"outcome": "ROUTINE_CREATED", "routine": routine, "auto_execute": False, "h01_approval_required": True},
        status_code=201,
        headers=_NO_STORE,
    )


@router.post("/routines/tick")
def tick_due_company_routines(body: dict[str, Any] | None = None) -> JSONResponse:
    now_epoch = body.get("now_epoch") if isinstance(body, dict) else None
    if now_epoch is not None and type(now_epoch) is not int:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_NOW_EPOCH"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        executed = _ROUTINES.run_due_routines(
            tenant_id="default-ceo-tenant",
            now_epoch=now_epoch,
            context_provider=_routine_live_context,
        )
    return JSONResponse(
        {
            "outcome": "OK",
            "executed_count": len(executed),
            "runs": executed,
            "auto_execute": False,
            "h01_approval_required": True,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/routines/{routine_id}/pause")
def set_company_routine_paused(routine_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict) or type(body.get("paused")) is not bool:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_PAUSED_FLAG"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        try:
            routine = _ROUTINES.set_paused(
                tenant_id="default-ceo-tenant",
                routine_id=routine_id,
                paused=body["paused"],
            )
        except RoutineSchedulerError as exc:
            status = 404 if exc.decision == "NOT_FOUND" else 422
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=status,
                headers=_NO_STORE,
            )
    return JSONResponse({"outcome": "UPDATED", "routine": routine}, status_code=200, headers=_NO_STORE)


@router.post("/routines/{routine_id}/run")
def run_company_routine_preview(routine_id: str) -> JSONResponse:
    with _LOCK:
        try:
            run_rec = _ROUTINES.run_routine_now(
                tenant_id="default-ceo-tenant",
                routine_id=routine_id,
                context_provider=_routine_live_context,
            )
        except RoutineSchedulerError as exc:
            status = 404 if exc.decision == "NOT_FOUND" else 422
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=status,
                headers=_NO_STORE,
            )
    return JSONResponse(
        {"outcome": "OK", "run": run_rec, "auto_execute": False, "h01_approval_required": True},
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/playbooks")
def list_company_playbooks() -> JSONResponse:
    with _LOCK:
        playbooks = _PLAYBOOKS.list_playbooks(tenant_id="default-ceo-tenant")
        summary = _PLAYBOOKS.summary(tenant_id="default-ceo-tenant")
    return JSONResponse(
        {
            "source": "live_backend",
            "summary": summary,
            "playbooks": playbooks,
            "auto_execute": False,
            "h01_approval_required": True,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/playbooks")
def create_company_playbook(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        try:
            pb = _PLAYBOOKS.create_playbook(
                tenant_id="default-ceo-tenant",
                playbook_id=body.get("playbook_id", ""),
                title=body.get("title", ""),
                department_slug=body.get("department_slug", ""),
                description=body.get("description", ""),
                steps=body.get("steps", []),
            )
        except PlaybookSandboxError as exc:
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=422,
                headers=_NO_STORE,
            )
    return JSONResponse(
        {"outcome": "PLAYBOOK_CREATED", "playbook": pb, "auto_execute": False, "h01_approval_required": True},
        status_code=201,
        headers=_NO_STORE,
    )


@router.post("/playbooks/{playbook_id}/run")
def run_company_playbook_dry_run(playbook_id: str, body: dict[str, Any] | None = None) -> JSONResponse:
    payload = body if isinstance(body, dict) else {}
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    sandbox_authorized = payload.get("sandbox_authorized", False) is True
    with _LOCK:
        try:
            run = _PLAYBOOKS.run_playbook_dry_run(
                tenant_id="default-ceo-tenant",
                playbook_id=playbook_id,
                inputs=inputs,
                sandbox_authorized=sandbox_authorized,
            )
        except PlaybookSandboxError as exc:
            if exc.decision == "NOT_FOUND":
                status = 404
            elif exc.decision == "HOLD":
                status = 403
            else:
                status = 422
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=status,
                headers=_NO_STORE,
            )
    return JSONResponse({"outcome": "OK", **run}, status_code=200, headers=_NO_STORE)


@router.post("/sandbox/eval")
def evaluate_isolated_python_sandbox(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    code = body.get("code", "")
    inputs = body.get("inputs") if isinstance(body.get("inputs"), dict) else {}
    sandbox_authorized = body.get("sandbox_authorized", False) is True
    try:
        res = _SANDBOX.execute(code, inputs=inputs, sandbox_authorized=sandbox_authorized)
    except PlaybookSandboxError as exc:
        status = 403 if exc.decision == "HOLD" else 422
        return JSONResponse(
            {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
            status_code=status,
            headers=_NO_STORE,
        )
    return JSONResponse({"outcome": res.status, **asdict(res)}, status_code=200, headers=_NO_STORE)


@router.get("/readiness")
def get_production_readiness_gate() -> JSONResponse:
    with _LOCK:
        gate_eval = _READINESS_GATE.evaluate_gate()
    return JSONResponse({"source": "live_backend", **gate_eval}, status_code=200, headers=_NO_STORE)


@router.post("/readiness/signoff")
def record_contract_owner_signoff(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        try:
            rec = _READINESS_GATE.record_owner_signoff(
                pin=body.get("pin", ""),
                owner_principal_id=body.get("owner_principal_id", ""),
                evidence_sha256=body.get("evidence_sha256", ""),
                note=str(body.get("note", "") or ""),
            )
            gate_eval = _READINESS_GATE.evaluate_gate()
        except ReadinessGateError as exc:
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=422,
                headers=_NO_STORE,
            )
    return JSONResponse(
        {"outcome": "SIGNOFF_RECORDED", "signoff": rec, "verdict": gate_eval["verdict"], "production_grant": gate_eval["production_grant"]},
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/readiness/witness-proof")
def record_external_witness_proof(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        try:
            proof = _READINESS_GATE.record_witness_proof(
                criterion_id=body.get("criterion_id", ""),
                verifier_principal_id=body.get("verifier_principal_id", ""),
                witness_domain_id=body.get("witness_domain_id", ""),
                evidence_sha256=body.get("evidence_sha256", ""),
                note=str(body.get("note", "") or ""),
            )
            gate_eval = _READINESS_GATE.evaluate_gate()
        except ReadinessGateError as exc:
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=422,
                headers=_NO_STORE,
            )
    return JSONResponse(
        {
            "outcome": "WITNESS_PROOF_RECORDED",
            "proof": proof,
            "external_custody_verified": gate_eval["external_custody_verified"],
            "production_grant": gate_eval["production_grant"],
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/readiness/h01-final")
def record_h01_final_production_signoff(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        try:
            rec = _READINESS_GATE.record_h01_final_signoff(
                h01_principal_id=body.get("h01_principal_id", ""),
                evidence_sha256=body.get("evidence_sha256", ""),
                note=str(body.get("note", "") or ""),
            )
            gate_eval = _READINESS_GATE.evaluate_gate()
        except ReadinessGateError as exc:
            status = 403 if exc.decision == "HOLD" else 422
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=status,
                headers=_NO_STORE,
            )
    return JSONResponse(
        {"outcome": "H01_FINAL_RECORDED", "h01_final_signoff": rec, "verdict": gate_eval["verdict"], "production_grant": gate_eval["production_grant"]},
        status_code=200,
        headers=_NO_STORE,
    )


def record_workflow_usage(stages: list[dict[str, Any]]) -> int:
    """Record completed workflow stage token & cost telemetry into the live budget meter."""
    recorded = 0
    with _LOCK:
        for st in stages:
            try:
                _BUDGET_METER.record_usage(
                    department=str(st.get("department_id", "general")),
                    agent_id=str(st.get("agent_instance_id", "unknown")),
                    model_name=str(st.get("model_name", "local")),
                    input_tokens=max(0, int(st.get("input_tokens", 0))),
                    output_tokens=max(0, int(st.get("output_tokens", 0))),
                    micro_usd=max(0, int(st.get("estimated_cost_micro_usd", 0))),
                )
                recorded += 1
            except Exception:
                # Never fail a completed local workflow if meter cap is already reached
                break
    return recorded


def archive_directive_report(*, artifact_id: str, title: str, content: str, created_by: str) -> None:
    """Save a new version of a directive report into the tenant-isolated artifact archive."""
    if not artifact_id or not title.strip() or not content.strip():
        return
    with _LOCK:
        _ARCHIVE.save_version(
            tenant_id="default-ceo-tenant",
            artifact_id=artifact_id,
            title=title.strip()[:120],
            format_name="markdown",
            content=content,
            created_by=created_by or "agent-orchestrator-0",
        )


def approve_archived_report(*, artifact_id: str, approver_principal_id: str) -> bool:
    """Mark latest archived version of a directive report as H01-approved."""
    if not artifact_id:
        return False
    with _LOCK:
        try:
            _ARCHIVE.approve_latest(
                tenant_id="default-ceo-tenant",
                artifact_id=artifact_id,
                approver_principal_id=approver_principal_id,
            )
            return True
        except Exception:
            return False


def notify_h01_event(
    *,
    event_type: str,
    severity: str,
    title: str,
    detail: str,
    channel: str | None = None,
    now_epoch: int | None = None,
) -> AlertMessage | None:
    """Route an operational event through the env-backed H01 notifier respecting event toggles."""
    with _LOCK:
        flag_key = _EVENT_FLAG_MAP.get(event_type.upper().strip())
        if flag_key and not _CONTROLS_STATE.get("events", {}).get(flag_key, True):
            return None
        _sync_notifier_from_controls()
        return _NOTIFIER.notify(
            event_type=event_type,
            severity=severity,
            title=title,
            detail=detail,
            channel=channel,
            now_epoch=now_epoch,
        )
