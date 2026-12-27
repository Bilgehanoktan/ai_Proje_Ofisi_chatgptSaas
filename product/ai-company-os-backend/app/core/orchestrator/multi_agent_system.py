"""DEC-28B & R05 Multi-Agent Parallel-Wave & Multi-Floor Company Orchestration Engine.

Upgrades the 3-agent sequential workflow into a full multi-department, multi-floor
multi-agent system aligned with DESIGN_MASTER (DEC-28A, DEC-28B B-01..B-16, R05, GROW-11):
  - Logical hierarchy separated from physical floors: Org -> Department -> Team -> AgentInstance <-> Skill.
  - Parallel DAG wave scheduling bounded by `concurrent_run_quota` (independent of `agent_quota`).
  - Cross-floor delegation validated through R05 `MultiFloorNavigationGraph` & `OfficeFloorPortal`.
  - Authoritative runtime outbox events (`run.started`, `portal.transit`, `run.completed`, `verification.decided`).
  - Separation of duties: QA reviewer must not be any producer agent; QA verdict alone never sets IV VERIFIED.
  - Honest provenance: real local Ollama (`qwen2.5-coder:3b`/`7b`) vs explicit synthetic mock (`spend_allowed=False`).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from dataclasses import dataclass, field
import threading
import time
from typing import Any

from app.core.agent_runtime.execution_coordinator import (
    AgentProfile,
    AgentRunExecutionCoordinator,
    DagTaskNode,
    ExecutionCoordinatorError,
    validate_dag_acyclic,
)
from app.engines.model_gateway.local_adapters import (
    AdapterInvocationRequest,
    LocalModelGatewayRouter,
    ModelAdapterError,
)
from app.engines.office_engine.multi_floor_graph import (
    FLOOR_TEMPLATES,
    MultiFloorEngineError,
    MultiFloorNavigationGraph,
    OfficeFloorPortal,
    build_floor_graph_from_template,
    compute_geometry_hash,
    validate_floor_lifecycle_transition,
)


def _now_epoch() -> int:
    return int(time.time())


@dataclass
class MultiFloorWorldService:
    """Thread-safe DEC-28B & R05 Multi-Floor Company World + Multi-Agent Orchestrator."""

    tenant_id: str = "pilot-local"
    company_id: str = "comp-aios-hq"
    environment_id: str = "TEST"
    world_id: str = "world-hq"
    building_id: str = "bldg-hq-1"
    building_name: str = "AI Company OS HQ"
    active_revision: str = "rev-1"
    asset_bundle_version: str = "bundle-orig-v1"
    asset_license_verified: bool = True
    outbox_retention_min_seq: int = 1
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    departments: dict[str, dict[str, Any]] = field(default_factory=dict)
    floors: dict[str, dict[str, Any]] = field(default_factory=dict)
    rooms: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    stations: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    portals: dict[str, dict[str, Any]] = field(default_factory=dict)
    agents: dict[str, dict[str, Any]] = field(default_factory=dict)
    placements: dict[str, dict[str, Any]] = field(default_factory=dict)  # active primary placement by agent_id
    placement_history: list[dict[str, Any]] = field(default_factory=list)
    revisions: list[dict[str, Any]] = field(default_factory=list)
    outbox: list[dict[str, Any]] = field(default_factory=list)
    audit_log: list[dict[str, Any]] = field(default_factory=list)
    workflow_runs: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.floors:
            self._bootstrap_default_company()

    def _emit_outbox(
        self,
        *,
        floor_id: str | None,
        event_type: str,
        payload: dict[str, Any],
        visibility_scope: str = "PUBLIC",
    ) -> int:
        seq = len(self.outbox) + 1
        self.outbox.append({
            "seq": seq,
            "event_id": f"evt-{seq}-{event_type}",
            "world_id": self.world_id,
            "floor_id": floor_id,
            "layout_revision": self.active_revision,
            "event_type": event_type,
            "visibility_scope": visibility_scope,
            "payload": deepcopy(payload),
            "created_at_epoch": _now_epoch(),
        })
        return seq

    def _write_audit(
        self,
        *,
        entity_type: str,
        entity_id: str,
        action: str,
        actor_principal_id: str,
        reason: str,
        approval_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry = {
            "audit_id": f"aud-{len(self.audit_log) + 1}",
            "entity_type": entity_type,
            "entity_id": entity_id,
            "action": action,
            "actor_principal_id": actor_principal_id,
            "approval_id": approval_id,
            "layout_revision": self.active_revision,
            "reason": reason,
            "details": deepcopy(details or {}),
            "created_at_epoch": _now_epoch(),
        }
        self.audit_log.append(entry)
        return entry

    def _bootstrap_default_company(self) -> None:
        self.revisions.append({
            "revision_id": self.active_revision,
            "base_revision": None,
            "status": "PUBLISHED",
            "geometry_hash": compute_geometry_hash({"world_id": self.world_id, "rev": self.active_revision}),
            "asset_bundle_version": self.asset_bundle_version,
            "asset_license_verified": True,
            "author_principal_id": "human-bootstrap",
            "approver_principal_id": "human-h01",
            "audit_reason": "dec28b_multi_floor_bootstrap",
            "created_at_epoch": _now_epoch(),
        })

        # 5 Logical Departments (independent of floors — B-01.1 / B-AT-14)
        for dep in (
            ("dept-orchestration", "orchestration", "Koordinasyon & Strateji", "#f59e0b"),
            ("dept-research", "research", "Araştırma & Analiz", "#a855f7"),
            ("dept-engineering", "engineering", "Mühendislik & Sistem", "#06b6d4"),
            ("dept-qa", "qa", "Kalite, Kanıt & Uyum", "#10b981"),
            ("dept-business", "reporting", "İş Operasyonları & Raporlama", "#3b82f6"),
        ):
            self.departments[dep[0]] = {
                "department_id": dep[0],
                "slug": dep[1],
                "name": dep[2],
                "color_token": dep[3],
                "lifecycle": "ACTIVE",
            }

        # 4 Public Floors (3 ACTIVE + 1 PLANNED reserve) + 1 RESTRICTED Security floor
        self._seed_floor("floor-0", 0, "Kat 0 · Çekirdek Operasyon (Core 4)", "CORE_OPERATIONS", "ACTIVE", "PUBLIC")
        self._seed_floor("floor-1", 1, "Kat 1 · Mühendislik & Araştırma Hub", "ENGINEERING_HUB", "ACTIVE", "PUBLIC")
        self._seed_floor("floor-2", 2, "Kat 2 · İş Operasyonları & Yönetişim", "BUSINESS_OPERATIONS", "ACTIVE", "PUBLIC")
        self._seed_floor("floor-3", 3, "Kat 3 · Özel Laboratuvarlar (Planlanan)", "SPECIALIZED_LABS", "PLANNED", "PUBLIC")
        self._seed_floor("floor-sec", 4, "Kat S · Bağımsız Güvenlik & IV Kasası", "SECURITY_COMPLIANCE", "ACTIVE", "RESTRICTED")

        # Cross-floor OfficeFloorPortals (Elevator core at corridor-6-4)
        for pid, ff, tf, ptype, lc in (
            ("portal-lift-0-1", "floor-0", "floor-1", "ELEVATOR", "ACTIVE"),
            ("portal-lift-1-2", "floor-1", "floor-2", "ELEVATOR", "ACTIVE"),
            ("portal-lift-0-2", "floor-0", "floor-2", "ELEVATOR", "ACTIVE"),
            ("portal-lift-2-3", "floor-2", "floor-3", "ELEVATOR", "PLANNED"),  # Not routable while floor-3 is PLANNED
            ("portal-lift-sec", "floor-2", "floor-sec", "ELEVATOR", "ACTIVE"),
        ):
            self.portals[pid] = {
                "portal_id": pid,
                "world_id": self.world_id,
                "from_floor_id": ff,
                "to_floor_id": tf,
                "portal_type": ptype,
                "entry_node_id": "corridor-6-4",
                "exit_node_id": "corridor-6-4",
                "accessibility": "ADA_ACCESSIBLE",
                "lifecycle": lc,
                "layout_revision": self.active_revision,
            }

        # 8 Public DEC-22A Admitted Agents across Floors 0, 1, 2 + 1 Restricted IV Agent on floor-sec
        seed_agents = [
            # Floor 0 — Core 4 (DEC-28A / B-02)
            ("agent-orchestrator-0", "dept-orchestration", "orchestrator", "Baş Orkestratör", ["planning", "delegation"], ["skill_plan"], "floor-0", "room-orchestrator", "st-room-orchestrator-1", "PUBLIC"),
            ("agent-research-0", "dept-research", "researcher", "Araştırma Uzmanı", ["research"], ["skill_research"], "floor-0", "room-research", "st-room-research-1", "PUBLIC"),
            ("agent-engineer-0", "dept-engineering", "engineer", "Çekirdek Mühendis", ["engineering"], ["skill_engineering"], "floor-0", "room-engineer", "st-room-engineer-1", "PUBLIC"),
            ("agent-qa-0", "dept-qa", "qa", "Kalite & Kanıt Denetçisi", ["qa", "evidence_check"], ["skill_qa"], "floor-0", "room-qa", "st-room-qa-1", "PUBLIC"),
            # Floor 1 — Engineering & Research Hub (spans dept-engineering & dept-research!)
            ("agent-backend-eng-1", "dept-engineering", "backend_engineer", "Mimari & Sistem Mühendisi", ["engineering", "architecture"], ["skill_engineering"], "floor-1", "room-backend", "st-room-backend-1", "PUBLIC"),
            ("agent-analyst-1", "dept-research", "analyst", "Veri & Pazar Analisti", ["analysis"], ["skill_analysis"], "floor-1", "room-arch-review", "st-room-arch-review-1", "PUBLIC"),
            # Floor 2 — Business Operations & Governance
            ("agent-reporter-2", "dept-business", "reporter", "Yönetici Raporlama Uzmanı", ["reporting"], ["skill_report"], "floor-2", "room-exec-brief", "st-room-exec-brief-1", "PUBLIC"),
            ("agent-compliance-2", "dept-qa", "compliance", "Uyum & Risk İnceleyici", ["compliance", "qa"], ["skill_compliance"], "floor-2", "room-governance", "st-room-governance-1", "PUBLIC"),
            # Floor S — Restricted Independent Verifier (invisible to PUBLIC scope!)
            ("agent-iv-sec", "dept-qa", "independent_verifier", "Bağımsız Doğrulayıcı (IV)", ["independent_verification"], ["skill_iv"], "floor-sec", "room-iv-chamber", "st-room-iv-chamber-1", "RESTRICTED"),
        ]
        for aid, dep_id, role, dname, caps, skills, fid, rid, sid, vis in seed_agents:
            self.agents[aid] = {
                "agent_instance_id": aid,
                "department_id": dep_id,
                "role": role,
                "display_name": dname,
                "capabilities": sorted(caps),
                "allowed_skills": sorted(skills),
                "model_profile": "qwen2.5-coder:3b",
                "dec22a_admitted": True,
                "grant_active": True,
                "concurrent_run_limit": 1,
                "operational_state": "IDLE",
                "active_run_id": None,
                "last_workitem_id": None,
                "last_tokens": 0,
                "last_latency_ms": 0,
                "is_real_local_model": None,
                "visibility_scope": vis,
            }
            plc = {
                "placement_id": f"plc-init-{aid}",
                "world_id": self.world_id,
                "agent_instance_id": aid,
                "building_id": self.building_id,
                "floor_id": fid,
                "room_id": rid,
                "station_id": sid,
                "layout_revision": self.active_revision,
                "is_primary": True,
                "active": True,
                "valid_from_epoch": _now_epoch(),
                "valid_to_epoch": None,
            }
            self.placements[aid] = plc
            self.placement_history.append(deepcopy(plc))

        self._emit_outbox(
            floor_id="floor-0",
            event_type="layout.published",
            payload={"world_id": self.world_id, "revision": self.active_revision, "active_floors": 3},
        )

    def _seed_floor(
        self,
        floor_id: str,
        floor_index: int,
        name: str,
        template_id: str,
        lifecycle: str,
        visibility_scope: str,
    ) -> None:
        tpl = FLOOR_TEMPLATES[template_id]
        self.floors[floor_id] = {
            "floor_id": floor_id,
            "building_id": self.building_id,
            "world_id": self.world_id,
            "floor_index": floor_index,
            "name": name,
            "template_id": template_id,
            "lifecycle": lifecycle,
            "layout_revision": self.active_revision,
            "bounds_width": int(tpl["width"]),
            "bounds_height": int(tpl["height"]),
            "visibility_scope": visibility_scope,
            "portal_anchor": deepcopy(tpl["portal_anchor"]),
        }
        room_lc = "ACTIVE" if lifecycle == "ACTIVE" else ("PLANNED" if lifecycle == "PLANNED" else "DRAFT")
        for r in tpl["rooms"]:
            rid = str(r["room_id"])
            eff_lc = "RESERVED" if r["room_type"] == "RESERVE" else room_lc
            self.rooms[(floor_id, rid)] = {
                "room_id": rid,
                "floor_id": floor_id,
                "name": r["name"],
                "room_type": r["room_type"],
                "department_slug": r["department_slug"],
                "x": int(r["x"]),
                "y": int(r["y"]),
                "w": int(r["w"]),
                "h": int(r["h"]),
                "capacity": int(r["capacity"]),
                "lifecycle": eff_lc,
                "visibility_scope": visibility_scope,
            }
            for s_idx in range(min(2, int(r["capacity"]))):
                sid = f"st-{rid}-{s_idx + 1}"
                self.stations[(floor_id, sid)] = {
                    "station_id": sid,
                    "floor_id": floor_id,
                    "room_id": rid,
                    "anchor_x": int(r["x"]) + 1 + s_idx,
                    "anchor_y": int(r["y"]) + 1,
                    "station_type": "WORKSTATION" if r["room_type"] != "BRIEFING" else "BRIEFING_SEAT",
                    "capacity": 1,
                    "status": "AVAILABLE",
                }

    def build_navigation_graph(self) -> MultiFloorNavigationGraph:
        with self._lock:
            floor_defs = {
                fid: build_floor_graph_from_template(
                    floor_id=fid,
                    layout_revision=self.active_revision,
                    template_id=f["template_id"],
                    lifecycle=f["lifecycle"],
                    visibility_scope=f["visibility_scope"],
                )
                for fid, f in self.floors.items()
            }
            portal_defs = {
                pid: OfficeFloorPortal(
                    world_id=self.world_id,
                    layout_revision=self.active_revision,
                    portal_id=pid,
                    from_floor_id=p["from_floor_id"],
                    to_floor_id=p["to_floor_id"],
                    entry_node_id=p["entry_node_id"],
                    exit_node_id=p["exit_node_id"],
                    portal_type=p["portal_type"],
                    lifecycle=p["lifecycle"],
                    accessibility=p["accessibility"],
                )
                for pid, p in self.portals.items()
            }
            return MultiFloorNavigationGraph(
                world_id=self.world_id,
                layout_revision=self.active_revision,
                asset_license_verified=self.asset_license_verified,
                floors=floor_defs,
                floor_portals=portal_defs,
            )

    def _authorized_floor_ids(self, allowed_scopes: frozenset[str]) -> frozenset[str]:
        return frozenset(fid for fid, f in self.floors.items() if f["visibility_scope"] in allowed_scopes)

    def get_world_overview(self, *, allowed_scopes: frozenset[str] = frozenset({"PUBLIC"})) -> dict[str, Any]:
        """B-10.1 & B-08.4: Server-filtered world overview; zero leakage of restricted floors/agents."""
        with self._lock:
            auth_floors = [
                f for f in sorted(self.floors.values(), key=lambda x: x["floor_index"])
                if f["visibility_scope"] in allowed_scopes
            ]
            floor_summaries = []
            for f in auth_floors:
                fid = f["floor_id"]
                vis_agents = [
                    self.agents[aid]
                    for aid, plc in self.placements.items()
                    if plc["active"] and plc["floor_id"] == fid and self.agents[aid]["visibility_scope"] in allowed_scopes
                ]
                running_cnt = sum(1 for a in vis_agents if a["operational_state"] == "RUNNING")
                completed_cnt = sum(1 for a in vis_agents if a["operational_state"] == "COMPLETED")
                floor_rooms = [r for (rfid, _), r in self.rooms.items() if rfid == fid]
                floor_depts = sorted({r["department_slug"] for r in floor_rooms})
                floor_summaries.append({
                    **deepcopy(f),
                    "room_count": len(floor_rooms),
                    "department_slugs": floor_depts,
                    "visible_agent_count": len(vis_agents),
                    "running_agent_count": running_cnt,
                    "completed_agent_count": completed_cnt,
                })

            auth_floor_ids = {f["floor_id"] for f in auth_floors}
            vis_portals = [
                deepcopy(p) for p in self.portals.values()
                if p["from_floor_id"] in auth_floor_ids and p["to_floor_id"] in auth_floor_ids
            ]
            vis_agents_total = sum(f["visible_agent_count"] for f in floor_summaries)
            vis_outbox = [e for e in self.outbox if e["visibility_scope"] in allowed_scopes]
            return {
                "schema_version": "office.world.overview.v1",
                "tenant_id": self.tenant_id,
                "company_id": self.company_id,
                "environment_id": self.environment_id,
                "world_id": self.world_id,
                "building_id": self.building_id,
                "building_name": self.building_name,
                "active_revision": self.active_revision,
                "asset_bundle_version": self.asset_bundle_version,
                "asset_license_verified": self.asset_license_verified,
                "last_applied_seq": vis_outbox[-1]["seq"] if vis_outbox else 0,
                "floor_count": len(floor_summaries),
                "active_floor_count": sum(1 for f in floor_summaries if f["lifecycle"] == "ACTIVE"),
                "visible_agent_count": vis_agents_total,
                "departments": [deepcopy(d) for d in self.departments.values()],
                "floors": floor_summaries,
                "portals": vis_portals,
                "available_templates": [
                    {"template_id": k, "semver": v["semver"], "description": v["description"]}
                    for k, v in FLOOR_TEMPLATES.items()
                ],
                "server_time": _now_epoch(),
                "spend_allowed": False,
                "external_egress": False,
            }

    def get_floor_snapshot(
        self,
        *,
        floor_id: str,
        allowed_scopes: frozenset[str] = frozenset({"PUBLIC"}),
    ) -> dict[str, Any]:
        """B-09.3 & B-10.1 & B-AT-16: Lazy-loaded single-floor snapshot; unauthorized floor denied fail-closed."""
        with self._lock:
            f = self.floors.get(floor_id)
            if f is None or f["visibility_scope"] not in allowed_scopes:
                raise MultiFloorEngineError("FLOOR_NOT_FOUND_OR_UNAUTHORIZED", status_code=404)
            auth_ids = self._authorized_floor_ids(allowed_scopes)
            floor_rooms = [deepcopy(r) for (rfid, _), r in self.rooms.items() if rfid == floor_id]
            floor_stations = [deepcopy(s) for (sfid, _), s in self.stations.items() if sfid == floor_id]
            floor_portals = [
                deepcopy(p) for p in self.portals.values()
                if (p["from_floor_id"] == floor_id or p["to_floor_id"] == floor_id)
                and p["from_floor_id"] in auth_ids and p["to_floor_id"] in auth_ids
            ]
            floor_agents = []
            for aid, plc in self.placements.items():
                if not plc["active"] or plc["floor_id"] != floor_id:
                    continue
                ag = self.agents[aid]
                if ag["visibility_scope"] not in allowed_scopes:
                    continue
                st = self.stations.get((floor_id, plc["station_id"]))
                dept = self.departments.get(ag["department_id"], {})
                floor_agents.append({
                    **deepcopy(ag),
                    "department_name": dept.get("name", ag["department_id"]),
                    "department_color": dept.get("color_token", "#38bdf8"),
                    "placement_id": plc["placement_id"],
                    "floor_id": plc["floor_id"],
                    "room_id": plc["room_id"],
                    "station_id": plc["station_id"],
                    "anchor_x": st["anchor_x"] if st else 1,
                    "anchor_y": st["anchor_y"] if st else 1,
                    "connectivity_state": "FRESH",
                })
            vis_outbox = [e for e in self.outbox if e["visibility_scope"] in allowed_scopes]
            return {
                "schema_version": "office.floor.snapshot.v1",
                "tenant_id": self.tenant_id,
                "environment_id": self.environment_id,
                "world_id": self.world_id,
                "building_id": self.building_id,
                "floor": deepcopy(f),
                "layout_revision": self.active_revision,
                "snapshot_revision": f"{self.active_revision}:{len(self.outbox)}",
                "last_applied_seq": vis_outbox[-1]["seq"] if vis_outbox else 0,
                "asset_bundle_version": self.asset_bundle_version,
                "freshness": "FRESH",
                "rooms": floor_rooms,
                "stations": floor_stations,
                "portals": floor_portals,
                "agents": floor_agents,
                "server_time": _now_epoch(),
                "spend_allowed": False,
                "external_egress": False,
            }

    def get_outbox_events(
        self,
        *,
        since_seq: int = 0,
        floor_id: str | None = None,
        allowed_scopes: frozenset[str] = frozenset({"PUBLIC"}),
    ) -> dict[str, Any]:
        with self._lock:
            if since_seq > 0 and since_seq < self.outbox_retention_min_seq - 1:
                return {
                    "status": "RESYNC_REQUIRED",
                    "reason": "OUTBOX_RETENTION_GAP",
                    "active_revision": self.active_revision,
                    "retention_min_seq": self.outbox_retention_min_seq,
                    "events": [],
                }
            events = [
                deepcopy(e) for e in self.outbox
                if e["seq"] > since_seq
                and e["visibility_scope"] in allowed_scopes
                and (floor_id is None or e["floor_id"] in (None, floor_id))
            ][-100:]
            return {
                "status": "OK",
                "active_revision": self.active_revision,
                "last_seq": events[-1]["seq"] if events else since_seq,
                "events": events,
            }

    def search(
        self,
        *,
        query: str,
        allowed_scopes: frozenset[str] = frozenset({"PUBLIC"}),
    ) -> dict[str, Any]:
        """B-08.4 & B-AT-26: Server-side search with zero leakage of restricted entities."""
        with self._lock:
            q = query.strip().lower()
            auth_ids = self._authorized_floor_ids(allowed_scopes)
            matched_agents = []
            for aid, ag in self.agents.items():
                if ag["visibility_scope"] not in allowed_scopes:
                    continue
                plc = self.placements.get(aid)
                if plc and plc["floor_id"] not in auth_ids:
                    continue
                dept = self.departments.get(ag["department_id"], {})
                haystack = f"{aid} {ag['display_name']} {ag['role']} {dept.get('name', '')}".lower()
                if not q or q in haystack:
                    matched_agents.append({
                        "agent_instance_id": aid,
                        "display_name": ag["display_name"],
                        "role": ag["role"],
                        "department_id": ag["department_id"],
                        "department_name": dept.get("name", ag["department_id"]),
                        "floor_id": plc["floor_id"] if plc else None,
                        "room_id": plc["room_id"] if plc else None,
                        "station_id": plc["station_id"] if plc else None,
                        "operational_state": ag["operational_state"],
                    })
            matched_floors = [
                {"floor_id": f["floor_id"], "name": f["name"], "lifecycle": f["lifecycle"], "floor_index": f["floor_index"]}
                for f in self.floors.values()
                if f["visibility_scope"] in allowed_scopes
                and (not q or q in f["name"].lower() or q in f["floor_id"].lower() or q in f["template_id"].lower())
            ]
            return {
                "query": query,
                "agent_count": len(matched_agents),
                "floor_count": len(matched_floors),
                "agents": matched_agents,
                "floors": matched_floors,
            }

    def create_floor(
        self,
        *,
        floor_id: str,
        name: str,
        template_id: str,
        actor_principal_id: str = "human-editor",
        visibility_scope: str = "PUBLIC",
    ) -> dict[str, Any]:
        with self._lock:
            if not floor_id or not floor_id.strip():
                raise MultiFloorEngineError("INVALID_FLOOR_ID")
            if floor_id in self.floors:
                raise MultiFloorEngineError("FLOOR_ALREADY_EXISTS", status_code=409)
            if template_id not in FLOOR_TEMPLATES:
                raise MultiFloorEngineError(f"UNKNOWN_FLOOR_TEMPLATE:{template_id}")
            next_idx = max((int(f["floor_index"]) for f in self.floors.values()), default=-1) + 1
            self._seed_floor(floor_id, next_idx, name.strip() or f"Kat {next_idx}", template_id, "DRAFT", visibility_scope)
            # Register an inactive portal linking from floor-0 to the new draft floor
            pid = f"portal-lift-0-{floor_id}"
            self.portals[pid] = {
                "portal_id": pid,
                "world_id": self.world_id,
                "from_floor_id": "floor-0",
                "to_floor_id": floor_id,
                "portal_type": "ELEVATOR",
                "entry_node_id": "corridor-6-4",
                "exit_node_id": "corridor-6-4",
                "accessibility": "ADA_ACCESSIBLE",
                "lifecycle": "DRAFT",
                "layout_revision": self.active_revision,
            }
            seq = self._emit_outbox(
                floor_id=floor_id,
                event_type="floor.created",
                payload={"floor_id": floor_id, "template_id": template_id, "lifecycle": "DRAFT"},
                visibility_scope=visibility_scope,
            )
            self._write_audit(
                entity_type="OfficeFloor",
                entity_id=floor_id,
                action="CREATE_FLOOR",
                actor_principal_id=actor_principal_id,
                reason=f"template={template_id}",
            )
            return {
                "floor": deepcopy(self.floors[floor_id]),
                "portal_id": pid,
                "auto_agents_created": 0,
                "outbox_seq": seq,
            }

    def transition_floor(
        self,
        *,
        floor_id: str,
        target_state: str,
        base_revision: str,
        actor_principal_id: str,
        approver_principal_id: str | None = None,
        has_validation_pass: bool = True,
        asset_license_verified: bool = True,
        reason: str = "lifecycle_transition",
    ) -> dict[str, Any]:
        with self._lock:
            if base_revision != self.active_revision:
                raise MultiFloorEngineError(
                    f"REVISION_CONFLICT:expected={self.active_revision}:got={base_revision}",
                    status_code=409,
                    decision="CONFLICT",
                )
            f = self.floors.get(floor_id)
            if f is None:
                raise MultiFloorEngineError("FLOOR_NOT_FOUND", status_code=404)
            active_plc = sum(1 for p in self.placements.values() if p["active"] and p["floor_id"] == floor_id)
            validate_floor_lifecycle_transition(
                current_state=f["lifecycle"],
                target_state=target_state,
                has_validation_pass=has_validation_pass,
                approver_principal_id=approver_principal_id,
                asset_license_verified=asset_license_verified and self.asset_license_verified,
                active_placement_count=active_plc,
            )
            prev_state = f["lifecycle"]
            if target_state == "PUBLISHED":
                new_rev = f"rev-{len(self.revisions) + 1}"
                self.revisions.append({
                    "revision_id": new_rev,
                    "base_revision": self.active_revision,
                    "status": "PUBLISHED",
                    "geometry_hash": compute_geometry_hash({"world_id": self.world_id, "floor_id": floor_id, "rev": new_rev}),
                    "asset_bundle_version": self.asset_bundle_version,
                    "asset_license_verified": True,
                    "author_principal_id": actor_principal_id,
                    "approver_principal_id": approver_principal_id,
                    "audit_reason": reason,
                    "created_at_epoch": _now_epoch(),
                })
                self.active_revision = new_rev
                for fl in self.floors.values():
                    fl["layout_revision"] = new_rev
                for pt in self.portals.values():
                    pt["layout_revision"] = new_rev
            f["lifecycle"] = target_state
            if target_state == "ACTIVE":
                for (rfid, _), rm in self.rooms.items():
                    if rfid == floor_id and rm["room_type"] != "RESERVE":
                        rm["lifecycle"] = "ACTIVE"
                for pt in self.portals.values():
                    if pt["to_floor_id"] == floor_id or pt["from_floor_id"] == floor_id:
                        other = pt["from_floor_id"] if pt["to_floor_id"] == floor_id else pt["to_floor_id"]
                        if self.floors[other]["lifecycle"] == "ACTIVE":
                            pt["lifecycle"] = "ACTIVE"
            seq = self._emit_outbox(
                floor_id=floor_id,
                event_type=f"floor.{target_state.lower()}",
                payload={"floor_id": floor_id, "from_state": prev_state, "to_state": target_state, "layout_revision": self.active_revision},
                visibility_scope=f["visibility_scope"],
            )
            self._write_audit(
                entity_type="OfficeFloor",
                entity_id=floor_id,
                action=f"TRANSITION_{target_state}",
                actor_principal_id=actor_principal_id,
                approval_id=approver_principal_id,
                reason=reason,
            )
            return {
                "floor_id": floor_id,
                "from_state": prev_state,
                "to_state": target_state,
                "layout_revision": self.active_revision,
                "outbox_seq": seq,
            }

    def create_department(
        self,
        *,
        department_id: str,
        slug: str,
        name: str,
        color_token: str = "#38bdf8",
    ) -> dict[str, Any]:
        with self._lock:
            if department_id in self.departments or any(d["slug"] == slug for d in self.departments.values()):
                raise MultiFloorEngineError("DEPARTMENT_ALREADY_EXISTS", status_code=409)
            dep = {
                "department_id": department_id,
                "slug": slug,
                "name": name,
                "color_token": color_token,
                "lifecycle": "ACTIVE",
            }
            self.departments[department_id] = dep
            return {**dep, "auto_agents_created": 0, "auto_budget_granted": False}

    def create_agent(
        self,
        *,
        agent_instance_id: str,
        department_id: str,
        role: str,
        display_name: str,
        capabilities: list[str],
        allowed_skills: list[str],
        dec22a_admitted: bool,
        floor_id: str | None = None,
        room_id: str | None = None,
        station_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if not dec22a_admitted:
                raise MultiFloorEngineError("DEC22A_ADMISSION_REQUIRED_HOLD", status_code=403, decision="HOLD")
            if department_id not in self.departments:
                raise MultiFloorEngineError("DEPARTMENT_NOT_FOUND", status_code=404)
            if agent_instance_id in self.agents:
                raise MultiFloorEngineError("AGENT_ALREADY_EXISTS", status_code=409)
            self.agents[agent_instance_id] = {
                "agent_instance_id": agent_instance_id,
                "department_id": department_id,
                "role": role,
                "display_name": display_name,
                "capabilities": sorted(set(capabilities)),
                "allowed_skills": sorted(set(allowed_skills)),
                "model_profile": "qwen2.5-coder:3b",
                "dec22a_admitted": True,
                "grant_active": True,
                "concurrent_run_limit": 1,
                "operational_state": "IDLE",
                "active_run_id": None,
                "last_workitem_id": None,
                "last_tokens": 0,
                "last_latency_ms": 0,
                "is_real_local_model": None,
                "visibility_scope": "PUBLIC",
            }
            placement = None
            if floor_id and room_id and station_id:
                placement = self.move_agent_placement(
                    agent_instance_id=agent_instance_id,
                    target_floor_id=floor_id,
                    target_room_id=room_id,
                    target_station_id=station_id,
                    actor_principal_id="human-admin",
                    reason="initial_assignment",
                )
            return {"agent": deepcopy(self.agents[agent_instance_id]), "placement": placement}

    def move_agent_placement(
        self,
        *,
        agent_instance_id: str,
        target_floor_id: str,
        target_room_id: str,
        target_station_id: str,
        actor_principal_id: str = "human-admin",
        reason: str = "reassignment",
        allowed_scopes: frozenset[str] = frozenset({"PUBLIC"}),
    ) -> dict[str, Any]:
        """B-07 MoveAgentPlacement (B-AT-10, B-AT-13, B-AT-15, B-AT-17):
        Validates R05 cross-floor portal path, atomic station capacity, single-primary-placement invariant,
        and guarantees agent grants/run state are untouched.
        """
        with self._lock:
            ag = self.agents.get(agent_instance_id)
            if ag is None or ag["visibility_scope"] not in allowed_scopes:
                raise MultiFloorEngineError("AGENT_NOT_FOUND", status_code=404)
            target_floor = self.floors.get(target_floor_id)
            if target_floor is None or target_floor["visibility_scope"] not in allowed_scopes:
                raise MultiFloorEngineError("TARGET_FLOOR_NOT_FOUND_OR_UNAUTHORIZED", status_code=404)
            if target_floor["lifecycle"] != "ACTIVE":
                raise MultiFloorEngineError("TARGET_FLOOR_NOT_ACTIVE_DENY", status_code=409)
            st = self.stations.get((target_floor_id, target_station_id))
            if st is None or st["room_id"] != target_room_id:
                raise MultiFloorEngineError("TARGET_STATION_NOT_FOUND", status_code=404)

            occupied = sum(
                1 for aid, p in self.placements.items()
                if p["active"] and p["floor_id"] == target_floor_id
                and p["station_id"] == target_station_id and aid != agent_instance_id
            )
            if occupied >= int(st["capacity"]):
                raise MultiFloorEngineError("STATION_CAPACITY_FULL_CONFLICT", status_code=409, decision="CONFLICT")

            prior = self.placements.get(agent_instance_id)
            route_result = None
            if prior and prior["active"]:
                graph = self.build_navigation_graph()
                route_result = graph.find_route(
                    from_floor_id=prior["floor_id"],
                    from_node_id=f"node-{prior['room_id']}",
                    to_floor_id=target_floor_id,
                    to_node_id=f"node-{target_room_id}",
                    expected_layout_revision=self.active_revision,
                    authorized_floors=self._authorized_floor_ids(allowed_scopes),
                )
                if not route_result["routable"]:
                    raise MultiFloorEngineError("CROSS_FLOOR_PORTAL_UNREACHABLE_DENY", status_code=409)
                prior["active"] = False
                prior["valid_to_epoch"] = _now_epoch()

            new_plc = {
                "placement_id": f"plc-{agent_instance_id}-{target_floor_id}-{len(self.placement_history) + 1}",
                "world_id": self.world_id,
                "agent_instance_id": agent_instance_id,
                "building_id": self.building_id,
                "floor_id": target_floor_id,
                "room_id": target_room_id,
                "station_id": target_station_id,
                "layout_revision": self.active_revision,
                "is_primary": True,
                "active": True,
                "valid_from_epoch": _now_epoch(),
                "valid_to_epoch": None,
            }
            self.placements[agent_instance_id] = new_plc
            self.placement_history.append(deepcopy(new_plc))

            seq = self._emit_outbox(
                floor_id=target_floor_id,
                event_type="placement.changed",
                payload={
                    "agent_instance_id": agent_instance_id,
                    "from_floor_id": prior["floor_id"] if prior else None,
                    "to_floor_id": target_floor_id,
                    "room_id": target_room_id,
                    "station_id": target_station_id,
                    "portal_transitions": route_result["portal_transitions"] if route_result else [],
                },
                visibility_scope=target_floor["visibility_scope"],
            )
            self._write_audit(
                entity_type="OfficeAgentPlacement",
                entity_id=new_plc["placement_id"],
                action="MOVE_PLACEMENT" if prior else "ASSIGN_STATION",
                actor_principal_id=actor_principal_id,
                reason=reason,
            )
            return {
                "placement": deepcopy(new_plc),
                "from_floor_id": prior["floor_id"] if prior else None,
                "to_floor_id": target_floor_id,
                "route": route_result,
                "grants_mutated": False,
                "run_started": False,
                "outbox_seq": seq,
            }

    def compute_route(
        self,
        *,
        from_floor_id: str,
        from_node_id: str,
        to_floor_id: str,
        to_node_id: str,
        expected_layout_revision: str | None = None,
        allowed_scopes: frozenset[str] = frozenset({"PUBLIC"}),
    ) -> dict[str, Any]:
        with self._lock:
            graph = self.build_navigation_graph()
            rev = expected_layout_revision or self.active_revision
            return graph.find_route(
                from_floor_id=from_floor_id,
                from_node_id=from_node_id,
                to_floor_id=to_floor_id,
                to_node_id=to_node_id,
                expected_layout_revision=rev,
                authorized_floors=self._authorized_floor_ids(allowed_scopes),
            )

    def execute_agent_action(
        self,
        *,
        agent_instance_id: str,
        action: str,
        actor_principal_id: str,
        evidence_digest: str,
        reason: str,
        expected_layout_revision: str,
        allowed_scopes: frozenset[str] = frozenset({"PUBLIC"}),
    ) -> dict[str, Any]:
        """Faz 5 — Authorized APPROVE / REJECT / RETRY with Policy Engine & SHA-256 evidence verification."""
        from app.engines.office_engine.agent_action_policy import evaluate_agent_action_policy

        with self._lock:
            ag = self.agents.get(agent_instance_id)
            if ag is None or ag["visibility_scope"] not in allowed_scopes:
                raise MultiFloorEngineError("AGENT_NOT_FOUND", status_code=404)

            verdict = evaluate_agent_action_policy(
                agent_instance_id=agent_instance_id,
                action=action,
                current_state=str(ag.get("operational_state", "IDLE")),
                actor_principal_id=actor_principal_id,
                evidence_digest=evidence_digest,
                reason=reason,
                expected_layout_revision=expected_layout_revision,
                active_layout_revision=self.active_revision,
                expected_evidence_digest=ag.get("last_evidence_digest"),
            )

            ag["operational_state"] = verdict.next_state
            ag["last_decision_evidence_digest"] = verdict.decision_evidence_digest

            plc = self.placements.get(agent_instance_id)
            floor_id = plc["floor_id"] if plc and plc.get("active") else "floor-0"

            seq = self._emit_outbox(
                floor_id=floor_id,
                event_type=f"agent.action.{verdict.action.lower()}",
                payload={
                    "agent_instance_id": agent_instance_id,
                    "action": verdict.action,
                    "prior_state": verdict.prior_state,
                    "next_state": verdict.next_state,
                    "actor_principal_id": verdict.actor_principal_id,
                    "evidence_digest": verdict.evidence_digest,
                    "decision_evidence_digest": verdict.decision_evidence_digest,
                    "policy_rule_id": verdict.policy_rule_id,
                },
                visibility_scope=ag["visibility_scope"],
            )
            self._write_audit(
                entity_type="OfficeAgentAction",
                entity_id=agent_instance_id,
                action=f"AGENT_{verdict.action}",
                actor_principal_id=verdict.actor_principal_id,
                reason=f"{verdict.policy_rule_id}:{reason.strip()}",
            )
            return {
                "outcome": "ALLOWED",
                "policy_verdict": "ALLOW",
                "policy_rule_id": verdict.policy_rule_id,
                "agent_instance_id": agent_instance_id,
                "action": verdict.action,
                "prior_state": verdict.prior_state,
                "next_state": verdict.next_state,
                "actor_principal_id": verdict.actor_principal_id,
                "evidence_digest": verdict.evidence_digest,
                "decision_evidence_digest": verdict.decision_evidence_digest,
                "layout_revision": self.active_revision,
                "outbox_seq": seq,
                "spend_allowed": False,
                "external_egress": False,
            }

    def plan_dynamic_delegation(
        self,
        *,
        user_request: str,
        qa_reviewer_id: str,
        max_specialists: int = 3,
        autonomous_sizing: bool = False,
    ) -> tuple[list[tuple[str, str, tuple[str, ...], str]], dict[str, Any]]:
        """Dynamically select admitted specialists across ACTIVE floors for H01 -> Orchestrator -> Specialists -> QA."""
        req_low = user_request.lower()
        domain_rules: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
            ("engineering", ("kod", "code", "api", "backend", "frontend", "mühendis", "sistem", "mimari", "bug", "deploy", "app", "saas", "yazılım"), ("eng", "dev", "arch", "backend", "frontend", "fullstack", "python", "react")),
            ("compliance", ("güvenlik", "security", "uyum", "compliance", "politika", "policy", "denetim", "audit", "kvkk", "gdpr", "risk"), ("comp", "sec", "gov", "ciso", "appsec")),
            ("analysis", ("veri", "data", "analiz", "metrik", "kpi", "finans", "bütçe", "maliyet", "fiyat", "gelir", "roi"), ("anal", "data", "fin", "budget")),
            ("research", ("araştır", "research", "pazar", "market", "rakip", "trend", "keşif", "literatür", "akademik", "bilimsel"), ("research", "analyst", "academic")),
            ("report", ("pazarlama", "marketing", "büyüme", "growth", "kampanya", "seo", "reklam", "medya", "lansman", "satış", "sales", "müşteri", "destek", "support"), ("market", "growth", "paid", "sales", "support", "report", "exec")),
            ("report", ("ürün", "product", "tasarım", "design", "ui", "ux", "proje", "project", "yol haritası", "sprint", "plan", "strateji", "özet", "rapor"), ("prod", "design", "pm", "project", "special")),
            ("engineering", ("oyun", "game", "3d", "xr", "ar", "vr", "mekânsal", "spatial", "harita", "gis", "sağlık", "health", "klinik"), ("game", "spatial", "gis", "health")),
            ("qa_summary", ("kalite", "qa", "test", "doğrula", "kanıt", "evidence"), ("qa", "test", "verif")),
        ]

        with self._lock:
            active_floor_ids = {fid for fid, fl in self.floors.items() if fl.get("lifecycle") == "ACTIVE"}
            eligible: list[tuple[int, str, dict[str, Any], str]] = []
            orchestrator_id = "agent-orchestrator-0"
            verifier_id: str | None = None

            for aid, ag in self.agents.items():
                if aid == qa_reviewer_id:
                    continue
                if not ag.get("dec22a_admitted") or not ag.get("grant_active"):
                    continue
                plc = self.placements.get(aid)
                if not plc or not plc.get("active") or plc.get("floor_id") not in active_floor_ids:
                    continue
                role_low = f"{ag.get('role', '')} {ag.get('display_name', '')} {ag.get('department_id', '')}".lower()
                if aid == orchestrator_id or "orch" in role_low:
                    orchestrator_id = aid
                    continue
                if verifier_id is None and ("qa" in role_low or "comp" in role_low or "report" in role_low):
                    verifier_id = aid

                score = 1
                matched_kind = "research"
                for stage_kind, req_terms, role_terms in domain_rules:
                    role_match = any(rt in role_low for rt in role_terms)
                    if role_match:
                        matched_kind = stage_kind
                        hits = sum(1 for kw in req_terms if kw in req_low)
                        score += 2 + hits * 4
                        break
                eligible.append((score, aid, ag, matched_kind))

        eligible.sort(key=lambda item: (-item[0], item[1]))
        if autonomous_sizing:
            # Orchestrator autonomously picks every strongly matched department (4..12 specialists)
            strong_depts = {str(it[2].get("department_id", "")) for it in eligible if it[0] >= 7}
            effective_cap = max(4, min(12, max(len(strong_depts) + 2, 6))) if len(eligible) >= 6 else max_specialists
        else:
            effective_cap = max_specialists

        chosen: list[tuple[int, str, dict[str, Any], str]] = []
        seen_depts: set[str] = set()
        for item in eligible:
            if len(chosen) >= effective_cap:
                break
            dept = str(item[2].get("department_id", ""))
            if dept not in seen_depts or len(chosen) < 2:
                chosen.append(item)
                seen_depts.add(dept)
        if len(chosen) < effective_cap:
            chosen_set = {c[1] for c in chosen}
            for item in eligible:
                if len(chosen) >= effective_cap:
                    break
                if item[1] not in chosen_set:
                    chosen.append(item)
                    chosen_set.add(item[1])

        if not chosen:
            raise ExecutionCoordinatorError("NO_ELIGIBLE_ACTIVE_SPECIALISTS", decision="DENY")

        chosen_ids = {c[1] for c in chosen}
        if verifier_id is None or verifier_id in chosen_ids:
            fallback_verifiers = [item[1] for item in eligible if item[1] not in chosen_ids]
            verifier_id = fallback_verifiers[0] if fallback_verifiers else "agent-qa-0"
            if verifier_id in chosen_ids and len(chosen) > 1:
                chosen = [c for c in chosen if c[1] != verifier_id]

        task_specs: list[tuple[str, str, tuple[str, ...], str]] = [
            ("t1_orchestrate", orchestrator_id, (), "plan"),
        ]
        wave2_tids: list[str] = []
        delegated_nodes: list[dict[str, Any]] = []
        for idx, (score, aid, ag, stage_kind) in enumerate(chosen, start=1):
            tid = f"t2_dyn_{idx}_{stage_kind}"
            task_specs.append((tid, aid, ("t1_orchestrate",), stage_kind))
            wave2_tids.append(tid)
            delegated_nodes.append({
                "level": "L2_SPECIALIST",
                "agent_instance_id": aid,
                "display_name": ag.get("display_name", aid),
                "role": ag.get("role", "specialist"),
                "department_id": ag.get("department_id", ""),
                "stage_kind": stage_kind,
                "match_score": score,
                "reports_to": orchestrator_id,
            })

        if verifier_id and verifier_id != orchestrator_id and verifier_id not in {c[1] for c in chosen}:
            task_specs.append(("t3_verify", verifier_id, tuple(wave2_tids), "qa_summary"))

        delegation_tree = {
            "mode": "dynamic_delegation",
            "root_authority": "H01 (İnsan CEO)",
            "orchestrator_id": orchestrator_id,
            "delegated_specialists": delegated_nodes,
            "synthesis_verifier_id": verifier_id,
            "independent_sod_qa_id": qa_reviewer_id,
        }
        return task_specs, delegation_tree

    def execute_multi_agent_workflow(
        self,
        *,
        user_request: str,
        router: LocalModelGatewayRouter,
        model_name: str,
        blueprint: str = "multi_floor_company",
        qa_reviewer_id: str = "qa-independent-auditor",
        concurrent_run_quota: int = 3,
        total_budget_micro_usd: int = 40000,
        max_output_tokens_per_stage: int = 96,
        timeout_seconds: float = 60.0,
        workitem_id: str | None = None,
        revision_note: str | None = None,
        attachments_context: str | None = None,
    ) -> dict[str, Any]:
        """Execute a full multi-agent, multi-floor parallel-wave DAG workflow.

        Blueprints:
          - `core_4` (G0): Floor 0 core 4 agents (Orchestrator -> [Research || Engineer] -> QA synthesis + independent SoD QA).
          - `multi_floor_company` (G1): 6 agents across 3 ACTIVE floors (Floor 0 Orchestrator -> [Floor 0 Research ||
            Floor 1 Backend Engineer || Floor 1 Data Analyst] -> Floor 2 Executive Reporter -> Floor 2 Compliance Review)
            with exact R05 OfficeFloorPortal handoff routes and authoritative outbox events.
          - `dynamic_delegation`: H01 -> Lead Orchestrator dynamically picks best-fit admitted specialists across ACTIVE floors.
        """
        if not user_request or not user_request.strip():
            raise ExecutionCoordinatorError("WORKFLOW_USER_REQUEST_EMPTY", decision="DENY")
        if not qa_reviewer_id or not qa_reviewer_id.strip():
            raise ExecutionCoordinatorError("QA_REVIEWER_REQUIRED", decision="DENY")
        autonomous_quota = concurrent_run_quota == 0
        if not autonomous_quota and not 1 <= concurrent_run_quota <= 16:
            raise ExecutionCoordinatorError("CONCURRENT_RUN_QUOTA_INVALID", decision="DENY")
        if blueprint not in ("core_4", "multi_floor_company", "dynamic_delegation"):
            raise ExecutionCoordinatorError(f"UNKNOWN_WORKFLOW_BLUEPRINT:{blueprint}", decision="DENY")

        wi_id = workitem_id or f"wi-ma-{int(time.time() * 1000)}"
        delegation_tree: dict[str, Any]

        if blueprint == "dynamic_delegation":
            task_specs, delegation_tree = self.plan_dynamic_delegation(
                user_request=user_request,
                qa_reviewer_id=qa_reviewer_id,
                max_specialists=12 if autonomous_quota else max(3, min(14, concurrent_run_quota)),
                autonomous_sizing=autonomous_quota,
            )
            if autonomous_quota:
                concurrent_run_quota = max(4, min(12, len(delegation_tree.get("delegated_specialists", []))))
        elif blueprint == "core_4":
            if autonomous_quota:
                concurrent_run_quota = 4
            task_specs = [
                ("t1_plan", "agent-orchestrator-0", (), "plan"),
                ("t2_research", "agent-research-0", ("t1_plan",), "research"),
                ("t3_engineering", "agent-engineer-0", ("t1_plan",), "engineering"),
                ("t4_qa_summary", "agent-qa-0", ("t2_research", "t3_engineering"), "qa_summary"),
            ]
            delegation_tree = {
                "mode": "core_4",
                "root_authority": "H01 (İnsan CEO)",
                "orchestrator_id": "agent-orchestrator-0",
                "delegated_specialists": ["agent-research-0", "agent-engineer-0"],
                "synthesis_verifier_id": "agent-qa-0",
                "independent_sod_qa_id": qa_reviewer_id,
            }
        else:
            if autonomous_quota:
                concurrent_run_quota = 6
            task_specs = [
                ("t1_orchestrate", "agent-orchestrator-0", (), "plan"),
                ("t2_research_f0", "agent-research-0", ("t1_orchestrate",), "research"),
                ("t3_engineer_f1", "agent-backend-eng-1", ("t1_orchestrate",), "engineering"),
                ("t4_analyst_f1", "agent-analyst-1", ("t1_orchestrate",), "analysis"),
                ("t5_report_f2", "agent-reporter-2", ("t2_research_f0", "t3_engineer_f1", "t4_analyst_f1"), "report"),
                ("t6_compliance_f2", "agent-compliance-2", ("t5_report_f2",), "compliance"),
            ]
            delegation_tree = {
                "mode": "multi_floor_company",
                "root_authority": "H01 (İnsan CEO)",
                "orchestrator_id": "agent-orchestrator-0",
                "delegated_specialists": ["agent-research-0", "agent-backend-eng-1", "agent-analyst-1", "agent-reporter-2"],
                "synthesis_verifier_id": "agent-compliance-2",
                "independent_sod_qa_id": qa_reviewer_id,
            }

        producer_ids = {aid for _, aid, _, _ in task_specs}
        if qa_reviewer_id in producer_ids:
            raise ExecutionCoordinatorError("QA_SEPARATION_OF_DUTIES_DENY", decision="DENY")

        # Snapshot agent profiles, placements & navigation graph under lock
        with self._lock:
            graph = self.build_navigation_graph()
            graph.validate()
            profiles: dict[str, AgentProfile] = {}
            agent_locations: dict[str, dict[str, str]] = {}
            for _, aid, _, _ in task_specs:
                ag = self.agents.get(aid)
                plc = self.placements.get(aid)
                if ag is None or plc is None or not plc["active"]:
                    raise ExecutionCoordinatorError(f"AGENT_OR_PLACEMENT_MISSING:{aid}", decision="DENY")
                if not ag["dec22a_admitted"] or not ag["grant_active"]:
                    raise ExecutionCoordinatorError(f"AGENT_NOT_ADMITTED_OR_GRANT_REVOKED:{aid}", decision="DENY")
                profiles[aid] = AgentProfile(
                    agent_instance_id=aid,
                    tenant_id=self.tenant_id,
                    project_id=self.company_id,
                    role=ag["role"],
                    capabilities=frozenset(ag["capabilities"]),
                    grant_active=True,
                    allowed_skills=frozenset(ag["allowed_skills"]),
                )
                agent_locations[aid] = {
                    "floor_id": plc["floor_id"],
                    "room_id": plc["room_id"],
                    "station_id": plc["station_id"],
                    "department_id": ag["department_id"],
                    "display_name": ag["display_name"],
                }

        # Register strict DAG in AgentRunExecutionCoordinator
        nodes: list[DagTaskNode] = []
        spec_by_tid: dict[str, tuple[str, str, tuple[str, ...], str]] = {}
        for tid, aid, deps, stage_kind in task_specs:
            prof = profiles[aid]
            nodes.append(DagTaskNode(
                task_id=tid,
                workitem_id=wi_id,
                required_role=prof.role,
                required_capabilities=prof.capabilities,
                depends_on=deps,
                allowed_skills=prof.allowed_skills,
            ))
            spec_by_tid[tid] = (tid, aid, deps, stage_kind)

        coord = AgentRunExecutionCoordinator(tenant_id=self.tenant_id, project_id=self.company_id)
        validate_dag_acyclic({n.task_id: n for n in nodes})
        coord.register_dag(nodes)

        # Compute deterministic parallel execution waves from DAG dependencies
        remaining_tids = [t[0] for t in task_specs]
        completed_set: set[str] = set()
        waves: list[list[str]] = []
        while remaining_tids:
            ready = [tid for tid in remaining_tids if all(d in completed_set for d in spec_by_tid[tid][2])]
            if not ready:
                raise ExecutionCoordinatorError("DAG_WAVE_SCHEDULER_DEADLOCK", decision="HOLD")
            waves.append(ready)
            for tid in ready:
                remaining_tids.remove(tid)
                completed_set.add(tid)

        stage_outputs: dict[str, str] = {}
        stage_records: list[dict[str, Any]] = []
        portal_handoffs: list[dict[str, Any]] = []
        wave_summaries: list[dict[str, Any]] = []
        remaining_budget = total_budget_micro_usd
        budget_lock = threading.Lock()
        run_seq = 0

        for wave_idx, wave_tids in enumerate(waves, start=1):
            wave_tasks_info: list[tuple[str, str, str, str, str]] = []
            for tid in wave_tids:
                _, aid, deps, stage_kind = spec_by_tid[tid]
                run_seq += 1
                run_id = f"run-{wi_id}-{run_seq}-{tid}"
                prof = profiles[aid]
                coord.dispatch_run(run_id=run_id, task_id=tid, agent=prof, lease_fence=1)
                coord.start_run(run_id=run_id, lease_fence=1)

                # Compute cross-floor R05 portal handoff routes from predecessor agents
                for dep_tid in deps:
                    dep_aid = spec_by_tid[dep_tid][1]
                    loc_from = agent_locations[dep_aid]
                    loc_to = agent_locations[aid]
                    if loc_from["floor_id"] != loc_to["floor_id"]:
                        route = graph.find_route(
                            from_floor_id=loc_from["floor_id"],
                            from_node_id=f"node-{loc_from['room_id']}",
                            to_floor_id=loc_to["floor_id"],
                            to_node_id=f"node-{loc_to['room_id']}",
                            expected_layout_revision=self.active_revision,
                        )
                        handoff = {
                            "wave": wave_idx,
                            "from_task_id": dep_tid,
                            "to_task_id": tid,
                            "from_agent_id": dep_aid,
                            "to_agent_id": aid,
                            "from_floor_id": loc_from["floor_id"],
                            "to_floor_id": loc_to["floor_id"],
                            "routable": route["routable"],
                            "portal_transitions": route.get("portal_transitions", []),
                            "step_count": route.get("step_count", 0),
                        }
                        portal_handoffs.append(handoff)
                        with self._lock:
                            self._emit_outbox(
                                floor_id=loc_to["floor_id"],
                                event_type="portal.transit",
                                payload=handoff,
                            )

                # Mark authoritative RUNNING state + emit run.started outbox event (B-INV-02)
                with self._lock:
                    self.agents[aid]["operational_state"] = "RUNNING"
                    self.agents[aid]["active_run_id"] = run_id
                    self._emit_outbox(
                        floor_id=agent_locations[aid]["floor_id"],
                        event_type="run.started",
                        payload={"workitem_id": wi_id, "task_id": tid, "run_id": run_id, "agent_instance_id": aid, "wave": wave_idx},
                    )

                dep_context = "\n".join(f"[{d}]: {stage_outputs[d]}" for d in deps if d in stage_outputs)
                loc_info = agent_locations[aid]
                prompt = _build_stage_prompt(
                    stage_kind,
                    user_request.strip(),
                    dep_context,
                    agent_name=loc_info["display_name"],
                    department_id=loc_info["department_id"],
                    role=prof.role,
                    revision_note=revision_note,
                    attachments_context=attachments_context,
                )
                wave_tasks_info.append((tid, run_id, aid, stage_kind, prompt))

            # Execute tasks in this wave in parallel, bounded by concurrent_run_quota (GROW-11)
            max_workers = min(concurrent_run_quota, len(wave_tasks_info))

            def _invoke_one(item: tuple[str, str, str, str, str]) -> tuple[str, str, str, Any]:
                tid_i, run_id_i, aid_i, _, prompt_i = item
                with budget_lock:
                    avail = remaining_budget
                res_i = router.invoke_with_budget_and_fallback(
                    AdapterInvocationRequest(
                        tenant_id=self.tenant_id,
                        project_id=self.company_id,
                        workitem_id=wi_id,
                        task_id=tid_i,
                        prompt=prompt_i,
                        model_name=model_name,
                        max_output_tokens=max_output_tokens_per_stage,
                        max_budget_micro_usd=avail,
                        timeout_seconds=timeout_seconds,
                    )
                )
                return tid_i, run_id_i, aid_i, res_i

            wave_results: list[tuple[str, str, str, Any]] = []
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futs = {pool.submit(_invoke_one, item): item for item in wave_tasks_info}
                for fut in as_completed(futs):
                    tid_i, run_id_i, aid_i, _, _ = futs[fut]
                    try:
                        wave_results.append(fut.result())
                    except ModelAdapterError as exc:
                        coord.fail_run(run_id=run_id_i, lease_fence=1, reason_code=exc.code)
                        with self._lock:
                            self.agents[aid_i]["operational_state"] = "BLOCKED"
                            self.agents[aid_i]["active_run_id"] = None
                            self._emit_outbox(
                                floor_id=agent_locations[aid_i]["floor_id"],
                                event_type="run.blocked",
                                payload={"workitem_id": wi_id, "task_id": tid_i, "run_id": run_id_i, "reason": exc.code},
                            )
                        raise

            # Deterministically settle wave results in original wave order
            res_map = {r[0]: r for r in wave_results}
            for tid in wave_tids:
                _, run_id_i, aid_i, res = res_map[tid]
                remaining_budget -= res.estimated_cost_micro_usd
                stage_outputs[tid] = res.output_text
                completion = coord.complete_run(
                    run_id=run_id_i,
                    lease_fence=1,
                    workitem_id=wi_id,
                    result_payload={
                        "task_id": tid,
                        "output_text": res.output_text,
                        "provenance_digest": res.provenance_digest,
                    },
                )
                loc = agent_locations[aid_i]
                with self._lock:
                    self.agents[aid_i]["operational_state"] = "COMPLETED"
                    self.agents[aid_i]["active_run_id"] = None
                    self.agents[aid_i]["last_workitem_id"] = wi_id
                    self.agents[aid_i]["last_tokens"] = res.input_tokens + res.output_tokens
                    self.agents[aid_i]["last_latency_ms"] = res.latency_ms
                    self.agents[aid_i]["is_real_local_model"] = res.is_real_local_model
                    self._emit_outbox(
                        floor_id=loc["floor_id"],
                        event_type="run.completed",
                        payload={
                            "workitem_id": wi_id,
                            "task_id": tid,
                            "run_id": run_id_i,
                            "agent_instance_id": aid_i,
                            "floor_id": loc["floor_id"],
                            "tokens": res.input_tokens + res.output_tokens,
                            "is_real_local_model": res.is_real_local_model,
                        },
                    )
                stage_records.append({
                    "wave": wave_idx,
                    "task_id": tid,
                    "run_id": run_id_i,
                    "agent_instance_id": aid_i,
                    "display_name": loc["display_name"],
                    "role": profiles[aid_i].role,
                    "department_id": loc["department_id"],
                    "floor_id": loc["floor_id"],
                    "room_id": loc["room_id"],
                    "station_id": loc["station_id"],
                    "provider": res.provider.value,
                    "model_name": res.model_name,
                    "input_tokens": res.input_tokens,
                    "output_tokens": res.output_tokens,
                    "estimated_cost_micro_usd": res.estimated_cost_micro_usd,
                    "latency_ms": res.latency_ms,
                    "is_mock": res.is_mock,
                    "is_real_local_model": res.is_real_local_model,
                    "fallback_used": res.fallback_used,
                    "output_text": res.output_text,
                    "result_digest": completion["result_digest"],
                })

            wave_summaries.append({
                "wave": wave_idx,
                "parallel_tasks": len(wave_tids),
                "task_ids": list(wave_tids),
                "floors_involved": sorted({agent_locations[spec_by_tid[t][1]]["floor_id"] for t in wave_tids}),
            })

        total_cost = sum(s["estimated_cost_micro_usd"] for s in stage_records)
        total_tokens = sum(s["input_tokens"] + s["output_tokens"] for s in stage_records)
        all_real = all(s["is_real_local_model"] for s in stage_records)
        any_mock = any(s["is_mock"] for s in stage_records)
        floors_touched = sorted({s["floor_id"] for s in stage_records})
        departments_touched = sorted({s["department_id"] for s in stage_records})
        final_report_stage = next((s for s in reversed(stage_records) if s["role"] in ("reporter", "qa")), stage_records[-1])

        qa_verdict = {
            "reviewer_id": qa_reviewer_id,
            "separation_of_duties_verified": True,
            "stages_completed": len(stage_records),
            "expected_stages": len(task_specs),
            "non_empty_final_report": bool(final_report_stage["output_text"].strip()),
            "verdict": "PASS" if len(stage_records) == len(task_specs) and final_report_stage["output_text"].strip() else "FAIL",
            "iv_verified": False,  # B-AT-22: QA verdict alone never equals Independent Verifier VERIFIED
            "human_approval_required": True,
        }

        with self._lock:
            self._emit_outbox(
                floor_id="floor-0",
                event_type="verification.decided",
                payload={"workitem_id": wi_id, "qa_verdict": qa_verdict["verdict"], "iv_verified": False},
            )
            run_record = {
                "workitem_id": wi_id,
                "blueprint": blueprint,
                "user_request": user_request.strip(),
                "model_name": model_name,
                "layout_revision": self.active_revision,
                "concurrent_run_quota": concurrent_run_quota,
                "wave_count": len(wave_summaries),
                "waves": wave_summaries,
                "delegation_tree": delegation_tree,
                "floors_touched": floors_touched,
                "departments_touched": departments_touched,
                "cross_floor_handoff_count": len(portal_handoffs),
                "portal_handoffs": portal_handoffs,
                "stages": stage_records,
                "final_report": final_report_stage["output_text"],
                "qa_verdict": qa_verdict,
                "total_tokens": total_tokens,
                "total_estimated_cost_micro_usd": total_cost,
                "remaining_budget_micro_usd": remaining_budget,
                "all_real_local_model": all_real,
                "any_mock_used": any_mock,
                "spend_allowed": False,
                "external_egress": False,
                "coordinator_snapshot": coord.export_durable_state(),
            }
            self.workflow_runs.append(run_record)
            return deepcopy(run_record)


def _build_stage_prompt(
    stage_kind: str,
    user_request: str,
    dep_context: str,
    *,
    agent_name: str = "",
    department_id: str = "",
    role: str = "",
    revision_note: str | None = None,
    attachments_context: str | None = None,
) -> str:
    identity = f"{agent_name} ({role or stage_kind}, {department_id})" if agent_name else stage_kind
    rev_block = f"\nH01 Revizyon Notu (öncelikli dikkate al): {revision_note.strip()}" if revision_note and revision_note.strip() else ""
    att_block = (
        f"\nEkli Salt-Okunur Belgeler (yalnızca okuma/analiz):\n{attachments_context.strip()}"
        if attachments_context and attachments_context.strip()
        else ""
    )
    ctx_block = f"\nÖnceki Aşama Çıktıları:\n{dep_context}" if dep_context else ""
    lang_rule = "Yanıtı kısa, net ve yönetici odaklı Türkçe maddeler halinde yaz."
    rev_block = f"{rev_block}{att_block}"

    if stage_kind == "plan":
        return (
            f"Rol: {identity}. Baş Orkestratör olarak şu CEO direktifini 2-3 somut iş paketine ve sorumluluk sırasına böl: "
            f"{user_request}{rev_block}\n{lang_rule}"
        )
    if stage_kind == "research":
        return (
            f"Rol: {identity}. Araştırma Uzmanı olarak şu direktif için 2 somut pazar/alan bulgusu ve fırsat çıkar: "
            f"{user_request}{rev_block}{ctx_block}\n{lang_rule}"
        )
    if stage_kind == "engineering":
        return (
            f"Rol: {identity}. Sistem Mühendisi olarak 2 uygulanabilir teknik adım ve entegrasyon riskini belirt: "
            f"{user_request}{rev_block}{ctx_block}\n{lang_rule}"
        )
    if stage_kind == "analysis":
        return (
            f"Rol: {identity}. Veri & Finans Analisti olarak 2 ölçülebilir KPI, maliyet veya darboğaz riski çıkar: "
            f"{user_request}{rev_block}{ctx_block}\n{lang_rule}"
        )
    if stage_kind == "report":
        return (
            f"Rol: {identity}. Yönetici Raporlayıcı olarak önceki çıktıları birleştirip H01 CEO için net bir karar özeti ve aksiyon listesi yaz."
            f"{rev_block}{ctx_block}\n{lang_rule}"
        )
    if stage_kind == "compliance":
        return (
            f"Rol: {identity}. Yönetişim & Uyum Denetçisi olarak güvenlik, yetki (H01) ve uyum açısından 2 kritik kontrol noktasını doğrula."
            f"{rev_block}{ctx_block}\n{lang_rule}"
        )
    return (
        f"Rol: {identity}. Bağımsız QA Kanıt İnceleyicisi olarak kapsam tamlığını, tutarlılığı ve H01 onayına hazır olup olmadığını 2 kısa maddede değerlendir."
        f"{rev_block}{ctx_block}\n{lang_rule}"
    )
