"""CEO Executive Command Engine, DEC-22A 267-Agent Hiring & CEO-03 Decision Box.

Strengthens the H01 Human CEO control plane while strictly preserving DESIGN_MASTER invariants:
  - 267 specialist agent catalog across 18 departments (DEC-28B B-03.2 / G5) with explicit separation
    between Catalog Capacity (267), Active Office Placements, and Concurrent Run Quota.
  - Governed DEC-22A hiring from the 267-agent catalog directly into live active floors.
  - CEO Strategic Directive dispatch with automatic cross-department specialist recommendation
    and real multi-floor parallel-wave execution (local Ollama or explicit mock).
  - CEO-03 Decision Box with stale-revision conflict guard (UAT31), explicit H01 rationale,
    no silent auto-signing, and fail-closed commercial/egress gates (`spend_allowed=False`).
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
import threading
import time
from typing import Any

from app.core.orchestrator.agent_catalog_267 import (
    CATALOG_BY_ID,
    DEPARTMENTS_18,
    MASTER_AGENT_CATALOG_267,
    recommend_specialists_for_directive,
)
from app.core.orchestrator.multi_agent_system import MultiFloorWorldService
from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter
from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError


def _now_epoch() -> int:
    return int(time.time())


def _digest(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


@dataclass
class CeoCommandService:
    """Thread-safe Executive CEO Command, 267-Agent Catalog & CEO-03 Decision Box service."""

    world: MultiFloorWorldService
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    hired_catalog_map: dict[str, str] = field(default_factory=dict)  # catalog_id -> live agent_instance_id
    pending_workitems: dict[str, dict[str, Any]] = field(default_factory=dict)
    directives: list[dict[str, Any]] = field(default_factory=list)
    decisions: dict[str, dict[str, Any]] = field(default_factory=dict)
    operations_halted: bool = False
    halt_reason: str | None = None
    operation_plans: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        # Bind the 8 already-bootstrapped active multi-floor agents to their catalog entries
        for item in MASTER_AGENT_CATALOG_267:
            live_id = item.get("live_agent_instance_id")
            if live_id and live_id in self.world.agents:
                self.hired_catalog_map[item["catalog_id"]] = live_id

        if not self.decisions:
            self._seed_initial_decisions()

    def _seed_initial_decisions(self) -> None:
        now = _now_epoch()
        initial = [
            {
                "decision_id": "dec-h01-floor3-expansion",
                "title": "Kat 3 (Özel Laboratuvarlar) genişleme planı incelemesi",
                "category": "FLOOR_EXPANSION",
                "risk_level": "MEDIUM",
                "status": "PENDING_H01",
                "revision": 1,
                "source_ref": "floor-3",
                "summary": "Kat 3 şu anda PLANNED durumundadır. Aktifleştirme için B-06.1 yaşam döngüsü ve H01 yayın onayı gerekir; otomatik ajan başlatmaz.",
                "options": [
                    {"id": "APPROVE_PLAN", "label": "Genişleme planını onayla (Taslağa hazır)"},
                    {"id": "DEFER_HOLD", "label": "Şimdilik beklet (HOLD)"},
                    {"id": "REJECT_PLAN", "label": "Reddet ve arşivle"},
                ],
                "evidence_digest": _digest({"floor_id": "floor-3", "lifecycle": "PLANNED", "auto_agents": 0}),
                "created_at_epoch": now,
                "resolved_at_epoch": None,
                "resolved_by": None,
                "chosen_option": None,
                "rationale": None,
                "auto_signed": False,
                "spend_impact_usd": 0,
            },
            {
                "decision_id": "dec-h01-g5-staffing-quota",
                "title": "267 Uzman Ajan Kataloğu · DEC-22A kontrollü kadro politikası",
                "category": "AGENT_GOVERNANCE",
                "risk_level": "LOW",
                "status": "PENDING_H01",
                "revision": 1,
                "source_ref": "catalog-267",
                "summary": "18 departmandaki 267 uzman profilinden aktif katlara yeni ajan terfisi yalnızca tek tek H01 DEC-22A onayı ve ücretsiz yerel Ollama kotasıyla yapılır.",
                "options": [
                    {"id": "APPROVE_LOCAL_ONLY", "label": "Ücretsiz yerel Ollama kotasıyla onayla"},
                    {"id": "DEFER_HOLD", "label": "Beklet (HOLD)"},
                    {"id": "RESTRICT_CORE_ONLY", "label": "Sadece çekirdek 8 ajanla sınırla"},
                ],
                "evidence_digest": _digest({"catalog_count": 267, "departments": 18, "spend_allowed": False}),
                "created_at_epoch": now,
                "resolved_at_epoch": None,
                "resolved_by": None,
                "chosen_option": None,
                "rationale": None,
                "auto_signed": False,
                "spend_impact_usd": 0,
            },
        ]
        for d in initial:
            self.decisions[d["decision_id"]] = d

    def get_ceo_summary(self) -> dict[str, Any]:
        with self._lock:
            overview = self.world.get_world_overview(allowed_scopes=frozenset({"PUBLIC"}))
            pending = [d for d in self.decisions.values() if d["status"] == "PENDING_H01"]
            resolved = [d for d in self.decisions.values() if d["status"] != "PENDING_H01"]
            total_tokens = sum(int(r.get("total_tokens", 0)) for r in self.world.workflow_runs)

            # Department breakdown across all 18 departments
            active_by_dept_slug: dict[str, int] = {}
            for cat_id in self.hired_catalog_map:
                cat = CATALOG_BY_ID.get(cat_id)
                if cat:
                    slug = cat["department_slug"]
                    active_by_dept_slug[slug] = active_by_dept_slug.get(slug, 0) + 1

            dept_breakdown = []
            for dept in DEPARTMENTS_18:
                cat_cnt = sum(1 for a in MASTER_AGENT_CATALOG_267 if a["department_slug"] == dept.slug)
                dept_breakdown.append({
                    "department_id": dept.department_id,
                    "slug": dept.slug,
                    "name_tr": dept.name_tr,
                    "name_en": dept.name_en,
                    "color_token": dept.color_token,
                    "recommended_floor_template": dept.recommended_floor_template,
                    "catalog_count": cat_cnt,
                    "active_in_office_count": active_by_dept_slug.get(dept.slug, 0),
                })

            return {
                "schema_version": "ceo.command.summary.v1",
                "ceo_role": "H01 · İnsan CEO",
                "operating_mode": "FREE_LOCAL_OLLAMA_ACTIVE",
                "catalog_agents_total": len(MASTER_AGENT_CATALOG_267),
                "departments_total": len(DEPARTMENTS_18),
                "active_office_agents": overview["visible_agent_count"],
                "active_floors": overview["active_floor_count"],
                "total_floors": overview["floor_count"],
                "active_layout_revision": overview["active_revision"],
                "pending_decisions_count": len(pending),
                "resolved_decisions_count": len(resolved),
                "pending_workitems_count": len(self.pending_workitems),
                "completed_directives_count": len(self.directives),
                "total_workflow_runs": len(self.world.workflow_runs),
                "total_tokens_used": total_tokens,
                "estimated_cost_usd": 0.0,
                "spend_allowed": False,
                "external_egress": False,
                "departments": dept_breakdown,
                "recent_directives": deepcopy(self.directives[-5:])[::-1],
                "server_time": _now_epoch(),
            }

    def query_catalog(
        self,
        *,
        query: str = "",
        department_slug: str = "",
        tier: str = "",
        status_filter: str = "ALL",
        page: int = 1,
        page_size: int = 24,
    ) -> dict[str, Any]:
        with self._lock:
            q = query.strip().lower()
            dep = department_slug.strip().lower()
            tr = tier.strip().upper()
            st_f = status_filter.strip().upper()
            page = max(1, page)
            page_size = max(1, min(100, page_size))

            enriched: list[dict[str, Any]] = []
            for item in MASTER_AGENT_CATALOG_267:
                live_id = self.hired_catalog_map.get(item["catalog_id"])
                is_active = live_id is not None and live_id in self.world.agents
                plc = self.world.placements.get(live_id) if live_id else None
                live_ag = self.world.agents.get(live_id) if live_id else None
                status = "ACTIVE_IN_OFFICE" if is_active else "CATALOG_TEMPLATE"

                if dep and item["department_slug"] != dep:
                    continue
                if tr and item["tier"] != tr:
                    continue
                if st_f == "ACTIVE" and status != "ACTIVE_IN_OFFICE":
                    continue
                if st_f == "TEMPLATE" and status != "CATALOG_TEMPLATE":
                    continue
                if q:
                    hay = f"{item['catalog_id']} {item['display_name']} {item['role']} {item['department_name']} {item['department_name_en']} {' '.join(item['capabilities'])}".lower()
                    if q not in hay:
                        continue

                enriched.append({
                    **item,
                    "admission_status": status,
                    "live_agent_instance_id": live_id if is_active else None,
                    "floor_id": plc["floor_id"] if plc and plc["active"] else None,
                    "room_id": plc["room_id"] if plc and plc["active"] else None,
                    "station_id": plc["station_id"] if plc and plc["active"] else None,
                    "operational_state": live_ag["operational_state"] if live_ag else "CATALOG_STANDBY",
                    "last_tokens": live_ag["last_tokens"] if live_ag else 0,
                })

            total = len(enriched)
            total_pages = max(1, (total + page_size - 1) // page_size)
            page = min(page, total_pages)
            start = (page - 1) * page_size
            slice_items = enriched[start:start + page_size]

            return {
                "catalog_total": len(MASTER_AGENT_CATALOG_267),
                "departments_total": len(DEPARTMENTS_18),
                "filtered_total": total,
                "active_in_office_total": len(self.hired_catalog_map),
                "page": page,
                "page_size": page_size,
                "total_pages": total_pages,
                "items": slice_items,
            }

    def recommend_team(self, *, directive: str, limit: int = 6) -> dict[str, Any]:
        with self._lock:
            recs = recommend_specialists_for_directive(directive, limit=max(1, min(12, limit)))
            out = []
            for item in recs:
                live_id = self.hired_catalog_map.get(item["catalog_id"])
                out.append({
                    **item,
                    "admission_status": "ACTIVE_IN_OFFICE" if live_id else "CATALOG_TEMPLATE",
                    "live_agent_instance_id": live_id,
                })
            return {"directive": directive, "count": len(out), "recommended_agents": out}

    def hire_catalog_agent(
        self,
        *,
        catalog_id: str,
        target_floor_id: str = "floor-1",
        approver_principal_id: str = "human-ceo-h01",
        reason: str = "ceo_dec22a_admission",
    ) -> dict[str, Any]:
        """Governed DEC-22A admission & placement of a specialist from the 267-agent catalog."""
        with self._lock:
            item = CATALOG_BY_ID.get(catalog_id)
            if item is None:
                raise MultiFloorEngineError(f"CATALOG_AGENT_NOT_FOUND:{catalog_id}", status_code=404)
            if not approver_principal_id or not approver_principal_id.strip():
                raise MultiFloorEngineError("DEC22A_CEO_APPROVER_REQUIRED", status_code=403)
            if catalog_id in self.hired_catalog_map:
                existing_id = self.hired_catalog_map[catalog_id]
                return {
                    "already_active": True,
                    "catalog_id": catalog_id,
                    "agent_instance_id": existing_id,
                    "placement": deepcopy(self.world.placements.get(existing_id)),
                }

            with self.world._lock:
                floor = self.world.floors.get(target_floor_id)
                if floor is None or floor["visibility_scope"] != "PUBLIC":
                    raise MultiFloorEngineError("TARGET_FLOOR_NOT_FOUND", status_code=404)
                if floor["lifecycle"] != "ACTIVE":
                    raise MultiFloorEngineError("TARGET_FLOOR_NOT_ACTIVE_DENY", status_code=409)

                # Ensure logical department exists in world
                dep_id = item["department_id"]
                if dep_id not in self.world.departments:
                    self.world.departments[dep_id] = {
                        "department_id": dep_id,
                        "slug": item["department_slug"],
                        "name": item["department_name"],
                        "color_token": item["color_token"],
                        "lifecycle": "ACTIVE",
                    }

                # Find an unoccupied workstation on target floor, or provision a new station inside an active WORK room
                occupied_stations = {
                    p["station_id"] for p in self.world.placements.values()
                    if p["active"] and p["floor_id"] == target_floor_id
                }
                free_st = next(
                    (
                        s for (sfid, sid), s in self.world.stations.items()
                        if sfid == target_floor_id and sid not in occupied_stations and s["station_type"] == "WORKSTATION"
                    ),
                    None,
                )
                if free_st is None:
                    # Allocate an expansion desk inside an active room on that floor
                    work_rooms = [
                        r for (rfid, _), r in self.world.rooms.items()
                        if rfid == target_floor_id and r["room_type"] not in ("BRIEFING", "RESERVE")
                    ]
                    if not work_rooms:
                        raise MultiFloorEngineError("TARGET_FLOOR_NO_WORK_ROOM", status_code=409)
                    rm = work_rooms[len(occupied_stations) % len(work_rooms)]
                    idx = len(self.world.stations) + 1
                    new_sid = f"st-{rm['room_id']}-exp-{idx}"
                    ax = rm["x"] + (idx % max(1, rm["w"]))
                    ay = rm["y"] + ((idx // max(1, rm["w"])) % max(1, rm["h"]))
                    free_st = {
                        "station_id": new_sid,
                        "floor_id": target_floor_id,
                        "room_id": rm["room_id"],
                        "anchor_x": ax,
                        "anchor_y": ay,
                        "station_type": "WORKSTATION",
                        "capacity": 1,
                        "status": "AVAILABLE",
                    }
                    self.world.stations[(target_floor_id, new_sid)] = free_st

                agent_id = f"agent-{item['department_slug'].replace('_', '-')}-{item['catalog_index']}"
                created = self.world.create_agent(
                    agent_instance_id=agent_id,
                    department_id=dep_id,
                    role=item["role"],
                    display_name=item["display_name"],
                    capabilities=item["capabilities"],
                    allowed_skills=item["default_skills"],
                    dec22a_admitted=True,
                    floor_id=target_floor_id,
                    room_id=free_st["room_id"],
                    station_id=free_st["station_id"],
                )
                self.hired_catalog_map[catalog_id] = agent_id
                self.world._write_audit(
                    entity_type="AgentInstance",
                    entity_id=agent_id,
                    action="CEO_DEC22A_HIRE_FROM_CATALOG_267",
                    actor_principal_id=approver_principal_id,
                    approval_id=approver_principal_id,
                    reason=f"catalog_id={catalog_id}; {reason}",
                )
                return {
                    "already_active": False,
                    "catalog_id": catalog_id,
                    "agent_instance_id": agent_id,
                    "display_name": item["display_name"],
                    "department_name": item["department_name"],
                    "floor_id": target_floor_id,
                    "room_id": free_st["room_id"],
                    "station_id": free_st["station_id"],
                    "dec22a_admitted": True,
                    "spend_allowed": False,
                    "external_egress": False,
                    "agent": created["agent"],
                    "placement": created["placement"],
                }

    def dispatch_ceo_directive(
        self,
        *,
        directive: str,
        priority: str = "STRATEGIC",
        blueprint: str = "multi_floor_company",
        router: LocalModelGatewayRouter,
        model_name: str,
        concurrent_run_quota: int = 3,
        max_output_tokens_per_stage: int = 96,
        total_budget_micro_usd: int = 40000,
        workitem_id: str | None = None,
        agent_budget_limit_micro_usd: int | None = None,
        task_budget_limit_micro_usd: int | None = None,
    ) -> dict[str, Any]:
        """Execute a CEO strategic directive across active floors and generate a CEO-03 Decision Box item."""
        if self.operations_halted:
            raise MultiFloorEngineError("OPERATIONS_HALTED", status_code=423)
        if not directive or not directive.strip():
            raise MultiFloorEngineError("CEO_DIRECTIVE_EMPTY", status_code=422)
        if priority not in ("STRATEGIC", "OPERATIONAL", "URGENT"):
            raise MultiFloorEngineError("CEO_DIRECTIVE_PRIORITY_INVALID", status_code=422)

        recommended = recommend_specialists_for_directive(directive.strip(), limit=6)
        custom_specs = None
        if blueprint == "dynamic":
            from app.core.orchestrator.agent_catalog_267 import decompose_directive_to_tasks, match_specialist_for_task
            raw_tasks = decompose_directive_to_tasks(directive.strip())
            custom_specs = []
            for rt in raw_tasks:
                match = match_specialist_for_task(
                    rt, active_agents=self.world.agents, hired_catalog_map=self.hired_catalog_map
                )
                aid = None
                if match and match["mode"] == "ACTIVE":
                    aid = match["agent_instance_id"]
                elif match and match["mode"] == "CATALOG_ADMIT":
                    try:
                        hired = self.hire_catalog_agent(
                            catalog_id=match["catalog_id"],
                            target_floor_id="floor-1" if "floor-1" in self.world.floors else "floor-0",
                            approver_principal_id="ceo-dynamic-planner",
                            reason="dynamic_team_formation",
                        )
                        aid = hired["agent_instance_id"]
                    except MultiFloorEngineError:
                        aid = match.get("fallback_agent_id")
                if not aid:
                    aid = "agent-orchestrator-0" if rt["stage_kind"] == "plan" else (
                        "agent-reporter-2" if rt["stage_kind"] == "report" and "agent-reporter-2" in self.world.agents else "agent-research-0"
                    )
                custom_specs.append((rt["task_id"], aid, tuple(rt["depends_on"]), rt["stage_kind"]))

        run_res = self.world.execute_multi_agent_workflow(
            total_budget_micro_usd=total_budget_micro_usd, workitem_id=workitem_id,
            user_request=f"[CEO {priority} DIRECTIVE] {directive.strip()}",
            router=router,
            model_name=model_name,
            blueprint=blueprint,
            qa_reviewer_id="qa-independent-ceo-office",
            concurrent_run_quota=concurrent_run_quota,
            max_output_tokens_per_stage=max_output_tokens_per_stage,
            agent_budget_limit_micro_usd=agent_budget_limit_micro_usd,
            task_budget_limit_micro_usd=task_budget_limit_micro_usd,
            custom_task_specs=custom_specs,
        )

        with self._lock:
            dir_id = f"dir-ceo-{len(self.directives) + 1}-{_now_epoch()}"
            dec_id = f"dec-ceo-{run_res['workitem_id']}"
            decision_item = {
                "decision_id": dec_id,
                "title": f"CEO Çıktı Onayı · {directive.strip()[:72]}",
                "category": "DELIVERABLE_SIGNOFF",
                "risk_level": "HIGH" if priority == "URGENT" else "MEDIUM",
                "status": "PENDING_H01",
                "revision": 1,
                "source_ref": run_res["workitem_id"],
                "summary": (
                    f"{len(run_res['stages'])} ajan, {len(run_res['floors_touched'])} kat ve "
                    f"{run_res['cross_floor_handoff_count']} portal geçişiyle üretilen rapor QA={run_res['qa_verdict']['verdict']} "
                    f"(IV Verified=false). H01 CEO onayı bekleniyor."
                ),
                "options": [
                    {"id": "APPROVE_DELIVERABLE", "label": "Raporu & aksiyon planını onayla"},
                    {"id": "REQUEST_REVISION", "label": "Revizyon iste (yeniden inceleme)"},
                    {"id": "DEFER_HOLD", "label": "Beklet (HOLD)"},
                ],
                "evidence_digest": _digest({
                    "workitem_id": run_res["workitem_id"],
                    "final_report": run_res["final_report"],
                    "qa_verdict": run_res["qa_verdict"],
                }),
                "created_at_epoch": _now_epoch(),
                "resolved_at_epoch": None,
                "resolved_by": None,
                "chosen_option": None,
                "rationale": None,
                "auto_signed": False,
                "spend_impact_usd": 0,
            }
            self.decisions[dec_id] = decision_item

            record = {
                "directive_id": dir_id,
                "directive": directive.strip(),
                "priority": priority,
                "blueprint": blueprint,
                "workitem_id": run_res["workitem_id"],
                "decision_id": dec_id,
                "recommended_specialists": [
                    {
                        "catalog_id": r["catalog_id"],
                        "display_name": r["display_name"],
                        "department_name": r["department_name"],
                        "color_token": r["color_token"],
                    }
                    for r in recommended
                ],
                "floors_touched": run_res["floors_touched"],
                "cross_floor_handoff_count": run_res["cross_floor_handoff_count"],
                "wave_count": run_res["wave_count"],
                "total_tokens": run_res["total_tokens"],
                "total_estimated_cost_micro_usd": run_res["total_estimated_cost_micro_usd"],
                "status": "COMPLETED",
                "all_real_local_model": run_res["all_real_local_model"],
                "any_mock_used": run_res["any_mock_used"],
                "qa_verdict": run_res["qa_verdict"],
                "final_report": run_res["final_report"],
                "created_at_epoch": _now_epoch(),
                "spend_allowed": False,
                "external_egress": False,
            }
            self.pending_workitems.pop(run_res["workitem_id"], None)
            self.directives.append(record)
            return {
                "directive_record": deepcopy(record),
                "decision_box_item": deepcopy(decision_item),
                "workflow_run": run_res,
            }

    def get_directive_history(self) -> dict[str, Any]:
        with self._lock:
            return {
                "completed_directives": deepcopy(self.directives),
                "pending_workitems": deepcopy(self.pending_workitems),
                "budget_ledger": deepcopy(self.world.budget_ledger),
            }

    def list_decisions(self, *, status_filter: str = "ALL") -> dict[str, Any]:
        with self._lock:
            st = status_filter.strip().upper()
            items = list(self.decisions.values())
            if st == "PENDING":
                items = [d for d in items if d["status"] == "PENDING_H01"]
            elif st == "RESOLVED":
                items = [d for d in items if d["status"] != "PENDING_H01"]
            items.sort(key=lambda d: (0 if d["status"] == "PENDING_H01" else 1, -int(d["created_at_epoch"])))
            return {
                "total": len(self.decisions),
                "pending_count": sum(1 for d in self.decisions.values() if d["status"] == "PENDING_H01"),
                "items": deepcopy(items),
            }

    def resolve_decision(
        self,
        *,
        decision_id: str,
        chosen_option: str,
        expected_revision: int,
        ceo_principal_id: str,
        rationale: str,
    ) -> dict[str, Any]:
        """CEO-03 Decision Box explicit resolution with UAT31 stale-revision guard & audit trail."""
        with self._lock:
            d = self.decisions.get(decision_id)
            if d is None:
                raise MultiFloorEngineError("DECISION_NOT_FOUND", status_code=404)
            if d["status"] != "PENDING_H01":
                raise MultiFloorEngineError("DECISION_ALREADY_RESOLVED_CONFLICT", status_code=409, decision="CONFLICT")
            if int(expected_revision) != int(d["revision"]):
                raise MultiFloorEngineError(
                    f"DECISION_STALE_REVISION_CONFLICT:expected={d['revision']}:got={expected_revision}",
                    status_code=409,
                    decision="CONFLICT",
                )
            valid_opts = {o["id"] for o in d["options"]}
            if chosen_option == "APPROVE_DELIVERABLE":
                source = next((run for run in self.world.workflow_runs
                               if run["workitem_id"] == d["source_ref"]), None)
                if not source or source.get("qa_verdict", {}).get("verdict") != "PASS":
                    raise MultiFloorEngineError("QA_REQUIRED", status_code=409)
            if chosen_option not in valid_opts:
                raise MultiFloorEngineError(f"DECISION_OPTION_INVALID:{chosen_option}", status_code=422)
            if not ceo_principal_id or not ceo_principal_id.strip():
                raise MultiFloorEngineError("CEO_PRINCIPAL_REQUIRED", status_code=403)
            if not rationale or len(rationale.strip()) < 3:
                raise MultiFloorEngineError("CEO_DECISION_RATIONALE_REQUIRED", status_code=422)

            if chosen_option == "DEFER_HOLD":
                d["revision"] = int(d["revision"]) + 1
                d["rationale"] = rationale.strip()
                status_out = "PENDING_H01"
            else:
                d["revision"] = int(d["revision"]) + 1
                if "APPROVE" in chosen_option:
                    d["status"] = "APPROVED_H01"
                elif chosen_option == "REQUEST_REVISION":
                    d["status"] = "REVISION_REQUESTED"
                else:
                    d["status"] = "REJECTED_H01"
                d["resolved_at_epoch"] = _now_epoch()
                d["resolved_by"] = ceo_principal_id.strip()
                d["chosen_option"] = chosen_option
                d["rationale"] = rationale.strip()
                status_out = d["status"]

            with self.world._lock:
                seq = self.world._emit_outbox(
                    floor_id="floor-0",
                    event_type="approval.resolved",
                    payload={
                        "decision_id": decision_id,
                        "chosen_option": chosen_option,
                        "status": status_out,
                        "resolved_by": ceo_principal_id.strip(),
                    },
                )
                self.world._write_audit(
                    entity_type="CeoDecision",
                    entity_id=decision_id,
                    action=f"CEO_RESOLVE_{chosen_option}",
                    actor_principal_id=ceo_principal_id.strip(),
                    approval_id=ceo_principal_id.strip(),
                    reason=rationale.strip(),
                )
            return {
                "decision": deepcopy(d),
                "outbox_seq": seq,
                "spend_allowed": False,
                "external_egress": False,
            }

    def rework_directive(
        self,
        *,
        decision_id: str,
        router: LocalModelGatewayRouter,
        model_name: str,
        revision_notes: str = "",
    ) -> dict[str, Any]:
        """Re-execute a rejected or revision-requested directive with correction notes."""
        with self._lock:
            dec = self.decisions.get(decision_id)
            if dec is None:
                raise MultiFloorEngineError("CEO_DECISION_NOT_FOUND", status_code=404)
            if dec["status"] not in ("REVISION_REQUESTED", "REJECTED_H01"):
                raise MultiFloorEngineError("CEO_REWORK_NOT_ELIGIBLE", status_code=409)
            orig = next((d for d in reversed(self.directives) if d.get("decision_id") == decision_id), None)
            if orig is None:
                raise MultiFloorEngineError("CEO_DIRECTIVE_FOR_DECISION_NOT_FOUND", status_code=404)
            base_directive = orig["directive"]
            blueprint = orig.get("blueprint", "dynamic")
            priority = orig.get("priority", "STRATEGIC")
            notes = (revision_notes or dec.get("rationale") or "H01 revision requested").strip()
        reworked = self.dispatch_ceo_directive(
            directive=f"{base_directive} [REWORK: {notes}]",
            priority=priority,
            blueprint=blueprint,
            router=router,
            model_name=model_name,
        )
        reworked["reworked_from_decision_id"] = decision_id
        return reworked

    def halt_operations(self, *, ceo_principal_id: str, reason: str) -> dict[str, Any]:
        """Human emergency stop / pause mechanism for supervised autonomous operations."""
        if not ceo_principal_id or not reason or not reason.strip():
            raise MultiFloorEngineError("HUMAN_HALT_REASON_REQUIRED", status_code=422)
        with self._lock:
            self.operations_halted = True
            self.halt_reason = reason.strip()
            with self.world._lock:
                self.world._emit_outbox(
                    floor_id="floor-0",
                    event_type="company.operations_halted",
                    payload={"actor": ceo_principal_id, "reason": self.halt_reason},
                )
                self.world._write_audit(
                    entity_type="CompanyOperation",
                    entity_id=self.world.company_id,
                    action="HUMAN_HALT_OPERATIONS",
                    actor_principal_id=ceo_principal_id,
                    approval_id=ceo_principal_id,
                    reason=self.halt_reason,
                )
            return {"operations_halted": True, "halt_reason": self.halt_reason}

    def resume_operations(self, *, ceo_principal_id: str, reason: str) -> dict[str, Any]:
        """Human resume mechanism after supervised pause."""
        if not ceo_principal_id or not reason or not reason.strip():
            raise MultiFloorEngineError("HUMAN_RESUME_REASON_REQUIRED", status_code=422)
        with self._lock:
            self.operations_halted = False
            self.halt_reason = None
            with self.world._lock:
                self.world._emit_outbox(
                    floor_id="floor-0",
                    event_type="company.operations_resumed",
                    payload={"actor": ceo_principal_id, "reason": reason.strip()},
                )
                self.world._write_audit(
                    entity_type="CompanyOperation",
                    entity_id=self.world.company_id,
                    action="HUMAN_RESUME_OPERATIONS",
                    actor_principal_id=ceo_principal_id,
                    approval_id=ceo_principal_id,
                    reason=reason.strip(),
                )
            return {"operations_halted": False, "halt_reason": None}

    def build_company_operation_plan(
        self,
        *,
        ceo_goal: str,
        projects: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Generate a company-wide cross-department operation plan from a CEO goal."""
        if not ceo_goal or not ceo_goal.strip() or not projects:
            raise MultiFloorEngineError("OPERATION_PLAN_INPUT_INVALID", status_code=422)
        plan_id = f"op-plan-{len(self.operation_plans) + 1}-{_now_epoch()}"
        workstreams = []
        for idx, proj in enumerate(projects, start=1):
            pid = str(proj.get("project_id", f"proj-{idx}")).strip()
            objective = str(proj.get("objective", ceo_goal)).strip()
            budget = int(proj.get("budget_micro_usd", 20000))
            recs = recommend_specialists_for_directive(objective, limit=4)
            workstreams.append({
                "project_id": pid,
                "objective": objective,
                "budget_micro_usd": budget,
                "departments": sorted({r["department_slug"] for r in recs}),
                "recommended_catalog_ids": [r["catalog_id"] for r in recs],
            })
        plan = {
            "plan_id": plan_id,
            "ceo_goal": ceo_goal.strip(),
            "project_count": len(workstreams),
            "workstreams": workstreams,
            "total_planned_budget_micro_usd": sum(w["budget_micro_usd"] for w in workstreams),
            "human_supervision_required": True,
        }
        with self._lock:
            self.operation_plans.append(plan)
        return deepcopy(plan)

    def run_supervised_company_operation(
        self,
        *,
        ceo_goal: str,
        projects: list[dict[str, Any]],
        router: LocalModelGatewayRouter,
        model_name: str,
        company_budget_limit_micro_usd: int,
        retrieval_authorized: bool = False,
        allowed_memory_departments: frozenset[str] = frozenset(),
    ) -> dict[str, Any]:
        """Execute multi-project, budget-controlled, memory-aware supervised autonomous operations."""
        if self.operations_halted:
            raise MultiFloorEngineError(
                f"COMPANY_OPERATIONS_HALTED_BY_HUMAN:{self.halt_reason}",
                status_code=423,
            )
        plan = self.build_company_operation_plan(ceo_goal=ceo_goal, projects=projects)
        memory_context_count = 0
        if retrieval_authorized and allowed_memory_departments:
            ks = self.world.get_knowledge_store()
            hits = ks.search_entries(
                tenant_id=self.world.tenant_id,
                allowed_departments=allowed_memory_departments,
                query=ceo_goal,
                retrieval_authorized=True,
            )
            memory_context_count = len(hits)

        project_results: list[dict[str, Any]] = []
        departments_coordinated: set[str] = set()
        for ws in plan["workstreams"]:
            if self.operations_halted:
                raise MultiFloorEngineError("COMPANY_OPERATIONS_HALTED_BY_HUMAN", status_code=423)
            self.world.check_cumulative_budget(
                project_id=ws["project_id"],
                requested_micro_usd=ws["budget_micro_usd"],
                company_limit=company_budget_limit_micro_usd,
            )
            res = self.dispatch_ceo_directive(
                directive=f"[{ws['project_id']}] {ws['objective']}",
                priority="STRATEGIC",
                blueprint="dynamic",
                router=router,
                model_name=model_name,
                total_budget_micro_usd=ws["budget_micro_usd"],
            )
            wf = res["workflow_run"]
            departments_coordinated.update(wf["departments_touched"])
            project_results.append({
                "project_id": ws["project_id"],
                "workitem_id": wf["workitem_id"],
                "qa_verdict": wf["qa_verdict"]["verdict"],
                "departments_touched": wf["departments_touched"],
                "cost_micro_usd": wf["total_estimated_cost_micro_usd"],
            })

        return {
            "plan_id": plan["plan_id"],
            "ceo_goal": plan["ceo_goal"],
            "projects_completed": len(project_results),
            "project_results": project_results,
            "departments_coordinated": sorted(departments_coordinated),
            "memory_context_used": memory_context_count,
            "company_spent_micro_usd": self.world.budget_ledger["company_spent_micro_usd"],
            "company_budget_limit_micro_usd": company_budget_limit_micro_usd,
            "human_supervision_required": True,
            "operations_halted": self.operations_halted,
        }
