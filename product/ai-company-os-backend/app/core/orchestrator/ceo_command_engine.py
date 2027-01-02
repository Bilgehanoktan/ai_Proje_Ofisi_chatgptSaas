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
from app.engines.integrations.document_readonly_intake import (
    DocumentIntakeError,
    format_attachments_context,
    sanitize_inline_attachments,
)
from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter
from app.engines.security.pii_and_injection_guard import scan_and_sanitize_untrusted_text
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
    state_file_path: str | None = None
    hired_catalog_map: dict[str, str] = field(default_factory=dict)  # catalog_id -> live agent_instance_id
    pending_workitems: dict[str, dict[str, Any]] = field(default_factory=dict)
    _hired_records: list[dict[str, str]] = field(default_factory=list)
    directives: list[dict[str, Any]] = field(default_factory=list)
    decisions: dict[str, dict[str, Any]] = field(default_factory=dict)
    operations_halted: bool = False
    halt_reason: str | None = None
    operation_plans: list[dict[str, Any]] = field(default_factory=list)
    live_events: list[dict[str, Any]] = field(default_factory=list)
    _live_event_seq: int = 0
    operations_state: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Bind the 8 already-bootstrapped active multi-floor agents to their catalog entries
        for item in MASTER_AGENT_CATALOG_267:
            live_id = item.get("live_agent_instance_id")
            if live_id and live_id in self.world.agents:
                self.hired_catalog_map[item["catalog_id"]] = live_id

        if self.state_file_path:
            self._load_persisted_hires()

        if not self.decisions:
            self._seed_initial_decisions()

    def _load_persisted_hires(self) -> None:
        if not self.state_file_path:
            return
        try:
            import pathlib
            p = pathlib.Path(self.state_file_path)
            if not p.exists():
                self.hire_department_leads(
                    approver_principal_id="human-ceo-h01",
                    reason="ceo_auto_seed_18_departments_v3",
                    per_department=3,
                )
                return
            data = json.loads(p.read_text(encoding="utf-8"))
            items = data.get("hired", []) if isinstance(data, dict) else []
            for entry in items:
                cid = str(entry.get("catalog_id", "")).strip()
                fid = str(entry.get("target_floor_id", "floor-1")).strip() or "floor-1"
                approver = str(entry.get("approver_principal_id", "human-ceo-h01")).strip() or "human-ceo-h01"
                reason = str(entry.get("reason", "restored_dec22a_hire")).strip() or "restored_dec22a_hire"
                if cid and cid not in self.hired_catalog_map and cid in CATALOG_BY_ID:
                    try:
                        self.hire_catalog_agent(
                            catalog_id=cid,
                            target_floor_id=fid,
                            approver_principal_id=approver,
                            reason=reason,
                            _persist=False,
                        )
                        self._hired_records.append({
                            "catalog_id": cid,
                            "target_floor_id": fid,
                            "approver_principal_id": approver,
                            "reason": reason,
                        })
                    except MultiFloorEngineError:
                        continue
            if isinstance(data, dict):
                saved_dirs = data.get("directives")
                if isinstance(saved_dirs, list):
                    self.directives = [d for d in saved_dirs if isinstance(d, dict)][-50:]
                saved_decs = data.get("decisions")
                if isinstance(saved_decs, dict) and saved_decs:
                    self.decisions = {str(k): v for k, v in saved_decs.items() if isinstance(v, dict)}
                if int(data.get("version", 1)) < 3:
                    self.hire_department_leads(
                        approver_principal_id="human-ceo-h01",
                        reason="ceo_auto_seed_18_departments_v3",
                        per_department=3,
                    )
        except Exception:
            pass

    def _save_persisted_hires(self) -> bool:
        if not self.state_file_path:
            return False
        try:
            import pathlib
            p = pathlib.Path(self.state_file_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": 3,
                "hired": self._hired_records,
                "directives": self.directives[-50:],
                "decisions": self.decisions,
            }
            p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            return True
        except Exception:
            return False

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
        _persist: bool = True,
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
                active_work_room_ids = {
                    r["room_id"]
                    for (rfid, _), r in self.world.rooms.items()
                    if rfid == target_floor_id
                    and r.get("lifecycle") == "ACTIVE"
                    and r["room_type"] not in ("BRIEFING", "RESERVE")
                }
                free_st = next(
                    (
                        s for (sfid, sid), s in self.world.stations.items()
                        if sfid == target_floor_id
                        and sid not in occupied_stations
                        and s["station_type"] == "WORKSTATION"
                        and s["room_id"] in active_work_room_ids
                    ),
                    None,
                )
                if free_st is None:
                    # Allocate an expansion desk inside an active work room on that floor
                    work_rooms = [
                        r for (rfid, _), r in self.world.rooms.items()
                        if rfid == target_floor_id
                        and r.get("lifecycle") == "ACTIVE"
                        and r["room_type"] not in ("BRIEFING", "RESERVE")
                    ]
                    if not work_rooms:
                        raise MultiFloorEngineError("TARGET_FLOOR_NO_WORK_ROOM", status_code=409)
                    rm = work_rooms[len(occupied_stations) % len(work_rooms)]
                    idx = len(self.world.stations) + 1
                    room_station_count = sum(
                        1 for (sfid, _), st in self.world.stations.items()
                        if sfid == target_floor_id and st.get("room_id") == rm["room_id"]
                    )
                    cols = max(2, int(rm["w"]))
                    rows = max(2, int(rm["h"]))
                    slot = room_station_count
                    col_i = slot % cols
                    row_i = (slot // cols) % rows
                    ax = round(rm["x"] + 0.45 + (col_i / max(1, cols - 1)) * max(0.6, rm["w"] - 0.9), 2)
                    ay = round(rm["y"] + 0.45 + (row_i / max(1, rows - 1)) * max(0.6, rm["h"] - 0.9), 2)
                    new_sid = f"st-{rm['room_id']}-exp-{idx}"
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
                persisted = False
                if _persist:
                    if not any(r.get("catalog_id") == catalog_id for r in self._hired_records):
                        self._hired_records.append({
                            "catalog_id": catalog_id,
                            "target_floor_id": target_floor_id,
                            "approver_principal_id": approver_principal_id,
                            "reason": reason,
                        })
                    persisted = self._save_persisted_hires()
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
                    "persisted": persisted,
                    "spend_allowed": False,
                    "external_egress": False,
                    "agent": created["agent"],
                    "placement": created["placement"],
                }

    def hire_department_leads(
        self,
        *,
        approver_principal_id: str = "human-ceo-h01",
        reason: str = "ceo_dec22a_18_department_leads",
        per_department: int = 3,
    ) -> dict[str, Any]:
        """H01 DEC-22A admission of active specialists per department across all 18 departments."""
        if not approver_principal_id or not approver_principal_id.strip():
            raise MultiFloorEngineError("DEC22A_CEO_APPROVER_REQUIRED", status_code=403)
        target_per_dept = max(1, min(6, int(per_department))) if per_department else 1
        with self._lock:
            dept_counts: dict[str, int] = {}
            for cid in self.hired_catalog_map:
                if cid in CATALOG_BY_ID:
                    sl = CATALOG_BY_ID[cid]["department_slug"]
                    dept_counts[sl] = dept_counts.get(sl, 0) + 1
            hired_now: list[dict[str, Any]] = []
            skipped = 0
            floor_cycle = ["floor-1", "floor-2", "floor-0"]
            for idx, dep in enumerate(DEPARTMENTS_18):
                slug = dep.slug
                existing_cnt = dept_counts.get(slug, 0)
                if existing_cnt >= target_per_dept:
                    skipped += 1
                    continue
                needed = target_per_dept - existing_cnt
                candidates = [
                    a for a in MASTER_AGENT_CATALOG_267
                    if a["department_slug"] == slug and a["catalog_id"] not in self.hired_catalog_map
                ]
                # Prioritize LEAD first, then SPECIALIST/CORE
                candidates.sort(key=lambda a: (0 if a.get("tier") == "LEAD" else 1, int(a.get("catalog_index", 999))))
                for pick_i, candidate in enumerate(candidates[:needed]):
                    target_floor = floor_cycle[(idx + pick_i) % len(floor_cycle)]
                    res = self.hire_catalog_agent(
                        catalog_id=candidate["catalog_id"],
                        target_floor_id=target_floor,
                        approver_principal_id=approver_principal_id,
                        reason=reason,
                        _persist=False,
                    )
                    if not res.get("already_active"):
                        if not any(r.get("catalog_id") == candidate["catalog_id"] for r in self._hired_records):
                            self._hired_records.append({
                                "catalog_id": candidate["catalog_id"],
                                "target_floor_id": target_floor,
                                "approver_principal_id": approver_principal_id,
                                "reason": reason,
                            })
                        hired_now.append({
                            "catalog_id": candidate["catalog_id"],
                            "display_name": candidate["display_name"],
                            "department_name": candidate["department_name"],
                            "floor_id": target_floor,
                        })
            persisted = self._save_persisted_hires()
            return {
                "outcome": "HIRED_DEPARTMENT_LEADS",
                "hired_count": len(hired_now),
                "skipped_already_active": skipped,
                "total_active_in_office": len(self.hired_catalog_map),
                "persisted": persisted,
                "spend_allowed": False,
                "hired_agents": hired_now,
            }

    def hire_all_catalog_agents(
        self,
        *,
        approver_principal_id: str = "human-ceo-h01",
        reason: str = "ceo_dec22a_activate_all_267",
    ) -> dict[str, Any]:
        """H01 DEC-22A governed admission of all 267 catalog specialists into active floors & departments."""
        if not approver_principal_id or not approver_principal_id.strip():
            raise MultiFloorEngineError("DEC22A_CEO_APPROVER_REQUIRED", status_code=403)
        template_to_floor = {
            "CORE_OPERATIONS": "floor-0",
            "ENGINEERING_HUB": "floor-1",
            "RESEARCH_PRODUCT": "floor-1",
            "BUSINESS_OPERATIONS": "floor-2",
            "SECURITY_COMPLIANCE": "floor-2",
            "SPECIALIZED_LABS": "floor-2",
        }
        with self._lock:
            floor3 = self.world.floors.get("floor-3")
            if floor3 and floor3.get("lifecycle") == "ACTIVE" and floor3.get("visibility_scope") == "PUBLIC":
                template_to_floor["SPECIALIZED_LABS"] = "floor-3"
            dept_template_by_slug = {d.slug: d.recommended_floor_template for d in DEPARTMENTS_18}
            hired_now: list[dict[str, Any]] = []
            skipped = 0
            for item in MASTER_AGENT_CATALOG_267:
                cid = item["catalog_id"]
                if cid in self.hired_catalog_map:
                    skipped += 1
                    continue
                tpl = dept_template_by_slug.get(item["department_slug"], "ENGINEERING_HUB")
                target_floor = template_to_floor.get(tpl, "floor-1")
                res = self.hire_catalog_agent(
                    catalog_id=cid,
                    target_floor_id=target_floor,
                    approver_principal_id=approver_principal_id,
                    reason=reason,
                    _persist=False,
                )
                if not res.get("already_active"):
                    if not any(r.get("catalog_id") == cid for r in self._hired_records):
                        self._hired_records.append({
                            "catalog_id": cid,
                            "target_floor_id": target_floor,
                            "approver_principal_id": approver_principal_id,
                            "reason": reason,
                        })
                    hired_now.append({
                        "catalog_id": cid,
                        "agent_instance_id": res["agent_instance_id"],
                        "display_name": item["display_name"],
                        "department_slug": item["department_slug"],
                        "department_name": item["department_name"],
                        "floor_id": target_floor,
                    })
                else:
                    skipped += 1
            persisted = self._save_persisted_hires()
            by_department: dict[str, int] = {}
            for cid in self.hired_catalog_map:
                cat = CATALOG_BY_ID.get(cid)
                if cat:
                    slug = cat["department_slug"]
                    by_department[slug] = by_department.get(slug, 0) + 1
            return {
                "outcome": "HIRED_ALL_CATALOG_267",
                "hired_count": len(hired_now),
                "skipped_already_active": skipped,
                "total_active_in_office": len(self.hired_catalog_map),
                "departments_active_count": len(by_department),
                "by_department": by_department,
                "persisted": persisted,
                "spend_allowed": False,
                "external_egress": False,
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
        revision_of_directive_id: str | None = None,
        revision_note: str | None = None,
        revision_number: int = 1,
        attachments: list[dict[str, Any]] | None = None,
        custom_task_specs_override: list[tuple[str, str, tuple[str, ...], str]] | None = None,
        ai_ceo_plan_metadata: dict[str, Any] | None = None,
        queue_job: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute a CEO strategic directive across active floors and generate a CEO-03 Decision Box item."""
        if self.operations_halted:
            raise MultiFloorEngineError("OPERATIONS_HALTED", status_code=423)
        if not directive or not directive.strip():
            raise MultiFloorEngineError("CEO_DIRECTIVE_EMPTY", status_code=422)
        if priority not in ("STRATEGIC", "OPERATIONAL", "URGENT"):
            raise MultiFloorEngineError("CEO_DIRECTIVE_PRIORITY_INVALID", status_code=422)

        sanitized_attachments: list[dict[str, Any]] = []
        blocked_injections = 0
        pii_masked = 0
        injection_flags: list[str] = []
        if attachments:
            try:
                sanitized_attachments = sanitize_inline_attachments(attachments)
            except DocumentIntakeError as exc:
                raise MultiFloorEngineError(exc.code, status_code=422) from exc
            for att in sanitized_attachments:
                scan = scan_and_sanitize_untrusted_text(str(att.get("content_excerpt", "")), mask_pii=True)
                att["content_excerpt"] = scan.sanitized_text
                blocked_injections += scan.blocked_injection_count
                pii_masked += scan.total_pii_masked
                for fl in scan.injection_flags:
                    if fl not in injection_flags:
                        injection_flags.append(fl)
        attachments_ctx = format_attachments_context(sanitized_attachments) if sanitized_attachments else None

        recommended = recommend_specialists_for_directive(directive.strip(), limit=6)
        if ai_ceo_plan_metadata:
            from app.core.orchestrator.team_coordination import OPERATIONS
            recommended = [e for e in recommended if e["department_slug"] in OPERATIONS]
        custom_specs = custom_task_specs_override
        if custom_specs is None and blueprint in ("dynamic", "dynamic_delegation"):
            original = next((d for d in self.directives if d["directive_id"] == revision_of_directive_id), None)
            return self.execute_goal_as_ai_ceo(
                goal=directive, router=router, model_name=model_name, priority_override=priority, blueprint=blueprint,
                routing=((original or {}).get("ai_ceo_plan") or {}).get("routing"),
                max_parallel=concurrent_run_quota, max_stage_tokens=max_output_tokens_per_stage,
                total_budget_micro_usd=total_budget_micro_usd, workitem_id=workitem_id,
                agent_budget_limit_micro_usd=agent_budget_limit_micro_usd,
                task_budget_limit_micro_usd=task_budget_limit_micro_usd, attachments=attachments,
                revision_of_directive_id=revision_of_directive_id, revision_note=revision_note, revision_number=revision_number,
            )

        rev_prefix = f"[REV #{revision_number}] " if revision_of_directive_id else ""
        run_res = self.world.execute_multi_agent_workflow(
            total_budget_micro_usd=total_budget_micro_usd,
            workitem_id=workitem_id,
            user_request=f"[CEO {priority} DIRECTIVE] {rev_prefix}{directive.strip()}",
            router=router,
            model_name=model_name,
            blueprint=blueprint,
            qa_reviewer_id="qa-independent-ceo-office",
            concurrent_run_quota=concurrent_run_quota,
            max_output_tokens_per_stage=max_output_tokens_per_stage,
            agent_budget_limit_micro_usd=agent_budget_limit_micro_usd,
            task_budget_limit_micro_usd=task_budget_limit_micro_usd,
            custom_task_specs=custom_specs,
            revision_note=revision_note,
            attachments_context=attachments_ctx,
            queue_job=queue_job,
        )
        if run_res.get("checkpoint"):
            return run_res

        with self._lock:
            dir_id = f"dir-ceo-{len(self.directives) + 1}-{_now_epoch()}"
            dec_id = f"dec-ceo-{run_res['workitem_id']}"
            title_prefix = f"CEO Revizyon #{revision_number} Onayı" if revision_of_directive_id else "CEO Çıktı Onayı"
            unresolved = run_res.get("unresolved_tasks", [])
            participants = len({s["agent_instance_id"] for s in run_res["stages"]})
            decision_item = {
                "decision_id": dec_id,
                "title": f"{title_prefix} · {directive.strip()[:68]}",
                "category": "DELIVERABLE_SIGNOFF",
                "risk_level": "HIGH" if priority == "URGENT" else "MEDIUM",
                "status": "PENDING_H01",
                "revision": 1,
                "source_ref": run_res["workitem_id"],
                "directive_id": dir_id,
                "artifact_id": revision_of_directive_id or dir_id,
                "summary": (
                    f"{participants} ajan, {len(run_res['stages'])} aşama, {len(run_res['floors_touched'])} kat ve "
                    f"{run_res['cross_floor_handoff_count']} portal geçişiyle üretilen rapor QA={run_res['qa_verdict']['verdict']}. "
                    f"H01 nihai kararı bekleniyor (IV N/A)."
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
                    "revision_of": revision_of_directive_id,
                    "steps": [(s["task_id"], s["agent_instance_id"], s["result_digest"]) for s in run_res["stages"]],
                    "unresolved_tasks": unresolved,
                }),
                "created_at_epoch": _now_epoch(),
                "resolved_at_epoch": None,
                "resolved_by": None,
                "chosen_option": None,
                "rationale": None,
                "auto_signed": False,
                "spend_impact_usd": 0,
            }
            security_scan = {
                "blocked_injections": blocked_injections,
                "pii_masked": pii_masked,
                "flags": injection_flags,
            }
            from app.core.orchestrator.critic_review_loop import run_critic_review

            critic_report = run_critic_review(
                directive=directive.strip(),
                priority=priority,
                stages=run_res["stages"],
                security_scan=security_scan,
            )
            final_report_text = str(run_res["final_report"])
            if critic_report.get("revised_summary_note"):
                final_report_text = f"{final_report_text}\n\n{critic_report['revised_summary_note']}"
                decision_item["summary"] = (
                    f"{decision_item['summary']} | Eleştirmen skoru: {critic_report['quality_score']}/100 ({critic_report['verdict']})"
                )
            if unresolved:
                decision_item["risk_level"] = "HIGH"
                decision_item["summary"] = (
                    f"Uzlaşma sağlanamadı. {len(unresolved)} açık konu için H01 revizyonu gerekiyor. "
                    + decision_item["summary"]
                )
                decision_item["options"] = [o for o in decision_item["options"] if o["id"] != "APPROVE_DELIVERABLE"]
            self.decisions[dec_id] = decision_item

            record = {
                "directive_id": dir_id,
                "directive": directive.strip(),
                "priority": priority,
                "blueprint": blueprint,
                "model_name": model_name,
                "workitem_id": run_res["workitem_id"],
                "decision_id": dec_id,
                "revision_number": revision_number,
                "revision_of_directive_id": revision_of_directive_id,
                "revision_note": revision_note.strip() if revision_note and revision_note.strip() else None,
                "attachments": [
                    {
                        "filename": a["filename"],
                        "extension": a["extension"],
                        "byte_size": a["byte_size"],
                        "content_sha256": a["content_sha256"],
                        "read_only": True,
                        "qa_h01_review_required": True,
                    }
                    for a in sanitized_attachments
                ],
                "security_scan": security_scan,
                "critic_report": critic_report,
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
                "waves": run_res["waves"],
                "stages": run_res["stages"],
                "portal_handoffs": run_res["portal_handoffs"],
                "delegation_tree": run_res["delegation_tree"],
                "total_tokens": run_res["total_tokens"],
                "total_estimated_cost_micro_usd": run_res["total_estimated_cost_micro_usd"],
                "status": "REVISION_REQUIRED" if unresolved else "COMPLETED",
                "all_real_local_model": run_res["all_real_local_model"],
                "any_mock_used": run_res["any_mock_used"],
                "qa_verdict": run_res["qa_verdict"],
                "final_report": final_report_text,
                "created_at_epoch": _now_epoch(),
                "ai_ceo_plan": deepcopy(ai_ceo_plan_metadata) if ai_ceo_plan_metadata else None,
                "spend_allowed": False,
                "external_egress": False,
            }
            self.pending_workitems.pop(run_res["workitem_id"], None)
            self.directives.append(record)
            self._emit_live_event_unlocked(
                "directive_started",
                {"directive_id": dir_id, "priority": priority, "blueprint": blueprint, "wave_count": run_res["wave_count"]},
            )
            for st in run_res["stages"]:
                self._emit_live_event_unlocked(
                    "wave_stage_completed",
                    {
                        "directive_id": dir_id,
                        "wave": st.get("wave", 1),
                        "floor_id": st.get("floor_id", ""),
                        "agent_instance_id": st.get("agent_instance_id", ""),
                        "display_name": st.get("display_name", ""),
                        "latency_ms": st.get("latency_ms", 0),
                    },
                )
            self._emit_live_event_unlocked(
                "critic_review_completed",
                {
                    "directive_id": dir_id,
                    "verdict": critic_report["verdict"],
                    "quality_score": critic_report["quality_score"],
                    "issue_count": len(critic_report["issues"]),
                },
            )
            self._emit_live_event_unlocked(
                "directive_completed",
                {
                    "directive_id": dir_id,
                    "decision_id": dec_id,
                    "total_tokens": run_res["total_tokens"],
                    "h01_approval_required": True,
                },
            )
            self._save_persisted_hires()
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

    def _emit_live_event_unlocked(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        self._live_event_seq += 1
        ev = {
            "seq": self._live_event_seq,
            "event_type": event_type,
            "ts_epoch": _now_epoch(),
            "payload": payload,
        }
        self.live_events.append(ev)
        if len(self.live_events) > 200:
            del self.live_events[:-200]
        return ev

    def get_live_events(self, *, after_seq: int = 0, limit: int = 40) -> list[dict[str, Any]]:
        with self._lock:
            lim = max(1, min(100, int(limit)))
            matched = [e for e in self.live_events if int(e["seq"]) > int(after_seq)]
            return deepcopy(matched[-lim:])

    def get_directive(self, directive_id: str) -> dict[str, Any] | None:
        with self._lock:
            found = next((d for d in self.directives if d["directive_id"] == directive_id), None)
            return deepcopy(found) if found is not None else None

    def list_directives(self, *, limit: int = 12) -> dict[str, Any]:
        with self._lock:
            lim = max(1, min(50, int(limit)))
            items = deepcopy(self.directives[-lim:])[::-1]
            return {
                "total": len(self.directives),
                "count": len(items),
                "items": items,
            }

    def revise_directive(
        self,
        *,
        directive_id: str,
        revision_note: str,
        router: LocalModelGatewayRouter,
        model_name: str,
        blueprint: str | None = None,
        total_budget_micro_usd: int = 40_000,
        workitem_id: str | None = None,
        concurrent_run_quota: int = 3,
        max_output_tokens_per_stage: int = 160,
        agent_budget_limit_micro_usd: int | None = None,
        task_budget_limit_micro_usd: int | None = None,
    ) -> dict[str, Any]:
        """Run a linked H01 revision pass on an existing directive with explicit feedback."""
        note = revision_note.strip() if isinstance(revision_note, str) else ""
        if len(note) < 3 or len(note) > 1000:
            raise MultiFloorEngineError("CEO_REVISION_NOTE_REQUIRED", status_code=422)
        with self._lock:
            parent = next((d for d in self.directives if d["directive_id"] == directive_id), None)
            if parent is None:
                raise MultiFloorEngineError(f"DIRECTIVE_NOT_FOUND:{directive_id}", status_code=404)
            parent_directive = parent["directive"]
            parent_priority = parent["priority"]
            parent_blueprint = parent["blueprint"] if parent.get("ai_ceo_plan") else blueprint or parent["blueprint"]
            next_rev = int(parent.get("revision_number", 1)) + 1

        return self.dispatch_ceo_directive(
            directive=parent_directive,
            priority=parent_priority,
            total_budget_micro_usd=total_budget_micro_usd,
            blueprint=parent_blueprint,
            router=router,
            model_name=model_name,
            workitem_id=workitem_id,
            concurrent_run_quota=concurrent_run_quota,
            max_output_tokens_per_stage=max_output_tokens_per_stage,
            agent_budget_limit_micro_usd=agent_budget_limit_micro_usd,
            task_budget_limit_micro_usd=task_budget_limit_micro_usd,
            revision_of_directive_id=directive_id,
            revision_note=note,
            revision_number=next_rev,
        )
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
            if chosen_option == "APPROVE_DELIVERABLE" and d.get("category", "DELIVERABLE_SIGNOFF") == "DELIVERABLE_SIGNOFF":
                source = next((run for run in self.world.workflow_runs
                               if run["workitem_id"] == d["source_ref"]), None)
                if source and source.get("unresolved_tasks"):
                    raise MultiFloorEngineError("UNRESOLVED_TEAM_DECISION", status_code=409)
                if not source or source.get("qa_verdict", {}).get("verdict") != "PASS":
                    raise MultiFloorEngineError("QA_REQUIRED", status_code=409)
            if chosen_option not in valid_opts:
                raise MultiFloorEngineError(f"DECISION_OPTION_INVALID:{chosen_option}", status_code=422)
            if not ceo_principal_id or not ceo_principal_id.strip():
                raise MultiFloorEngineError("CEO_PRINCIPAL_REQUIRED", status_code=403)
            if not rationale or len(rationale.strip()) < 3:
                raise MultiFloorEngineError("CEO_DECISION_RATIONALE_REQUIRED", status_code=422)

            hired_on_approval: list[str] = []
            if "APPROVE" in chosen_option and d.get("category") == "A3_STAFFING_PROPOSAL":
                for cat_id in d.get("recommended_catalog_ids") or []:
                    try:
                        hired_res = self.hire_catalog_agent(
                            catalog_id=str(cat_id),
                            approver_principal_id=ceo_principal_id.strip(),
                        )
                        aid = hired_res.get("agent_instance_id")
                        if aid:
                            hired_on_approval.append(str(aid))
                    except MultiFloorEngineError:
                        continue
                if hired_on_approval:
                    d["hired_agent_ids"] = hired_on_approval

            if d.get("category") == "A3_FACTORY_DELIVERABLE" and d.get("source_ref"):
                from app.core.orchestrator.project_factory import apply_factory_run, reject_factory_run
                if chosen_option == "APPROVE_AND_APPLY":
                    apply_factory_run(
                        self,
                        str(d["source_ref"]),
                        principal=ceo_principal_id.strip(),
                        rationale=rationale.strip(),
                        _sync_decision=False,
                    )
                elif chosen_option in ("REQUEST_REVISION", "REJECT_FACTORY_RUN"):
                    reject_factory_run(
                        self,
                        str(d["source_ref"]),
                        principal=ceo_principal_id.strip(),
                        rationale=rationale.strip(),
                        request_revision=(chosen_option == "REQUEST_REVISION"),
                        _sync_decision=False,
                    )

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
            self._save_persisted_hires()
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

    def simulate_directive(
        self,
        *,
        directive: str,
        blueprint: str = "multi_floor_company",
        max_output_tokens_per_stage: int = 192,
        mode: str = "ollama",
    ) -> dict[str, Any]:
        """Dry-run cost, token, wave, and latency estimator before launching a directive."""
        if not directive or not directive.strip():
            raise MultiFloorEngineError("CEO_DIRECTIVE_EMPTY", status_code=422)
        if blueprint not in ("multi_floor_company", "core_4", "dynamic", "dynamic_delegation"):
            raise MultiFloorEngineError(f"UNKNOWN_WORKFLOW_BLUEPRINT:{blueprint}", status_code=422)
        stage_counts = {"core_4": (4, 3, 1), "multi_floor_company": (6, 4, 3), "dynamic": (5, 3, 2), "dynamic_delegation": (5, 3, 2)}
        est_agents, est_waves, est_floors = stage_counts[blueprint]
        input_est = max(64, len(directive.strip().split()) * 2 + 90)
        est_tokens = est_agents * (input_est + int(max_output_tokens_per_stage))
        est_latency_sec = round(
            est_waves * (6.5 if mode.startswith("cmux") else 1.8 if mode == "ollama" else 0.15),
            1,
        )
        est_hybrid_cloud_usd = round((est_tokens / 1_000_000) * 1.5, 4)
        return {
            "blueprint": blueprint,
            "mode": mode,
            "estimated_agents": est_agents,
            "estimated_waves": est_waves,
            "estimated_floors": est_floors,
            "estimated_tokens": est_tokens,
            "estimated_latency_sec": est_latency_sec,
            "local_cost_usd": 0.0,
            "estimated_hybrid_cloud_usd": est_hybrid_cloud_usd,
            "spend_allowed": False,
        }

    def get_agent_scorecard(self) -> dict[str, Any]:
        """Aggregate per-agent execution & H01 approval performance metrics."""
        with self._lock:
            decision_by_dir = {
                d.get("directive_id"): d
                for d in self.decisions.values()
                if d.get("directive_id")
            }
            stats: dict[str, dict[str, Any]] = {}
            for rec in self.directives:
                dec = decision_by_dir.get(rec["directive_id"])
                approved = dec is not None and dec.get("status") == "APPROVED_H01"
                revised = dec is not None and dec.get("chosen_option") == "REQUEST_REVISION"
                for st in rec.get("stages", []):
                    aid = str(st.get("agent_instance_id", "unknown"))
                    row = stats.setdefault(aid, {
                        "agent_instance_id": aid,
                        "display_name": st.get("display_name", aid),
                        "role": st.get("role", ""),
                        "department_id": st.get("department_id", ""),
                        "runs": 0,
                        "total_tokens": 0,
                        "total_latency_ms": 0,
                        "h01_approved_runs": 0,
                        "revision_requested_runs": 0,
                    })
                    row["runs"] += 1
                    row["total_tokens"] += int(st.get("input_tokens", 0)) + int(st.get("output_tokens", 0))
                    row["total_latency_ms"] += int(st.get("latency_ms", 0))
                    if approved:
                        row["h01_approved_runs"] += 1
                    if revised:
                        row["revision_requested_runs"] += 1
            items: list[dict[str, Any]] = []
            for row in stats.values():
                runs = max(1, row["runs"])
                items.append({
                    "agent_instance_id": row["agent_instance_id"],
                    "display_name": row["display_name"],
                    "role": row["role"],
                    "department_id": row["department_id"],
                    "runs": row["runs"],
                    "total_tokens": row["total_tokens"],
                    "avg_latency_ms": round(row["total_latency_ms"] / runs),
                    "h01_approved_runs": row["h01_approved_runs"],
                    "revision_requested_runs": row["revision_requested_runs"],
                    "approval_rate_pct": round((row["h01_approved_runs"] / runs) * 100),
                })
            items.sort(key=lambda x: (-x["runs"], -x["approval_rate_pct"]))
            return {"total_agents_measured": len(items), "items": items}

    # ------------------------------------------------------------------
    # Faz A (Stages 2-5 & 8): AI CEO Autonomy Matrix & Hierarchical Execution
    # ------------------------------------------------------------------
    def get_ai_ceo_toggles(self) -> dict[str, bool]:
        from app.core.orchestrator.ai_ceo_autonomy import normalize_autonomy_toggles

        with self._lock:
            saved = self.operations_state.get("ai_ceo_toggles") if isinstance(self.operations_state, dict) else None
            return normalize_autonomy_toggles(saved)

    def get_ai_ceo_policy_view(self) -> dict[str, Any]:
        from app.core.orchestrator.ai_ceo_autonomy import serialize_policy_view
        from app.core.orchestrator.team_coordination import routing_choices

        with self._lock:
            view = serialize_policy_view(
                toggles=self.get_ai_ceo_toggles(),
                active_agents=self.world.agents,
                hired_catalog_map=self.hired_catalog_map,
            )

            view["routing_choices"] = routing_choices(self.world.agents, self.hired_catalog_map)
            return view

    def update_ai_ceo_policy(
        self,
        *,
        actor_principal_id: str,
        updates: dict[str, Any] | None = None,
        reset_defaults: bool = False,
    ) -> dict[str, Any]:
        from app.core.orchestrator.ai_ceo_autonomy import (
            AI_CEO_AGENT_ID,
            CAPABILITY_BY_ID,
            default_autonomy_toggles,
            normalize_autonomy_toggles,
        )

        if not actor_principal_id or actor_principal_id == AI_CEO_AGENT_ID or actor_principal_id.startswith("agent-"):
            raise MultiFloorEngineError("AI_CEO_SELF_ESCALATION_DENY", status_code=403)

        with self._lock:
            if not isinstance(self.operations_state, dict):
                self.operations_state = {}
            if reset_defaults:
                next_toggles = default_autonomy_toggles()
            else:
                next_toggles = self.get_ai_ceo_toggles()
                for cid, val in (updates or {}).items():
                    spec = CAPABILITY_BY_ID.get(str(cid))
                    if spec is None:
                        raise MultiFloorEngineError(f"UNKNOWN_AI_CEO_CAPABILITY:{cid}", status_code=422)
                    if type(val) is not bool:
                        raise MultiFloorEngineError(f"INVALID_CAPABILITY_BOOL:{cid}", status_code=422)
                    if (spec.level == "A4" or not spec.h01_configurable) and val is True:
                        raise MultiFloorEngineError(f"A4_NON_DELEGABLE_AUTHORITY_DENY:{cid}", status_code=403)
                    if spec.h01_configurable:
                        next_toggles[spec.capability_id] = val
                next_toggles = normalize_autonomy_toggles(next_toggles)

            self.operations_state["ai_ceo_toggles"] = next_toggles
            self.world._write_audit(
                entity_type="AiCeoAutonomyPolicy",
                entity_id=self.world.company_id,
                action="UPDATE_AI_CEO_AUTONOMY_POLICY",
                actor_principal_id=actor_principal_id,
                approval_id=actor_principal_id,
                reason="reset_defaults" if reset_defaults else "h01_policy_update",
            )
            return self.get_ai_ceo_policy_view()

    def plan_goal_as_ai_ceo(
        self,
        *,
        goal: str,
        routing: dict[str, str] | None = None,
        max_parallel: int = 4,
        max_stage_tokens: int = 192,
        available_playbooks: list[dict[str, Any]] | None = None,
        allowed_skills: frozenset[str] = frozenset({"skill_analysis", "skill_report"}),
    ) -> dict[str, Any]:
        from app.core.orchestrator.ai_ceo_autonomy import evaluate_ai_ceo_action
        from app.core.orchestrator.team_coordination import plan_team

        if not isinstance(goal, str) or len(goal.strip()) < 3 or len(goal.strip()) > 2000:
            raise MultiFloorEngineError("AI_CEO_GOAL_REQUIRED", status_code=422)

        with self._lock:
            toggles = self.get_ai_ceo_toggles()
            plan_gate = evaluate_ai_ceo_action("auto_project_planning", toggles=toggles)
            if not plan_gate.allowed:
                raise MultiFloorEngineError(plan_gate.reason, status_code=403)
            return plan_team(
                goal.strip(), routing=routing,
                active_agents=self.world.agents,
                hired_catalog_map=self.hired_catalog_map,
                max_parallel=max_parallel,
                max_stage_tokens=max_stage_tokens,
                available_playbooks=available_playbooks,
                allowed_skills=allowed_skills,
                toggles=toggles,
            )

    def execute_goal_as_ai_ceo(
        self,
        *,
        goal: str,
        routing: dict[str, str] | None = None,
        priority_override: str | None = None,
        blueprint: str = "dynamic_delegation",
        revision_of_directive_id: str | None = None,
        revision_note: str | None = None,
        revision_number: int = 1,
        router: LocalModelGatewayRouter,
        model_name: str,
        workitem_id: str | None = None,
        max_parallel: int = 4,
        max_stage_tokens: int = 192,
        total_budget_micro_usd: int = 40000,
        agent_budget_limit_micro_usd: int | None = None,
        task_budget_limit_micro_usd: int | None = None,
        available_playbooks: list[dict[str, Any]] | None = None,
        allowed_skills: frozenset[str] = frozenset({"skill_analysis", "skill_report"}),
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        from app.core.orchestrator.ai_ceo_autonomy import evaluate_ai_ceo_action
        from app.engines.model_gateway.local_adapters import DynamicLocalTieredAdapter

        toggles = self.get_ai_ceo_toggles()
        for req_cap in ("auto_project_planning", "auto_team_formation", "task_assignment_and_prioritization"):
            gate = evaluate_ai_ceo_action(req_cap, toggles=toggles, within_policy_limits=True)
            if not gate.allowed:
                raise MultiFloorEngineError(gate.reason, status_code=403)

        plan = self.plan_goal_as_ai_ceo(
            goal=goal, routing=routing,
            max_parallel=max_parallel,
            max_stage_tokens=max_stage_tokens,
            available_playbooks=available_playbooks,
            allowed_skills=allowed_skills,
        )

        if plan["execution_holds"]:
            raise MultiFloorEngineError(plan["execution_holds"][0], status_code=409, decision="HOLD")

        # Inject per-task 3B/7B model table if the router uses DynamicLocalTieredAdapter
        if isinstance(router.primary, DynamicLocalTieredAdapter):
            router.primary.task_model_map.update({
                s["task_id"]: s["preferred_local_model"]
                for s in plan["stage_model_plan"]
            })

        custom_specs = [
            (t["task_id"], t["agent_id"], tuple(t["depends_on"]), t["stage_kind"])
            for t in plan["custom_task_specs"]
        ]
        cls = plan["classification"]
        effective_quota = max(1, min(max_parallel, int(plan["resource_profile"]["recommended_concurrent_quota"])))
        effective_tokens = max(16, min(max_stage_tokens, int(plan["resource_profile"]["recommended_max_stage_tokens"])))

        res = self.dispatch_ceo_directive(
            directive=goal.strip(),
            priority=priority_override or cls["priority"],
            blueprint=blueprint,
            revision_of_directive_id=revision_of_directive_id,
            revision_note=revision_note,
            revision_number=revision_number,
            router=router,
            model_name=model_name,
            concurrent_run_quota=effective_quota,
            max_output_tokens_per_stage=effective_tokens,
            total_budget_micro_usd=total_budget_micro_usd,
            workitem_id=workitem_id,
            agent_budget_limit_micro_usd=agent_budget_limit_micro_usd,
            task_budget_limit_micro_usd=task_budget_limit_micro_usd,
            attachments=attachments,
            custom_task_specs_override=custom_specs,
            ai_ceo_plan_metadata=plan,
        )

        # Emit A3 Staffing Proposal to H01 Decision Box when ideal catalog specialists aren't yet admitted
        a3_decisions: list[dict[str, Any]] = []
        gaps = plan.get("a3_staffing_recommendations") or []
        staff_gate = evaluate_ai_ceo_action("staffing_recommendations", toggles=toggles)
        roster_gate = evaluate_ai_ceo_action("permanent_roster_change", toggles=toggles)
        if gaps and staff_gate.allowed and not roster_gate.allowed:
            with self._lock:
                wi = res["workflow_run"]["workitem_id"]
                staff_dec_id = f"dec-a3-staffing-{wi}"
                gap_names = ", ".join(f"{g['display_name']} ({g['department_name']})" for g in gaps[:4])
                staff_item = {
                    "decision_id": staff_dec_id,
                    "title": f"[A3 Kadro Önerisi] {len(gaps)} uzman katalogdan kalıcı atama bekliyor",
                    "category": "A3_STAFFING_PROPOSAL",
                    "autonomy_level": "A3",
                    "risk_level": "LOW",
                    "status": "PENDING_H01",
                    "revision": 1,
                    "source_ref": wi,
                    "directive_id": res["directive_record"]["directive_id"],
                    "recommended_catalog_ids": [g["catalog_id"] for g in gaps],
                    "summary": (
                        f"AI CEO görevi mevcut yetkili kadroyla tamamladı; gelecekteki benzer hedeflerde doğrudan görevlendirme için "
                        f"şu uzmanların kalıcı DEC-22A onayı öneriliyor: {gap_names}."
                    ),
                    "options": [
                        {"id": "APPROVE_A3_STAFFING", "label": "Kadro önerisini onayla ve katalogdan ata (H01)"},
                        {"id": "DEFER_HOLD", "label": "Mevcut kadroyla devam et (Beklet)"},
                        {"id": "REJECT_PROPOSAL", "label": "Kadro önerisini reddet"},
                    ],
                    "evidence_digest": _digest({"workitem_id": wi, "gaps": [g["catalog_id"] for g in gaps]}),
                    "created_at_epoch": _now_epoch(),
                    "resolved_at_epoch": None,
                    "resolved_by": None,
                    "chosen_option": None,
                    "rationale": None,
                    "auto_signed": False,
                    "spend_impact_usd": 0,
                }
                self.decisions[staff_dec_id] = staff_item
                a3_decisions.append(deepcopy(staff_item))

        # Stage 6: Automatically fire post-execution proactive trigger (0 extra LLM tokens)
        qa_verdict = str(res.get("workflow_run", {}).get("qa_verdict", {}).get("verdict", "HOLD")).upper()
        auto_trigger = ("task_failed" if res["workflow_run"].get("unresolved_tasks") else
                        "task_completed" if qa_verdict == "PASS" else "qa_failed")
        try:
            self.trigger_proactive_ai_ceo_event(
                trigger_id=auto_trigger,
                context={
                    "subject": goal.strip()[:160],
                    "workitem_id": res["workflow_run"]["workitem_id"],
                    "department_slug": (cls.get("target_departments") or ["operations"])[0],
                },
            )
        except MultiFloorEngineError:
            pass

        return {
            **res,
            "ai_ceo_plan": plan,
            "a3_escalations": a3_decisions,
        }

    # ------------------------------------------------------------------
    # Faz B (Stages 6 & 7): Proactive Event Dispatcher & Live Briefing
    # ------------------------------------------------------------------
    def _proactive_log(self) -> list[dict[str, Any]]:
        if not isinstance(self.operations_state, dict):
            self.operations_state = {}
        raw = self.operations_state.get("proactive_event_log")
        if not isinstance(raw, list):
            raw = []
            self.operations_state["proactive_event_log"] = raw
        return raw

    def trigger_proactive_ai_ceo_event(
        self,
        *,
        trigger_id: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from app.core.orchestrator.ai_ceo_autonomy import AI_CEO_AGENT_ID, evaluate_proactive_event

        now = _now_epoch()
        with self._lock:
            toggles = self.get_ai_ceo_toggles()
            try:
                outcome = evaluate_proactive_event(
                    trigger_id,
                    context=context,
                    toggles=toggles,
                    active_agents=self.world.agents,
                    now_epoch=now,
                )
            except ValueError as exc:
                raise MultiFloorEngineError(str(exc), status_code=422) from None

            log = self._proactive_log()
            event_id = f"proactive-{len(log) + 1}-{now}"
            record = {"event_id": event_id, **outcome}
            created_decision: dict[str, Any] | None = None

            draft = outcome.get("h01_decision_draft")
            if isinstance(draft, dict):
                dec_id = f"dec-{outcome['trigger_id'].replace('_', '-')}-{len(self.decisions) + 1}-{now}"
                dec_item = {
                    "decision_id": dec_id,
                    "title": draft["title"],
                    "category": draft["category"],
                    "autonomy_level": draft["autonomy_level"],
                    "risk_level": draft["risk_level"],
                    "status": "PENDING_H01",
                    "revision": 1,
                    "source_ref": event_id,
                    "directive_id": None,
                    "summary": draft["summary"],
                    "options": draft["options"],
                    "evidence_digest": _digest({"event_id": event_id, "trigger_id": trigger_id, "now": now}),
                    "created_at_epoch": now,
                    "resolved_at_epoch": None,
                    "resolved_by": None,
                    "chosen_option": None,
                    "rationale": None,
                    "auto_signed": False,
                    "spend_impact_usd": 0,
                }
                self.decisions[dec_id] = dec_item
                record["decision_id"] = dec_id
                created_decision = deepcopy(dec_item)

            log.append(record)
            if len(log) > 60:
                del log[:-60]

            with self.world._lock:
                self.world._emit_outbox(
                    floor_id="floor-0",
                    event_type=f"ai_ceo.proactive.{outcome['trigger_id']}",
                    payload={
                        "event_id": event_id,
                        "action_code": outcome["action_code"],
                        "status": outcome["status"],
                        "autonomy_level": outcome["autonomy_level"],
                    },
                )
                self.world._write_audit(
                    entity_type="AiCeoProactiveEvent",
                    entity_id=event_id,
                    action=outcome["action_code"],
                    actor_principal_id=AI_CEO_AGENT_ID,
                    reason=outcome["status"],
                )

            briefing = self.get_ai_ceo_executive_briefing()
            self.operations_state["latest_ai_ceo_briefing"] = briefing
            return {
                "outcome": outcome["status"],
                "event": deepcopy(record),
                "created_decision": created_decision,
                "briefing": briefing,
                "spend_allowed": False,
                "external_egress": False,
            }

    def get_ai_ceo_executive_briefing(self, *, pending_queue_count_override: int | None = None) -> dict[str, Any]:
        from app.core.orchestrator.ai_ceo_autonomy import synthesize_executive_briefing

        with self._lock:
            summary = self.get_ceo_summary()
            policy_view = self.get_ai_ceo_policy_view()
            pending_cnt = (
                int(pending_queue_count_override)
                if pending_queue_count_override is not None
                else int(summary.get("pending_decisions_count", 0) or 0)
            )
            return synthesize_executive_briefing(
                summary=summary,
                directives=self.directives,
                pending_queue_count=pending_cnt,
                policy_view=policy_view,
                proactive_events=self._proactive_log(),
                operations_halted=self.operations_halted,
                halt_reason=self.halt_reason,
                now_epoch=_now_epoch(),
            )
