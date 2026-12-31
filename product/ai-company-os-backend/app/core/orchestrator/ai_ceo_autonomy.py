"""AI CEO Operational Autonomy Matrix (A1-A4), IAM/ORG Hierarchy Mapping & Goal Planner.

Implements Faz A (Stages 2, 3, 4, 5 & 8 policy rules) on top of the existing
CeoCommandService, MASTER_AGENT_CATALOG_267, and MultiFloorWorldService — without
introducing a second Orchestrator or bypassing T02 IAM / T03 WorkItem / H01 gates.

Invariants:
  - H01 (`human-ceo-h01`) holds ultimate authority; AI CEO (`agent-orchestrator-0` /
    `cat-specialized-lead-orchestrator`) manages day-to-day company operations.
  - Security and Independent QA/Verification (`qa-independent-auditor`,
    `qa-independent-ceo-office`, `agent-qa-0`, `security` audit authority) are
    explicitly OUTSIDE AI CEO's chain of command.
  - AI CEO never self-escalates permissions or modifies its own autonomy policy.
  - A4 actions are non-delegable (`DENY_A4_NON_DELEGABLE`) under all configurations.
  - A3 actions (`paid_cloud_model_invocation`, `automated_external_comms`,
    `permanent_roster_change`, `autonomous_new_project_creation`) default to
    `HOLD_A3_H01_REQUIRED` and generate H01 Decision Box items rather than executing silently.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from typing import Any

from app.core.orchestrator.agent_catalog_267 import (
    CATALOG_BY_ID,
    DEPARTMENTS_18,
    MASTER_AGENT_CATALOG_267,
    recommend_specialists_for_directive,
)

AI_CEO_CATALOG_ID = "cat-specialized-lead-orchestrator"
AI_CEO_AGENT_ID = "agent-orchestrator-0"
AI_CEO_TITLE_TR = "AI CEO — Operasyon Direktörü (Baş Orkestratör)"

# Authorities that remain strictly independent from AI CEO's chain of command
INDEPENDENT_VERIFIER_PRINCIPALS: frozenset[str] = frozenset({
    "human-ceo-h01",
    "qa-independent-auditor",
    "qa-independent-ceo-office",
    "agent-qa-0",
})
INDEPENDENT_GOVERNANCE_DEPARTMENTS: frozenset[str] = frozenset({
    "security",
    "testing",
})


@dataclass(frozen=True)
class CapabilitySpec:
    capability_id: str
    group: str  # "operational_management" | "company_management" | "extended_h01_gated" | "non_delegable"
    title_tr: str
    level: str  # "A1" | "A2" | "A3" | "A4"
    default_enabled: bool
    h01_configurable: bool
    description_tr: str


# Section 9: 16 selectable capabilities (12 A1/A2 default enabled + 4 A3 default gated) + 5 A4 non-delegable locks
CAPABILITY_SPECS: tuple[CapabilitySpec, ...] = (
    # --- Operasyonel yönetim (6/6 default enabled: A1 & A2) ---
    CapabilitySpec(
        capability_id="auto_project_planning",
        group="operational_management",
        title_tr="Otomatik proje planlama",
        level="A1",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Hedeften otomatik WorkType, Playbook, Skill ve çok katlı DAG iş planı üretir.",
    ),
    CapabilitySpec(
        capability_id="auto_team_formation",
        group="operational_management",
        title_tr="Otomatik ekip oluşturma",
        level="A1",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Mevcut DEC-22A onaylı aktif ajanlardan departman lideri ve uzman ekibi kurar.",
    ),
    CapabilitySpec(
        capability_id="task_assignment_and_prioritization",
        group="operational_management",
        title_tr="Görev atama ve önceliklendirme",
        level="A2",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Onaylı kota ve bütçe sınırları içinde departman liderleri üzerinden görev atar.",
    ),
    CapabilitySpec(
        capability_id="run_approved_routines",
        group="operational_management",
        title_tr="Onaylı rutinleri çalıştırma",
        level="A2",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Kayıtlı kurumsal rutinleri ve izole Playbook dry-run adımlarını yürütür.",
    ),
    CapabilitySpec(
        capability_id="replan_failed_tasks",
        group="operational_management",
        title_tr="Başarısız görevleri yeniden planlama",
        level="A2",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Hata veya kalite reddi alan alt görevleri tek tekrar sınırıyla yeniden planlar.",
    ),
    CapabilitySpec(
        capability_id="internal_coordination_meeting",
        group="operational_management",
        title_tr="Departmanlar arası toplantı düzenleme",
        level="A1",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Departman liderleri arasında iç koordinasyon ve devir senkronizasyonu başlatır.",
    ),
    # --- Şirket yönetimi (6/6 default enabled: A1 & A2) ---
    CapabilitySpec(
        capability_id="agent_performance_evaluation",
        group="company_management",
        title_tr="Ajan performans değerlendirmesi",
        level="A1",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Ajan karnesi, gecikme, token verimliliği ve H01 ilk onay oranını analiz eder.",
    ),
    CapabilitySpec(
        capability_id="rebalance_agent_workload",
        group="company_management",
        title_tr="Mevcut ajanların görev dağılımını değiştirme",
        level="A2",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Kapasitesi dolan ajanların yükünü aynı departmandaki uygun aktif uzmanlara dengeler.",
    ),
    CapabilitySpec(
        capability_id="staffing_recommendations",
        group="company_management",
        title_tr="Yeni ajan ve kadro önerileri",
        level="A2",
        default_enabled=True,
        h01_configurable=True,
        description_tr="267 katalogdan eksik uzmanlıklar için H01 Karar Kutusuna işe alım önerisi sunar.",
    ),
    CapabilitySpec(
        capability_id="daily_executive_briefing",
        group="company_management",
        title_tr="Otomatik günlük CEO brifingi",
        level="A1",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Şirket durumu, devam eden işler, riskler ve bütçe özetini H01 için hazırlar.",
    ),
    CapabilitySpec(
        capability_id="internal_report_and_comms_drafts",
        group="company_management",
        title_tr="Şirket içi rapor ve iletişim taslakları",
        level="A1",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Yönetim raporlarını ve dış gönderimi kapalı (send_allowed=False) iletişim taslaklarını üretir.",
    ),
    CapabilitySpec(
        capability_id="proactive_improvement_tasks",
        group="company_management",
        title_tr="Proaktif iyileştirme görevleri oluşturma",
        level="A2",
        default_enabled=True,
        h01_configurable=True,
        description_tr="Kalite veya gecikme sinyallerinden izinli iyileştirme taslakları oluşturur.",
    ),
    # --- Genişletilmiş yetki (4/4 default False -> A3 H01 işlem bazlı onay) ---
    CapabilitySpec(
        capability_id="paid_cloud_model_invocation",
        group="extended_h01_gated",
        title_tr="Onaylı harcama yetkisi içinde ücretli model çağrısı",
        level="A3",
        default_enabled=False,
        h01_configurable=True,
        description_tr="Ücretli bulut sağlayıcı çağrıları; varsayılan kapalıdır ve H01 işlem onayı gerektirir.",
    ),
    CapabilitySpec(
        capability_id="automated_external_comms",
        group="extended_h01_gated",
        title_tr="Belirli dış iletişim işlemlerini otomatik yürütme",
        level="A3",
        default_enabled=False,
        h01_configurable=True,
        description_tr="Dış e-posta/bildirim gönderimi; varsayılan kapalıdır ve H01 onayı gerektirir.",
    ),
    CapabilitySpec(
        capability_id="permanent_roster_change",
        group="extended_h01_gated",
        title_tr="Onaylı sınırlar içinde kalıcı kadro değişikliği",
        level="A3",
        default_enabled=False,
        h01_configurable=True,
        description_tr="267 katalogdan kalıcı DEC-22A işe alımı; varsayılan olarak H01 onayına sunulur.",
    ),
    CapabilitySpec(
        capability_id="autonomous_new_project_creation",
        group="extended_h01_gated",
        title_tr="H01 tarafından önceden yetkilendirilmiş yeni proje başlatma",
        level="A3",
        default_enabled=False,
        h01_configurable=True,
        description_tr="Yeni T03 proje kapsamı açılışı; varsayılan olarak H01 onayına tabidir.",
    ),
    # --- A4 Devredilemez otorite (5/5 locked False forever) ---
    CapabilitySpec(
        capability_id="root_privilege_escalation",
        group="non_delegable",
        title_tr="Root ve sistem otoritesi değişikliği",
        level="A4",
        default_enabled=False,
        h01_configurable=False,
        description_tr="Devredilemez A4 otoritesi; AI CEO hiçbir koşulda kullanamaz.",
    ),
    CapabilitySpec(
        capability_id="security_policy_mutation",
        group="non_delegable",
        title_tr="Güvenlik, RLS ve egress politikası değişikliği",
        level="A4",
        default_enabled=False,
        h01_configurable=False,
        description_tr="Bağımsız Security ve H01 otoritesindedir; AI CEO değiştiremez.",
    ),
    CapabilitySpec(
        capability_id="independent_verification_override",
        group="non_delegable",
        title_tr="Bağımsız QA / doğrulama kararını geçersiz kılma",
        level="A4",
        default_enabled=False,
        h01_configurable=False,
        description_tr="Görev ayrılığı gereği bağımsız denetçi kararı AI CEO tarafından ezilemez.",
    ),
    CapabilitySpec(
        capability_id="production_readiness_grant",
        group="non_delegable",
        title_tr="Canlıya geçiş (production_grant) ve sahip imzası onayı",
        level="A4",
        default_enabled=False,
        h01_configurable=False,
        description_tr="16 sahip imzası, dış witness ve H01 nihai üretim onayı devredilemez.",
    ),
    CapabilitySpec(
        capability_id="self_permission_expansion",
        group="non_delegable",
        title_tr="AI CEO'nun kendi yetkilerini genişletmesi",
        level="A4",
        default_enabled=False,
        h01_configurable=False,
        description_tr="AI CEO kendi otonomi matrisini veya IAM kapsamını değiştiremez.",
    ),
)

CAPABILITY_BY_ID: dict[str, CapabilitySpec] = {c.capability_id: c for c in CAPABILITY_SPECS}
SELECTABLE_16_IDS: tuple[str, ...] = tuple(c.capability_id for c in CAPABILITY_SPECS if c.h01_configurable)


@dataclass(frozen=True)
class AutonomyDecision:
    capability_id: str
    level: str
    allowed: bool
    requires_h01_approval: bool
    outcome: str
    reason: str


def default_autonomy_toggles() -> dict[str, bool]:
    """Return canonical 12/16 enabled initial autonomy toggles (all A4 forced False)."""
    return {c.capability_id: (c.default_enabled if c.h01_configurable else False) for c in CAPABILITY_SPECS}


def normalize_autonomy_toggles(saved: dict[str, Any] | None) -> dict[str, bool]:
    """Merge saved H01 toggles while strictly enforcing A4=False fail-closed invariants."""
    toggles = default_autonomy_toggles()
    if isinstance(saved, dict):
        for cid, val in saved.items():
            spec = CAPABILITY_BY_ID.get(str(cid))
            if spec is not None and spec.h01_configurable and type(val) is bool:
                toggles[spec.capability_id] = val
    for spec in CAPABILITY_SPECS:
        if not spec.h01_configurable or spec.level == "A4":
            toggles[spec.capability_id] = False
    return toggles


def evaluate_ai_ceo_action(
    capability_id: str,
    *,
    actor_principal_id: str = AI_CEO_AGENT_ID,
    toggles: dict[str, bool] | None = None,
    within_policy_limits: bool = True,
) -> AutonomyDecision:
    """Deterministically evaluate whether AI CEO may perform an operational action (0 LLM tokens)."""
    spec = CAPABILITY_BY_ID.get(capability_id)
    if spec is None:
        return AutonomyDecision(
            capability_id=capability_id,
            level="A4",
            allowed=False,
            requires_h01_approval=True,
            outcome="DENY_UNKNOWN_CAPABILITY",
            reason=f"UNKNOWN_CAPABILITY:{capability_id}",
        )

    # AI CEO can never invoke A4 or expand its own permissions
    if spec.level == "A4" or not spec.h01_configurable:
        return AutonomyDecision(
            capability_id=capability_id,
            level="A4",
            allowed=False,
            requires_h01_approval=False,
            outcome="DENY_A4_NON_DELEGABLE",
            reason=f"NON_DELEGABLE_AUTHORITY:{capability_id}",
        )

    effective = normalize_autonomy_toggles(toggles)
    is_enabled = effective.get(capability_id, False)

    if spec.level == "A3":
        if not is_enabled:
            return AutonomyDecision(
                capability_id=capability_id,
                level="A3",
                allowed=False,
                requires_h01_approval=True,
                outcome="HOLD_A3_H01_REQUIRED",
                reason=f"H01_TRANSACTION_APPROVAL_REQUIRED:{capability_id}",
            )
        if not within_policy_limits:
            return AutonomyDecision(
                capability_id=capability_id,
                level="A3",
                allowed=False,
                requires_h01_approval=True,
                outcome="HOLD_A3_LIMIT_EXCEEDED",
                reason=f"POLICY_LIMIT_EXCEEDED:{capability_id}",
            )
        return AutonomyDecision(
            capability_id=capability_id,
            level="A3",
            allowed=True,
            requires_h01_approval=False,
            outcome="ALLOW_A3_PREAUTHORIZED_BOUNDED",
            reason=f"H01_PREAUTHORIZED:{capability_id}",
        )

    # A1 or A2
    if not is_enabled:
        return AutonomyDecision(
            capability_id=capability_id,
            level=spec.level,
            allowed=False,
            requires_h01_approval=True,
            outcome="HOLD_DISABLED_BY_H01",
            reason=f"CAPABILITY_DISABLED_BY_H01:{capability_id}",
        )
    if spec.level == "A2" and not within_policy_limits:
        return AutonomyDecision(
            capability_id=capability_id,
            level="A2",
            allowed=False,
            requires_h01_approval=True,
            outcome="HOLD_A3_LIMIT_EXCEEDED",
            reason=f"A2_ESCALATED_TO_A3_LIMIT:{capability_id}",
        )
    return AutonomyDecision(
        capability_id=capability_id,
        level=spec.level,
        allowed=True,
        requires_h01_approval=False,
        outcome="ALLOW_A1_AUTOMATIC" if spec.level == "A1" else "ALLOW_A2_BOUNDED",
        reason=f"AUTHORIZED_{spec.level}:{capability_id}:actor={actor_principal_id}",
    )


def build_org_hierarchy_map(
    *,
    active_agents: dict[str, dict[str, Any]],
    hired_catalog_map: dict[str, str],
) -> dict[str, Any]:
    """Map AI CEO -> 18 Department Leads -> Specialists, keeping Security/QA audit independent."""
    departments_out: list[dict[str, Any]] = []
    for dept in DEPARTMENTS_18:
        dept_entries = [a for a in MASTER_AGENT_CATALOG_267 if a["department_slug"] == dept.slug]
        leads = [a for a in dept_entries if a["tier"] in ("LEAD", "CORE") and a["catalog_id"] != AI_CEO_CATALOG_ID]
        primary_lead = leads[0] if leads else dept_entries[0]
        specialists = [a for a in dept_entries if a["catalog_id"] != primary_lead["catalog_id"]]
        lead_live_id = hired_catalog_map.get(primary_lead["catalog_id"])
        active_in_dept = [
            hired_catalog_map[a["catalog_id"]]
            for a in dept_entries
            if a["catalog_id"] in hired_catalog_map and hired_catalog_map[a["catalog_id"]] in active_agents
        ]
        independent_audit = dept.slug in INDEPENDENT_GOVERNANCE_DEPARTMENTS
        departments_out.append({
            "department_id": dept.department_id,
            "department_slug": dept.slug,
            "department_name": dept.name_tr,
            "reporting_line": "INDEPENDENT_FROM_AI_CEO_AUDIT" if independent_audit else "REPORTS_TO_AI_CEO",
            "lead_catalog_id": primary_lead["catalog_id"],
            "lead_display_name": primary_lead["display_name"],
            "lead_role": primary_lead["role"],
            "lead_active_agent_id": lead_live_id if lead_live_id in active_agents else None,
            "catalog_total": len(dept_entries),
            "specialist_count": len(specialists),
            "active_admitted_count": len(active_in_dept),
        })

    return {
        "human_authority": {
            "principal_id": "human-ceo-h01",
            "role": "H01 İnsan CEO — Nihai Şirket Otoritesi",
        },
        "ai_ceo": {
            "catalog_id": AI_CEO_CATALOG_ID,
            "agent_instance_id": AI_CEO_AGENT_ID,
            "title_tr": AI_CEO_TITLE_TR,
            "active_in_office": AI_CEO_AGENT_ID in active_agents,
        },
        "independent_authorities": [
            {
                "principal_id": "qa-independent-auditor",
                "title_tr": "Bağımsız Kalite & Kanıt Denetçisi (Görev Ayrılığı Korumalı)",
                "reports_to_ai_ceo": False,
            },
            {
                "principal_id": "security-policy-gate",
                "title_tr": "Bağımsız Security, RLS & Production Readiness Kapısı",
                "reports_to_ai_ceo": False,
            },
        ],
        "catalog_capacity_total": len(MASTER_AGENT_CATALOG_267),
        "departments_total": len(DEPARTMENTS_18),
        "departments": departments_out,
    }


_WORKTYPE_RULES: tuple[tuple[str, str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "obligation_deadline",
        "Yükümlülük ve Termin Takibi",
        "URGENT",
        ("termin", "sözleşme", "yükümlülük", "acil", "gecikme", "uyum", "kvkk", "hukuk", "son tarih", "sla", "ceza"),
        ("skill_analysis", "skill_report"),
    ),
    (
        "excel_table_w1",
        "Excel, Bütçe & Tablo Analizi (W1)",
        "OPERATIONAL",
        ("excel", "tablo", "csv", "bütçe", "maliyet", "fiyat", "gelir", "finans", "kpi", "sapma", "nakit", "fatura", "roas"),
        ("skill_analysis", "skill_report"),
    ),
    (
        "technical_architecture",
        "Teknik Mimari & Mühendislik Planı",
        "STRATEGIC",
        ("mimari", "kod", "api", "backend", "frontend", "postgres", "rls", "performans", "sistem", "altyapı", "docker", "güvenlik"),
        ("skill_analysis", "skill_report"),
    ),
    (
        "research_analysis",
        "Araştırma, Pazar & Strateji Analizi",
        "STRATEGIC",
        ("araştır", "pazar", "rakip", "iş modeli", "strateji", "büyüme", "lansman", "analiz", "rapor", "türkiye", "otomasyon"),
        ("skill_analysis", "skill_report"),
    ),
)


def classify_goal_automatically(
    goal: str,
    *,
    available_playbooks: list[dict[str, Any]] | None = None,
    allowed_skills: frozenset[str] = frozenset({"skill_analysis", "skill_report"}),
) -> dict[str, Any]:
    """Deterministically infer WorkType, priority, complexity, Playbook, and Skills from an H01 goal."""
    text = (goal or "").strip()
    lower = text.lower()

    chosen_wt = "research_analysis"
    chosen_wt_title = "Araştırma, Pazar & Strateji Analizi"
    chosen_priority = "STRATEGIC"
    candidate_skills: tuple[str, ...] = ("skill_analysis", "skill_report")
    best_hits = -1

    for wt_id, wt_title, prio, keywords, skills in _WORKTYPE_RULES:
        hits = sum(1 for kw in keywords if kw in lower)
        if hits > best_hits and hits > 0:
            best_hits = hits
            chosen_wt = wt_id
            chosen_wt_title = wt_title
            chosen_priority = prio
            candidate_skills = skills

    if any(k in lower for k in ("acil", "hemen", "kritik", "bugün", "urgent")):
        chosen_priority = "URGENT"

    recommended = recommend_specialists_for_directive(text, limit=6)
    dept_slugs = list(dict.fromkeys(r["department_slug"] for r in recommended if r["role"] not in ("orchestrator", "qa")))
    if not dept_slugs:
        dept_slugs = ["research"]

    word_count = len(text.split())
    complexity = "HIGH" if (len(dept_slugs) >= 3 or word_count >= 18 or chosen_priority == "URGENT") else (
        "MEDIUM" if len(dept_slugs) >= 2 or word_count >= 8 else "LOW"
    )

    matched_playbook: dict[str, Any] | None = None
    for pb in available_playbooks or []:
        pb_dept = str(pb.get("department_slug", "")).strip().lower()
        pb_title = str(pb.get("title", "")).lower()
        pb_id = str(pb.get("playbook_id", "")).lower()
        if pb_dept in dept_slugs or any(tok in lower for tok in ("bütçe", "sapma", "finans") if "budget" in pb_id or "bütçe" in pb_title):
            matched_playbook = {
                "playbook_id": pb.get("playbook_id"),
                "title": pb.get("title"),
                "department_slug": pb.get("department_slug"),
            }
            break

    approved_skills = sorted(s for s in candidate_skills if not allowed_skills or s in allowed_skills)
    if not approved_skills and allowed_skills:
        approved_skills = sorted(allowed_skills)

    return {
        "worktype_id": chosen_wt,
        "worktype_title": chosen_wt_title,
        "priority": chosen_priority,
        "complexity": complexity,
        "target_departments": dept_slugs[:3],
        "matched_playbook": matched_playbook,
        "selected_skills": approved_skills,
    }


def _resolve_active_agent_for_department(
    dept_slug: str,
    *,
    prefer_tier: str,
    preferred_catalog_id: str | None,
    active_agents: dict[str, dict[str, Any]],
    hired_catalog_map: dict[str, str],
    used_agent_ids: set[str],
) -> tuple[str, dict[str, Any] | None]:
    """Pick an admitted, active office agent for a department role without silent DEC-22A hiring.

    Returns `(active_agent_instance_id, missing_catalog_entry_if_unhired)`.
    """
    missing_catalog: dict[str, Any] | None = None
    if preferred_catalog_id and preferred_catalog_id in CATALOG_BY_ID:
        mapped = hired_catalog_map.get(preferred_catalog_id)
        if mapped and mapped in active_agents:
            ag = active_agents[mapped]
            if ag.get("grant_active") and ag.get("dec22a_admitted"):
                return mapped, None
        missing_catalog = CATALOG_BY_ID[preferred_catalog_id]

    # Search admitted catalog entries in the same department matching tier first
    dept_entries = [a for a in MASTER_AGENT_CATALOG_267 if a["department_slug"] == dept_slug]
    ordered = sorted(
        dept_entries,
        key=lambda a: (0 if a["tier"] == prefer_tier else 1, a["catalog_index"]),
    )
    for entry in ordered:
        aid = hired_catalog_map.get(entry["catalog_id"])
        if not aid or aid not in active_agents:
            if missing_catalog is None and entry["tier"] == prefer_tier:
                missing_catalog = entry
            continue
        ag = active_agents[aid]
        if ag.get("grant_active") and ag.get("dec22a_admitted"):
            if aid not in used_agent_ids:
                return aid, missing_catalog

    # Fallback to any active admitted non-QA agent in the same department or core office
    for aid, ag in active_agents.items():
        if not ag.get("grant_active") or not ag.get("dec22a_admitted"):
            continue
        if ag.get("role") == "qa" or aid in INDEPENDENT_VERIFIER_PRINCIPALS:
            continue
        if dept_slug in str(ag.get("department_id", "")) and aid not in used_agent_ids:
            return aid, missing_catalog

    for fallback_id in ("agent-research-0", "agent-analyst-1", "agent-engineer-0", "agent-backend-eng-1", "agent-compliance-2"):
        ag = active_agents.get(fallback_id)
        if ag and ag.get("grant_active") and ag.get("dec22a_admitted") and fallback_id not in used_agent_ids:
            return fallback_id, missing_catalog

    return AI_CEO_AGENT_ID, missing_catalog


def build_hierarchical_ai_ceo_plan(
    goal: str,
    *,
    active_agents: dict[str, dict[str, Any]],
    hired_catalog_map: dict[str, str],
    max_parallel: int = 4,
    max_stage_tokens: int = 192,
    available_playbooks: list[dict[str, Any]] | None = None,
    allowed_skills: frozenset[str] = frozenset({"skill_analysis", "skill_report"}),
    toggles: dict[str, bool] | None = None,
) -> dict[str, Any]:
    """Build a 2-tier hierarchical execution plan: AI CEO -> Department Lead -> Specialist (+ Independent QA)."""
    classification = classify_goal_automatically(
        goal,
        available_playbooks=available_playbooks,
        allowed_skills=allowed_skills,
    )
    target_depts = [
        d for d in classification["target_departments"]
        if d not in ("testing",)  # Independent QA runs as separate verification gate, not under AI CEO
    ] or ["research"]

    recommended = recommend_specialists_for_directive(goal, limit=6)
    used_agents: set[str] = {AI_CEO_AGENT_ID}
    staffing_gaps: list[dict[str, Any]] = []
    department_delegations: list[dict[str, Any]] = []

    # Wave 1: AI CEO sets cross-department operational plan
    task_specs: list[tuple[str, str, tuple[str, ...], str]] = [
        ("t1_ai_ceo_plan", AI_CEO_AGENT_ID, (), "plan"),
    ]
    terminal_specialist_tasks: list[str] = []

    # Limit departments to respect 16 GB RAM & company concurrency policy cleanly
    effective_dept_limit = max(1, min(len(target_depts), max(1, min(3, max_parallel))))
    for d_idx, dept_slug in enumerate(target_depts[:effective_dept_limit], start=1):
        dept_meta = next((d for d in DEPARTMENTS_18 if d.slug == dept_slug), None)
        dept_entries = [a for a in MASTER_AGENT_CATALOG_267 if a["department_slug"] == dept_slug]
        lead_cat = next((a for a in dept_entries if a["tier"] in ("LEAD", "CORE") and a["catalog_id"] != AI_CEO_CATALOG_ID), dept_entries[0])
        pref_spec = next(
            (r for r in recommended if r["department_slug"] == dept_slug and r["catalog_id"] != lead_cat["catalog_id"]),
            next((a for a in dept_entries if a["tier"] == "SPECIALIST"), lead_cat),
        )

        lead_agent_id, missing_lead = _resolve_active_agent_for_department(
            dept_slug,
            prefer_tier="LEAD",
            preferred_catalog_id=lead_cat["catalog_id"],
            active_agents=active_agents,
            hired_catalog_map=hired_catalog_map,
            used_agent_ids=used_agents,
        )
        used_agents.add(lead_agent_id)

        lead_task_id = f"t2_lead_{dept_slug}_{d_idx}"
        task_specs.append((lead_task_id, lead_agent_id, ("t1_ai_ceo_plan",), f"lead_{dept_slug}"))

        spec_agent_id, missing_spec = _resolve_active_agent_for_department(
            dept_slug,
            prefer_tier="SPECIALIST",
            preferred_catalog_id=pref_spec["catalog_id"],
            active_agents=active_agents,
            hired_catalog_map=hired_catalog_map,
            used_agent_ids=used_agents,
        )
        used_agents.add(spec_agent_id)

        spec_task_id = f"t3_spec_{dept_slug}_{d_idx}"
        task_specs.append((spec_task_id, spec_agent_id, (lead_task_id,), f"analysis_{dept_slug}"))
        terminal_specialist_tasks.append(spec_task_id)

        for gap in (missing_lead, missing_spec):
            if gap is not None and not any(g["catalog_id"] == gap["catalog_id"] for g in staffing_gaps):
                staffing_gaps.append({
                    "catalog_id": gap["catalog_id"],
                    "display_name": gap["display_name"],
                    "tier": gap["tier"],
                    "department_slug": gap["department_slug"],
                    "department_name": gap["department_name"],
                    "autonomy_level": "A3",
                    "reason": "Katalog uzmanı henüz aktif ofis kadrosunda değil; mevcut yetkili ajanla yürütülüp H01 kadro önerisi oluşturuldu.",
                })

        department_delegations.append({
            "department_slug": dept_slug,
            "department_name": dept_meta.name_tr if dept_meta else dept_slug,
            "lead_catalog_id": lead_cat["catalog_id"],
            "lead_title": lead_cat["display_name"],
            "assigned_lead_agent_id": lead_agent_id,
            "lead_task_id": lead_task_id,
            "specialist_catalog_id": pref_spec["catalog_id"],
            "specialist_title": pref_spec["display_name"],
            "assigned_specialist_agent_id": spec_agent_id,
            "specialist_task_id": spec_task_id,
        })

    # Wave 4: Executive Synthesis Report
    reporter_id = "agent-reporter-2" if "agent-reporter-2" in active_agents else AI_CEO_AGENT_ID
    task_specs.append(("t4_executive_report", reporter_id, tuple(terminal_specialist_tasks), "report"))

    # Stage 8: Model routing table per task (16 GB RAM / RTX 4070 8 GB VRAM aware)
    stage_model_plan: list[dict[str, Any]] = []
    for tid, aid, deps, stage_kind in task_specs:
        tier_info = recommend_local_model_tier(
            stage_kind=stage_kind,
            complexity=classification["complexity"],
            priority=classification["priority"],
        )
        stage_model_plan.append({
            "task_id": tid,
            "agent_instance_id": aid,
            "depends_on": list(deps),
            "stage_kind": stage_kind,
            **tier_info,
        })

    uses_7b = any("7b" in s["preferred_local_model"] for s in stage_model_plan)
    # On 16 GB RAM + 8 GB VRAM, bound concurrent 7B stages to 2 to prevent VRAM/swap thrashing
    recommended_quota = min(max_parallel, 2 if uses_7b else min(3, max_parallel))
    recommended_tokens = min(max_stage_tokens, 192 if classification["complexity"] != "LOW" else 128)

    autonomy_checks = [
        asdict(evaluate_ai_ceo_action("auto_project_planning", toggles=toggles)),
        asdict(evaluate_ai_ceo_action("auto_team_formation", toggles=toggles)),
        asdict(evaluate_ai_ceo_action("task_assignment_and_prioritization", toggles=toggles)),
    ]
    if staffing_gaps:
        autonomy_checks.append(asdict(evaluate_ai_ceo_action("permanent_roster_change", toggles=toggles)))

    return {
        "goal": (goal or "").strip(),
        "ai_ceo": {
            "agent_instance_id": AI_CEO_AGENT_ID,
            "catalog_id": AI_CEO_CATALOG_ID,
            "title_tr": AI_CEO_TITLE_TR,
        },
        "independent_qa_gate": {
            "reviewer_id": "qa-independent-ceo-office",
            "reports_to_ai_ceo": False,
        },
        "classification": classification,
        "hierarchy_waves": 4,
        "department_delegations": department_delegations,
        "custom_task_specs": [
            {"task_id": tid, "agent_id": aid, "depends_on": list(deps), "stage_kind": sk}
            for tid, aid, deps, sk in task_specs
        ],
        "stage_model_plan": stage_model_plan,
        "resource_profile": {
            "host_ram_gb": 16,
            "gpu_vram_gb": 8,
            "uses_7b_specialist_tier": uses_7b,
            "recommended_concurrent_quota": recommended_quota,
            "recommended_max_stage_tokens": recommended_tokens,
            "single_shared_gateway": True,
        },
        "autonomy_checks": autonomy_checks,
        "a3_staffing_recommendations": staffing_gaps,
        "spend_allowed": False,
        "external_egress": False,
    }


def recommend_local_model_tier(
    *,
    stage_kind: str,
    complexity: str = "MEDIUM",
    priority: str = "STRATEGIC",
) -> dict[str, str]:
    """Stage 8: 16 GB RAM / RTX 4070 8 GB VRAM task-to-model routing rule."""
    sk = (stage_kind or "").strip().lower()
    if sk in ("report", "summary", "triage", "routine", "outline"):
        return {
            "compute_tier": "FAST_3B",
            "preferred_local_model": "qwen2.5-coder:3b",
            "fallback_local_model": "qwen2.5-coder:3b",
            "rationale_tr": "Özetleme ve rapor birleştirme için düşük bellekli hızlı 3B yerel model.",
        }
    if sk == "plan":
        use_7b = complexity == "HIGH" or priority in ("STRATEGIC", "URGENT")
        return {
            "compute_tier": "STRATEGIC_7B" if use_7b else "FAST_3B",
            "preferred_local_model": "qwen2.5-coder:7b" if use_7b else "qwen2.5-coder:3b",
            "fallback_local_model": "qwen2.5-coder:3b",
            "rationale_tr": (
                "Karmaşık stratejik hedef kırılımı için 7B yerel model (8 GB VRAM uyumlu)."
                if use_7b
                else "Standart görev kırılımı için hızlı 3B yerel model."
            ),
        }
    if any(tok in sk for tok in ("engineering", "security", "finance", "product", "academic", "healthcare", "gis", "spatial", "analysis")):
        return {
            "compute_tier": "SPECIALIST_7B",
            "preferred_local_model": "qwen2.5-coder:7b",
            "fallback_local_model": "qwen2.5-coder:3b",
            "rationale_tr": "Teknik/analitik uzman aşaması için 7B yerel model (yoksa 3B yedekli).",
        }
    return {
        "compute_tier": "BALANCED_3B",
        "preferred_local_model": "qwen2.5-coder:3b",
        "fallback_local_model": "qwen2.5-coder:3b",
        "rationale_tr": "Departman koordinasyonu için bellek dostu 3B yerel model.",
    }


def serialize_policy_view(
    *,
    toggles: dict[str, bool] | None,
    active_agents: dict[str, dict[str, Any]],
    hired_catalog_map: dict[str, str],
) -> dict[str, Any]:
    """Return full inspectable A1-A4 autonomy policy, 12/16 selection summary, and ORG hierarchy."""
    effective = normalize_autonomy_toggles(toggles)
    capabilities = []
    enabled_selectable = 0
    for spec in CAPABILITY_SPECS:
        en = effective[spec.capability_id]
        if spec.h01_configurable and en:
            enabled_selectable += 1
        capabilities.append({
            **asdict(spec),
            "enabled": en,
        })
    return {
        "levels": {
            "A1": "Tam otomatik operasyon (H01 onayı gerekmez)",
            "A2": "Sınırlandırılmış otonom yürütme (mevcut kota/bütçe/IAM limitleriyle)",
            "A3": "İşlem bazlı H01 onayı (AI CEO hazırlar, H01 karar verir)",
            "A4": "Devredilemez otorite (H01 ve bağımsız Security/QA)",
        },
        "selectable_total": len(SELECTABLE_16_IDS),
        "selectable_enabled_count": enabled_selectable,
        "capabilities": capabilities,
        "proactive_triggers": [asdict(t) for t in PROACTIVE_TRIGGER_SPECS],
        "org_hierarchy": build_org_hierarchy_map(
            active_agents=active_agents,
            hired_catalog_map=hired_catalog_map,
        ),
        "hardware_routing_policy": {
            "host_ram_gb": 16,
            "gpu_vram_gb": 8,
            "deterministic_rules": ["routine_trigger", "iam_autonomy_check", "budget_quota_fence", "worktype_classification"],
            "local_3b_model": "qwen2.5-coder:3b",
            "local_7b_model": "qwen2.5-coder:7b",
            "max_parallel_when_7b_active": 2,
            "cmux_canonical_dependency": False,
        },
    }


# ------------------------------------------------------------------
# Faz B (Stages 6 & 7): Event-Driven Proactive Operations & Unified H01 Queue
# ------------------------------------------------------------------
@dataclass(frozen=True)
class ProactiveTriggerSpec:
    trigger_id: str
    title_tr: str
    action_code: str
    action_summary_tr: str
    capability_id: str | None  # None when routed strictly to Independent Security
    default_level: str
    requires_independent_security: bool = False


PROACTIVE_TRIGGER_SPECS: tuple[ProactiveTriggerSpec, ...] = (
    ProactiveTriggerSpec(
        trigger_id="new_goal",
        title_tr="Yeni hedef oluşturuldu",
        action_code="BUILD_GOAL_PLAN_AND_TEAM",
        action_summary_tr="İş planı, WorkType, DAG dalgaları ve departman ekibini otomatik hazırlar.",
        capability_id="auto_project_planning",
        default_level="A1",
    ),
    ProactiveTriggerSpec(
        trigger_id="task_completed",
        title_tr="Görev tamamlandı",
        action_code="EVALUATE_DEPENDENT_WAVE",
        action_summary_tr="Bağımlı görevin başlatılmasını ve bağımsız QA kabul kapısına devri değerlendirir.",
        capability_id="task_assignment_and_prioritization",
        default_level="A2",
    ),
    ProactiveTriggerSpec(
        trigger_id="task_failed",
        title_tr="Görev başarısız oldu",
        action_code="ROOT_CAUSE_AND_BOUNDED_REPLAN",
        action_summary_tr="Kök neden analizi yapar; tek tekrar sınırında yeniden planlar, aşarsa H01'e sunar.",
        capability_id="replan_failed_tasks",
        default_level="A2",
    ),
    ProactiveTriggerSpec(
        trigger_id="deadline_approaching",
        title_tr="Termin yaklaşıyor",
        action_code="PRIORITIZE_AND_REALLOCATE_DEADLINE",
        action_summary_tr="Kaynak ve iş önceliğini URGENT seviyesine çekerek kritik yolu hızlandırır.",
        capability_id="task_assignment_and_prioritization",
        default_level="A2",
    ),
    ProactiveTriggerSpec(
        trigger_id="agent_capacity_full",
        title_tr="Ajan kapasitesi doldu",
        action_code="SELECT_ALTERNATE_ACTIVE_SPECIALIST",
        action_summary_tr="Aynı departmandaki uygun aktif uzmanı seçerek iş yükünü dengeler.",
        capability_id="rebalance_agent_workload",
        default_level="A2",
    ),
    ProactiveTriggerSpec(
        trigger_id="qa_failed",
        title_tr="Kalite kontrolü başarısız",
        action_code="CREATE_REMEDIATION_TASK",
        action_summary_tr="Bağımsız QA kararını ezmeden eksikleri gidermek için düzeltme görevi oluşturur.",
        capability_id="proactive_improvement_tasks",
        default_level="A2",
    ),
    ProactiveTriggerSpec(
        trigger_id="budget_threshold_near",
        title_tr="Bütçe sınırına yaklaşıldı",
        action_code="THROTTLE_TO_3B_OR_PAUSE",
        action_summary_tr="Model yönlendirmesini 3B yerel katmana çeker; limit artışı gerekirse H01'e sunar.",
        capability_id="task_assignment_and_prioritization",
        default_level="A2",
    ),
    ProactiveTriggerSpec(
        trigger_id="department_conflict",
        title_tr="Departmanlar arasında uyuşmazlık",
        action_code="SCHEDULE_COORDINATION_MEETING",
        action_summary_tr="İlgili departman liderleri arasında iç koordinasyon toplantısı düzenler.",
        capability_id="internal_coordination_meeting",
        default_level="A1",
    ),
    ProactiveTriggerSpec(
        trigger_id="new_knowledge",
        title_tr="Yeni bilgi elde edildi",
        action_code="REEVALUATE_AFFECTED_PLANS",
        action_summary_tr="Yeni kurumsal bilgi ışığında etkilenen aktif iş planlarını yeniden değerlendirir.",
        capability_id="auto_project_planning",
        default_level="A1",
    ),
    ProactiveTriggerSpec(
        trigger_id="security_violation",
        title_tr="Güvenlik ihlali tespit edildi",
        action_code="ESCALATE_TO_INDEPENDENT_SECURITY",
        action_summary_tr="Bağımsız Security mekanizmasına ve H01'e anında eskale eder; AI CEO müdahale edemez.",
        capability_id=None,
        default_level="A4",
        requires_independent_security=True,
    ),
    ProactiveTriggerSpec(
        trigger_id="daily_morning_routine",
        title_tr="Günlük rutin zamanı geldi",
        action_code="GENERATE_MORNING_EXECUTIVE_BRIEFING",
        action_summary_tr="Şirketin güncel durumunu, aktif işleri ve bekleyen kararları inceleyip günlük brifing üretir.",
        capability_id="daily_executive_briefing",
        default_level="A1",
    ),
)

PROACTIVE_TRIGGER_BY_ID: dict[str, ProactiveTriggerSpec] = {t.trigger_id: t for t in PROACTIVE_TRIGGER_SPECS}


def evaluate_proactive_event(
    trigger_id: str,
    *,
    context: dict[str, Any] | None = None,
    toggles: dict[str, bool] | None = None,
    active_agents: dict[str, dict[str, Any]] | None = None,
    now_epoch: int = 0,
) -> dict[str, Any]:
    """Deterministically handle a Section 6 proactive event without background idle LLM loops."""
    ctx = dict(context or {})
    spec = PROACTIVE_TRIGGER_BY_ID.get((trigger_id or "").strip().lower())
    if spec is None:
        raise ValueError(f"UNKNOWN_PROACTIVE_TRIGGER:{trigger_id}")

    agents = active_agents or {}
    retry_count = int(ctx.get("retry_count", 0) or 0)
    request_limit_increase = bool(ctx.get("request_limit_increase", False))
    subject = str(ctx.get("subject") or ctx.get("goal") or spec.title_tr).strip()[:240]
    dept_slug = str(ctx.get("department_slug") or "operations").strip().lower()

    # 1. Security violation: always escalate to Independent Security + H01 (AI CEO cannot override)
    if spec.requires_independent_security:
        return {
            "trigger_id": spec.trigger_id,
            "title_tr": spec.title_tr,
            "action_code": spec.action_code,
            "autonomy_level": "A4",
            "status": "ESCALATED_INDEPENDENT_SECURITY",
            "executed_autonomously": False,
            "requires_h01_decision": True,
            "target_authority": "SECURITY_INDEPENDENT_AND_H01",
            "llm_tokens_used": 0,
            "summary_tr": (
                f"Güvenlik sinyali ({subject}) bağımsız Security denetimine ve H01 Karar Kutusuna eskale edildi. "
                "AI CEO güvenlik politikasını değiştiremez veya geçersiz kılamaz."
            ),
            "h01_decision_draft": {
                "category": "A3_SECURITY_ESCALATION",
                "autonomy_level": "A4",
                "risk_level": "HIGH",
                "title": f"[Bağımsız Security Eskalasyonu] {subject[:110]}",
                "summary": (
                    f"Olay bazlı izleme güvenlik sinyali tespit etti ({subject}). "
                    "Görev ayrılığı gereği işlem duraklatıldı ve bağımsız Security + H01 incelemesine sunuldu."
                ),
                "options": [
                    {"id": "APPROVE_SECURITY_CONTAINMENT", "label": "İzolasyon ve güvenlik incelemesini onayla (H01)"},
                    {"id": "DEFER_HOLD", "label": "HOLD konumunda tut ve ek kanıt iste"},
                ],
            },
            "triggered_at_epoch": now_epoch,
        }

    # 2. Check policy limits (retry_count <= 1 for task_failed; no budget cap increase without H01)
    within_limits = True
    if spec.trigger_id == "task_failed" and retry_count >= 1:
        within_limits = False
    if spec.trigger_id == "budget_threshold_near" and request_limit_increase:
        within_limits = False

    gate = evaluate_ai_ceo_action(
        spec.capability_id or "auto_project_planning",
        toggles=toggles,
        within_policy_limits=within_limits,
    )

    if not gate.allowed:
        return {
            "trigger_id": spec.trigger_id,
            "title_tr": spec.title_tr,
            "action_code": spec.action_code,
            "autonomy_level": "A3" if gate.requires_h01_approval else gate.level,
            "status": "QUEUED_FOR_H01",
            "executed_autonomously": False,
            "requires_h01_decision": True,
            "target_authority": "H01",
            "llm_tokens_used": 0,
            "gate_reason": gate.reason,
            "summary_tr": (
                f"{spec.title_tr} ({subject}) izinli otonom limitleri aştığı veya yetki kapalı olduğu için "
                "H01 Karar Kutusuna yönlendirildi."
            ),
            "h01_decision_draft": {
                "category": "A3_PROACTIVE_ESCALATION",
                "autonomy_level": "A3",
                "risk_level": "MEDIUM" if spec.trigger_id != "task_failed" else "HIGH",
                "title": f"[A3 H01 Onayı Gerekli] {spec.title_tr}: {subject[:96]}",
                "summary": (
                    f"AI CEO proaktif tetikleyicisi ({spec.action_code}) politika sınırı nedeniyle durduruldu "
                    f"({gate.reason}). H01 kararı bekleniyor."
                ),
                "options": [
                    {"id": "APPROVE_A3_ACTION", "label": "AI CEO aksiyonuna tek seferlik onay ver (H01)"},
                    {"id": "DEFER_HOLD", "label": "Beklet (HOLD)"},
                    {"id": "REJECT_PROPOSAL", "label": "Reddet"},
                ],
            },
            "triggered_at_epoch": now_epoch,
        }

    # 3. Authorized A1 / A2 bounded execution (deterministic state action, 0 idle LLM polling)
    detail_tr = spec.action_summary_tr
    selected_agent_id: str | None = None
    if spec.trigger_id == "agent_capacity_full":
        candidates = [
            aid
            for aid, ag in sorted(agents.items())
            if ag.get("grant_active")
            and ag.get("dec22a_admitted")
            and aid not in INDEPENDENT_VERIFIER_PRINCIPALS
            and ag.get("role") != "qa"
            and str(ag.get("operational_state", "IDLE")).upper() in ("IDLE", "COMPLETED")
        ]
        selected_agent_id = candidates[0] if candidates else AI_CEO_AGENT_ID
        detail_tr = f"Kapasite dengelemesi tamamlandı: iş yükü aktif uzman `{selected_agent_id}` üzerine yönlendirildi."
    elif spec.trigger_id == "budget_threshold_near":
        detail_tr = "Maliyet koruma modu etkinleştirildi: rutin ve özetleme görevleri yerel `qwen2.5-coder:3b` ($0) katmanına sabitlendi."
    elif spec.trigger_id == "department_conflict":
        depts = ctx.get("departments") or [dept_slug, "project_management"]
        detail_tr = f"Departman liderleri ({', '.join(str(d) for d in depts[:3])}) arasında iç koordinasyon toplantısı ve devir protokolü oluşturuldu."
    elif spec.trigger_id == "qa_failed":
        detail_tr = (
            f"Bağımsız QA bulgusu korundu (override kapalı); `{dept_slug}` ekibi için hedefli düzeltme görevi taslağı açıldı."
        )
    elif spec.trigger_id == "task_failed":
        detail_tr = f"Kök neden analizi kaydedildi ve izinli tek tekrar (deneme 1/1) kapsamında `{subject}` yeniden planlandı."
    elif spec.trigger_id == "deadline_approaching":
        detail_tr = f"`{subject}` işinin önceliği `URGENT` seviyesine yükseltildi ve paralel sıra öne alındı."

    return {
        "trigger_id": spec.trigger_id,
        "title_tr": spec.title_tr,
        "action_code": spec.action_code,
        "autonomy_level": gate.level,
        "status": "EXECUTED_BOUNDED",
        "executed_autonomously": True,
        "requires_h01_decision": False,
        "target_authority": "AI_CEO",
        "selected_agent_id": selected_agent_id,
        "llm_tokens_used": 0,
        "gate_reason": gate.reason,
        "summary_tr": detail_tr,
        "h01_decision_draft": None,
        "triggered_at_epoch": now_epoch,
    }


def build_live_department_flows(directives: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate real department operation progress from persisted directives (zero synthetic numbers)."""
    dept_name_by_slug = {d.slug: d.name_tr for d in DEPARTMENTS_18}
    dept_stats: dict[str, dict[str, Any]] = {}

    for rec in directives[-10:]:
        goal_title = str(rec.get("directive") or "Şirket Operasyonu").strip()
        wf_status = str(rec.get("status") or "SUCCEEDED").upper()
        plan_meta = rec.get("ai_ceo_plan") if isinstance(rec.get("ai_ceo_plan"), dict) else {}
        model_by_task = {
            str(s.get("task_id")): str(s.get("preferred_local_model", ""))
            for s in (plan_meta.get("stage_model_plan") or [])
            if isinstance(s, dict)
        }
        for st in rec.get("stages", []):
            raw_dept = str(st.get("department_id") or "operations").strip().lower()
            slug = raw_dept.replace("dept-", "").replace("-", "_")
            matched_slug = next((d.slug for d in DEPARTMENTS_18 if d.slug == slug or d.slug in slug), slug)
            bucket = dept_stats.setdefault(
                matched_slug,
                {
                    "department_slug": matched_slug,
                    "department_name": dept_name_by_slug.get(matched_slug, raw_dept),
                    "latest_goal": goal_title[:110],
                    "stages_total": 0,
                    "stages_completed": 0,
                    "agents": [],
                    "models": [],
                    "total_tokens": 0,
                },
            )
            bucket["latest_goal"] = goal_title[:110]
            bucket["stages_total"] += 1
            st_status = str(st.get("status") or wf_status).upper()
            if st_status in ("COMPLETED", "SUCCEEDED", "PASS", "DONE"):
                bucket["stages_completed"] += 1
            aid = str(st.get("display_name") or st.get("agent_instance_id") or "")
            if aid and aid not in bucket["agents"]:
                bucket["agents"].append(aid)
            mdl = str(st.get("model_name") or model_by_task.get(str(st.get("task_id")), "") or "yerel")
            if mdl and mdl not in bucket["models"]:
                bucket["models"].append(mdl)
            bucket["total_tokens"] += int(st.get("input_tokens", 0) or 0) + int(st.get("output_tokens", 0) or 0)

    flows: list[dict[str, Any]] = []
    for row in dept_stats.values():
        tot = max(1, int(row["stages_total"]))
        done = min(tot, int(row["stages_completed"]))
        flows.append({
            **row,
            "progress_pct": int(round((done / tot) * 100)),
        })
    flows.sort(key=lambda r: (-r["stages_total"], r["department_name"]))
    return flows[:8]


def synthesize_executive_briefing(
    *,
    summary: dict[str, Any],
    directives: list[dict[str, Any]],
    pending_queue_count: int,
    policy_view: dict[str, Any],
    proactive_events: list[dict[str, Any]],
    operations_halted: bool,
    halt_reason: str | None,
    now_epoch: int,
) -> dict[str, Any]:
    """Generate a live, deterministic AI CEO Executive Briefing (0 LLM tokens)."""
    active_agents = int(summary.get("active_office_agents", 0) or 0)
    catalog_total = int(summary.get("catalog_agents_total", len(MASTER_AGENT_CATALOG_267)) or 267)
    depts_total = int(summary.get("departments_total", len(DEPARTMENTS_18)) or 18)
    completed_dirs = int(summary.get("completed_directives_count", len(directives)) or 0)
    tokens_used = int(summary.get("total_tokens_used", 0) or 0)
    enabled_caps = int(policy_view.get("selectable_enabled_count", 12) or 12)
    total_caps = int(policy_view.get("selectable_total", 16) or 16)

    flows = build_live_department_flows(directives)
    status_badge = "PAUSED_BY_H01" if operations_halted else "AUTONOMOUS_SUPERVISED"
    headline = (
        f"Operasyonlar H01 tarafından duraklatıldı ({halt_reason or 'neden belirtilmedi'})."
        if operations_halted
        else (
            f"Şirket operasyonları aktif: {active_agents}/{catalog_total} ajan sahada, "
            f"{completed_dirs} tamamlanan operasyon, {pending_queue_count} konu H01 kararını bekliyor."
        )
    )
    bullets = [
        f"Otonomi politikası: {enabled_caps}/{total_caps} A1–A2 yetkisi açık; A3 işlemler H01 onayına sunuluyor, 5 A4 otorite kilitli.",
        f"Kaynak profili (16 GB RAM / 8 GB VRAM): Ortak Model Gateway üzerinden 3B/7B dinamik yerel yönlendirme ($0.00, {tokens_used:,} token).",
        (
            f"Departman iş akışı: {', '.join(f['department_name'] + ' %' + str(f['progress_pct']) for f in flows[:4])}."
            if flows
            else "Henüz tamamlanmış departman dalgası yok; yukarıdan yeni bir stratejik hedef vererek AI CEO planlamasını başlatabilirsiniz."
        ),
        (
            f"H01 Karar Kutusu: {pending_queue_count} işlem kararınızı bekliyor; AI CEO diğer izinli operasyonları kesintisiz sürdürüyor."
            if pending_queue_count > 0
            else "H01 Karar Kutusu temiz: bekleyen kritik onay bulunmuyor."
        ),
    ]
    return {
        "ai_ceo_title": AI_CEO_TITLE_TR,
        "ai_ceo_agent_id": AI_CEO_AGENT_ID,
        "status_badge": status_badge,
        "generated_at_epoch": now_epoch,
        "headline_tr": headline,
        "bullets_tr": bullets,
        "kpis": {
            "catalog_agents_total": catalog_total,
            "departments_total": depts_total,
            "active_office_agents": active_agents,
            "completed_directives_count": completed_dirs,
            "pending_h01_items_count": pending_queue_count,
            "enabled_capabilities_count": enabled_caps,
            "selectable_capabilities_total": total_caps,
            "total_tokens_used": tokens_used,
            "local_cost_usd": 0.0,
        },
        "department_flows": flows,
        "recent_proactive_events": list(reversed(proactive_events[-8:])),
    }


def build_unified_h01_approval_queue(
    *,
    decisions: list[dict[str, Any]],
    advisor_proposals: list[dict[str, Any]] | None = None,
    comms_drafts: list[dict[str, Any]] | None = None,
    authority_guard: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stage 7: Consolidate all H01 decision/approval sources into one prioritized queue."""
    unified: list[dict[str, Any]] = []

    prio_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}

    for d in decisions:
        pending = d.get("status") == "PENDING_H01"
        risk = str(d.get("risk_level") or "MEDIUM").upper()
        level = str(d.get("autonomy_level") or ("A3" if str(d.get("category", "")).startswith("A3_") else "A3"))
        unified.append({
            "queue_id": f"decision:{d['decision_id']}",
            "source_type": "DECISION",
            "item_id": d["decision_id"],
            "autonomy_level": level,
            "priority": "CRITICAL" if level == "A4" else (risk if risk in prio_rank else "MEDIUM"),
            "category": str(d.get("category") or "DELIVERABLE_SIGNOFF"),
            "title": str(d.get("title") or d["decision_id"]),
            "summary": str(d.get("summary") or ""),
            "status": str(d.get("status") or "PENDING_H01"),
            "is_pending": pending,
            "revision": int(d.get("revision", 1) or 1),
            "directive_id": d.get("directive_id"),
            "source_ref": d.get("source_ref"),
            "options": list(d.get("options") or []),
            "spend_impact_usd": float(d.get("spend_impact_usd", 0) or 0),
            "created_at_epoch": int(d.get("created_at_epoch", 0) or 0),
            "resolvable_inline": pending,
        })

    for p in advisor_proposals or []:
        if p.get("snoozed"):
            continue
        prio = str(p.get("priority") or "MEDIUM").upper()
        unified.append({
            "queue_id": f"proposal:{p['proposal_id']}",
            "source_type": "ADVISOR_PROPOSAL",
            "item_id": str(p["proposal_id"]),
            "autonomy_level": "A3",
            "priority": prio if prio in prio_rank else "MEDIUM",
            "category": f"ADVISOR_{str(p.get('category', 'general')).upper()}",
            "title": str(p.get("title") or p["proposal_id"]),
            "summary": str(p.get("recommendation") or ""),
            "status": "PENDING_H01",
            "is_pending": True,
            "revision": 1,
            "directive_id": None,
            "source_ref": str(p.get("suggested_action") or "PROACTIVE_ADVISOR"),
            "options": [],
            "spend_impact_usd": 0.0,
            "created_at_epoch": int(p.get("created_at_epoch", 0) or 0),
            "resolvable_inline": False,
        })

    for c in comms_drafts or []:
        unified.append({
            "queue_id": f"comms:{c['draft_id']}",
            "source_type": "COMMS_DRAFT",
            "item_id": str(c["draft_id"]),
            "autonomy_level": "A3",
            "priority": "MEDIUM",
            "category": f"EXTERNAL_COMMS_{str(c.get('kind', 'draft')).upper()}",
            "title": f"[Dış İletişim Taslağı · Gönderim Kilitli] {c.get('subject', c['draft_id'])}",
            "summary": f"Alıcı: {c.get('recipient_label', '—')} — {c.get('body_preview', '')}",
            "status": "HOLD_H01_EXTERNAL_COMMS",
            "is_pending": True,
            "revision": 1,
            "directive_id": None,
            "source_ref": str(c["draft_id"]),
            "options": [],
            "spend_impact_usd": 0.0,
            "created_at_epoch": int(c.get("created_at_epoch", 0) or 0),
            "resolvable_inline": False,
        })

    if isinstance(authority_guard, dict) and not authority_guard.get("production_grant", False):
        unified.append({
            "queue_id": "readiness:production_grant",
            "source_type": "READINESS_GATE",
            "item_id": "production-readiness-gate",
            "autonomy_level": "A4",
            "priority": "LOW",
            "category": "A4_PRODUCTION_READINESS",
            "title": f"[A4 Devredilemez Kapı] Canlıya Geçiş Hazırlığı: {authority_guard.get('readiness_verdict', 'HOLD')}",
            "summary": (
                f"Sorumlu imzaları: {authority_guard.get('owner_signoffs_approved', 0)}/{authority_guard.get('owner_signoffs_total', 16)} · "
                f"Dış tanık kanıtları: {authority_guard.get('witness_criteria_verified', 0)}/{authority_guard.get('witness_criteria_total', 4)}. "
                "Yalnızca H01 ve bağımsız sahipler Güvenlik sekmesinden tamamlayabilir."
            ),
            "status": "HOLD_A4_NON_DELEGABLE",
            "is_pending": False,
            "revision": 1,
            "directive_id": None,
            "source_ref": "ProductionReadinessGate",
            "options": [],
            "spend_impact_usd": 0.0,
            "created_at_epoch": 0,
            "resolvable_inline": False,
        })

    unified.sort(
        key=lambda x: (
            0 if x["is_pending"] else 1,
            0 if x["source_type"] == "DECISION" else 1,
            prio_rank.get(x["priority"], 3),
            -int(x["created_at_epoch"]),
        )
    )
    pending_items = [u for u in unified if u["is_pending"]]
    return {
        "total_count": len(unified),
        "pending_count": len(pending_items),
        "counts_by_source": {
            "DECISION": sum(1 for u in unified if u["source_type"] == "DECISION" and u["is_pending"]),
            "ADVISOR_PROPOSAL": sum(1 for u in unified if u["source_type"] == "ADVISOR_PROPOSAL" and u["is_pending"]),
            "COMMS_DRAFT": sum(1 for u in unified if u["source_type"] == "COMMS_DRAFT" and u["is_pending"]),
            "READINESS_GATE": sum(1 for u in unified if u["source_type"] == "READINESS_GATE"),
        },
        "items": unified,
    }
