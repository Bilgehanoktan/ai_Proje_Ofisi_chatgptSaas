"""DEC-28B & R05 Physical PostgreSQL Multi-Floor & Multi-Agent Office Store (ENABLE+FORCE RLS).

Implements all 14 multi-floor logical entities from DESIGN_MASTER B-05..B-09:
  office_worlds, office_buildings, office_floors, office_departments, office_teams,
  office_rooms, office_room_department_bindings, office_stations, office_agent_registry,
  office_agent_placements, office_floor_portals, office_layout_revisions,
  office_outbox_events, office_audit_log.

Every table enforces:
  - Tenant + Company + Environment scope isolation via embedded ENABLE + FORCE ROW LEVEL SECURITY.
  - At most ONE active primary placement per (scope, world, agent) — B-AT-13.
  - Atomic station capacity enforcement via FOR UPDATE row locks — B-AT-10.
  - Optimistic concurrency on layout revisions (409 REVISION_CONFLICT) & immutable history — B-AT-09/25.
  - Strict Floor lifecycle transitions & archive protection when active placements exist — B-AT-08/24.
  - Server-side visibility_scope filtering so unauthorized floors/agents never leak — B-AT-16/26/36.
  - Transactional Outbox with retention watermark and RESYNC_REQUIRED — B-AT-19/38.
"""
from __future__ import annotations

import json
import time
from typing import Any

from app.core.transaction.postgres_product_rls import build_product_rls_ddl
from app.core.transaction.postgres_t03_workitem_store import T03Scope
from app.engines.office_engine.multi_floor_graph import (
    DEPARTMENT_LIFECYCLE_STATES,
    FLOOR_TEMPLATES,
    FloorGraphDefinition,
    MultiFloorEngineError,
    MultiFloorNavigationGraph,
    OfficeFloorPortal,
    build_floor_graph_from_template,
    compute_geometry_hash,
    validate_floor_lifecycle_transition,
)

OFFICE_ENGINE_RLS_TABLES: tuple[str, ...] = (
    "office_worlds",
    "office_buildings",
    "office_floors",
    "office_departments",
    "office_teams",
    "office_rooms",
    "office_room_department_bindings",
    "office_stations",
    "office_agent_registry",
    "office_agent_placements",
    "office_floor_portals",
    "office_layout_revisions",
    "office_outbox_events",
    "office_audit_log",
)

OFFICE_ENGINE_MULTI_FLOOR_DDL = """
CREATE SCHEMA IF NOT EXISTS office_engine_candidate;

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_worlds (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    world_id TEXT NOT NULL,
    active_revision TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    asset_bundle_version TEXT NOT NULL DEFAULT 'bundle-orig-v1',
    asset_license_verified BOOLEAN NOT NULL DEFAULT TRUE,
    outbox_retention_min_seq BIGINT NOT NULL DEFAULT 1,
    created_at_epoch BIGINT NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, world_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_buildings (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    building_id TEXT NOT NULL,
    world_id TEXT NOT NULL,
    slug TEXT NOT NULL,
    name TEXT NOT NULL,
    lifecycle TEXT NOT NULL DEFAULT 'ACTIVE',
    order_index INTEGER NOT NULL DEFAULT 0,
    theme_bundle_ref TEXT NOT NULL DEFAULT 'theme-corp-v1',
    PRIMARY KEY (tenant_id, company_id, environment_id, building_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, world_id)
        REFERENCES office_engine_candidate.office_worlds (tenant_id, company_id, environment_id, world_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_floors (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    floor_id TEXT NOT NULL,
    building_id TEXT NOT NULL,
    world_id TEXT NOT NULL,
    floor_index INTEGER NOT NULL,
    name TEXT NOT NULL,
    template_id TEXT NOT NULL,
    lifecycle TEXT NOT NULL,
    layout_revision TEXT NOT NULL,
    bounds_width INTEGER NOT NULL DEFAULT 12,
    bounds_height INTEGER NOT NULL DEFAULT 8,
    visibility_scope TEXT NOT NULL DEFAULT 'PUBLIC',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (tenant_id, company_id, environment_id, floor_id),
    UNIQUE (tenant_id, company_id, environment_id, building_id, floor_index),
    FOREIGN KEY (tenant_id, company_id, environment_id, building_id)
        REFERENCES office_engine_candidate.office_buildings (tenant_id, company_id, environment_id, building_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_departments (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    department_id TEXT NOT NULL,
    parent_department_id TEXT,
    slug TEXT NOT NULL,
    name TEXT NOT NULL,
    color_token TEXT NOT NULL DEFAULT '#38bdf8',
    lifecycle TEXT NOT NULL DEFAULT 'ACTIVE',
    PRIMARY KEY (tenant_id, company_id, environment_id, department_id),
    UNIQUE (tenant_id, company_id, environment_id, slug)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_teams (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    team_id TEXT NOT NULL,
    department_id TEXT NOT NULL,
    name TEXT NOT NULL,
    lifecycle TEXT NOT NULL DEFAULT 'ACTIVE',
    PRIMARY KEY (tenant_id, company_id, environment_id, team_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, department_id)
        REFERENCES office_engine_candidate.office_departments (tenant_id, company_id, environment_id, department_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_rooms (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    room_id TEXT NOT NULL,
    floor_id TEXT NOT NULL,
    building_id TEXT NOT NULL,
    world_id TEXT NOT NULL,
    room_type TEXT NOT NULL,
    name TEXT NOT NULL,
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    w INTEGER NOT NULL,
    h INTEGER NOT NULL,
    capacity INTEGER NOT NULL DEFAULT 4,
    lifecycle TEXT NOT NULL DEFAULT 'ACTIVE',
    visibility_scope TEXT NOT NULL DEFAULT 'PUBLIC',
    PRIMARY KEY (tenant_id, company_id, environment_id, floor_id, room_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, floor_id)
        REFERENCES office_engine_candidate.office_floors (tenant_id, company_id, environment_id, floor_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_room_department_bindings (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    binding_id TEXT NOT NULL,
    floor_id TEXT NOT NULL,
    room_id TEXT NOT NULL,
    department_id TEXT NOT NULL,
    allocation_role TEXT NOT NULL DEFAULT 'PRIMARY',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (tenant_id, company_id, environment_id, binding_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, floor_id, room_id)
        REFERENCES office_engine_candidate.office_rooms (tenant_id, company_id, environment_id, floor_id, room_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, department_id)
        REFERENCES office_engine_candidate.office_departments (tenant_id, company_id, environment_id, department_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_stations (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    station_id TEXT NOT NULL,
    floor_id TEXT NOT NULL,
    room_id TEXT NOT NULL,
    anchor_x INTEGER NOT NULL,
    anchor_y INTEGER NOT NULL,
    station_type TEXT NOT NULL DEFAULT 'WORKSTATION',
    capacity INTEGER NOT NULL DEFAULT 1 CHECK (capacity >= 1),
    status TEXT NOT NULL DEFAULT 'AVAILABLE',
    PRIMARY KEY (tenant_id, company_id, environment_id, floor_id, station_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, floor_id, room_id)
        REFERENCES office_engine_candidate.office_rooms (tenant_id, company_id, environment_id, floor_id, room_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_agent_registry (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    agent_instance_id TEXT NOT NULL,
    department_id TEXT NOT NULL,
    team_id TEXT,
    role TEXT NOT NULL,
    display_name TEXT NOT NULL,
    capabilities_json TEXT NOT NULL DEFAULT '[]',
    allowed_skills_json TEXT NOT NULL DEFAULT '[]',
    model_profile TEXT NOT NULL DEFAULT 'qwen2.5-coder:3b',
    dec22a_admitted BOOLEAN NOT NULL DEFAULT FALSE,
    grant_active BOOLEAN NOT NULL DEFAULT FALSE,
    concurrent_run_limit INTEGER NOT NULL DEFAULT 1,
    operational_state TEXT NOT NULL DEFAULT 'IDLE',
    active_run_id TEXT,
    last_workitem_id TEXT,
    last_tokens INTEGER NOT NULL DEFAULT 0,
    last_latency_ms INTEGER NOT NULL DEFAULT 0,
    is_real_local_model BOOLEAN,
    visibility_scope TEXT NOT NULL DEFAULT 'PUBLIC',
    PRIMARY KEY (tenant_id, company_id, environment_id, agent_instance_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, department_id)
        REFERENCES office_engine_candidate.office_departments (tenant_id, company_id, environment_id, department_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_agent_placements (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    placement_id TEXT NOT NULL,
    world_id TEXT NOT NULL,
    agent_instance_id TEXT NOT NULL,
    building_id TEXT NOT NULL,
    floor_id TEXT NOT NULL,
    room_id TEXT NOT NULL,
    station_id TEXT NOT NULL,
    layout_revision TEXT NOT NULL,
    is_primary BOOLEAN NOT NULL DEFAULT TRUE,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    valid_from_epoch BIGINT NOT NULL,
    valid_to_epoch BIGINT,
    PRIMARY KEY (tenant_id, company_id, environment_id, placement_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, agent_instance_id)
        REFERENCES office_engine_candidate.office_agent_registry (tenant_id, company_id, environment_id, agent_instance_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, floor_id, station_id)
        REFERENCES office_engine_candidate.office_stations (tenant_id, company_id, environment_id, floor_id, station_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_office_agent_primary_placement
    ON office_engine_candidate.office_agent_placements (tenant_id, company_id, environment_id, world_id, agent_instance_id)
    WHERE active = TRUE AND is_primary = TRUE;

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_floor_portals (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    portal_id TEXT NOT NULL,
    world_id TEXT NOT NULL,
    from_floor_id TEXT NOT NULL,
    to_floor_id TEXT NOT NULL,
    portal_type TEXT NOT NULL DEFAULT 'ELEVATOR',
    entry_node_id TEXT NOT NULL,
    exit_node_id TEXT NOT NULL,
    accessibility TEXT NOT NULL DEFAULT 'ADA_ACCESSIBLE',
    lifecycle TEXT NOT NULL DEFAULT 'ACTIVE',
    layout_revision TEXT NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, portal_id),
    CHECK (from_floor_id <> to_floor_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, from_floor_id)
        REFERENCES office_engine_candidate.office_floors (tenant_id, company_id, environment_id, floor_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, to_floor_id)
        REFERENCES office_engine_candidate.office_floors (tenant_id, company_id, environment_id, floor_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_layout_revisions (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    revision_id TEXT NOT NULL,
    world_id TEXT NOT NULL,
    base_revision TEXT,
    status TEXT NOT NULL,
    geometry_hash TEXT NOT NULL,
    asset_bundle_version TEXT NOT NULL,
    asset_license_verified BOOLEAN NOT NULL DEFAULT TRUE,
    author_principal_id TEXT NOT NULL,
    approver_principal_id TEXT,
    audit_reason TEXT NOT NULL DEFAULT '',
    created_at_epoch BIGINT NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, revision_id),
    FOREIGN KEY (tenant_id, company_id, environment_id, world_id)
        REFERENCES office_engine_candidate.office_worlds (tenant_id, company_id, environment_id, world_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_outbox_events (
    seq BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    world_id TEXT NOT NULL,
    floor_id TEXT,
    layout_revision TEXT NOT NULL,
    event_type TEXT NOT NULL,
    visibility_scope TEXT NOT NULL DEFAULT 'PUBLIC',
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at_epoch BIGINT NOT NULL,
    UNIQUE (tenant_id, company_id, environment_id, event_id)
);

CREATE TABLE IF NOT EXISTS office_engine_candidate.office_audit_log (
    audit_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    action TEXT NOT NULL,
    actor_principal_id TEXT NOT NULL,
    approval_id TEXT,
    layout_revision TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at_epoch BIGINT NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, audit_id)
);
""" + "\n" + build_product_rls_ddl("office_engine_candidate", OFFICE_ENGINE_RLS_TABLES)


def _now_epoch() -> int:
    return int(time.time())


def _apply_scope(cursor: Any, scope: T03Scope) -> None:
    cursor.execute("SELECT set_config('app.tenant_id', %s, true)", (scope.tenant_id,))
    cursor.execute("SELECT set_config('app.company_id', %s, true)", (scope.company_id,))
    cursor.execute("SELECT set_config('app.environment_id', %s, true)", (scope.environment_id,))


def _emit_outbox(
    cursor: Any,
    *,
    scope: T03Scope,
    event_id: str,
    world_id: str,
    floor_id: str | None,
    layout_revision: str,
    event_type: str,
    payload: dict[str, Any],
    visibility_scope: str = "PUBLIC",
) -> int:
    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_outbox_events
            (tenant_id, company_id, environment_id, event_id, world_id, floor_id,
             layout_revision, event_type, visibility_scope, payload_json, created_at_epoch)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING seq
        """,
        (
            scope.tenant_id,
            scope.company_id,
            scope.environment_id,
            event_id,
            world_id,
            floor_id,
            layout_revision,
            event_type,
            visibility_scope,
            json.dumps(payload, sort_keys=True),
            _now_epoch(),
        ),
    )
    return int(cursor.fetchone()[0])


def _write_audit(
    cursor: Any,
    *,
    scope: T03Scope,
    audit_id: str,
    entity_type: str,
    entity_id: str,
    action: str,
    actor_principal_id: str,
    layout_revision: str,
    reason: str,
    approval_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_audit_log
            (audit_id, tenant_id, company_id, environment_id, entity_type, entity_id,
             action, actor_principal_id, approval_id, layout_revision, reason, details_json, created_at_epoch)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            audit_id,
            scope.tenant_id,
            scope.company_id,
            scope.environment_id,
            entity_type,
            entity_id,
            action,
            actor_principal_id,
            approval_id,
            layout_revision,
            reason,
            json.dumps(details or {}, sort_keys=True),
            _now_epoch(),
        ),
    )


def create_world_and_building(
    cursor: Any,
    *,
    scope: T03Scope,
    world_id: str,
    building_id: str,
    building_name: str,
    initial_revision: str = "rev-1",
    asset_bundle_version: str = "bundle-orig-v1",
    asset_license_verified: bool = True,
    actor_principal_id: str = "human-admin",
) -> dict[str, Any]:
    _apply_scope(cursor, scope)
    if not asset_license_verified:
        raise MultiFloorEngineError("ASSET_LICENSE_HOLD", status_code=403, decision="HOLD")
    now = _now_epoch()
    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_worlds
            (tenant_id, company_id, environment_id, world_id, active_revision, status,
             asset_bundle_version, asset_license_verified, created_at_epoch)
        VALUES (%s, %s, %s, %s, %s, 'ACTIVE', %s, %s, %s)
        ON CONFLICT (tenant_id, company_id, environment_id, world_id) DO NOTHING
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id, initial_revision, asset_bundle_version, True, now),
    )
    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_buildings
            (tenant_id, company_id, environment_id, building_id, world_id, slug, name, lifecycle, order_index)
        VALUES (%s, %s, %s, %s, %s, %s, %s, 'ACTIVE', 0)
        ON CONFLICT (tenant_id, company_id, environment_id, building_id) DO NOTHING
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, building_id, world_id, building_id.lower(), building_name),
    )
    geom_hash = compute_geometry_hash({"world_id": world_id, "building_id": building_id, "revision": initial_revision})
    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_layout_revisions
            (tenant_id, company_id, environment_id, revision_id, world_id, base_revision, status,
             geometry_hash, asset_bundle_version, asset_license_verified, author_principal_id,
             approver_principal_id, audit_reason, created_at_epoch)
        VALUES (%s, %s, %s, %s, %s, NULL, 'PUBLISHED', %s, %s, TRUE, %s, %s, 'initial_bootstrap', %s)
        ON CONFLICT (tenant_id, company_id, environment_id, revision_id) DO NOTHING
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, initial_revision, world_id, geom_hash, asset_bundle_version, actor_principal_id, actor_principal_id, now),
    )
    return {"world_id": world_id, "building_id": building_id, "active_revision": initial_revision}


def create_department(
    cursor: Any,
    *,
    scope: T03Scope,
    department_id: str,
    slug: str,
    name: str,
    color_token: str = "#38bdf8",
    lifecycle: str = "ACTIVE",
    parent_department_id: str | None = None,
) -> dict[str, Any]:
    """B-07 CreateDepartment: creating a department never spawns agents, budget or tool grants."""
    _apply_scope(cursor, scope)
    if lifecycle not in DEPARTMENT_LIFECYCLE_STATES:
        raise MultiFloorEngineError(f"INVALID_DEPARTMENT_LIFECYCLE:{lifecycle}")
    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_departments
            (tenant_id, company_id, environment_id, department_id, parent_department_id,
             slug, name, color_token, lifecycle)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (tenant_id, company_id, environment_id, department_id) DO NOTHING
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, department_id, parent_department_id, slug, name, color_token, lifecycle),
    )
    return {
        "department_id": department_id,
        "slug": slug,
        "name": name,
        "color_token": color_token,
        "lifecycle": lifecycle,
        "auto_agents_created": 0,
        "auto_budget_granted": False,
    }


def create_floor_from_template(
    cursor: Any,
    *,
    scope: T03Scope,
    world_id: str,
    building_id: str,
    floor_id: str,
    floor_index: int,
    name: str,
    template_id: str,
    lifecycle: str = "DRAFT",
    visibility_scope: str = "PUBLIC",
    actor_principal_id: str = "human-editor",
) -> dict[str, Any]:
    """B-07 CreateFloor: materializes rooms & stations from FloorTemplateVersion; never auto-spawns agents."""
    _apply_scope(cursor, scope)
    if template_id not in FLOOR_TEMPLATES:
        raise MultiFloorEngineError(f"UNKNOWN_FLOOR_TEMPLATE:{template_id}")
    if lifecycle not in ("PLANNED", "DRAFT", "ACTIVE"):
        raise MultiFloorEngineError(f"INVALID_INITIAL_FLOOR_LIFECYCLE:{lifecycle}")

    cursor.execute(
        """
        SELECT active_revision FROM office_engine_candidate.office_worlds
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise MultiFloorEngineError("WORLD_NOT_FOUND", status_code=404)
    active_rev = str(row[0])
    tpl = FLOOR_TEMPLATES[template_id]

    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_floors
            (tenant_id, company_id, environment_id, floor_id, building_id, world_id,
             floor_index, name, template_id, lifecycle, layout_revision, bounds_width, bounds_height,
             visibility_scope, metadata_json)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            scope.tenant_id,
            scope.company_id,
            scope.environment_id,
            floor_id,
            building_id,
            world_id,
            floor_index,
            name,
            template_id,
            lifecycle,
            active_rev,
            int(tpl["width"]),
            int(tpl["height"]),
            visibility_scope,
            json.dumps({"semver": tpl["semver"], "license_provenance": tpl["license_provenance"]}),
        ),
    )

    rooms_created = []
    stations_created = []
    room_lc = "ACTIVE" if lifecycle == "ACTIVE" else ("PLANNED" if lifecycle == "PLANNED" else "DRAFT")
    for r in tpl["rooms"]:
        rid = str(r["room_id"])
        effective_room_lc = "RESERVED" if r["room_type"] == "RESERVE" else room_lc
        cursor.execute(
            """
            INSERT INTO office_engine_candidate.office_rooms
                (tenant_id, company_id, environment_id, room_id, floor_id, building_id, world_id,
                 room_type, name, x, y, w, h, capacity, lifecycle, visibility_scope)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                scope.tenant_id, scope.company_id, scope.environment_id,
                rid, floor_id, building_id, world_id,
                r["room_type"], r["name"], int(r["x"]), int(r["y"]), int(r["w"]), int(r["h"]),
                int(r["capacity"]), effective_room_lc, visibility_scope,
            ),
        )
        rooms_created.append(rid)

        # Create up to 2 workstation anchors inside each non-briefing room
        if r["room_type"] != "BRIEFING":
            for s_idx in range(min(2, int(r["capacity"]))):
                sid = f"st-{rid}-{s_idx + 1}"
                ax = int(r["x"]) + 1 + s_idx
                ay = int(r["y"]) + 1
                cursor.execute(
                    """
                    INSERT INTO office_engine_candidate.office_stations
                        (tenant_id, company_id, environment_id, station_id, floor_id, room_id,
                         anchor_x, anchor_y, station_type, capacity, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'WORKSTATION', 1, 'AVAILABLE')
                    """,
                    (scope.tenant_id, scope.company_id, scope.environment_id, sid, floor_id, rid, ax, ay),
                )
                stations_created.append(sid)

    seq = _emit_outbox(
        cursor,
        scope=scope,
        event_id=f"evt-floor-create-{floor_id}-{_now_epoch()}",
        world_id=world_id,
        floor_id=floor_id,
        layout_revision=active_rev,
        event_type="floor.created",
        payload={"floor_id": floor_id, "floor_index": floor_index, "template_id": template_id, "lifecycle": lifecycle},
        visibility_scope=visibility_scope,
    )
    _write_audit(
        cursor,
        scope=scope,
        audit_id=f"aud-floor-create-{floor_id}-{seq}",
        entity_type="OfficeFloor",
        entity_id=floor_id,
        action="CREATE_FLOOR",
        actor_principal_id=actor_principal_id,
        layout_revision=active_rev,
        reason=f"template={template_id}",
    )
    return {
        "floor_id": floor_id,
        "floor_index": floor_index,
        "lifecycle": lifecycle,
        "layout_revision": active_rev,
        "rooms": rooms_created,
        "stations": stations_created,
        "auto_agents_created": 0,
        "outbox_seq": seq,
    }


def transition_floor_lifecycle(
    cursor: Any,
    *,
    scope: T03Scope,
    world_id: str,
    floor_id: str,
    target_state: str,
    base_revision: str,
    actor_principal_id: str,
    approver_principal_id: str | None = None,
    has_validation_pass: bool = True,
    asset_license_verified: bool = True,
    reason: str = "lifecycle_transition",
) -> dict[str, Any]:
    """B-06.1 & B-AT-08/09/24/27: Atomic floor lifecycle transition with CAS revision lock and audit trail."""
    _apply_scope(cursor, scope)
    cursor.execute(
        """
        SELECT active_revision, asset_bundle_version, asset_license_verified
        FROM office_engine_candidate.office_worlds
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        FOR UPDATE
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    wrow = cursor.fetchone()
    if wrow is None:
        raise MultiFloorEngineError("WORLD_NOT_FOUND", status_code=404)
    current_world_rev, asset_bundle_version, world_license_ok = str(wrow[0]), str(wrow[1]), bool(wrow[2])
    if base_revision != current_world_rev:
        raise MultiFloorEngineError(
            f"REVISION_CONFLICT:expected={current_world_rev}:got={base_revision}",
            status_code=409,
            decision="CONFLICT",
        )

    cursor.execute(
        """
        SELECT lifecycle, visibility_scope FROM office_engine_candidate.office_floors
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND floor_id = %s
        FOR UPDATE
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, floor_id),
    )
    frow = cursor.fetchone()
    if frow is None:
        raise MultiFloorEngineError("FLOOR_NOT_FOUND", status_code=404)
    current_state, vis_scope = str(frow[0]), str(frow[1])

    cursor.execute(
        """
        SELECT COUNT(*) FROM office_engine_candidate.office_agent_placements
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s
          AND floor_id = %s AND active = TRUE
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, floor_id),
    )
    active_placements = int(cursor.fetchone()[0])

    validate_floor_lifecycle_transition(
        current_state=current_state,
        target_state=target_state,
        has_validation_pass=has_validation_pass,
        approver_principal_id=approver_principal_id,
        asset_license_verified=asset_license_verified and world_license_ok,
        active_placement_count=active_placements,
    )

    new_revision = current_world_rev
    if target_state == "PUBLISHED":
        cursor.execute(
            """
            SELECT COUNT(*) FROM office_engine_candidate.office_layout_revisions
            WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
            """,
            (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
        )
        rev_num = int(cursor.fetchone()[0]) + 1
        new_revision = f"rev-{rev_num}"
        geom_hash = compute_geometry_hash({"world_id": world_id, "floor_id": floor_id, "rev": new_revision, "state": target_state})
        cursor.execute(
            """
            INSERT INTO office_engine_candidate.office_layout_revisions
                (tenant_id, company_id, environment_id, revision_id, world_id, base_revision, status,
                 geometry_hash, asset_bundle_version, asset_license_verified, author_principal_id,
                 approver_principal_id, audit_reason, created_at_epoch)
            VALUES (%s, %s, %s, %s, %s, %s, 'PUBLISHED', %s, %s, TRUE, %s, %s, %s, %s)
            """,
            (
                scope.tenant_id, scope.company_id, scope.environment_id,
                new_revision, world_id, current_world_rev, geom_hash, asset_bundle_version,
                actor_principal_id, approver_principal_id, reason, _now_epoch(),
            ),
        )
        cursor.execute(
            """
            UPDATE office_engine_candidate.office_worlds
            SET active_revision = %s
            WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
            """,
            (new_revision, scope.tenant_id, scope.company_id, scope.environment_id, world_id),
        )
        cursor.execute(
            """
            UPDATE office_engine_candidate.office_floors
            SET layout_revision = %s
            WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
            """,
            (new_revision, scope.tenant_id, scope.company_id, scope.environment_id, world_id),
        )
        cursor.execute(
            """
            UPDATE office_engine_candidate.office_floor_portals
            SET layout_revision = %s
            WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
            """,
            (new_revision, scope.tenant_id, scope.company_id, scope.environment_id, world_id),
        )

    cursor.execute(
        """
        UPDATE office_engine_candidate.office_floors
        SET lifecycle = %s, layout_revision = %s
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND floor_id = %s
        """,
        (target_state, new_revision, scope.tenant_id, scope.company_id, scope.environment_id, floor_id),
    )

    if target_state == "ACTIVE":
        cursor.execute(
            """
            UPDATE office_engine_candidate.office_rooms
            SET lifecycle = 'ACTIVE'
            WHERE tenant_id = %s AND company_id = %s AND environment_id = %s
              AND floor_id = %s AND room_type <> 'RESERVE'
            """,
            (scope.tenant_id, scope.company_id, scope.environment_id, floor_id),
        )

    seq = _emit_outbox(
        cursor,
        scope=scope,
        event_id=f"evt-floor-{floor_id}-{target_state}-{new_revision}-{_now_epoch()}",
        world_id=world_id,
        floor_id=floor_id,
        layout_revision=new_revision,
        event_type=f"floor.{target_state.lower()}",
        payload={"floor_id": floor_id, "from_state": current_state, "to_state": target_state, "layout_revision": new_revision},
        visibility_scope=vis_scope,
    )
    _write_audit(
        cursor,
        scope=scope,
        audit_id=f"aud-floor-{floor_id}-{target_state}-{seq}",
        entity_type="OfficeFloor",
        entity_id=floor_id,
        action=f"TRANSITION_{target_state}",
        actor_principal_id=actor_principal_id,
        approval_id=approver_principal_id,
        layout_revision=new_revision,
        reason=reason,
    )
    return {
        "floor_id": floor_id,
        "from_state": current_state,
        "to_state": target_state,
        "layout_revision": new_revision,
        "outbox_seq": seq,
    }


def rollback_layout_revision(
    cursor: Any,
    *,
    scope: T03Scope,
    world_id: str,
    target_historical_revision: str,
    actor_principal_id: str,
    approver_principal_id: str,
    reason: str = "rollback_to_known_good",
) -> dict[str, Any]:
    """B-AT-25: Rollback creates a NEW immutable revision preserving old hashes & audit history."""
    _apply_scope(cursor, scope)
    cursor.execute(
        """
        SELECT active_revision, asset_bundle_version FROM office_engine_candidate.office_worlds
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        FOR UPDATE
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    wrow = cursor.fetchone()
    if wrow is None:
        raise MultiFloorEngineError("WORLD_NOT_FOUND", status_code=404)
    current_rev, bundle_ver = str(wrow[0]), str(wrow[1])

    cursor.execute(
        """
        SELECT geometry_hash FROM office_engine_candidate.office_layout_revisions
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s
          AND world_id = %s AND revision_id = %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id, target_historical_revision),
    )
    hrow = cursor.fetchone()
    if hrow is None:
        raise MultiFloorEngineError("TARGET_ROLLBACK_REVISION_NOT_FOUND", status_code=404)

    cursor.execute(
        """
        SELECT COUNT(*) FROM office_engine_candidate.office_layout_revisions
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    new_rev = f"rev-{int(cursor.fetchone()[0]) + 1}"
    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_layout_revisions
            (tenant_id, company_id, environment_id, revision_id, world_id, base_revision, status,
             geometry_hash, asset_bundle_version, asset_license_verified, author_principal_id,
             approver_principal_id, audit_reason, created_at_epoch)
        VALUES (%s, %s, %s, %s, %s, %s, 'PUBLISHED', %s, %s, TRUE, %s, %s, %s, %s)
        """,
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            new_rev, world_id, current_rev, str(hrow[0]), bundle_ver,
            actor_principal_id, approver_principal_id, f"rollback_of={target_historical_revision}:{reason}", _now_epoch(),
        ),
    )
    cursor.execute(
        """
        UPDATE office_engine_candidate.office_worlds SET active_revision = %s
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (new_rev, scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    cursor.execute(
        """
        UPDATE office_engine_candidate.office_floors SET layout_revision = %s
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (new_rev, scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    cursor.execute(
        """
        UPDATE office_engine_candidate.office_floor_portals SET layout_revision = %s
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (new_rev, scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    seq = _emit_outbox(
        cursor,
        scope=scope,
        event_id=f"evt-rollback-{new_rev}-{_now_epoch()}",
        world_id=world_id,
        floor_id=None,
        layout_revision=new_rev,
        event_type="layout.published",
        payload={"new_revision": new_rev, "rollback_from": current_rev, "restored_hash_from": target_historical_revision},
    )
    return {"new_revision": new_rev, "previous_revision": current_rev, "restored_from": target_historical_revision, "outbox_seq": seq}


def register_agent(
    cursor: Any,
    *,
    scope: T03Scope,
    agent_instance_id: str,
    department_id: str,
    role: str,
    display_name: str,
    capabilities: list[str],
    allowed_skills: list[str],
    dec22a_admitted: bool,
    grant_active: bool = True,
    model_profile: str = "qwen2.5-coder:3b",
    concurrent_run_limit: int = 1,
    visibility_scope: str = "PUBLIC",
) -> dict[str, Any]:
    """B-07 CreateAgent & B-AT-05: DEC-22A admission gate required before an agent becomes active."""
    _apply_scope(cursor, scope)
    if not dec22a_admitted:
        raise MultiFloorEngineError("DEC22A_ADMISSION_REQUIRED_HOLD", status_code=403, decision="HOLD")
    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_agent_registry
            (tenant_id, company_id, environment_id, agent_instance_id, department_id, role,
             display_name, capabilities_json, allowed_skills_json, model_profile,
             dec22a_admitted, grant_active, concurrent_run_limit, operational_state, visibility_scope)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, %s, 'IDLE', %s)
        ON CONFLICT (tenant_id, company_id, environment_id, agent_instance_id) DO UPDATE
        SET role = EXCLUDED.role, display_name = EXCLUDED.display_name,
            capabilities_json = EXCLUDED.capabilities_json, allowed_skills_json = EXCLUDED.allowed_skills_json,
            grant_active = EXCLUDED.grant_active
        """,
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            agent_instance_id, department_id, role, display_name,
            json.dumps(sorted(set(capabilities))), json.dumps(sorted(set(allowed_skills))),
            model_profile, grant_active, concurrent_run_limit, visibility_scope,
        ),
    )
    return {
        "agent_instance_id": agent_instance_id,
        "department_id": department_id,
        "role": role,
        "dec22a_admitted": True,
        "grant_active": grant_active,
    }


def assign_or_move_agent_placement(
    cursor: Any,
    *,
    scope: T03Scope,
    world_id: str,
    agent_instance_id: str,
    building_id: str,
    target_floor_id: str,
    target_room_id: str,
    target_station_id: str,
    actor_principal_id: str = "human-admin",
    reason: str = "station_assignment",
) -> dict[str, Any]:
    """B-07 AssignStation / MoveAgentPlacement (B-AT-10, B-AT-13, B-AT-15):
    Atomic station capacity lock, single active primary placement invariant, never mutates runs/grants.
    """
    _apply_scope(cursor, scope)
    cursor.execute(
        """
        SELECT active_revision FROM office_engine_candidate.office_worlds
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    wrow = cursor.fetchone()
    if wrow is None:
        raise MultiFloorEngineError("WORLD_NOT_FOUND", status_code=404)
    active_rev = str(wrow[0])

    cursor.execute(
        """
        SELECT lifecycle, visibility_scope FROM office_engine_candidate.office_floors
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND floor_id = %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, target_floor_id),
    )
    frow = cursor.fetchone()
    if frow is None:
        raise MultiFloorEngineError("TARGET_FLOOR_NOT_FOUND", status_code=404)
    if str(frow[0]) != "ACTIVE":
        raise MultiFloorEngineError("TARGET_FLOOR_NOT_ACTIVE_DENY", status_code=409)
    vis_scope = str(frow[1])

    # Lock target station row atomically (B-AT-10)
    cursor.execute(
        """
        SELECT capacity, status FROM office_engine_candidate.office_stations
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s
          AND floor_id = %s AND room_id = %s AND station_id = %s
        FOR UPDATE
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, target_floor_id, target_room_id, target_station_id),
    )
    srow = cursor.fetchone()
    if srow is None:
        raise MultiFloorEngineError("TARGET_STATION_NOT_FOUND", status_code=404)
    cap = int(srow[0])

    cursor.execute(
        """
        SELECT COUNT(*) FROM office_engine_candidate.office_agent_placements
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s
          AND floor_id = %s AND station_id = %s AND active = TRUE AND agent_instance_id <> %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, target_floor_id, target_station_id, agent_instance_id),
    )
    occupied = int(cursor.fetchone()[0])
    if occupied >= cap:
        raise MultiFloorEngineError("STATION_CAPACITY_FULL_CONFLICT", status_code=409, decision="CONFLICT")

    now = _now_epoch()
    # Deactivate prior primary placement (preserving historical record!)
    cursor.execute(
        """
        SELECT floor_id, station_id FROM office_engine_candidate.office_agent_placements
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s
          AND world_id = %s AND agent_instance_id = %s AND active = TRUE AND is_primary = TRUE
        FOR UPDATE
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id, agent_instance_id),
    )
    prior = cursor.fetchone()
    prior_floor = str(prior[0]) if prior else None

    cursor.execute(
        """
        UPDATE office_engine_candidate.office_agent_placements
        SET active = FALSE, valid_to_epoch = %s
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s
          AND world_id = %s AND agent_instance_id = %s AND active = TRUE AND is_primary = TRUE
        """,
        (now, scope.tenant_id, scope.company_id, scope.environment_id, world_id, agent_instance_id),
    )

    placement_id = f"plc-{agent_instance_id}-{target_floor_id}-{target_station_id}-{now}-{occupied}"
    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_agent_placements
            (tenant_id, company_id, environment_id, placement_id, world_id, agent_instance_id,
             building_id, floor_id, room_id, station_id, layout_revision, is_primary, active, valid_from_epoch)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, TRUE, %s)
        """,
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            placement_id, world_id, agent_instance_id, building_id,
            target_floor_id, target_room_id, target_station_id, active_rev, now,
        ),
    )

    seq = _emit_outbox(
        cursor,
        scope=scope,
        event_id=f"evt-plc-{placement_id}",
        world_id=world_id,
        floor_id=target_floor_id,
        layout_revision=active_rev,
        event_type="placement.changed",
        payload={
            "agent_instance_id": agent_instance_id,
            "from_floor_id": prior_floor,
            "to_floor_id": target_floor_id,
            "room_id": target_room_id,
            "station_id": target_station_id,
            "cross_floor": prior_floor is not None and prior_floor != target_floor_id,
        },
        visibility_scope=vis_scope,
    )
    _write_audit(
        cursor,
        scope=scope,
        audit_id=f"aud-plc-{seq}",
        entity_type="OfficeAgentPlacement",
        entity_id=placement_id,
        action="MOVE_PLACEMENT" if prior_floor else "ASSIGN_STATION",
        actor_principal_id=actor_principal_id,
        layout_revision=active_rev,
        reason=reason,
    )
    return {
        "placement_id": placement_id,
        "agent_instance_id": agent_instance_id,
        "from_floor_id": prior_floor,
        "to_floor_id": target_floor_id,
        "room_id": target_room_id,
        "station_id": target_station_id,
        "layout_revision": active_rev,
        "run_started": False,  # B-07: placement never starts a run or changes grants
        "outbox_seq": seq,
    }


def register_floor_portal(
    cursor: Any,
    *,
    scope: T03Scope,
    world_id: str,
    portal_id: str,
    from_floor_id: str,
    to_floor_id: str,
    entry_node_id: str = "corridor-6-4",
    exit_node_id: str = "corridor-6-4",
    portal_type: str = "ELEVATOR",
    lifecycle: str = "ACTIVE",
) -> dict[str, Any]:
    _apply_scope(cursor, scope)
    cursor.execute(
        """
        SELECT active_revision FROM office_engine_candidate.office_worlds
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    wrow = cursor.fetchone()
    if wrow is None:
        raise MultiFloorEngineError("WORLD_NOT_FOUND", status_code=404)
    active_rev = str(wrow[0])
    cursor.execute(
        """
        INSERT INTO office_engine_candidate.office_floor_portals
            (tenant_id, company_id, environment_id, portal_id, world_id, from_floor_id, to_floor_id,
             portal_type, entry_node_id, exit_node_id, accessibility, lifecycle, layout_revision)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'ADA_ACCESSIBLE', %s, %s)
        ON CONFLICT (tenant_id, company_id, environment_id, portal_id) DO UPDATE
        SET lifecycle = EXCLUDED.lifecycle, layout_revision = EXCLUDED.layout_revision
        """,
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            portal_id, world_id, from_floor_id, to_floor_id,
            portal_type, entry_node_id, exit_node_id, lifecycle, active_rev,
        ),
    )
    return {"portal_id": portal_id, "from_floor_id": from_floor_id, "to_floor_id": to_floor_id, "lifecycle": lifecycle}


def query_world_overview(
    cursor: Any,
    *,
    scope: T03Scope,
    world_id: str,
    allowed_visibility_scopes: frozenset[str] = frozenset({"PUBLIC"}),
) -> dict[str, Any]:
    """B-10.1 World Overview & B-08.4/B-AT-26/36: Server-side visibility filtering; zero unauthorized floor/agent leakage."""
    _apply_scope(cursor, scope)
    scopes_list = sorted(allowed_visibility_scopes)
    cursor.execute(
        """
        SELECT active_revision, status, asset_bundle_version, asset_license_verified
        FROM office_engine_candidate.office_worlds
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    wrow = cursor.fetchone()
    if wrow is None:
        raise MultiFloorEngineError("WORLD_NOT_FOUND", status_code=404)

    cursor.execute(
        """
        SELECT f.floor_id, f.building_id, f.floor_index, f.name, f.template_id, f.lifecycle,
               f.layout_revision, f.visibility_scope,
               (SELECT COUNT(*) FROM office_engine_candidate.office_agent_placements p
                JOIN office_engine_candidate.office_agent_registry a
                  ON a.tenant_id = p.tenant_id AND a.company_id = p.company_id
                 AND a.environment_id = p.environment_id AND a.agent_instance_id = p.agent_instance_id
                WHERE p.tenant_id = f.tenant_id AND p.company_id = f.company_id
                  AND p.environment_id = f.environment_id AND p.floor_id = f.floor_id
                  AND p.active = TRUE AND a.visibility_scope = ANY(%s)) AS visible_agents
        FROM office_engine_candidate.office_floors f
        WHERE f.tenant_id = %s AND f.company_id = %s AND f.environment_id = %s
          AND f.world_id = %s AND f.visibility_scope = ANY(%s)
        ORDER BY f.floor_index ASC
        """,
        (scopes_list, scope.tenant_id, scope.company_id, scope.environment_id, world_id, scopes_list),
    )
    floors = [
        {
            "floor_id": r[0],
            "building_id": r[1],
            "floor_index": int(r[2]),
            "name": r[3],
            "template_id": r[4],
            "lifecycle": r[5],
            "layout_revision": r[6],
            "visibility_scope": r[7],
            "visible_agent_count": int(r[8]),
        }
        for r in cursor.fetchall()
    ]

    cursor.execute(
        """
        SELECT COALESCE(MAX(seq), 0) FROM office_engine_candidate.office_outbox_events
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s
          AND world_id = %s AND visibility_scope = ANY(%s)
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id, scopes_list),
    )
    last_seq = int(cursor.fetchone()[0])

    return {
        "world_id": world_id,
        "tenant_id": scope.tenant_id,
        "environment_id": scope.environment_id,
        "active_revision": wrow[0],
        "status": wrow[1],
        "asset_bundle_version": wrow[2],
        "asset_license_verified": bool(wrow[3]),
        "last_applied_seq": last_seq,
        "floor_count": len(floors),
        "floors": floors,
        "server_time": _now_epoch(),
    }


def query_outbox_events(
    cursor: Any,
    *,
    scope: T03Scope,
    world_id: str,
    since_seq: int = 0,
    allowed_visibility_scopes: frozenset[str] = frozenset({"PUBLIC"}),
) -> dict[str, Any]:
    """B-09.4 & B-AT-19/38: Incremental outbox replay with retention watermark RESYNC_REQUIRED."""
    _apply_scope(cursor, scope)
    cursor.execute(
        """
        SELECT active_revision, outbox_retention_min_seq FROM office_engine_candidate.office_worlds
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    wrow = cursor.fetchone()
    if wrow is None:
        raise MultiFloorEngineError("WORLD_NOT_FOUND", status_code=404)
    active_rev, min_seq = str(wrow[0]), int(wrow[1])
    if since_seq > 0 and since_seq < min_seq - 1:
        return {
            "status": "RESYNC_REQUIRED",
            "reason": "OUTBOX_RETENTION_GAP",
            "active_revision": active_rev,
            "retention_min_seq": min_seq,
            "events": [],
        }

    cursor.execute(
        """
        SELECT seq, event_id, floor_id, layout_revision, event_type, visibility_scope, payload_json, created_at_epoch
        FROM office_engine_candidate.office_outbox_events
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s
          AND world_id = %s AND seq > %s AND visibility_scope = ANY(%s)
        ORDER BY seq ASC
        LIMIT 200
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id, since_seq, sorted(allowed_visibility_scopes)),
    )
    events = [
        {
            "seq": int(r[0]),
            "event_id": r[1],
            "floor_id": r[2],
            "layout_revision": r[3],
            "event_type": r[4],
            "visibility_scope": r[5],
            "payload": json.loads(r[6]),
            "created_at_epoch": int(r[7]),
        }
        for r in cursor.fetchall()
    ]
    return {
        "status": "OK",
        "active_revision": active_rev,
        "last_seq": events[-1]["seq"] if events else since_seq,
        "events": events,
    }


def search_authorized_entities(
    cursor: Any,
    *,
    scope: T03Scope,
    world_id: str,
    query: str,
    allowed_visibility_scopes: frozenset[str] = frozenset({"PUBLIC"}),
) -> dict[str, Any]:
    """B-08.4 & B-AT-26: Authorized search; hidden floors/agents never leak in matches or counts."""
    _apply_scope(cursor, scope)
    q = f"%{query.strip().lower()}%"
    scopes_list = sorted(allowed_visibility_scopes)
    cursor.execute(
        """
        SELECT a.agent_instance_id, a.display_name, a.role, d.name, p.floor_id, p.room_id, p.station_id, a.operational_state
        FROM office_engine_candidate.office_agent_registry a
        JOIN office_engine_candidate.office_departments d
          ON d.tenant_id = a.tenant_id AND d.company_id = a.company_id
         AND d.environment_id = a.environment_id AND d.department_id = a.department_id
        LEFT JOIN office_engine_candidate.office_agent_placements p
          ON p.tenant_id = a.tenant_id AND p.company_id = a.company_id
         AND p.environment_id = a.environment_id AND p.agent_instance_id = a.agent_instance_id
         AND p.world_id = %s AND p.active = TRUE
        LEFT JOIN office_engine_candidate.office_floors f
          ON f.tenant_id = p.tenant_id AND f.company_id = p.company_id
         AND f.environment_id = p.environment_id AND f.floor_id = p.floor_id
        WHERE a.tenant_id = %s AND a.company_id = %s AND a.environment_id = %s
          AND a.visibility_scope = ANY(%s)
          AND (f.floor_id IS NULL OR f.visibility_scope = ANY(%s))
          AND (
              LOWER(a.display_name) LIKE %s
              OR LOWER(a.role) LIKE %s
              OR LOWER(a.agent_instance_id) LIKE %s
              OR LOWER(d.name) LIKE %s
          )
        ORDER BY a.agent_instance_id ASC
        LIMIT 100
        """,
        (world_id, scope.tenant_id, scope.company_id, scope.environment_id, scopes_list, scopes_list, q, q, q, q),
    )
    matches = [
        {
            "agent_instance_id": r[0],
            "display_name": r[1],
            "role": r[2],
            "department": r[3],
            "floor_id": r[4],
            "room_id": r[5],
            "station_id": r[6],
            "operational_state": r[7],
        }
        for r in cursor.fetchall()
    ]
    return {"query": query, "count": len(matches), "agents": matches}


def build_navigation_graph_from_pg(
    cursor: Any,
    *,
    scope: T03Scope,
    world_id: str,
) -> MultiFloorNavigationGraph:
    """Hydrate an exact R05 MultiFloorNavigationGraph directly from live PostgreSQL world state."""
    _apply_scope(cursor, scope)
    cursor.execute(
        """
        SELECT active_revision, asset_license_verified FROM office_engine_candidate.office_worlds
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    wrow = cursor.fetchone()
    if wrow is None:
        raise MultiFloorEngineError("WORLD_NOT_FOUND", status_code=404)
    rev, lic_ok = str(wrow[0]), bool(wrow[1])

    cursor.execute(
        """
        SELECT floor_id, template_id, lifecycle, visibility_scope
        FROM office_engine_candidate.office_floors
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        ORDER BY floor_index ASC
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    floors: dict[str, FloorGraphDefinition] = {}
    for fid, tpl_id, lc, vis in cursor.fetchall():
        floors[str(fid)] = build_floor_graph_from_template(
            floor_id=str(fid),
            layout_revision=rev,
            template_id=str(tpl_id),
            lifecycle=str(lc),
            visibility_scope=str(vis),
        )

    cursor.execute(
        """
        SELECT portal_id, from_floor_id, to_floor_id, portal_type, entry_node_id, exit_node_id, accessibility, lifecycle
        FROM office_engine_candidate.office_floor_portals
        WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND world_id = %s
        """,
        (scope.tenant_id, scope.company_id, scope.environment_id, world_id),
    )
    portals: dict[str, OfficeFloorPortal] = {}
    for pid, ff, tf, ptype, en, ex, acc, lc in cursor.fetchall():
        portals[str(pid)] = OfficeFloorPortal(
            world_id=world_id,
            layout_revision=rev,
            portal_id=str(pid),
            from_floor_id=str(ff),
            to_floor_id=str(tf),
            entry_node_id=str(en),
            exit_node_id=str(ex),
            portal_type=str(ptype),
            lifecycle=str(lc),
            accessibility=str(acc),
        )

    return MultiFloorNavigationGraph(
        world_id=world_id,
        layout_revision=rev,
        asset_license_verified=lic_ok,
        floors=floors,
        floor_portals=portals,
    )
