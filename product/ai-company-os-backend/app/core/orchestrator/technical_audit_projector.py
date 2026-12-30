"""Technical Control Center (Teknik Denetim) Live Telemetry & OpenTelemetry Span Projector.

Derives a unified, read-only technical audit view directly from live runtime state
(`world.workflow_runs`, `world.agents`, `world.outbox`, `ceo.directives`, `ceo.decisions`):
  - OpenTelemetry-style trace & span timeline (model, latency, tokens, tools, status)
  - Model call breakdown (local Ollama vs gateway, token & latency averages)
  - Tool / skill invocation telemetry
  - Authority & policy audit trails (IAM/ORG, H01 gate, SoD, Security/IV independence)
  - Structured error, blocked-stage, and expired-lease incident logs
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
from typing import Any

from app.core.orchestrator.multi_agent_system import (
    enrich_agent_runtime_fields,
    is_independent_oversight_department,
)


def _short_hex(raw: str, length: int = 16) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:length]


def build_technical_audit_projection(
    *,
    agents: dict[str, dict[str, Any]],
    departments: dict[str, dict[str, Any]],
    workflow_runs: list[dict[str, Any]],
    outbox_events: list[dict[str, Any]] | None = None,
    directives: list[dict[str, Any]] | None = None,
    decisions: list[dict[str, Any]] | None = None,
    agent_filter: str | None = None,
    status_filter: str | None = None,
    model_filter: str | None = None,
) -> dict[str, Any]:
    """Build live Technical Control Center projection with OTel-compatible spans."""
    ag_filter = (agent_filter or "").strip().lower()
    st_filter = (status_filter or "").strip().upper()
    md_filter = (model_filter or "").strip().lower()

    spans: list[dict[str, Any]] = []
    error_logs: list[dict[str, Any]] = []
    authority_trails: list[dict[str, Any]] = []

    model_agg: dict[tuple[str, str], dict[str, Any]] = {}
    tool_invocations: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"tool_name": "", "invocation_count": 0, "authorized_agents": set(), "denied_count": 0}
    )

    # Register authorized tool scopes from live agents + detect lease/error incidents
    independent_count = 0
    for aid, ag in sorted(agents.items()):
        dept = departments.get(ag.get("department_id", ""), {})
        enriched = enrich_agent_runtime_fields(ag, dept)
        dept_id = str(ag.get("department_id", "general"))
        dept_name = str(dept.get("name", dept_id))
        if not enriched["ai_ceo_managed"]:
            independent_count += 1
        for sk in ag.get("allowed_skills", []) or []:
            sk_name = str(sk)
            entry = tool_invocations[sk_name]
            entry["tool_name"] = sk_name
            entry["authorized_agents"].add(aid)

        canonical = enriched["canonical_state"]
        lease_status = enriched["lease_status"]
        if canonical in ("ERROR", "OFFLINE") or lease_status in ("STALE", "EXPIRED"):
            error_logs.append({
                "error_id": f"err-{_short_hex(f'{aid}:{canonical}:{lease_status}', 10)}",
                "code": f"LEASE_{lease_status}" if lease_status in ("STALE", "EXPIRED") else f"AGENT_{canonical}",
                "severity": "CRITICAL" if not enriched["ai_ceo_managed"] else "HIGH",
                "agent_instance_id": aid,
                "display_name": ag.get("display_name", aid),
                "department_id": dept_id,
                "department_name": dept_name,
                "message": (
                    f"Runtime lease {lease_status} durumunda; ajan çevrimdışı olarak işaretlendi."
                    if lease_status in ("STALE", "EXPIRED")
                    else f"Ajan {canonical} durumunda; policy kapısı üzerinden inceleme gerekiyor."
                ),
                "recoverable_via_policy": bool(enriched["ai_ceo_managed"]),
                "ai_ceo_managed": bool(enriched["ai_ceo_managed"]),
            })

    # Extract OTel-style spans, model calls, tool usage, and stage errors from workflow_runs
    for run_idx, run in enumerate(reversed(workflow_runs[-40:])):
        workitem_id = str(run.get("workitem_id") or run.get("run_id") or f"run-{run_idx}")
        trace_id = _short_hex(f"trace:{workitem_id}:{run_idx}", 32)
        root_span_id = _short_hex(f"root:{trace_id}", 16)
        directive_title = str(run.get("user_request") or run.get("directive") or run.get("blueprint") or "Çoklu Ajan Yürütmesi")

        qa_verdict = run.get("qa_verdict") or {}
        if isinstance(qa_verdict, dict) and qa_verdict:
            authority_trails.append({
                "trail_id": f"auth-{_short_hex(f'qa:{workitem_id}:{run_idx}', 10)}",
                "category": "SOD_QA_GATE",
                "subject": workitem_id,
                "decision": "VERIFIED" if qa_verdict.get("separation_of_duties_verified") else "HOLD",
                "detail": (
                    f"SoD doğrulandı={bool(qa_verdict.get('separation_of_duties_verified'))} · "
                    f"H01 onayı gerekli={bool(qa_verdict.get('human_approval_required', True))}"
                ),
                "enforced_fail_closed": True,
            })

        for st_idx, st in enumerate(run.get("stages", []) or []):
            aid = str(st.get("agent_instance_id", "unknown"))
            ag = agents.get(aid, {})
            dept_id = str(st.get("department_id") or ag.get("department_id") or "general")
            dept = departments.get(dept_id, {})
            dept_name = str(dept.get("name", dept_id))
            ai_ceo_managed = not is_independent_oversight_department(dept_id, dept_name)

            raw_st = str(st.get("status") or "COMPLETED").upper()
            otel_status = "ERROR" if raw_st in ("ERROR", "BLOCKED", "FAILED") else "OK"
            model_name = str(st.get("model_name") or ag.get("active_model") or "local-model")
            provider = str(st.get("provider") or ("ollama" if st.get("is_real_local_model") else "model_gateway"))
            in_tok = max(0, int(st.get("input_tokens", 0) or 0))
            out_tok = max(0, int(st.get("output_tokens", 0) or 0))
            lat_ms = max(0, int(st.get("latency_ms", 0) or 0))
            skills = list(st.get("tools_used") or ag.get("allowed_skills") or [])

            for sk in skills:
                sk_name = str(sk)
                entry = tool_invocations[sk_name]
                entry["tool_name"] = sk_name
                entry["invocation_count"] += 1
                entry["authorized_agents"].add(aid)

            mkey = (model_name, provider)
            if mkey not in model_agg:
                model_agg[mkey] = {
                    "model_name": model_name,
                    "provider": provider,
                    "is_real_local_model": bool(st.get("is_real_local_model")),
                    "call_count": 0,
                    "total_input_tokens": 0,
                    "total_output_tokens": 0,
                    "total_latency_ms": 0,
                    "error_count": 0,
                }
            ma = model_agg[mkey]
            ma["call_count"] += 1
            ma["total_input_tokens"] += in_tok
            ma["total_output_tokens"] += out_tok
            ma["total_latency_ms"] += lat_ms
            if otel_status == "ERROR":
                ma["error_count"] += 1
                error_logs.append({
                    "error_id": f"err-{_short_hex(f'{trace_id}:{aid}:{st_idx}', 10)}",
                    "code": str(st.get("error_code") or "STAGE_EXECUTION_ERROR"),
                    "severity": "HIGH",
                    "agent_instance_id": aid,
                    "display_name": str(st.get("display_name") or ag.get("display_name") or aid),
                    "department_id": dept_id,
                    "department_name": dept_name,
                    "message": str(st.get("error") or f"{directive_title} aşamasında yürütme hatası."),
                    "recoverable_via_policy": ai_ceo_managed,
                    "ai_ceo_managed": ai_ceo_managed,
                })

            span_row = {
                "trace_id": trace_id,
                "span_id": _short_hex(f"{trace_id}:{aid}:{st_idx}", 16),
                "parent_span_id": root_span_id,
                "workitem_id": workitem_id,
                "operation_name": f"agent.stage.{st.get('role', 'execute')}",
                "directive_title": directive_title,
                "wave": int(st.get("wave", 1) or 1),
                "agent_instance_id": aid,
                "display_name": str(st.get("display_name") or ag.get("display_name") or aid),
                "department_id": dept_id,
                "department_name": dept_name,
                "model_name": model_name,
                "provider": provider,
                "is_real_local_model": bool(st.get("is_real_local_model")),
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "total_tokens": in_tok + out_tok,
                "latency_ms": lat_ms,
                "status_code": otel_status,
                "tools_invoked": skills[:6],
                "authority_scope": "SECURITY_IV_INDEPENDENT" if not ai_ceo_managed else "AI_CEO_BOUNDED_H01",
                "ai_ceo_managed": ai_ceo_managed,
            }

            if ag_filter and ag_filter not in f"{aid} {span_row['display_name']}".lower():
                continue
            if st_filter and st_filter != "ALL" and otel_status != st_filter:
                continue
            if md_filter and md_filter not in f"{model_name} {provider}".lower():
                continue
            spans.append(span_row)

    # Add H01 decision & directive authority trails
    for dec in reversed((decisions or [])[-20:]):
        authority_trails.append({
            "trail_id": f"auth-{_short_hex(str(dec.get('decision_id', 'dec')), 10)}",
            "category": "H01_DECISION_GATE",
            "subject": str(dec.get("title") or dec.get("decision_id") or "H01 Karar"),
            "decision": str(dec.get("status") or "PENDING"),
            "detail": f"Karar sahibi: {dec.get('owner', 'human-ceo-h01')} · auto_execute=false",
            "enforced_fail_closed": True,
        })

    # Always include baseline fail-closed governance invariant record
    authority_trails.append({
        "trail_id": "auth-baseline-fail-closed",
        "category": "GOVERNANCE_INVARIANT",
        "subject": "AI Company OS Fail-Closed Policy",
        "decision": "ENFORCED",
        "detail": (
            f"auto_execute=false · h01_approval_required=true · outbound_send_allowed=false · "
            f"spend_allowed=false · Bağımsız Security/IV ajan sayısı={independent_count}"
        ),
        "enforced_fail_closed": True,
    })

    model_calls = [
        {
            "model_name": m["model_name"],
            "provider": m["provider"],
            "is_real_local_model": m["is_real_local_model"],
            "call_count": m["call_count"],
            "total_input_tokens": m["total_input_tokens"],
            "total_output_tokens": m["total_output_tokens"],
            "avg_latency_ms": int(round(m["total_latency_ms"] / max(1, m["call_count"]))),
            "error_count": m["error_count"],
        }
        for m in sorted(model_agg.values(), key=lambda x: (-x["call_count"], x["model_name"]))
    ]

    tool_usage = [
        {
            "tool_name": t["tool_name"],
            "invocation_count": t["invocation_count"],
            "authorized_agent_count": len(t["authorized_agents"]),
            "denied_count": t["denied_count"],
        }
        for t in sorted(tool_invocations.values(), key=lambda x: (-x["invocation_count"], x["tool_name"]))
        if t["tool_name"]
    ]

    total_tokens = sum(s["total_tokens"] for s in spans)
    avg_latency = int(round(sum(s["latency_ms"] for s in spans) / len(spans))) if spans else 0

    return {
        "source": "live_backend",
        "otel_schema": "aios.otel.trace.v1",
        "summary": {
            "total_spans": len(spans),
            "total_model_calls": sum(m["call_count"] for m in model_calls),
            "total_tokens": total_tokens,
            "avg_latency_ms": avg_latency,
            "error_count": len(error_logs),
            "authority_events": len(authority_trails),
            "independent_oversight_agents": independent_count,
            "outbox_event_count": len(outbox_events or []),
            "directive_count": len(directives or []),
        },
        "traces": spans[:80],
        "model_calls": model_calls,
        "tool_usage": tool_usage[:40],
        "authority_trails": authority_trails[:40],
        "error_logs": error_logs[:40],
        "governance": {
            "auto_execute": False,
            "h01_approval_required": True,
            "outbound_send_allowed": False,
            "spend_allowed": False,
            "ai_ceo_can_override_security_or_iv": False,
        },
    }
