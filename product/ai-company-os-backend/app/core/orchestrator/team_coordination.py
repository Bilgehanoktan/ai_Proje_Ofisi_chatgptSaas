"""Server-owned task graph. Model text may inform the next stage, never grant authority."""
from __future__ import annotations

import re
from dataclasses import asdict

from app.core.orchestrator.agent_catalog_267 import (
    DEPARTMENTS_18, MASTER_AGENT_CATALOG_267, recommend_specialists_for_directive,
)
from app.core.orchestrator.ai_ceo_autonomy import (
    AI_CEO_AGENT_ID, AI_CEO_CATALOG_ID, AI_CEO_TITLE_TR,
    INDEPENDENT_GOVERNANCE_DEPARTMENTS, INDEPENDENT_VERIFIER_PRINCIPALS,
    classify_goal_automatically, evaluate_ai_ceo_action, recommend_local_model_tier,
)
from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError

DEPTS = {d.slug: d for d in DEPARTMENTS_18}
OPERATIONS = set(DEPTS) - INDEPENDENT_GOVERNANCE_DEPARTMENTS
AUDIT_IDS = {d.department_id for d in DEPARTMENTS_18 if d.slug not in OPERATIONS} | {"dept-qa"}
EXCLUDED = {AI_CEO_AGENT_ID, "agent-reporter-2"} | INDEPENDENT_VERIFIER_PRINCIPALS
COLLABORATION_VERBS = (
    "DELEGATE",
    "HANDOFF",
    "REQUEST_SUPPORT",
    "DISCUSS",
    "REVIEW",
    "CHALLENGE",
    "ESCALATE",
    "RESUME",
)
STEP_VERBS = {
    "plan": "DELEGATE",
    "lead": "DELEGATE",
    "analysis": "DELEGATE",
    "offer": "HANDOFF",
    "accept": "HANDOFF",
    "peer": "HANDOFF",
    "review": "REVIEW",
    "challenge": "CHALLENGE",
    "reply": "DISCUSS",
    "conclude": "REVIEW",
    "report": "REVIEW",
}
STEPS = {
    "lead": ("Görev dağıtımı", "Müdür olarak iş paketini, sorumlu uzmanı, girdileri ve ölçülebilir kabul koşullarını belirt."),
    "analysis": ("Uzman çalışması", "Uzman olarak müdürünün iş paketini gerçekleştir. Somut teslimatı, kanıtı ve eksikleri belirt."),
    "offer": ("Devir talebi", "Uzmanın bulgusunu diğer lidere aktar. İstenen teslimatı, açık soruyu ve kabul ölçütünü belirt."),
    "accept": ("Devir değerlendirmesi", "Gelen devri değerlendir. Kapsam içindeki işi uzmanına tarif et. Yetki veya bilgi eksikse engeli açıkla."),
    "peer": ("Uzman devri", "Önceki uzmanın teslimini kontrol et. Sorumlu olduğun kısmı tamamla, eksikler ve gerekçeni yaz."),
    "review": ("İnceleme", "Diğer ajanın çalışmasını kalite, kapsam ve tutarlılık açısından incele. Onayladığın noktaları, somut eksikleri ve düzeltme önerini yaz."),
    "challenge": ("Karşı görüş", "Diğer uzmanın çözümüne en güçlü itirazı, bir alternatif ve somut bir sınama önerisini yaz."),
    "reply": ("Yanıt", "İtirazı kendi çözümünle karşılaştır. Hangi değişikliği kabul ettiğini veya neden itiraz ettiğini kanıta dayandır."),
    "conclude": ("Lider değerlendirmesi", "Görüşleri uzlaştır. Öneri, gerekçe, sorumlu ve çözülmeyen itirazları ayrı yaz. Çözümsüz bir itiraz veya yetki engeli varsa yanıtı [H01] ile başlat ve karar sorusunu belirt."),
}


def available(agents, mapping):
    """Only roster-bound, admitted producers are selectable. No silent hiring."""
    blocked = {mapping.get(e["catalog_id"]) for e in MASTER_AGENT_CATALOG_267
               if e["department_slug"] not in OPERATIONS}
    for e in MASTER_AGENT_CATALOG_267:
        aid = mapping.get(e["catalog_id"])
        a = agents.get(aid)
        if (not a or aid in blocked or aid in EXCLUDED or e["department_slug"] not in OPERATIONS
                or a.get("department_id") in AUDIT_IDS or a.get("role") == "qa"
                or (not e["live_agent_instance_id"] and a.get("department_id") != e["department_id"])
                or (e["live_agent_instance_id"] and aid != e["live_agent_instance_id"])
                or not a.get("grant_active") or not a.get("dec22a_admitted")):
            continue
        yield {**e, "agent_id": aid}


def routing_choices(agents, mapping):
    return [{k: e[k] for k in ("catalog_id", "department_slug", "department_name", "display_name", "tier")}
            for e in available(agents, mapping)]


def classify(goal, playbooks, skills):
    base = classify_goal_automatically(goal, available_playbooks=playbooks, allowed_skills=skills)
    text = goal.lower().replace("i\u0307", "i")
    game = bool(re.search(r"\boyun|\bgame\b", text))
    design = bool(re.search(r"(sadece|yalnızca|yalnız|salt).{0,40}(mimari|plan|tasarım)|mimarisini yaz|kod yazma\b", text))
    external = bool(re.search(r"herkes|internete|herkese açık|online|dış ağ|canlıya|public|tünel", text))
    ops = []
    for action, pattern in [
        ("ADD_FEATURE", r"\bekle|\bilave|\bsekme aç"),
        ("REMOVE_SAFE", r"\bkaldır|\barşivle|\bsil\b"),
        ("REFACTOR", r"yeniden (tasarla|düzenle)|refactor"),
        ("FIX", r"\bdüzelt|\bonar|\bhata gider"),
    ]:
        if re.search(pattern, text):
            ops.append(action)
    create = bool(re.search(r"sıfırdan|yeni (bir )?(oyun|uygulama|proje|site|platform|saas)|\b(oyun|uygulama|saas) (yap|kur|oluştur)", text))
    if create:
        ops.append("CREATE_PROJECT")
    if design:
        ops = ["ARCHITECT_ONLY"]
    if game or ops:
        base.update(worktype_id="technical_architecture" if design else "GAME_DEV" if game else "software_project",
                    worktype_title="Mimari ve plan" if design else "Oyun geliştirme" if game else "Yazılım projesi")
    ranked = recommend_specialists_for_directive(text, limit=len(MASTER_AGENT_CATALOG_267))
    targets = [e["department_slug"] for e in ranked]
    if game:
        targets = ["game_development", "engineering", *targets]
    elif ops or re.search(r"\b(persistence|database|sql|storage)\b|veritabanı|kalıcılık", text):
        targets = ["engineering", *targets]
    everyone = bool(re.search(r"\b(tüm|bütün) (ajan|uzman|çalışan)|267 ajan", text))
    if "tüm departman" in text or "tüm ekipler" in text or everyone:
        targets.extend(DEPTS)
    audit = sorted(set(targets) & INDEPENDENT_GOVERNANCE_DEPARTMENTS)
    if external:
        audit = sorted(set(audit) | {"security"})
    base.update(
        include_all=everyone, operations=ops, project_mode="NEW_PROJECT_FACTORY" if create else "SELF_EVOLUTION" if ops and not design else "ADVISORY",
        target_departments=list(dict.fromkeys(d for d in targets if d in OPERATIONS)),
        independent_reviews=audit, external_publish_requested=external,
        approval_flags=(["A3_EXTERNAL_PUBLISH"] if external else []) + (["A3_NEW_PROJECT"] if create and not design else []),
    )
    return base


def stage_prompt(kind):
    prefix, _, slug = kind.partition("_")
    if prefix not in STEPS or slug not in DEPTS:
        return None
    return f"{DEPTS[slug].name_tr} · {STEPS[prefix][1]}"


def plan_team(goal, *, active_agents, hired_catalog_map, max_parallel, max_stage_tokens,
              available_playbooks, allowed_skills, toggles, routing=None):
    req = {} if routing is None else routing
    if type(req) is not dict or set(req) - {"mode", "target", "interaction"}:
        raise MultiFloorEngineError("ROUTING_INVALID", status_code=422)
    mode, target, interaction = req.get("mode", "auto"), req.get("target", ""), req.get("interaction", "auto")
    if (mode not in ("auto", "project", "department", "specialist") or not isinstance(target, str)
            or interaction not in ("auto", "handoff", "discussion")
            or (mode in ("auto", "project") and target)):
        raise MultiFloorEngineError("ROUTING_INVALID", status_code=422)
    roster = list(available(active_agents, hired_catalog_map))
    cls = classify(goal, available_playbooks, allowed_skills)
    depts = cls["target_departments"]
    selected = None
    if mode == "specialist":
        selected = next((a for a in roster if a["catalog_id"] == target and a["tier"] != "LEAD"), None)
        if not selected:
            raise MultiFloorEngineError("SPECIALIST_NOT_ADMITTED", status_code=403)
        depts = [selected["department_slug"]]
    if mode == "department":
        if target not in OPERATIONS:
            raise MultiFloorEngineError("DEPARTMENT_NOT_MANAGED", status_code=403)
        depts = [target]
    if not cls["target_departments"] and cls["independent_reviews"]:
        depts = []
    cls["target_departments"] = depts
    if len(depts) > 2:
        cls["complexity"] = "HIGH"
    if interaction == "auto":
        if re.search(r"tartış|müzakere|fikir alışveriş|görüş al|karşı görüş|alternatifleri|debate", goal, re.I):
            interaction = "discussion"
        elif mode == "project" or re.search(r"devret|devir|pasla|iş aktar|birlikte|handoff", goal, re.I):
            interaction = "handoff"
    checks = [asdict(evaluate_ai_ceo_action(k, toggles=toggles)) for k in (
        "auto_project_planning", "auto_team_formation", "task_assignment_and_prioritization")]
    if interaction != "auto" or cls["include_all"]:
        meeting = evaluate_ai_ceo_action("internal_coordination_meeting", toggles=toggles)
        if not meeting.allowed:
            raise MultiFloorEngineError(meeting.reason, status_code=403)
        checks.append(asdict(meeting))
    tasks, events, gaps, teams, holds = [], [], [], [], []
    depth = {}
    actors = {}

    def add(tid, actor, kind, deps, label, dept=""):
        if not active_agents[actor].get("grant_active") or not active_agents[actor].get("dec22a_admitted"):
            raise MultiFloorEngineError("AGENT_NOT_ADMITTED", status_code=403)
        tasks.append(dict(task_id=tid, agent_id=actor, depends_on=deps, stage_kind=kind))
        depth[tid] = 1 + max((depth[d] for d in deps), default=0)
        actors[tid] = actor
        prefix = kind.partition("_")[0]
        verb = STEP_VERBS.get(prefix, "DELEGATE")
        events.append(dict(task_id=tid, actor=active_agents[actor].get("display_name", actor),
                           department=DEPTS[dept].name_tr if dept and actor != AI_CEO_AGENT_ID else "",
                           label="CEO değerlendirmesi" if actor == AI_CEO_AGENT_ID and dept else label,
                           verb=verb, depends_on=deps))
        return tid

    def step(prefix, dep, actor, deps):
        return add(f"t{len(tasks)+1}_{prefix}_{dep}", actor, f"{prefix}_{dep}", deps, STEPS[prefix][0], dep)

    if AI_CEO_AGENT_ID not in active_agents:
        raise MultiFloorEngineError("AI_CEO_UNAVAILABLE", status_code=409)
    root = add("t1_ai_ceo_plan", AI_CEO_AGENT_ID, "plan", [], "CEO planı")
    assigned = []
    for dep in depts:
        people = [e for e in roster if e["department_slug"] == dep]
        leaders = [e for e in people if e["tier"] in ("LEAD", "CORE") and e != selected]
        leaders.sort(key=lambda e: e["tier"] != "LEAD")
        leader = leaders[0] if leaders else None
        peers = [e for e in people if leader and e["agent_id"] != leader["agent_id"]]
        peers.sort(key=lambda e: (e != selected, -sum(k in goal.lower() for k in e["capabilities"]),
                                  e["tier"] == "LEAD", e["catalog_index"]))
        if not leader or not peers or (selected and selected != peers[0]):
            missing = [e for e in MASTER_AGENT_CATALOG_267 if e["department_slug"] == dep
                       and e["catalog_id"] not in hired_catalog_map and e["catalog_id"] != AI_CEO_CATALOG_ID]
            missing.sort(key=lambda e: e["tier"] != ("LEAD" if not leader else "SPECIALIST"))
            for e in missing[:2 if not people else 1]:
                gaps.append({**{k: e[k] for k in ("catalog_id", "display_name", "department_slug", "department_name", "tier")},
                             "autonomy_level": "A3", "reason": "Aktif lider veya uzman eksik."})
            if mode in ("department", "specialist", "project") or not missing or cls["include_all"] or interaction != "auto":
                holds.append("TEAM_NOT_ADMITTED")
            continue
        assigned.append((dep, leader, peers))
    if mode == "auto" and interaction == "auto" and len(assigned) > 1 and cls["operations"]:
        meeting = evaluate_ai_ceo_action("internal_coordination_meeting", toggles=toggles)
        checks.append(asdict(meeting))
        if not meeting.allowed:
            holds.append("internal_coordination_meeting")
        interaction = "handoff"
    if not assigned:
        holds.append("INDEPENDENT_REVIEW_REQUIRED" if not depts else "TEAM_NOT_ADMITTED")
    if gaps:
        checks.append(asdict(evaluate_ai_ceo_action("permanent_roster_change", toggles=toggles)))
    # Cross-department transfers always traverse both managers. Peer review is bounded to one round.
    outputs = []
    for i, (dep, lead, peers) in enumerate(assigned, 1):
        spec = peers[0]
        lid, sid = lead["agent_id"], spec["agent_id"]
        deps = [root]
        if i > 1 and interaction != "auto":
            prev = teams[-1]
            deps.append(step("offer", prev["department_slug"], prev["assigned_lead_agent_id"], [outputs[-1]]))
        lk = "lead" if len(deps) == 1 else "accept"
        lt = add(f"t2_lead_{dep}_{i}", lid, f"{lk}_{dep}", deps, STEPS[lk][0], dep)
        st = add(f"t3_spec_{dep}_{i}", sid, f"analysis_{dep}", [lt], STEPS["analysis"][0], dep)
        teams.append(dict(department_slug=dep, department_name=DEPTS[dep].name_tr,
                          lead_catalog_id=lead["catalog_id"], lead_title=lead["display_name"],
                          assigned_lead_agent_id=lid, lead_task_id=lt,
                          specialist_catalog_id=spec["catalog_id"], specialist_title=spec["display_name"],
                          assigned_specialist_agent_id=sid, specialist_task_id=st))
        # Expand only on explicit full-roster requests. Reports reference compact
        # summaries rather than concatenating every specialist's raw response.
        if cls["include_all"] and not selected and len(peers) > 1:
            work = [st]
            for peer in peers[1:]:
                # A full-roster relay passes each contribution to the next specialist.
                # The lead remains an explicit dependency, even across checkpoints.
                deps = [lt, work[-1]] if interaction == "handoff" else [lt]
                work.append(step("analysis", dep, peer["agent_id"], deps))
            while len(work) > 1:
                work = [step("conclude", dep, lid, work[j:j+6]) for j in range(0, len(work), 6)]
            outputs.extend(work)
        else:
            outputs.append(st)
    if interaction != "auto" and assigned:
        dep, chair, peers = assigned[-1]
        if len(assigned) == 1 and len(peers) > 1 and not cls["include_all"]:
            outputs.append(step("peer", dep, peers[1]["agent_id"], [teams[-1]["lead_task_id"], outputs[-1]]))
        if interaction == "discussion":
            if len(assigned) > 1:
                # The receiving manager brings the last specialist's result back to the originating manager.
                a_dep, a, _ = assigned[0]
                critic, respondent = a["agent_id"], chair["agent_id"]
                proposal = step("offer", dep, respondent, [outputs[-1]])
                owner = AI_CEO_AGENT_ID
            else:
                a_dep, proposal = dep, outputs[-1]
                respondent = actors[proposal]
                critic = actors[outputs[0]] if len(outputs) > 1 else chair["agent_id"]
                if respondent == critic:
                    critic = peers[0]["agent_id"]
                owner = chair["agent_id"]
            if critic == respondent:
                raise MultiFloorEngineError("DISTINCT_PARTICIPANTS_REQUIRED", status_code=409)
            objection = step("challenge", a_dep, critic, list(dict.fromkeys([outputs[0], proposal])))
            answer = step("reply", dep, respondent, [proposal, objection])
            outputs.append(step("conclude", a_dep, owner, [objection, answer]))
        else:
            outputs.append(step("conclude", dep, chair["agent_id"], outputs[-2:]))
    reporter = "agent-reporter-2" if "agent-reporter-2" in active_agents else AI_CEO_AGENT_ID
    add("t4_executive_report", reporter, "report", outputs or [root], "H01 karar özeti")
    models = [dict(task_id=t["task_id"], agent_instance_id=t["agent_id"], depends_on=t["depends_on"],
                   stage_kind=t["stage_kind"], **recommend_local_model_tier(
                       stage_kind=t["stage_kind"], complexity=cls["complexity"], priority=cls["priority"])) for t in tasks]
    heavy = any("7b" in s["preferred_local_model"] for s in models)
    return dict(goal=goal, ai_ceo=dict(agent_instance_id=AI_CEO_AGENT_ID, catalog_id=AI_CEO_CATALOG_ID, title_tr=AI_CEO_TITLE_TR),
                independent_qa_gate=dict(reviewer_id="qa-independent-ceo-office", reports_to_ai_ceo=False),
                classification=cls, hierarchy_waves=max(depth.values()), department_delegations=teams,
                custom_task_specs=tasks, stage_model_plan=models, routing=dict(mode=mode, target=target, interaction=interaction),
                coordination=events, execution_holds=sorted(set(holds)),
                resource_profile=dict(host_ram_gb=16, gpu_vram_gb=8, uses_7b_specialist_tier=heavy,
                                      recommended_concurrent_quota=min(max_parallel, 2 if heavy else 3),
                                      recommended_max_stage_tokens=min(max_stage_tokens, 192),
                                      single_shared_gateway=True),
                resource_estimate=estimate_team_plan_resources(models, tasks, depts),
                autonomy_checks=checks, a3_staffing_recommendations=gaps,
                spend_allowed=False, external_egress=False)


def estimate_team_plan_resources(stage_model_plan, tasks, depts):
    """Pre-execution estimate of steps, unique agents, 3B/7B split, tokens, duration, and budget."""
    total_steps = len(tasks)
    unique_agents = len({t["agent_id"] for t in tasks})
    steps_3b = sum(1 for s in stage_model_plan if "3b" in s["preferred_local_model"])
    steps_7b = sum(1 for s in stage_model_plan if "7b" in s["preferred_local_model"])
    recommended_budget = max(40000, min(500000, ((total_steps * 450 + 9999) // 10000) * 10000))
    return dict(
        total_steps=total_steps,
        unique_agents=unique_agents,
        departments_count=len(depts),
        steps_3b=steps_3b,
        steps_7b=steps_7b,
        estimated_tokens_low=total_steps * 220,
        estimated_tokens_high=total_steps * 420,
        recommended_budget_micro_usd=recommended_budget,
        estimated_duration_sec_low=steps_3b * 2 + steps_7b * 6,
        estimated_duration_sec_high=steps_3b * 6 + steps_7b * 18,
        ram_profile_note_tr=(
            f"16 GB RAM / 8 GB VRAM uyumlu: {steps_3b} adım 3B, {steps_7b} adım 7B"
            + (" (sıralı veya en fazla 2 paralel 7B)" if steps_7b else "")
        ),
    )
