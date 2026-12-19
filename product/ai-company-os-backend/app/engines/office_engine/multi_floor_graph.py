"""R05 & DEC-28B Multi-Floor Office Engine Graph, Portal Routing & Lifecycle State Machine.

Implements the normative architecture contracts from DESIGN_MASTER (R05 & DEC-28B B-03..B-08):
  - Exact composite scope keys `(floor_id, layout_revision, node_id)` — REC148-O01.
  - Directed PathEdge with obstacle collision checks & DoorPortal one-way/closed rejection — REC148-O02, B-AT-18.
  - Revision pin enforcement on route frames — REC148-O03.
  - Unauthorized floor / missing asset license fail-closed HOLD — REC148-O04, B-AT-27.
  - OfficeFloorPortal cross-floor transitions rejecting non-ACTIVE floors/portals — B-08.1, B-AT-17.
  - Strict Floor/Room/Department lifecycle state machines (no VALIDATING -> PUBLISHED skip) — B-06.1..3, B-AT-08.
  - Versioned FloorTemplateVersion catalog (B-03.1 / B-05.2).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import heapq
import json
from typing import Any


class MultiFloorEngineError(ValueError):
    """Deterministic fail-closed denial or hold in R05/DEC-28B Office Engine."""

    def __init__(self, code: str, *, status_code: int = 400, decision: str = "DENY") -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code
        self.decision = decision


# B-06.1 Floor Lifecycle: PLANNED -> DRAFT -> VALIDATING -> APPROVAL_PENDING -> PUBLISHED -> ACTIVE -> DRAINING -> ARCHIVED
FLOOR_LIFECYCLE_ORDER: tuple[str, ...] = (
    "PLANNED",
    "DRAFT",
    "VALIDATING",
    "APPROVAL_PENDING",
    "PUBLISHED",
    "ACTIVE",
    "DRAINING",
    "ARCHIVED",
)

FLOOR_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "PLANNED": frozenset({"DRAFT", "ARCHIVED"}),
    "DRAFT": frozenset({"VALIDATING", "ARCHIVED"}),
    "VALIDATING": frozenset({"APPROVAL_PENDING", "DRAFT"}),  # Direct VALIDATING -> PUBLISHED forbidden!
    "APPROVAL_PENDING": frozenset({"PUBLISHED", "DRAFT"}),
    "PUBLISHED": frozenset({"ACTIVE", "DRAINING", "ARCHIVED"}),
    "ACTIVE": frozenset({"DRAINING"}),
    "DRAINING": frozenset({"ARCHIVED", "ACTIVE"}),
    "ARCHIVED": frozenset(),
}

# B-06.2 Room Lifecycle
ROOM_LIFECYCLE_STATES: frozenset[str] = frozenset({
    "PLANNED",
    "DRAFT",
    "PUBLISHED",
    "ACTIVE",
    "RESERVED",
    "MAINTENANCE",
    "DRAINING",
    "ARCHIVED",
})

# B-06.3 Department Lifecycle
DEPARTMENT_LIFECYCLE_STATES: frozenset[str] = frozenset({
    "PROPOSED",
    "APPROVAL_PENDING",
    "ACTIVE",
    "SUSPENDED",
    "ARCHIVED",
})

# B-03.1 Floor Template Catalog (versioned blueprints — never auto-open floors or spawn agents)
FLOOR_TEMPLATES: dict[str, dict[str, Any]] = {
    "CORE_OPERATIONS": {
        "template_id": "CORE_OPERATIONS",
        "semver": "1.0.0",
        "schema_version": "floor.template.v1",
        "width": 12,
        "height": 8,
        "description": "İlk dört çekirdek ajan (Orchestrator, Research, Engineer, QA), merkezi Briefing ve Rezerv alanı.",
        "rooms": [
            {"room_id": "room-research", "name": "Research Lab", "room_type": "WORK", "x": 0, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "research"},
            {"room_id": "room-briefing", "name": "Briefing / Giriş", "room_type": "BRIEFING", "x": 4, "y": 0, "w": 4, "h": 3, "capacity": 8, "department_slug": "core"},
            {"room_id": "room-engineer", "name": "Engineering Studio", "room_type": "WORK", "x": 8, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "engineering"},
            {"room_id": "room-reserve", "name": "Rezerv Alan", "room_type": "RESERVE", "x": 0, "y": 5, "w": 4, "h": 3, "capacity": 2, "department_slug": "core"},
            {"room_id": "room-orchestrator", "name": "Orchestrator Hub", "room_type": "COMMAND", "x": 4, "y": 5, "w": 4, "h": 3, "capacity": 2, "department_slug": "orchestration"},
            {"room_id": "room-qa", "name": "QA & Evidence", "room_type": "VERIFICATION", "x": 8, "y": 5, "w": 4, "h": 3, "capacity": 4, "department_slug": "qa"},
        ],
        "portal_anchor": {"x": 6, "y": 4},
        "license_provenance": "AI-Company-OS-Original-Commercial-Clean-v1",
    },
    "ENGINEERING_HUB": {
        "template_id": "ENGINEERING_HUB",
        "semver": "1.0.0",
        "schema_version": "floor.template.v1",
        "width": 12,
        "height": 8,
        "description": "Geliştirme, API, otomasyon, kod inceleme ve ortak test istasyonları.",
        "rooms": [
            {"room_id": "room-backend", "name": "Backend Systems", "room_type": "WORK", "x": 0, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "engineering"},
            {"room_id": "room-frontend", "name": "Frontend & UI Studio", "room_type": "WORK", "x": 4, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "engineering"},
            {"room_id": "room-devops", "name": "Platform & Automation", "room_type": "WORK", "x": 8, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "engineering"},
            {"room_id": "room-test-lab", "name": "Integration Test Lab", "room_type": "VERIFICATION", "x": 0, "y": 5, "w": 6, "h": 3, "capacity": 4, "department_slug": "qa"},
            {"room_id": "room-arch-review", "name": "Architecture Review", "room_type": "MEETING", "x": 6, "y": 5, "w": 6, "h": 3, "capacity": 4, "department_slug": "engineering"},
        ],
        "portal_anchor": {"x": 6, "y": 4},
        "license_provenance": "AI-Company-OS-Original-Commercial-Clean-v1",
    },
    "RESEARCH_PRODUCT": {
        "template_id": "RESEARCH_PRODUCT",
        "semver": "1.0.0",
        "schema_version": "floor.template.v1",
        "width": 12,
        "height": 8,
        "description": "Araştırma, pazar analizi, ürün tanımı ve raporlama birimleri.",
        "rooms": [
            {"room_id": "room-market-res", "name": "Market Intelligence", "room_type": "WORK", "x": 0, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "research"},
            {"room_id": "room-data-ana", "name": "Data Analytics", "room_type": "WORK", "x": 4, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "analytics"},
            {"room_id": "room-product", "name": "Product Strategy", "room_type": "WORK", "x": 8, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "product"},
            {"room_id": "room-reporting", "name": "Executive Reporting", "room_type": "WORK", "x": 0, "y": 5, "w": 6, "h": 3, "capacity": 4, "department_slug": "reporting"},
            {"room_id": "room-synthesis", "name": "Synthesis Room", "room_type": "MEETING", "x": 6, "y": 5, "w": 6, "h": 3, "capacity": 4, "department_slug": "research"},
        ],
        "portal_anchor": {"x": 6, "y": 4},
        "license_provenance": "AI-Company-OS-Original-Commercial-Clean-v1",
    },
    "BUSINESS_OPERATIONS": {
        "template_id": "BUSINESS_OPERATIONS",
        "semver": "1.0.0",
        "schema_version": "floor.template.v1",
        "width": 12,
        "height": 8,
        "description": "Satış, pazarlama, müşteri desteği, finans ve uyum operasyonları.",
        "rooms": [
            {"room_id": "room-finance", "name": "Finance & Billing", "room_type": "WORK", "x": 0, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "finance"},
            {"room_id": "room-sales", "name": "Sales & Growth", "room_type": "WORK", "x": 4, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "sales"},
            {"room_id": "room-support", "name": "Customer Operations", "room_type": "WORK", "x": 8, "y": 0, "w": 4, "h": 3, "capacity": 4, "department_slug": "support"},
            {"room_id": "room-exec-brief", "name": "Executive Briefing", "room_type": "BRIEFING", "x": 0, "y": 5, "w": 6, "h": 3, "capacity": 6, "department_slug": "reporting"},
            {"room_id": "room-governance", "name": "Governance & Compliance", "room_type": "VERIFICATION", "x": 6, "y": 5, "w": 6, "h": 3, "capacity": 4, "department_slug": "security"},
        ],
        "portal_anchor": {"x": 6, "y": 4},
        "license_provenance": "AI-Company-OS-Original-Commercial-Clean-v1",
    },
    "SECURITY_COMPLIANCE": {
        "template_id": "SECURITY_COMPLIANCE",
        "semver": "1.0.0",
        "schema_version": "floor.template.v1",
        "width": 12,
        "height": 8,
        "description": "Bağımsız güvenlik, denetim ve onay inceleme katı (görsel tema yetki vermez).",
        "rooms": [
            {"room_id": "room-sec-audit", "name": "Security Audit Vault", "room_type": "VERIFICATION", "x": 0, "y": 0, "w": 6, "h": 3, "capacity": 4, "department_slug": "security"},
            {"room_id": "room-iv-chamber", "name": "Independent Verifier", "room_type": "VERIFICATION", "x": 6, "y": 0, "w": 6, "h": 3, "capacity": 4, "department_slug": "qa"},
            {"room_id": "room-policy-review", "name": "Policy Review Room", "room_type": "MEETING", "x": 0, "y": 5, "w": 12, "h": 3, "capacity": 6, "department_slug": "security"},
        ],
        "portal_anchor": {"x": 6, "y": 4},
        "license_provenance": "AI-Company-OS-Original-Commercial-Clean-v1",
    },
    "SPECIALIZED_LABS": {
        "template_id": "SPECIALIZED_LABS",
        "semver": "1.0.0",
        "schema_version": "floor.template.v1",
        "width": 12,
        "height": 8,
        "description": "Özel dikey laboratuvarlar (lisans ve mevzuat kapısına tabi).",
        "rooms": [
            {"room_id": "room-lab-alpha", "name": "Specialized Lab A", "room_type": "WORK", "x": 0, "y": 0, "w": 6, "h": 3, "capacity": 4, "department_slug": "specialized"},
            {"room_id": "room-lab-beta", "name": "Specialized Lab B", "room_type": "WORK", "x": 6, "y": 0, "w": 6, "h": 3, "capacity": 4, "department_slug": "specialized"},
            {"room_id": "room-lab-qa", "name": "Lab Validation", "room_type": "VERIFICATION", "x": 0, "y": 5, "w": 12, "h": 3, "capacity": 4, "department_slug": "qa"},
        ],
        "portal_anchor": {"x": 6, "y": 4},
        "license_provenance": "AI-Company-OS-Original-Commercial-Clean-v1",
    },
    "CUSTOM": {
        "template_id": "CUSTOM",
        "semver": "1.0.0",
        "schema_version": "floor.template.v1",
        "width": 12,
        "height": 8,
        "description": "Müşteri özel yerleşim şablonu.",
        "rooms": [
            {"room_id": "room-custom-1", "name": "Custom Workspace 1", "room_type": "WORK", "x": 0, "y": 0, "w": 6, "h": 3, "capacity": 4, "department_slug": "core"},
            {"room_id": "room-custom-2", "name": "Custom Workspace 2", "room_type": "WORK", "x": 6, "y": 0, "w": 6, "h": 3, "capacity": 4, "department_slug": "core"},
            {"room_id": "room-custom-hub", "name": "Custom Hub", "room_type": "MEETING", "x": 0, "y": 5, "w": 12, "h": 3, "capacity": 6, "department_slug": "core"},
        ],
        "portal_anchor": {"x": 6, "y": 4},
        "license_provenance": "AI-Company-OS-Original-Commercial-Clean-v1",
    },
}


def compute_geometry_hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def validate_floor_lifecycle_transition(
    *,
    current_state: str,
    target_state: str,
    has_validation_pass: bool = False,
    approver_principal_id: str | None = None,
    asset_license_verified: bool = True,
    active_placement_count: int = 0,
) -> dict[str, Any]:
    """B-06.1 & B-AT-08/24/27: Strict floor lifecycle transition guard."""
    if current_state not in FLOOR_ALLOWED_TRANSITIONS:
        raise MultiFloorEngineError(f"UNKNOWN_FLOOR_STATE:{current_state}")
    if target_state not in FLOOR_ALLOWED_TRANSITIONS:
        raise MultiFloorEngineError(f"UNKNOWN_TARGET_FLOOR_STATE:{target_state}")
    if current_state == "VALIDATING" and target_state == "PUBLISHED":
        raise MultiFloorEngineError("FLOOR_LIFECYCLE_SKIP_DENY:VALIDATING_TO_PUBLISHED_FORBIDDEN")
    if target_state not in FLOOR_ALLOWED_TRANSITIONS[current_state]:
        raise MultiFloorEngineError(f"FLOOR_INVALID_TRANSITION:{current_state}->{target_state}")

    if target_state == "APPROVAL_PENDING" and not has_validation_pass:
        raise MultiFloorEngineError("FLOOR_VALIDATION_REQUIRED_BEFORE_APPROVAL")
    if target_state == "PUBLISHED":
        if not asset_license_verified:
            raise MultiFloorEngineError("ASSET_LICENSE_HOLD:UNVERIFIED_ASSET_BUNDLE", status_code=403, decision="HOLD")
        if not approver_principal_id or not approver_principal_id.strip():
            raise MultiFloorEngineError("FLOOR_APPROVAL_REQUIRED_FOR_PUBLISH", status_code=403)
    if target_state == "ARCHIVED" and active_placement_count > 0:
        raise MultiFloorEngineError("ACTIVE_PLACEMENTS_REQUIRE_REASSIGN_BEFORE_ARCHIVE", status_code=409)

    return {
        "from_state": current_state,
        "to_state": target_state,
        "allowed": True,
    }


@dataclass(frozen=True)
class PathNode:
    floor_id: str
    layout_revision: str
    node_id: str
    x: int
    y: int
    room_id: str | None = None
    walkable: bool = True
    obstacle: bool = False

    @property
    def scoped_key(self) -> tuple[str, str, str]:
        return (self.floor_id, self.layout_revision, self.node_id)


@dataclass(frozen=True)
class PathEdge:
    floor_id: str
    layout_revision: str
    edge_id: str
    from_node_id: str
    to_node_id: str
    bidirectional: bool = False  # R05: default reverse is NOT allowed unless explicitly bidirectional
    cost: float = 1.0
    clearance: int = 1
    blocked_by_obstacle: bool = False


@dataclass(frozen=True)
class DoorPortal:
    floor_id: str
    layout_revision: str
    door_id: str
    from_room_id: str
    to_room_id: str
    from_node_id: str
    to_node_id: str
    direction: str = "BIDIRECTIONAL"  # BIDIRECTIONAL | FORWARD_ONLY
    open_state: bool = True
    clearance: int = 1


@dataclass(frozen=True)
class OfficeFloorPortal:
    world_id: str
    layout_revision: str
    portal_id: str
    from_floor_id: str
    to_floor_id: str
    entry_node_id: str
    exit_node_id: str
    portal_type: str = "ELEVATOR"  # ELEVATOR | STAIRS | BRIDGE
    lifecycle: str = "ACTIVE"
    accessibility: str = "ADA_ACCESSIBLE"
    bidirectional: bool = True
    cost: float = 3.0


@dataclass(frozen=True)
class FloorGraphDefinition:
    floor_id: str
    layout_revision: str
    lifecycle: str
    width: int
    height: int
    nodes: tuple[PathNode, ...]
    edges: tuple[PathEdge, ...]
    doors: tuple[DoorPortal, ...] = ()
    visibility_scope: str = "PUBLIC"


@dataclass
class MultiFloorNavigationGraph:
    """R05 Multi-Floor Office Engine Navigation & Validation Graph."""

    world_id: str
    layout_revision: str
    asset_license_verified: bool = True
    floors: dict[str, FloorGraphDefinition] = field(default_factory=dict)
    floor_portals: dict[str, OfficeFloorPortal] = field(default_factory=dict)

    def validate(self) -> dict[str, Any]:
        """Validate all floors, node scope uniqueness, edge obstacles, door clearance & cross-floor portals."""
        if not self.asset_license_verified:
            raise MultiFloorEngineError("ASSET_LICENSE_HOLD", status_code=403, decision="HOLD")
        if not self.world_id or not self.layout_revision:
            raise MultiFloorEngineError("LAYOUT_UNAVAILABLE:WORLD_OR_REVISION_MISSING")
        if not self.floors:
            raise MultiFloorEngineError("LAYOUT_UNAVAILABLE:NO_FLOORS")

        node_index: dict[tuple[str, str, str], PathNode] = {}
        for fid, fdef in self.floors.items():
            if fdef.floor_id != fid or fdef.layout_revision != self.layout_revision:
                raise MultiFloorEngineError(f"FLOOR_REVISION_SCOPE_MISMATCH:{fid}")
            if fdef.width < 1 or fdef.height < 1:
                raise MultiFloorEngineError(f"FLOOR_BOUNDS_INVALID:{fid}")
            for n in fdef.nodes:
                if n.floor_id != fid or n.layout_revision != self.layout_revision:
                    raise MultiFloorEngineError(f"NODE_SCOPE_MISMATCH:{n.node_id}")
                if not (0 <= n.x < fdef.width and 0 <= n.y < fdef.height):
                    raise MultiFloorEngineError(f"NODE_OUT_OF_BOUNDS:{fid}:{n.node_id}")
                if n.scoped_key in node_index:
                    raise MultiFloorEngineError(f"NODE_DUPLICATE_ID:{fid}:{n.node_id}")
                node_index[n.scoped_key] = n

            for e in fdef.edges:
                if e.floor_id != fid or e.layout_revision != self.layout_revision:
                    raise MultiFloorEngineError(f"EDGE_SCOPE_MISMATCH:{e.edge_id}")
                if e.cost <= 0:
                    raise MultiFloorEngineError(f"EDGE_COST_INVALID:{e.edge_id}")
                k1 = (fid, self.layout_revision, e.from_node_id)
                k2 = (fid, self.layout_revision, e.to_node_id)
                if k1 not in node_index or k2 not in node_index:
                    raise MultiFloorEngineError(f"EDGE_ENDPOINT_MISSING:{e.edge_id}")

            for d in fdef.doors:
                if d.floor_id != fid or d.layout_revision != self.layout_revision:
                    raise MultiFloorEngineError(f"DOOR_SCOPE_MISMATCH:{d.door_id}")
                if d.direction not in ("BIDIRECTIONAL", "FORWARD_ONLY"):
                    raise MultiFloorEngineError(f"DOOR_DIRECTION_INVALID:{d.door_id}")
                k1 = (fid, self.layout_revision, d.from_node_id)
                k2 = (fid, self.layout_revision, d.to_node_id)
                if k1 not in node_index or k2 not in node_index:
                    raise MultiFloorEngineError(f"DOOR_ENDPOINT_MISSING:{d.door_id}")

        for pid, portal in self.floor_portals.items():
            if portal.portal_id != pid or portal.world_id != self.world_id:
                raise MultiFloorEngineError(f"PORTAL_WORLD_SCOPE_MISMATCH:{pid}")
            if portal.layout_revision != self.layout_revision:
                raise MultiFloorEngineError(f"PORTAL_REVISION_MISMATCH:{pid}")
            if portal.from_floor_id == portal.to_floor_id:
                raise MultiFloorEngineError(f"PORTAL_SAME_FLOOR_DENY:{pid}")
            if portal.from_floor_id not in self.floors or portal.to_floor_id not in self.floors:
                raise MultiFloorEngineError(f"PORTAL_FLOOR_MISSING:{pid}")
            k_entry = (portal.from_floor_id, self.layout_revision, portal.entry_node_id)
            k_exit = (portal.to_floor_id, self.layout_revision, portal.exit_node_id)
            if k_entry not in node_index or k_exit not in node_index:
                raise MultiFloorEngineError(f"PORTAL_NODE_ENDPOINT_MISSING:{pid}")
            if not node_index[k_entry].walkable or node_index[k_entry].obstacle:
                raise MultiFloorEngineError(f"PORTAL_ENTRY_NOT_WALKABLE:{pid}")
            if not node_index[k_exit].walkable or node_index[k_exit].obstacle:
                raise MultiFloorEngineError(f"PORTAL_EXIT_NOT_WALKABLE:{pid}")

        return {
            "valid": True,
            "world_id": self.world_id,
            "layout_revision": self.layout_revision,
            "floor_count": len(self.floors),
            "node_count": len(node_index),
            "portal_count": len(self.floor_portals),
        }

    def find_route(
        self,
        *,
        from_floor_id: str,
        from_node_id: str,
        to_floor_id: str,
        to_node_id: str,
        expected_layout_revision: str,
        authorized_floors: frozenset[str] | None = None,
    ) -> dict[str, Any]:
        """Compute deterministic shortest path (A*/Dijkstra) across intra-floor edges, DoorPortals & OfficeFloorPortals.

        Enforces REC148-O01..O04 and B-AT-16..18:
          - Revision mismatch -> REVISION_DRIFT_RESYNC_REQUIRED (stop animation, resync).
          - Unauthorized floor -> UNAUTHORIZED_FLOOR_DENY (zero leakage).
          - Non-ACTIVE floor/portal -> ROUTE_BLOCKED_INACTIVE_FLOOR.
          - One-way door reverse / closed door / obstacle -> NO_SAFE_ROUTE (fallback).
        """
        if not self.asset_license_verified:
            raise MultiFloorEngineError("ASSET_LICENSE_HOLD", status_code=403, decision="HOLD")
        if expected_layout_revision != self.layout_revision:
            raise MultiFloorEngineError("REVISION_DRIFT_RESYNC_REQUIRED", status_code=409, decision="HOLD")

        if authorized_floors is not None:
            if from_floor_id not in authorized_floors or to_floor_id not in authorized_floors:
                raise MultiFloorEngineError("UNAUTHORIZED_FLOOR_DENY", status_code=403, decision="DENY")

        if from_floor_id not in self.floors or to_floor_id not in self.floors:
            raise MultiFloorEngineError("FLOOR_NOT_FOUND", status_code=404)

        if self.floors[from_floor_id].lifecycle != "ACTIVE" or self.floors[to_floor_id].lifecycle != "ACTIVE":
            raise MultiFloorEngineError("ROUTE_BLOCKED_INACTIVE_FLOOR", status_code=409, decision="HOLD")

        # Build exact scoped node map and adjacency list over ACTIVE & authorized floors only
        nodes: dict[tuple[str, str], PathNode] = {}
        adj: dict[tuple[str, str], list[tuple[tuple[str, str], float, dict[str, Any]]]] = {}

        for fid, fdef in self.floors.items():
            if fdef.lifecycle != "ACTIVE":
                continue
            if authorized_floors is not None and fid not in authorized_floors:
                continue
            for n in fdef.nodes:
                if n.walkable and not n.obstacle:
                    nodes[(fid, n.node_id)] = n
                    adj.setdefault((fid, n.node_id), [])

        start = (from_floor_id, from_node_id)
        goal = (to_floor_id, to_node_id)
        if start not in nodes:
            raise MultiFloorEngineError(f"START_NODE_UNREACHABLE:{from_floor_id}:{from_node_id}", status_code=400)
        if goal not in nodes:
            raise MultiFloorEngineError(f"GOAL_NODE_UNREACHABLE:{to_floor_id}:{to_node_id}", status_code=400)

        for fid, fdef in self.floors.items():
            if fdef.lifecycle != "ACTIVE":
                continue
            if authorized_floors is not None and fid not in authorized_floors:
                continue
            for e in fdef.edges:
                if e.blocked_by_obstacle or e.clearance < 1:
                    continue
                u = (fid, e.from_node_id)
                v = (fid, e.to_node_id)
                if u in nodes and v in nodes:
                    adj[u].append((v, e.cost, {"kind": "EDGE", "edge_id": e.edge_id, "floor_id": fid}))
                    if e.bidirectional:
                        adj[v].append((u, e.cost, {"kind": "EDGE", "edge_id": e.edge_id, "floor_id": fid}))
            for d in fdef.doors:
                if not d.open_state or d.clearance < 1:
                    continue
                u = (fid, d.from_node_id)
                v = (fid, d.to_node_id)
                if u in nodes and v in nodes:
                    adj[u].append((v, 1.0, {"kind": "DOOR", "door_id": d.door_id, "floor_id": fid}))
                    if d.direction == "BIDIRECTIONAL":
                        adj[v].append((u, 1.0, {"kind": "DOOR", "door_id": d.door_id, "floor_id": fid}))

        for portal in self.floor_portals.values():
            if portal.lifecycle != "ACTIVE":
                continue
            u = (portal.from_floor_id, portal.entry_node_id)
            v = (portal.to_floor_id, portal.exit_node_id)
            if u in nodes and v in nodes:
                adj[u].append((
                    v,
                    portal.cost,
                    {
                        "kind": "FLOOR_PORTAL",
                        "portal_id": portal.portal_id,
                        "portal_type": portal.portal_type,
                        "from_floor_id": portal.from_floor_id,
                        "to_floor_id": portal.to_floor_id,
                    },
                ))
                if portal.bidirectional:
                    adj[v].append((
                        u,
                        portal.cost,
                        {
                            "kind": "FLOOR_PORTAL",
                            "portal_id": portal.portal_id,
                            "portal_type": portal.portal_type,
                            "from_floor_id": portal.to_floor_id,
                            "to_floor_id": portal.from_floor_id,
                        },
                    ))

        # Dijkstra / A* (deterministic tie-breaking by node key)
        dist: dict[tuple[str, str], float] = {start: 0.0}
        prev: dict[tuple[str, str], tuple[tuple[str, str], dict[str, Any]]] = {}
        heap: list[tuple[float, tuple[str, str]]] = [(0.0, start)]

        while heap:
            cost_u, u = heapq.heappop(heap)
            if cost_u > dist.get(u, float("inf")):
                continue
            if u == goal:
                break
            for v, edge_cost, meta in adj.get(u, ()):
                nc = cost_u + edge_cost
                if nc < dist.get(v, float("inf")):
                    dist[v] = nc
                    prev[v] = (u, meta)
                    heapq.heappush(heap, (nc, v))

        if goal not in dist:
            return {
                "routable": False,
                "reason": "NO_SAFE_ROUTE",
                "fallback": "STATIC_LIST_OR_SAFE_SNAP",
                "layout_revision": self.layout_revision,
                "cross_floor": from_floor_id != to_floor_id,
                "steps": [],
                "portal_transitions": [],
            }

        path_keys: list[tuple[str, str]] = []
        transitions: list[dict[str, Any]] = []
        cur = goal
        while cur != start:
            path_keys.append(cur)
            p_node, meta = prev[cur]
            transitions.append({"from": {"floor_id": p_node[0], "node_id": p_node[1]}, "to": {"floor_id": cur[0], "node_id": cur[1]}, **meta})
            cur = p_node
        path_keys.append(start)
        path_keys.reverse()
        transitions.reverse()

        steps = [
            {
                "floor_id": k[0],
                "layout_revision": self.layout_revision,
                "node_id": k[1],
                "x": nodes[k].x,
                "y": nodes[k].y,
                "room_id": nodes[k].room_id,
            }
            for k in path_keys
        ]
        portal_transitions = [t for t in transitions if t["kind"] == "FLOOR_PORTAL"]
        return {
            "routable": True,
            "reason": "OK",
            "layout_revision": self.layout_revision,
            "cross_floor": from_floor_id != to_floor_id,
            "total_cost": dist[goal],
            "step_count": len(steps),
            "steps": steps,
            "transitions": transitions,
            "portal_transitions": portal_transitions,
            "visual_only_movement": True,  # R05: path movement never mutates operational authority
        }


def build_floor_graph_from_template(
    *,
    floor_id: str,
    layout_revision: str,
    template_id: str,
    lifecycle: str = "ACTIVE",
    visibility_scope: str = "PUBLIC",
) -> FloorGraphDefinition:
    """Materialize a standard corridor + room + door + portal-landing PathGraph for a FloorTemplateVersion."""
    if template_id not in FLOOR_TEMPLATES:
        raise MultiFloorEngineError(f"UNKNOWN_FLOOR_TEMPLATE:{template_id}")
    tpl = FLOOR_TEMPLATES[template_id]
    w, h = int(tpl["width"]), int(tpl["height"])
    nodes: list[PathNode] = []
    edges: list[PathEdge] = []
    doors: list[DoorPortal] = []

    # Main horizontal corridor at y = 3 and y = 4 (x = 0..w-1)
    for x in range(w):
        nodes.append(PathNode(floor_id, layout_revision, f"corridor-{x}-3", x, 3, room_id="corridor"))
        nodes.append(PathNode(floor_id, layout_revision, f"corridor-{x}-4", x, 4, room_id="corridor"))
        edges.append(PathEdge(floor_id, layout_revision, f"edge-v-{x}", f"corridor-{x}-3", f"corridor-{x}-4", bidirectional=True))
        if x > 0:
            edges.append(PathEdge(floor_id, layout_revision, f"edge-h3-{x}", f"corridor-{x-1}-3", f"corridor-{x}-3", bidirectional=True))
            edges.append(PathEdge(floor_id, layout_revision, f"edge-h4-{x}", f"corridor-{x-1}-4", f"corridor-{x}-4", bidirectional=True))

    # Room anchor nodes and DoorPortals connecting each room to the main corridor
    for room in tpl["rooms"]:
        rid = str(room["room_id"])
        rx, ry, rw, rh = int(room["x"]), int(room["y"]), int(room["w"]), int(room["h"])
        cx = rx + rw // 2
        cy = ry + rh // 2
        room_node_id = f"node-{rid}"
        nodes.append(PathNode(floor_id, layout_revision, room_node_id, cx, cy, room_id=rid))
        corridor_y = 3 if ry < 3 else 4
        corridor_node_id = f"corridor-{cx}-{corridor_y}"
        doors.append(
            DoorPortal(
                floor_id=floor_id,
                layout_revision=layout_revision,
                door_id=f"door-{rid}",
                from_room_id="corridor",
                to_room_id=rid,
                from_node_id=corridor_node_id,
                to_node_id=room_node_id,
                direction="BIDIRECTIONAL",
                open_state=True,
                clearance=1,
            )
        )

    return FloorGraphDefinition(
        floor_id=floor_id,
        layout_revision=layout_revision,
        lifecycle=lifecycle,
        width=w,
        height=h,
        nodes=tuple(nodes),
        edges=tuple(edges),
        doors=tuple(doors),
        visibility_scope=visibility_scope,
    )
