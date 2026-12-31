"""CEO Operations, Proactive Advisor, Live Budget Meter & Safe Controls Router.

Wires operational engines into live FastAPI endpoints with full CompanySession
authentication, per-company/per-project PostgreSQL persistence (`company_world`
JSONB via `session.ceo.operations_state`), and fail-closed invariants:
  - Every endpoint requires an authenticated H01 `Session`.
  - `outbound_send_allowed` is always False (H01 required).
  - `auto_execute` on advisor proposals, routines, and playbooks is always False.
  - Domain allowlist rejects protocols, wildcards, localhost, and private/link-local IPs.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict
import hashlib
import ipaddress
import os
import re
import threading
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from app.api.company_session import Session, transactional
from app.core.contracts.production_readiness_gate import (
    H01FinalSignoff,
    OwnerSignoffRecord,
    ProductionReadinessGate,
    ReadinessGateError,
    WitnessCriterionProof,
)
from app.core.orchestrator.ai_ceo_operational_monitor import (
    ROLE_KPI_WEIGHTS,
    compute_role_weighted_kpi_profile,
    evaluate_ai_ceo_monitoring_rules,
)
from app.core.orchestrator.technical_audit_projector import (
    build_technical_audit_projection,
)
from app.core.orchestrator.multi_agent_system import (
    CANONICAL_AGENT_STATES,
    enrich_agent_runtime_fields,
    is_independent_oversight_department,
    normalize_canonical_agent_state,
)
from app.core.orchestrator.proactive_advisor_loop import (
    AdvisorSignalSnapshot,
    ProactiveAdvisorLoop,
)
from app.core.orchestrator.scheduled_company_routines import (
    CompanyRoutine,
    CompanyRoutineScheduler,
    RoutineRunRecord,
    RoutineSchedulerError,
)
from app.engines.budget_engine.live_usage_meter import LiveUsageMeter
from app.engines.integrations.comms_readonly_adapter import (
    CommsAdapterError,
    DraftProposal,
    ReadOnlyCommsAdapter,
)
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
from app.engines.knowledge_engine.corporate_rag import (
    CorporateRagIndex,
    RagAccessError,
    RagChunk,
)
from app.engines.security.pii_and_injection_guard import scan_and_sanitize_untrusted_text
from app.engines.skill_engine.playbook_sandbox import (
    CompanyPlaybook,
    IsolatedPythonSandbox,
    PlaybookRegistry,
    PlaybookSandboxError,
    PlaybookStep,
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

_DEFAULT_CONTROLS: dict[str, Any] = {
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


def _init_env_alert_sender() -> AlertSender | None:
    try:
        return build_env_alert_sender()
    except AlertNotifierError:
        return None


_ADVISOR = ProactiveAdvisorLoop()
_SANDBOX = IsolatedPythonSandbox()
_NOTIFIER = H01AlertNotifier(
    default_channel="local_log",
    cooldown_seconds=300,
    live_dispatch_enabled=False,
    sender=_init_env_alert_sender(),
)
# Legacy compatibility references (kept only for direct unit-test helper calls)
_BUDGET_METER = LiveUsageMeter(tenant_id="default-ceo-tenant", hard_cap_micro_usd=20_000_000)
_ARCHIVE = VersionedArtifactArchive()
_CONTROLS_STATE: dict[str, Any] = deepcopy(_DEFAULT_CONTROLS)


def _sanitize_rag_text(text: str) -> str:
    return scan_and_sanitize_untrusted_text(text, mask_pii=True).sanitized_text


def _session_tenant_id(session: Session) -> str:
    w = session.ceo.world
    proj = str(w.project_id or "default").strip() or "default"
    return f"{w.tenant_id}:{w.company_id}:{w.environment_id}:{proj}"


def _ops_bucket(session: Session) -> dict[str, Any]:
    if not isinstance(session.ceo.operations_state, dict):
        session.ceo.operations_state = {}
    return session.ceo.operations_state


def _load_controls(session: Session) -> dict[str, Any]:
    ops = _ops_bucket(session)
    saved = ops.get("controls")
    ctrl = deepcopy(_DEFAULT_CONTROLS)
    if isinstance(saved, dict):
        for k in ("egress_draft_enabled", "allowed_domains", "alert_channel", "cooldown_minutes", "live_notify_draft"):
            if k in saved:
                ctrl[k] = deepcopy(saved[k])
        if isinstance(saved.get("events"), dict):
            for ek in ("approvalPending", "agentError", "budgetWarn", "securityHold"):
                if ek in saved["events"] and type(saved["events"][ek]) is bool:
                    ctrl["events"][ek] = saved["events"][ek]
    ctrl["outbound_send_allowed"] = False
    ctrl["live_egress_requires_h01"] = True
    return ctrl


def _save_controls(session: Session, ctrl: dict[str, Any]) -> None:
    ctrl["outbound_send_allowed"] = False
    ctrl["live_egress_requires_h01"] = True
    _ops_bucket(session)["controls"] = deepcopy(ctrl)
    _CONTROLS_STATE.update(deepcopy(ctrl))
    _sync_notifier_from_controls(ctrl)


def _load_snoozed(session: Session) -> set[str]:
    raw = _ops_bucket(session).get("snoozed_proposals")
    if isinstance(raw, list):
        return {str(x) for x in raw if isinstance(x, str)}
    return set()


def _save_snoozed(session: Session, snoozed: set[str]) -> None:
    _ops_bucket(session)["snoozed_proposals"] = sorted(snoozed)


def _load_comms(session: Session) -> ReadOnlyCommsAdapter:
    tid = _session_tenant_id(session)
    ops = _ops_bucket(session)
    adapter = ReadOnlyCommsAdapter(tenant_id=tid, agent_id="agent-comms-0", max_drafts_per_session=50)
    raw = ops.get("comms_drafts")
    if isinstance(raw, list):
        for item in raw[:50]:
            if not isinstance(item, dict):
                continue
            try:
                adapter.drafts.append(
                    DraftProposal(
                        draft_id=str(item["draft_id"]),
                        kind=str(item["kind"]),
                        subject=str(item["subject"]),
                        body_preview=str(item["body_preview"]),
                        recipient_label=str(item["recipient_label"]),
                        created_at_epoch=int(item["created_at_epoch"]),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
    else:
        adapter.prepare_email_reply_draft(
            recipient_label="Kurumsal Müşteri Adayı · Finans Ekibi",
            subject="Yıllık SaaS Teklif ve Güvenlik Özeti",
            body="H01 incelemesi için hazırlanmış yanıt taslağıdır. Fiyatlandırma ve KVKK/RLS güvenlik özetimiz ektedir; gönderim yalnızca H01 onayıyla yapılır.",
        )
        adapter.prepare_meeting_draft(
            attendee_label="Mühendislik & QA Liderleri",
            title="Haftalık QA + H01 Yayın İnceleme Toplantısı",
            agenda="Gündem: 1) Aktif direktif çıktıları 2) D-01..D-04 yetki ve PG/RLS kontrolü 3) Öncelikli riskler.",
        )
    return adapter


def _save_comms(session: Session, adapter: ReadOnlyCommsAdapter) -> None:
    _ops_bucket(session)["comms_drafts"] = [
        {
            "draft_id": d.draft_id,
            "kind": d.kind,
            "subject": d.subject,
            "body_preview": d.body_preview,
            "recipient_label": d.recipient_label,
            "created_at_epoch": d.created_at_epoch,
        }
        for d in adapter.drafts
    ]


def _load_rag(session: Session) -> CorporateRagIndex:
    rag = CorporateRagIndex(storage_path=None, sanitizer_fn=_sanitize_rag_text)
    raw = _ops_bucket(session).get("rag_chunks")
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                ch = RagChunk(**item)
                rag._docs.setdefault((ch.tenant_id, ch.doc_id), []).append(ch)
            except TypeError:
                continue
    return rag


def _save_rag(session: Session, rag: CorporateRagIndex) -> None:
    chunks = [asdict(ch) for chs in rag._docs.values() for ch in chs]
    _ops_bucket(session)["rag_chunks"] = chunks


def _load_routines(session: Session) -> CompanyRoutineScheduler:
    tid = _session_tenant_id(session)
    sched = CompanyRoutineScheduler(storage_path=None)
    raw = _ops_bucket(session).get("routines_state")
    if isinstance(raw, dict):
        sched._run_seq = int(raw.get("run_seq", 0) or 0)
        for item in raw.get("routines", []):
            if not isinstance(item, dict):
                continue
            try:
                r = CompanyRoutine(**item)
                r.auto_execute = False
                r.h01_approval_required = True
                r.outbound_send_allowed = False
                sched._routines[(r.tenant_id, r.routine_id)] = r
            except TypeError:
                continue
        for run_tid, recs in (raw.get("runs") or {}).items():
            if not isinstance(recs, list):
                continue
            loaded: list[RoutineRunRecord] = []
            for rec in recs:
                if isinstance(rec, dict):
                    try:
                        loaded.append(RoutineRunRecord(**rec))
                    except TypeError:
                        continue
            sched._runs[str(run_tid)] = loaded
    else:
        sched.seed_default_routines(tenant_id=tid)
    return sched


def _save_routines(session: Session, sched: CompanyRoutineScheduler) -> None:
    _ops_bucket(session)["routines_state"] = {
        "run_seq": sched._run_seq,
        "routines": [asdict(r) for r in sched._routines.values()],
        "runs": {tid: [asdict(rec) for rec in recs] for tid, recs in sched._runs.items()},
    }


def _load_playbooks(session: Session) -> PlaybookRegistry:
    tid = _session_tenant_id(session)
    reg = PlaybookRegistry(storage_path=None, sandbox=_SANDBOX)
    raw = _ops_bucket(session).get("playbooks_state")
    if isinstance(raw, dict):
        for item in raw.get("playbooks", []):
            if not isinstance(item, dict):
                continue
            try:
                steps = [PlaybookStep(**s) for s in item.get("steps", []) if isinstance(s, dict)]
                pb = CompanyPlaybook(
                    playbook_id=item["playbook_id"],
                    tenant_id=item["tenant_id"],
                    title=item["title"],
                    department_slug=item["department_slug"],
                    description=item.get("description", ""),
                    steps=steps,
                    created_at_epoch=int(item.get("created_at_epoch", 0) or 0),
                    auto_execute=False,
                    h01_approval_required=True,
                    outbound_send_allowed=False,
                )
                reg._playbooks[(pb.tenant_id, pb.playbook_id)] = pb
            except (KeyError, TypeError, ValueError):
                continue
    else:
        reg.seed_default_playbooks(tenant_id=tid)
    return reg


def _save_playbooks(session: Session, reg: PlaybookRegistry) -> None:
    _ops_bucket(session)["playbooks_state"] = {
        "playbooks": [asdict(pb) for pb in reg._playbooks.values()],
    }


def _load_readiness(session: Session) -> ProductionReadinessGate:
    gate = ProductionReadinessGate(storage_path=None)
    raw = _ops_bucket(session).get("readiness_state")
    if isinstance(raw, dict):
        for item in raw.get("signoffs", []):
            if not isinstance(item, dict):
                continue
            pin = str(item.get("pin", "")).upper()
            if pin in gate._signoffs:
                try:
                    gate._signoffs[pin] = OwnerSignoffRecord(**item)
                except TypeError:
                    continue
        for item in raw.get("witness_proofs", []):
            if not isinstance(item, dict):
                continue
            cid = str(item.get("criterion_id", "")).lower()
            if cid in gate._witness_proofs:
                try:
                    gate._witness_proofs[cid] = WitnessCriterionProof(**item)
                except TypeError:
                    continue
        h01 = raw.get("h01_final")
        if isinstance(h01, dict):
            try:
                gate._h01_final = H01FinalSignoff(**h01)
            except TypeError:
                pass
    return gate


def _save_readiness(session: Session, gate: ProductionReadinessGate) -> None:
    _ops_bucket(session)["readiness_state"] = {
        "signoffs": [asdict(s) for s in gate._signoffs.values()],
        "witness_proofs": [asdict(w) for w in gate._witness_proofs.values()],
        "h01_final": asdict(gate._h01_final) if gate._h01_final is not None else None,
    }


def _build_session_budget_meter(session: Session) -> dict[str, Any]:
    """Derive persistent budget/token usage directly from the session's PostgreSQL company state."""
    tid = _session_tenant_id(session)
    meter = LiveUsageMeter(tenant_id=tid, hard_cap_micro_usd=20_000_000)
    seen_workitems: set[str] = set()

    for rec in session.ceo.directives:
        wi = str(rec.get("workitem_id") or "")
        if wi:
            seen_workitems.add(wi)
        for st in rec.get("stages", []):
            try:
                meter.record_usage(
                    department=str(st.get("department_id", "general")),
                    agent_id=str(st.get("agent_instance_id", "unknown")),
                    model_name=str(st.get("model_name", rec.get("model_name", "local"))),
                    input_tokens=max(0, int(st.get("input_tokens", 0) or 0)),
                    output_tokens=max(0, int(st.get("output_tokens", 0) or 0)),
                    micro_usd=max(0, int(st.get("estimated_cost_micro_usd", 0) or 0)),
                )
            except Exception:
                break

    for run in session.ceo.world.workflow_runs:
        wi = str(run.get("workitem_id") or "")
        if wi and wi in seen_workitems:
            continue
        for st in run.get("stages", []):
            try:
                meter.record_usage(
                    department=str(st.get("department_id", "general")),
                    agent_id=str(st.get("agent_instance_id", "unknown")),
                    model_name=str(st.get("model_name", run.get("model_name", "local"))),
                    input_tokens=max(0, int(st.get("input_tokens", 0) or 0)),
                    output_tokens=max(0, int(st.get("output_tokens", 0) or 0)),
                    micro_usd=max(0, int(st.get("estimated_cost_micro_usd", 0) or 0)),
                )
            except Exception:
                break

    return meter.finance_snapshot()


def _build_session_artifacts(session: Session) -> list[dict[str, Any]]:
    """Build versioned deliverable archive directly from persisted company directives and H01 decisions."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for rec in session.ceo.directives:
        dir_id = str(rec.get("directive_id") or "").strip()
        content = str(rec.get("final_report") or "")
        if not dir_id or not content.strip():
            continue
        root_id = str(rec.get("revision_of_directive_id") or dir_id).strip()
        groups.setdefault(root_id, []).append(rec)

    decisions = session.ceo.decisions
    items: list[dict[str, Any]] = []
    for root_id, chain in groups.items():
        chain.sort(
            key=lambda d: (
                int(d.get("revision_number", 1) or 1),
                int(d.get("created_at_epoch", 0) or 0),
            )
        )
        latest = chain[-1]
        latest_dir_id = str(latest.get("directive_id") or root_id)
        latest_dec_id = str(latest.get("decision_id") or "")
        content = str(latest.get("final_report") or "")
        title = str(latest.get("directive") or "CEO Direktifi").strip()[:120]
        created_by = str(latest.get("model_name") or "agent-orchestrator-0")
        created_at = int(latest.get("created_at_epoch", 0) or 0)
        digest = "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()

        h01_approved = False
        if latest_dec_id and latest_dec_id in decisions:
            h01_approved = decisions[latest_dec_id].get("status") == "APPROVED_H01"
        else:
            for dec in decisions.values():
                if dec.get("directive_id") in (latest_dir_id, root_id) or dec.get("artifact_id") in (latest_dir_id, root_id):
                    if dec.get("status") == "APPROVED_H01":
                        h01_approved = True
                        break

        items.append(
            {
                "artifact_id": root_id,
                "directive_id": latest_dir_id,
                "version": max(len(chain), int(latest.get("revision_number", 1) or 1)),
                "version_count": len(chain),
                "title": title,
                "format_name": "markdown",
                "content_preview": content[:420],
                "content_sha256": digest,
                "created_by": created_by,
                "created_at_epoch": created_at,
                "h01_approved": h01_approved,
            }
        )

    items.sort(key=lambda r: int(r["created_at_epoch"]), reverse=True)
    return items


def _sync_notifier_from_controls(ctrl: dict[str, Any] | None = None) -> None:
    cfg = ctrl if ctrl is not None else _CONTROLS_STATE
    chan = str(cfg.get("alert_channel", "local_log")).strip().lower()
    if chan in ALLOWED_CHANNELS:
        _NOTIFIER.default_channel = chan
    cm = int(cfg.get("cooldown_minutes", 5) or 5)
    _NOTIFIER.cooldown_seconds = max(60, min(7200, cm * 60))
    env_opt_in = os.environ.get("AICOS_H01_LIVE_ALERT_DISPATCH", "").strip() == "1"
    _NOTIFIER.live_dispatch_enabled = bool(env_opt_in and cfg.get("live_notify_draft", False))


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


def _build_state_payload(session: Session) -> dict[str, Any]:
    tid = _session_tenant_id(session)
    summary = session.ceo.get_ceo_summary()
    pending_decisions = int(summary.get("pending_decisions_count", 0))
    active_agents = int(summary.get("active_office_agents", 0))
    total_tokens = int(summary.get("total_tokens_used", 0))

    meter_snap = _build_session_budget_meter(session)
    controls = _load_controls(session)
    snoozed = _load_snoozed(session)
    comms = _load_comms(session)
    rag = _load_rag(session)
    routines = _load_routines(session)
    playbooks = _load_playbooks(session)
    readiness = _load_readiness(session)
    archived_items = _build_session_artifacts(session)

    snapshot = AdvisorSignalSnapshot(
        tenant_id=tid,
        budget_used_ratio=float(meter_snap["used_ratio"]),
        pending_approvals=pending_decisions,
        errored_agents=int(summary.get("errored_agents_count", summary.get("errored_agents", 0)) or 0),
        stale_tasks_over_24h=int(summary.get("stale_tasks_over_24h", 0) or 0),
        open_role_gaps=max(0, 18 - active_agents) if active_agents < 18 else 0,
    )
    evaluated = _ADVISOR.to_learning_policy_records(_ADVISOR.evaluate(snapshot))
    for item in evaluated:
        item["snoozed"] = item["proposal_id"] in snoozed

    ev = readiness.evaluate_gate()
    return {
        "source": "live_backend",
        "advisor_proposals": evaluated,
        "snoozed_ids": sorted(snoozed),
        "budget_meter": {
            **meter_snap,
            "ceo_total_tokens_used": total_tokens,
            "scope": "project",
            "local_model_mode": "Yerel Ollama ($0)",
            "cloud_api_status": "HOLD",
        },
        "controls": {
            **controls,
            "allowed_extensions": sorted(ALLOWED_EXTENSIONS),
            "alert_history_count": len(_NOTIFIER.history),
            "alert_sender_configured": _NOTIFIER._sender is not None,
            "alert_live_dispatch_enabled": _NOTIFIER.live_dispatch_enabled,
        },
        "archive_summary": {
            "h01_approval_required": True,
            "tracked_artifacts": len(archived_items),
            "items": archived_items,
        },
        "comms_drafts": {
            "send_allowed": False,
            "h01_approval_required": True,
            "count": len(comms.drafts),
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
                for d in reversed(comms.drafts)
            ],
        },
        "authority_guard": {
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
        },
        "research_egress": {
            "egress_enabled": False,
            "qa_h01_review_required": True,
            "allowed_domains": list(controls["allowed_domains"]),
            "audit_log_count": 0,
            "recent_entries": [],
        },
        "rag_summary": {
            "indexed_documents": sum(1 for (doc_tid, _did) in rag._docs if doc_tid == tid),
            "retrieval_authorization_required": True,
            "tenant_isolated": True,
            "department_acl_enforced": True,
        },
        "routines_summary": routines.summary(tenant_id=tid),
        "playbooks_summary": playbooks.summary(tenant_id=tid),
        "auto_execute": False,
        "decision_owner": session.principal,
    }


@router.get("/state")
def get_operations_state(session: Session) -> JSONResponse:
    with _LOCK:
        payload = _build_state_payload(session)
    return JSONResponse(payload, status_code=200, headers=_NO_STORE)


@router.post("/controls")
@transactional
def update_operations_controls(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)

    with _LOCK:
        ctrl = _load_controls(session)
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
            ctrl["allowed_domains"] = validated

        if "egress_draft_enabled" in body:
            if type(body["egress_draft_enabled"]) is not bool:
                return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_EGRESS_FLAG"}, status_code=422, headers=_NO_STORE)
            ctrl["egress_draft_enabled"] = body["egress_draft_enabled"]

        if "alert_channel" in body:
            chan = str(body["alert_channel"]).strip().lower()
            if chan not in ALLOWED_CHANNELS:
                return JSONResponse({"outcome": "REJECTED", "reason": f"INVALID_CHANNEL:{chan}"}, status_code=422, headers=_NO_STORE)
            ctrl["alert_channel"] = chan

        if "cooldown_minutes" in body:
            cm = body["cooldown_minutes"]
            if type(cm) is not int or not (1 <= cm <= 120):
                return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_COOLDOWN"}, status_code=422, headers=_NO_STORE)
            ctrl["cooldown_minutes"] = cm

        if "live_notify_draft" in body:
            if type(body["live_notify_draft"]) is not bool:
                return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_NOTIFY_FLAG"}, status_code=422, headers=_NO_STORE)
            ctrl["live_notify_draft"] = body["live_notify_draft"]

        if "events" in body and isinstance(body["events"], dict):
            for key in ("approvalPending", "agentError", "budgetWarn", "securityHold"):
                if key in body["events"] and type(body["events"][key]) is bool:
                    ctrl["events"][key] = body["events"][key]

        _save_controls(session, ctrl)
        payload = _build_state_payload(session)

    return JSONResponse({"outcome": "SAVED_DRAFT", **payload}, status_code=200, headers=_NO_STORE)


@router.post("/proposals/{proposal_id}/snooze")
@transactional
def toggle_proposal_snooze(session: Session, proposal_id: str) -> JSONResponse:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{3,80}", proposal_id):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_PROPOSAL_ID"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        snoozed_set = _load_snoozed(session)
        if proposal_id in snoozed_set:
            snoozed_set.remove(proposal_id)
            snoozed = False
        else:
            snoozed_set.add(proposal_id)
            snoozed = True
        _save_snoozed(session, snoozed_set)
        return JSONResponse(
            {"outcome": "UPDATED", "proposal_id": proposal_id, "snoozed": snoozed, "snoozed_ids": sorted(snoozed_set)},
            status_code=200,
            headers=_NO_STORE,
        )


@router.get("/artifacts")
def list_archived_artifacts(session: Session) -> JSONResponse:
    with _LOCK:
        items = _build_session_artifacts(session)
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
    session: Session,
    directive_id: str,
    format: str = "md",
) -> JSONResponse:
    from app.engines.knowledge_engine.artifact_exporter import export_directive

    rec = session.ceo.get_directive(directive_id.strip())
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
def get_agent_scorecard(session: Session) -> JSONResponse:
    return JSONResponse(
        {"source": "live_backend", **session.ceo.get_agent_scorecard()},
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/agents")
def list_operational_agents(
    session: Session,
    state: str | None = None,
    department: str | None = None,
    q: str | None = None,
) -> JSONResponse:
    """Centralized live 9-state Agent Operations Center projection with Security/IV independence."""
    world = session.ceo.world
    scorecard_items = session.ceo.get_agent_scorecard().get("items", [])
    score_by_id = {str(r.get("agent_instance_id", "")): r for r in scorecard_items}

    state_filter = (state or "").strip().upper()
    dept_filter = (department or "").strip().lower()
    query_filter = (q or "").strip().lower()

    summary: dict[str, int] = {st.lower(): 0 for st in CANONICAL_AGENT_STATES}
    summary["blocked"] = 0
    summary["independent_count"] = 0

    items: list[dict[str, Any]] = []
    with world._lock:
        for aid, ag in sorted(world.agents.items()):
            dept = world.departments.get(ag.get("department_id", ""), {})
            plc = world.placements.get(aid) or {}
            enriched = enrich_agent_runtime_fields(ag, dept)
            canonical = enriched["canonical_state"]
            summary[canonical.lower()] = summary.get(canonical.lower(), 0) + 1
            if canonical in ("ERROR", "APPROVAL_PENDING"):
                summary["blocked"] += 1
            if not enriched["ai_ceo_managed"]:
                summary["independent_count"] += 1

            dept_name = str(dept.get("name", ag.get("department_id", "")))
            sc = score_by_id.get(aid, {})
            row = {
                "agent_instance_id": aid,
                "display_name": ag.get("display_name", aid),
                "role": ag.get("role", "specialist"),
                "department_id": ag.get("department_id", ""),
                "department_name": dept_name,
                "department_color": dept.get("color_token", "#38bdf8"),
                "floor_id": plc.get("floor_id"),
                "room_id": plc.get("room_id"),
                "station_id": plc.get("station_id"),
                "operational_state": ag.get("operational_state", "IDLE"),
                **enriched,
                "allowed_skills": list(ag.get("allowed_skills", [])),
                "last_tokens": int(ag.get("last_tokens", 0) or 0),
                "last_latency_ms": int(ag.get("last_latency_ms", 0) or 0),
                "is_real_local_model": ag.get("is_real_local_model"),
                "runs": int(sc.get("runs", 0) or 0),
                "total_tokens": int(sc.get("total_tokens", ag.get("last_tokens", 0)) or 0),
                "avg_latency_ms": int(sc.get("avg_latency_ms", ag.get("last_latency_ms", 0)) or 0),
                "h01_approved_runs": int(sc.get("h01_approved_runs", 0) or 0),
                "revision_requested_runs": int(sc.get("revision_requested_runs", 0) or 0),
                "approval_rate_pct": sc.get("approval_rate_pct"),
            }

            if state_filter and state_filter != "ALL":
                if state_filter == "INTERVENTION":
                    if canonical not in ("ERROR", "APPROVAL_PENDING", "OFFLINE", "WAITING"):
                        continue
                elif canonical != state_filter:
                    continue
            if dept_filter and dept_filter != "all":
                if dept_filter not in f"{row['department_id']} {dept_name}".lower():
                    continue
            if query_filter:
                hay = f"{aid} {row['display_name']} {row['role']} {dept_name} {row.get('active_model') or ''}".lower()
                if query_filter not in hay:
                    continue
            items.append(row)

    return JSONResponse(
        {
            "source": "live_backend",
            "target_roster": 267,
            "total_registered": len(world.agents),
            "summary": summary,
            "count": len(items),
            "items": items,
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/agents/{agent_id}/dossier")
def get_agent_dossier(session: Session, agent_id: str) -> JSONResponse:
    """8-tab Digital Personnel File (identity decoupled from active LLM model)."""
    world = session.ceo.world
    with world._lock:
        ag = world.agents.get(agent_id)
        if ag is None:
            return JSONResponse(
                {"outcome": "NOT_FOUND", "reason": f"AGENT_NOT_FOUND:{agent_id}"},
                status_code=404,
                headers=_NO_STORE,
            )
        dept = world.departments.get(ag.get("department_id", ""), {})
        plc = world.placements.get(agent_id) or {}
        enriched = enrich_agent_runtime_fields(ag, dept)
        workflow_runs = list(world.workflow_runs)
        all_agents_meta = {k: v.get("display_name", k) for k, v in world.agents.items()}

    scorecard_items = session.ceo.get_agent_scorecard().get("items", [])
    sc = next((r for r in scorecard_items if r.get("agent_instance_id") == agent_id), {})

    recent_tasks: list[dict[str, Any]] = []
    error_logs: list[dict[str, Any]] = []
    partner_counts: dict[tuple[str, str], int] = {}
    for run in reversed(workflow_runs[-30:]):
        for st in run.get("stages", []):
            if st.get("agent_instance_id") == agent_id:
                recent_tasks.append({
                    "task_id": str(st.get("task_id") or run.get("workitem_id") or "task"),
                    "title": str(run.get("user_request") or run.get("directive") or st.get("role") or "Görev"),
                    "status": str(st.get("status") or "COMPLETED"),
                    "latency_ms": int(st.get("latency_ms", 0) or 0),
                    "model_name": st.get("model_name"),
                })
                if str(st.get("status", "")).upper() in ("ERROR", "BLOCKED", "FAILED"):
                    error_logs.append({
                        "code": str(st.get("error_code") or "STAGE_BLOCKED"),
                        "message": str(st.get("error") or "Aşama yürütmesi engellendi."),
                    })
        for hf in run.get("handoffs", []):
            if hf.get("from_agent_id") == agent_id and hf.get("to_agent_id"):
                key = (str(hf["to_agent_id"]), "outgoing")
                partner_counts[key] = partner_counts.get(key, 0) + 1
            elif hf.get("to_agent_id") == agent_id and hf.get("from_agent_id"):
                key = (str(hf["from_agent_id"]), "incoming")
                partner_counts[key] = partner_counts.get(key, 0) + 1

    handoff_partners = [
        {
            "agent_id": pid,
            "display_name": all_agents_meta.get(pid, pid),
            "direction": direction,
            "count": cnt,
        }
        for (pid, direction), cnt in sorted(partner_counts.items(), key=lambda kv: -kv[1])
    ]
    dept_id = str(ag.get("department_id", "company"))
    dept_name = str(dept.get("name", dept_id))
    is_local = ag.get("is_real_local_model") is True

    return JSONResponse(
        {
            "source": "live_backend",
            "agent_instance_id": agent_id,
            "display_name": ag.get("display_name", agent_id),
            "role": ag.get("role", "specialist"),
            "department_id": dept_id,
            "department_name": dept_name,
            "floor_id": plc.get("floor_id"),
            "room_id": plc.get("room_id"),
            "station_id": plc.get("station_id"),
            "operational_state": ag.get("operational_state", "IDLE"),
            **enriched,
            "provider": "ollama" if is_local else "model_gateway",
            "allowed_skills": list(ag.get("allowed_skills", [])),
            "memory_namespaces": [f"org/{dept_id}", f"agent/{agent_id}"],
            "recent_tasks": recent_tasks[:15],
            "error_logs": error_logs[:15],
            "handoff_partners": handoff_partners[:15],
            "scorecard": {
                "runs": int(sc.get("runs", 0) or 0),
                "total_tokens": int(sc.get("total_tokens", ag.get("last_tokens", 0)) or 0),
                "avg_latency_ms": int(sc.get("avg_latency_ms", ag.get("last_latency_ms", 0)) or 0),
                "h01_approved_runs": int(sc.get("h01_approved_runs", 0) or 0),
                "revision_requested_runs": int(sc.get("revision_requested_runs", 0) or 0),
                "approval_rate_pct": sc.get("approval_rate_pct"),
            },
            "kpi_profile": compute_role_weighted_kpi_profile({
                "department_id": dept_id,
                "department_name": dept_name,
                "role": ag.get("role", "specialist"),
                "operational_state": ag.get("operational_state", "IDLE"),
                **enriched,
                "runs": int(sc.get("runs", 0) or 0),
                "h01_approved_runs": int(sc.get("h01_approved_runs", 0) or 0),
                "revision_requested_runs": int(sc.get("revision_requested_runs", 0) or 0),
                "total_tokens": int(sc.get("total_tokens", ag.get("last_tokens", 0)) or 0),
                "avg_latency_ms": int(sc.get("avg_latency_ms", ag.get("last_latency_ms", 0)) or 0),
            }),
            "cost_usd": 0.0 if is_local else None,
            "policy": {
                "auto_execute": False,
                "h01_approval_required": True,
                "outbound_send_allowed": False,
                "spend_allowed": False,
                "ai_ceo_managed": enriched["ai_ceo_managed"],
            },
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/ai-ceo-monitor")
def get_ai_ceo_operational_monitor(session: Session) -> JSONResponse:
    """Faz 4: Bounded AI CEO automatic monitoring queue + role-weighted KPI profiles."""
    world = session.ceo.world
    scorecard_items = session.ceo.get_agent_scorecard().get("items", [])
    score_by_id = {str(r.get("agent_instance_id", "")): r for r in scorecard_items}

    rows: list[dict[str, Any]] = []
    kpi_profiles: list[dict[str, Any]] = []
    with world._lock:
        for aid, ag in sorted(world.agents.items()):
            dept = world.departments.get(ag.get("department_id", ""), {})
            enriched = enrich_agent_runtime_fields(ag, dept)
            sc = score_by_id.get(aid, {})
            row = {
                "agent_instance_id": aid,
                "display_name": ag.get("display_name", aid),
                "role": ag.get("role", "specialist"),
                "department_id": ag.get("department_id", ""),
                "department_name": str(dept.get("name", ag.get("department_id", ""))),
                "operational_state": ag.get("operational_state", "IDLE"),
                **enriched,
                "last_workitem_id": ag.get("last_workitem_id"),
                "current_task": ag.get("current_task"),
                "runs": int(sc.get("runs", 0) or 0),
                "h01_approved_runs": int(sc.get("h01_approved_runs", 0) or 0),
                "revision_requested_runs": int(sc.get("revision_requested_runs", 0) or 0),
                "total_tokens": int(sc.get("total_tokens", ag.get("last_tokens", 0)) or 0),
                "avg_latency_ms": int(sc.get("avg_latency_ms", ag.get("last_latency_ms", 0)) or 0),
            }
            rows.append(row)
            kpi_profiles.append({
                "agent_instance_id": aid,
                "display_name": row["display_name"],
                "department_name": row["department_name"],
                "ai_ceo_managed": row["ai_ceo_managed"],
                **compute_role_weighted_kpi_profile(row),
            })

    meter = _build_session_budget_meter(session)
    budget_ratio = float(meter.get("budget_used_ratio", 0.0) or 0.0)
    actions = evaluate_ai_ceo_monitoring_rules(rows, budget_used_ratio=budget_ratio)

    return JSONResponse(
        {
            "source": "live_backend",
            "action_count": len(actions),
            "actions": actions,
            "role_kpi_weights": ROLE_KPI_WEIGHTS,
            "kpi_profiles": kpi_profiles,
            "governance": {
                "auto_execute": False,
                "h01_approval_required": True,
                "outbound_send_allowed": False,
                "spend_allowed": False,
                "ai_ceo_can_override_security_or_iv": False,
            },
        },
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/technical-audit")
def get_technical_audit_control_center(
    session: Session,
    agent_id: str | None = None,
    status: str | None = None,
    model: str | None = None,
) -> JSONResponse:
    """Technical Control Center: OTel spans, model calls, tool usage, authority trails & errors."""
    world = session.ceo.world
    with world._lock:
        agents = deepcopy(world.agents)
        departments = deepcopy(world.departments)
        workflow_runs = list(world.workflow_runs)
        outbox_events = list(world.outbox[-100:])

    raw_directives = getattr(session.ceo, "directives", [])
    raw_decisions = getattr(session.ceo, "decisions", [])
    iter_directives = raw_directives.values() if isinstance(raw_directives, dict) else raw_directives
    iter_decisions = raw_decisions.values() if isinstance(raw_decisions, dict) else raw_decisions
    directives = [
        asdict(d) if hasattr(d, "__dataclass_fields__") else dict(d)
        for d in iter_directives
        if isinstance(d, dict) or hasattr(d, "__dataclass_fields__")
    ]
    decisions = [
        asdict(d) if hasattr(d, "__dataclass_fields__") else dict(d)
        for d in iter_decisions
        if isinstance(d, dict) or hasattr(d, "__dataclass_fields__")
    ]

    projection = build_technical_audit_projection(
        agents=agents,
        departments=departments,
        workflow_runs=workflow_runs,
        outbox_events=outbox_events,
        directives=directives,
        decisions=decisions,
        agent_filter=agent_id,
        status_filter=status,
        model_filter=model,
    )
    return JSONResponse(projection, status_code=200, headers=_NO_STORE)


@router.post("/comms/drafts")
@transactional
def create_comms_draft(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    kind = str(body.get("kind", "email_reply")).strip().lower()
    recipient = str(body.get("recipient_label", "")).strip()
    subject = str(body.get("subject", "")).strip()
    content = str(body.get("body", "")).strip()
    if kind not in ("email_reply", "calendar_invite"):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_DRAFT_KIND"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        comms = _load_comms(session)
        try:
            draft = (
                comms.prepare_email_reply_draft(recipient_label=recipient, subject=subject, body=content)
                if kind == "email_reply"
                else comms.prepare_meeting_draft(attendee_label=recipient, title=subject, agenda=content)
            )
        except CommsAdapterError as exc:
            return JSONResponse({"outcome": exc.decision, "reason": exc.code}, status_code=422, headers=_NO_STORE)
        _save_comms(session, comms)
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
@transactional
def index_corporate_rag_document(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    tid = _session_tenant_id(session)
    with _LOCK:
        rag = _load_rag(session)
        try:
            res = rag.index_document(
                tenant_id=tid,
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
        _save_rag(session, rag)
    return JSONResponse({"outcome": "INDEXED", **res}, status_code=201, headers=_NO_STORE)


@router.post("/rag/search")
def search_corporate_rag(session: Session, body: dict[str, Any]) -> JSONResponse:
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
    tid = _session_tenant_id(session)
    with _LOCK:
        rag = _load_rag(session)
        try:
            hits = rag.search(
                tenant_id=tid,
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
    session: Session,
    departments: str = "",
    retrieval_authorized: bool = False,
) -> JSONResponse:
    dept_list = [d.strip() for d in departments.split(",") if d.strip()]
    tid = _session_tenant_id(session)
    with _LOCK:
        rag = _load_rag(session)
        try:
            docs = rag.list_documents(
                tenant_id=tid,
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


def _routine_live_context(session: Session) -> dict[str, Any]:
    tid = _session_tenant_id(session)
    summary = session.ceo.get_ceo_summary()
    meter_snap = _build_session_budget_meter(session)
    rag = _load_rag(session)
    return {
        "pending_decisions_count": int(summary.get("pending_decisions_count", 0) or 0),
        "active_office_agents": int(summary.get("active_office_agents", 0) or 0),
        "errored_agents": int(summary.get("errored_agents_count", summary.get("errored_agents", 0)) or 0),
        "budget_used_ratio": float(meter_snap.get("used_ratio", 0.0) or 0.0),
        "indexed_rag_documents": sum(1 for (doc_tid, _did) in rag._docs if doc_tid == tid),
    }


@router.get("/routines")
def list_company_routines(session: Session, limit: int = 20) -> JSONResponse:
    tid = _session_tenant_id(session)
    with _LOCK:
        sched = _load_routines(session)
        routines = sched.list_routines(tenant_id=tid)
        recent_runs = sched.list_runs(tenant_id=tid, limit=limit)
        summary = sched.summary(tenant_id=tid)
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
@transactional
def create_company_routine(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    tid = _session_tenant_id(session)
    with _LOCK:
        sched = _load_routines(session)
        try:
            routine = sched.create_routine(
                tenant_id=tid,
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
        _save_routines(session, sched)
    return JSONResponse(
        {"outcome": "ROUTINE_CREATED", "routine": routine, "auto_execute": False, "h01_approval_required": True},
        status_code=201,
        headers=_NO_STORE,
    )


@router.post("/routines/tick")
@transactional
def tick_due_company_routines(session: Session, body: dict[str, Any] | None = None) -> JSONResponse:
    now_epoch = body.get("now_epoch") if isinstance(body, dict) else None
    if now_epoch is not None and type(now_epoch) is not int:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_NOW_EPOCH"}, status_code=422, headers=_NO_STORE)
    tid = _session_tenant_id(session)
    with _LOCK:
        sched = _load_routines(session)
        executed = sched.run_due_routines(
            tenant_id=tid,
            now_epoch=now_epoch,
            context_provider=lambda: _routine_live_context(session),
        )
        _save_routines(session, sched)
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
@transactional
def set_company_routine_paused(session: Session, routine_id: str, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict) or type(body.get("paused")) is not bool:
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_PAUSED_FLAG"}, status_code=422, headers=_NO_STORE)
    tid = _session_tenant_id(session)
    with _LOCK:
        sched = _load_routines(session)
        try:
            routine = sched.set_paused(
                tenant_id=tid,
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
        _save_routines(session, sched)
    return JSONResponse({"outcome": "UPDATED", "routine": routine}, status_code=200, headers=_NO_STORE)


@router.post("/routines/{routine_id}/run")
@transactional
def run_company_routine_preview(session: Session, routine_id: str) -> JSONResponse:
    tid = _session_tenant_id(session)
    with _LOCK:
        sched = _load_routines(session)
        try:
            run_rec = sched.run_routine_now(
                tenant_id=tid,
                routine_id=routine_id,
                context_provider=lambda: _routine_live_context(session),
            )
        except RoutineSchedulerError as exc:
            status = 404 if exc.decision == "NOT_FOUND" else 422
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=status,
                headers=_NO_STORE,
            )
        _save_routines(session, sched)
    return JSONResponse(
        {"outcome": "OK", "run": run_rec, "auto_execute": False, "h01_approval_required": True},
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/playbooks")
def list_company_playbooks(session: Session) -> JSONResponse:
    tid = _session_tenant_id(session)
    with _LOCK:
        reg = _load_playbooks(session)
        playbooks = reg.list_playbooks(tenant_id=tid)
        summary = reg.summary(tenant_id=tid)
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
@transactional
def create_company_playbook(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    tid = _session_tenant_id(session)
    with _LOCK:
        reg = _load_playbooks(session)
        try:
            pb = reg.create_playbook(
                tenant_id=tid,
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
        _save_playbooks(session, reg)
    return JSONResponse(
        {"outcome": "PLAYBOOK_CREATED", "playbook": pb, "auto_execute": False, "h01_approval_required": True},
        status_code=201,
        headers=_NO_STORE,
    )


@router.post("/playbooks/{playbook_id}/run")
@transactional
def run_company_playbook_dry_run(session: Session, playbook_id: str, body: dict[str, Any] | None = None) -> JSONResponse:
    payload = body if isinstance(body, dict) else {}
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    sandbox_authorized = payload.get("sandbox_authorized", False) is True
    tid = _session_tenant_id(session)
    with _LOCK:
        reg = _load_playbooks(session)
        try:
            run = reg.run_playbook_dry_run(
                tenant_id=tid,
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
def evaluate_isolated_python_sandbox(session: Session, body: dict[str, Any]) -> JSONResponse:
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
def get_production_readiness_gate(session: Session) -> JSONResponse:
    with _LOCK:
        gate = _load_readiness(session)
        gate_eval = gate.evaluate_gate()
    return JSONResponse({"source": "live_backend", **gate_eval}, status_code=200, headers=_NO_STORE)


@router.post("/readiness/signoff")
@transactional
def record_contract_owner_signoff(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        gate = _load_readiness(session)
        try:
            rec = gate.record_owner_signoff(
                pin=body.get("pin", ""),
                owner_principal_id=body.get("owner_principal_id", ""),
                evidence_sha256=body.get("evidence_sha256", ""),
                note=str(body.get("note", "") or ""),
            )
            gate_eval = gate.evaluate_gate()
        except ReadinessGateError as exc:
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=422,
                headers=_NO_STORE,
            )
        _save_readiness(session, gate)
    return JSONResponse(
        {"outcome": "SIGNOFF_RECORDED", "signoff": rec, "verdict": gate_eval["verdict"], "production_grant": gate_eval["production_grant"]},
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/readiness/witness-proof")
@transactional
def record_external_witness_proof(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        gate = _load_readiness(session)
        try:
            proof = gate.record_witness_proof(
                criterion_id=body.get("criterion_id", ""),
                verifier_principal_id=body.get("verifier_principal_id", ""),
                witness_domain_id=body.get("witness_domain_id", ""),
                evidence_sha256=body.get("evidence_sha256", ""),
                note=str(body.get("note", "") or ""),
            )
            gate_eval = gate.evaluate_gate()
        except ReadinessGateError as exc:
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=422,
                headers=_NO_STORE,
            )
        _save_readiness(session, gate)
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
@transactional
def record_h01_final_production_signoff(session: Session, body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    if body.get("h01_principal_id", session.principal) != session.principal:
        raise HTTPException(403, "H01_PRINCIPAL_MISMATCH")
    with _LOCK:
        gate = _load_readiness(session)
        try:
            rec = gate.record_h01_final_signoff(
                h01_principal_id=session.principal,
                evidence_sha256=body.get("evidence_sha256", ""),
                note=str(body.get("note", "") or ""),
            )
            gate_eval = gate.evaluate_gate()
        except ReadinessGateError as exc:
            status = 403 if exc.decision == "HOLD" else 422
            return JSONResponse(
                {"outcome": exc.decision, "reason": exc.code, "detail": exc.detail},
                status_code=status,
                headers=_NO_STORE,
            )
        _save_readiness(session, gate)
    return JSONResponse(
        {"outcome": "H01_FINAL_RECORDED", "h01_final_signoff": rec, "verdict": gate_eval["verdict"], "production_grant": gate_eval["production_grant"]},
        status_code=200,
        headers=_NO_STORE,
    )


def record_workflow_usage(stages: list[dict[str, Any]]) -> int:
    """Record completed workflow stage token & cost telemetry into the compatibility budget meter."""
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
                break
    return recorded


def archive_directive_report(*, artifact_id: str, title: str, content: str, created_by: str) -> None:
    """Compatibility helper; live archives derive directly from persisted session directives."""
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
    """Compatibility helper; live approval status derives directly from persisted session decisions."""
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
