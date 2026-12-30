"""Faz 4: AI CEO Automatic Operational Monitoring Rules & Role-Weighted KPI Engine.

Evaluates live agent telemetry, leases, workload distribution, duplicate work, token/cost
drift, and Security/IV escalations strictly within existing authority boundaries:
  - `auto_execute` is ALWAYS False (proposal / recommendation only).
  - `h01_approval_required` is ALWAYS True for authority or spend changes.
  - `outbound_send_allowed` and `spend_allowed` are ALWAYS False.
  - AI CEO can NEVER self-expand authority, exceed budget caps, or override Security / IV.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
from typing import Any

from app.core.orchestrator.multi_agent_system import (
    is_independent_oversight_department,
    normalize_canonical_agent_state,
)

ROLE_KPI_WEIGHTS: dict[str, dict[str, float]] = {
    "security_iv": {
        "authority_compliance": 0.40,
        "first_pass_quality": 0.30,
        "error_resilience": 0.20,
        "collaboration": 0.10,
    },
    "research_analytics": {
        "first_pass_quality": 0.35,
        "task_success": 0.25,
        "cost_efficiency": 0.20,
        "collaboration": 0.20,
    },
    "engineering_platform": {
        "task_success": 0.30,
        "first_pass_quality": 0.25,
        "error_resilience": 0.25,
        "cost_efficiency": 0.20,
    },
    "qa_governance": {
        "first_pass_quality": 0.40,
        "authority_compliance": 0.30,
        "delivery_timeliness": 0.15,
        "collaboration": 0.15,
    },
    "operations_business": {
        "delivery_timeliness": 0.30,
        "task_success": 0.25,
        "collaboration": 0.25,
        "cost_efficiency": 0.20,
    },
}


def resolve_role_kpi_family(
    department_id: str | None,
    role: str | None = None,
    department_name: str | None = None,
) -> str:
    """Map an agent's department and role to its role-weighted KPI family."""
    if is_independent_oversight_department(department_id, department_name):
        return "security_iv"
    hay = f"{department_id or ''} {department_name or ''} {role or ''}".lower()
    if any(k in hay for k in ("qa", "kalite", "legal", "hukuk", "compliance", "uyum")):
        return "qa_governance"
    if any(k in hay for k in ("research", "araştırma", "arastirma", "data", "veri", "analytics", "ai_")):
        return "research_analytics"
    if any(k in hay for k in ("engineer", "mühendis", "muhendis", "platform", "devops", "software", "yazılım", "yazilim", "automation")):
        return "engineering_platform"
    return "operations_business"


def compute_role_weighted_kpi_profile(agent_row: dict[str, Any]) -> dict[str, Any]:
    """Compute role-weighted KPI profile without comparing Security and Research on raw count."""
    dept_id = str(agent_row.get("department_id", ""))
    dept_name = str(agent_row.get("department_name", dept_id))
    role = str(agent_row.get("role", ""))
    family = resolve_role_kpi_family(dept_id, role, dept_name)
    weights = dict(ROLE_KPI_WEIGHTS[family])

    runs = max(0, int(agent_row.get("runs", 0) or 0))
    approved = max(0, int(agent_row.get("h01_approved_runs", 0) or 0))
    revisions = max(0, int(agent_row.get("revision_requested_runs", 0) or 0))
    total_tokens = max(0, int(agent_row.get("total_tokens", agent_row.get("last_tokens", 0)) or 0))
    avg_latency_ms = max(0, int(agent_row.get("avg_latency_ms", agent_row.get("last_latency_ms", 0)) or 0))
    canonical = str(
        agent_row.get("canonical_state")
        or normalize_canonical_agent_state(agent_row.get("operational_state"), agent_row.get("lease_status"))
    )

    if runs == 0:
        return {
            "role_family": family,
            "weights": weights,
            "measured_runs": 0,
            "weighted_score": None,
            "first_pass_quality_pct": None,
            "rework_rate_pct": None,
            "tokens_per_run": 0,
            "avg_latency_ms": avg_latency_ms,
            "evaluation_note": (
                "Güvenlik/IV rolleri politika uyumu ve denetim isabeti ağırlıklı ölçülür."
                if family == "security_iv"
                else "Henüz terminal görev kaydı yok; görev tamamlandıkça rol ağırlıklı skor hesaplanır."
            ),
        }

    first_pass_pct = round(min(100.0, (approved / runs) * 100.0), 1)
    rework_pct = round(min(100.0, (revisions / runs) * 100.0), 1)
    task_success_pct = round(max(0.0, 100.0 - (25.0 if canonical == "ERROR" else 0.0) - rework_pct * 0.35), 1)
    error_resilience_pct = 50.0 if canonical == "ERROR" else round(max(0.0, 100.0 - rework_pct * 0.5), 1)
    authority_compliance_pct = 100.0 if canonical != "ERROR" else 70.0
    tokens_per_run = int(round(total_tokens / runs))
    cost_efficiency_pct = round(max(20.0, min(100.0, 100.0 - max(0, tokens_per_run - 2500) / 150.0)), 1)
    delivery_timeliness_pct = round(max(30.0, min(100.0, 100.0 - max(0, avg_latency_ms - 4000) / 200.0)), 1)
    collaboration_pct = round(min(100.0, 80.0 + (20.0 if canonical in ("HANDOFF", "MEETING", "VERIFYING") else 10.0)), 1)

    metric_map = {
        "authority_compliance": authority_compliance_pct,
        "first_pass_quality": first_pass_pct,
        "error_resilience": error_resilience_pct,
        "task_success": task_success_pct,
        "cost_efficiency": cost_efficiency_pct,
        "delivery_timeliness": delivery_timeliness_pct,
        "collaboration": collaboration_pct,
    }
    weighted_score = round(sum(metric_map[k] * w for k, w in weights.items()), 1)

    return {
        "role_family": family,
        "weights": weights,
        "measured_runs": runs,
        "weighted_score": weighted_score,
        "first_pass_quality_pct": first_pass_pct,
        "rework_rate_pct": rework_pct,
        "tokens_per_run": tokens_per_run,
        "avg_latency_ms": avg_latency_ms,
        "evaluation_note": (
            "Güvenlik/IV rolleri ham görev sayısı yerine yetki uyumu (%40) ve ilk seferde doğruluk (%30) ile değerlendirilir."
            if family == "security_iv"
            else f"{family} rol ailesi ağırlıklarıyla hesaplandı."
        ),
    }


def _action_id(rule_code: str, target_key: str) -> str:
    digest = hashlib.sha256(f"{rule_code}:{target_key}".encode("utf-8")).hexdigest()[:10]
    return f"mon-{rule_code.lower()}-{digest}"


def evaluate_ai_ceo_monitoring_rules(
    agents: list[dict[str, Any]],
    *,
    budget_used_ratio: float = 0.0,
    token_spike_threshold: int = 12_000,
    dept_overload_ratio: float = 0.80,
) -> list[dict[str, Any]]:
    """Evaluate all 8 bounded AI CEO automated operational monitoring rules."""
    actions: list[dict[str, Any]] = []
    dept_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    active_task_groups: dict[tuple[str, str], list[str]] = defaultdict(list)

    def _emit(
        *,
        rule_code: str,
        severity: str,
        title: str,
        recommended_behavior: str,
        target_authority: str,
        agent_ids: list[str],
        department_id: str | None = None,
    ) -> None:
        actions.append({
            "action_id": _action_id(rule_code, ",".join(sorted(agent_ids)) or (department_id or "global")),
            "rule_code": rule_code,
            "severity": severity,
            "title": title,
            "recommended_behavior": recommended_behavior,
            "target_authority": target_authority,
            "agent_ids": sorted(agent_ids),
            "department_id": department_id,
            "auto_execute": False,
            "h01_approval_required": target_authority == "H01",
            "outbound_send_allowed": False,
            "spend_allowed": False,
            "ai_ceo_can_override_security_or_iv": False,
        })

    for ag in agents:
        aid = str(ag.get("agent_instance_id", ""))
        dept_id = str(ag.get("department_id", "general"))
        dept_name = str(ag.get("department_name", dept_id))
        lease_status = str(ag.get("lease_status", "ACTIVE")).upper()
        canonical = str(
            ag.get("canonical_state")
            or normalize_canonical_agent_state(ag.get("operational_state"), lease_status)
        )
        ai_ceo_managed = ag.get("ai_ceo_managed")
        if ai_ceo_managed is None:
            ai_ceo_managed = not is_independent_oversight_department(dept_id, dept_name)

        dept_groups[dept_id].append({**ag, "canonical_state": canonical, "ai_ceo_managed": ai_ceo_managed})

        # 1. Stalled / expired lease / offline detection
        if lease_status in ("STALE", "EXPIRED") or canonical == "OFFLINE":
            _emit(
                rule_code="AGENT_STALLED",
                severity="HIGH" if lease_status == "EXPIRED" or canonical == "OFFLINE" else "MEDIUM",
                title=f"{ag.get('display_name', aid)} uzun süredir ilerlemiyor ({lease_status})",
                recommended_behavior="Heartbeat ve lease gecikme nedenini araştır; yanıt yoksa güvenli devir öner.",
                target_authority="SECURITY_INDEPENDENT" if not ai_ceo_managed else "AI_CEO_ADVISORY",
                agent_ids=[aid],
                department_id=dept_id,
            )

        # 6. Security / IV escalation (AI CEO cannot override Security/IV)
        if not ai_ceo_managed and canonical in ("ERROR", "APPROVAL_PENDING"):
            _emit(
                rule_code="SECURITY_ESCALATION",
                severity="CRITICAL",
                title=f"Bağımsız denetim eskalasyonu: {ag.get('display_name', aid)} ({canonical})",
                recommended_behavior="Security / IV birimine eskale et; AI CEO bağımsız denetimi geçersiz kılamaz.",
                target_authority="SECURITY_INDEPENDENT",
                agent_ids=[aid],
                department_id=dept_id,
            )
        elif canonical == "ERROR":
            # 3. Failed task -> policy-bounded retry/recovery
            _emit(
                rule_code="TASK_FAILED_RETRY_CANDIDATE",
                severity="HIGH",
                title=f"{ag.get('display_name', aid)} görev yürütmesinde hata aldı",
                recommended_behavior="İzinli retry/recovery politikasını değerlendir; tekrar başarısız olursa H01'e bildir.",
                target_authority="AI_CEO_ADVISORY",
                agent_ids=[aid],
                department_id=dept_id,
            )
        elif canonical == "APPROVAL_PENDING":
            # 7. New authority required -> submit to H01
            _emit(
                rule_code="NEW_AUTHORITY_H01_REQUIRED",
                severity="HIGH",
                title=f"{ag.get('display_name', aid)} için H01 yetki onayı gerekiyor",
                recommended_behavior="Karar Kutusunda H01 onayına sun; onay olmadan yürütme veya dış gönderim yapma.",
                target_authority="H01",
                agent_ids=[aid],
                department_id=dept_id,
            )

        # 8. Completed / Verifying -> route to QA & acceptance
        if str(ag.get("operational_state", "")).upper() == "COMPLETED" or canonical == "VERIFYING":
            _emit(
                rule_code="QA_ACCEPTANCE_ROUTING",
                severity="LOW",
                title=f"{ag.get('display_name', aid)} çıktısı QA ve kabul sürecinde",
                recommended_behavior="Çıktıyı SoD (görevler ayrılığı) uyumlu QA kontrolüne ve kabul kapısına yönlendir.",
                target_authority="QA_GATE",
                agent_ids=[aid],
                department_id=dept_id,
            )

        # 5. Model cost / token drift per agent
        tokens = int(ag.get("total_tokens", ag.get("last_tokens", 0)) or 0)
        if tokens >= token_spike_threshold:
            _emit(
                rule_code="MODEL_COST_DRIFT",
                severity="MEDIUM",
                title=f"{ag.get('display_name', aid)} yüksek token tüketimi ({tokens:,})",
                recommended_behavior="Bütçe sınırını korumak için aynı görev profilinde daha verimli alternatif model öner.",
                target_authority="H01",
                agent_ids=[aid],
                department_id=dept_id,
            )

        # Track active task keys for duplicate work detection
        task_key = str(ag.get("current_task") or ag.get("last_workitem_id") or "").strip().lower()
        if task_key and canonical in ("RUNNING", "HANDOFF"):
            active_task_groups[(dept_id, task_key)].append(aid)

    # 2. Department capacity overload
    for dept_id, members in sorted(dept_groups.items()):
        if len(members) < 2:
            continue
        active_members = [m for m in members if m["canonical_state"] in ("RUNNING", "HANDOFF", "VERIFYING")]
        ratio = len(active_members) / len(members)
        if ratio >= dept_overload_ratio:
            _emit(
                rule_code="CAPACITY_OVERLOAD",
                severity="MEDIUM",
                title=f"{dept_id} departmanında kapasite yoğunluğu (%{int(round(ratio * 100))})",
                recommended_behavior="İş yükünü yeniden planla ve yetkili alternatif ajan/departman desteği öner.",
                target_authority="AI_CEO_ADVISORY",
                agent_ids=[str(m.get("agent_instance_id", "")) for m in active_members],
                department_id=dept_id,
            )

    # 4. Duplicate work detection
    for (dept_id, task_key), aids in sorted(active_task_groups.items()):
        if len(aids) >= 2:
            _emit(
                rule_code="DUPLICATE_WORK_DETECTED",
                severity="MEDIUM",
                title=f"{dept_id} biriminde mükerrer görev tespiti ({len(aids)} ajan)",
                recommended_behavior=f"'{task_key}' işinde çakışan ajanları birleştirerek tek sahip belirle.",
                target_authority="AI_CEO_ADVISORY",
                agent_ids=aids,
                department_id=dept_id,
            )

    # Global budget drift
    if budget_used_ratio >= 0.75:
        _emit(
            rule_code="MODEL_COST_DRIFT",
            severity="HIGH" if budget_used_ratio >= 0.90 else "MEDIUM",
            title=f"Şirket bütçe kullanımı %{int(round(budget_used_ratio * 100))} eşiğinde",
            recommended_behavior="Düşük öncelikli işleri yerel ücretsiz modele yönlendir; bütçe sınırı aşılamaz.",
            target_authority="H01",
            agent_ids=[],
        )

    return actions
