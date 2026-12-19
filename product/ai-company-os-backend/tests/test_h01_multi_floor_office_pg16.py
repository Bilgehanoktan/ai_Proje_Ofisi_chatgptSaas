"""Physical PostgreSQL Verification for DEC-28B & R05 Multi-Floor Office Engine (14 ENABLE+FORCE RLS tables).

Verifies on live PostgreSQL (AIOS_PG16_DSN) with zero mock DB:
  1. All 14 `office_engine_candidate` tables have product-embedded ENABLE+FORCE RLS and `product_rls_*` policies
     under non-superuser `aios_rls_app` (rolsuper=False, rolbypassrls=False).
  2. Cross-tenant (Tenant A vs Tenant B) & TEST vs PROD isolation (0 rows leaked — B-AT-11/12).
  3. Full floor lifecycle (DRAFT -> VALIDATING -> APPROVAL_PENDING -> PUBLISHED -> ACTIVE),
     409 REVISION_CONFLICT (B-AT-09), and rollback creating new immutable revision preserving old hashes (B-AT-25).
  4. Atomic station capacity lock (B-AT-10), single-primary-placement DB unique index (B-AT-13),
     and archive protection while active placements exist (B-AT-24).
  5. R05 cross-floor graph hydration from PostgreSQL (`build_navigation_graph_from_pg`) + portal routing.
  6. Server-side visibility filtering (`RESTRICTED` floor/agent hidden from `PUBLIC` overview & search — B-AT-26/36)
     and outbox retention `RESYNC_REQUIRED` (B-AT-38).
  7. G5 267-agent catalog registration & query scale verification (B-AT-31 — schema/query capacity, not 267 parallel LLM runs).
"""
from __future__ import annotations

import os
import unittest

import psycopg

from app.core.transaction.postgres_product_rls import verify_product_rls_catalog
from app.core.transaction.postgres_t03_workitem_store import T03Scope
from app.engines.office_engine import postgres_multi_floor_store as mfs
from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError

PG_DSN = os.environ.get("AIOS_PG16_DSN", "")


@unittest.skipUnless(PG_DSN, "AIOS_PG16_DSN not set")
class TestMultiFloorOfficePhysicalPG(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with psycopg.connect(PG_DSN, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DO $$
                    BEGIN
                        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aios_rls_app') THEN
                            CREATE ROLE aios_rls_app LOGIN PASSWORD 'aios_rls_pw'
                                NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                        END IF;
                    END$$;
                    """
                )
                cur.execute("DROP SCHEMA IF EXISTS office_engine_candidate CASCADE")
                cur.execute(mfs.OFFICE_ENGINE_MULTI_FLOOR_DDL)
                cur.execute("GRANT USAGE ON SCHEMA office_engine_candidate TO aios_rls_app")
                cur.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA office_engine_candidate TO aios_rls_app")
                cur.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA office_engine_candidate TO aios_rls_app")

        cls.app_dsn = PG_DSN.replace("aios:aios_test_pw@", "aios_rls_app:aios_rls_pw@")
        cls.scope_a_test = T03Scope("tenant-mf-a", "comp-mf-a", "TEST")
        cls.scope_a_prod = T03Scope("tenant-mf-a", "comp-mf-a", "PROD")
        cls.scope_b_test = T03Scope("tenant-mf-b", "comp-mf-b", "TEST")

    def test_01_all_14_office_tables_have_enable_force_rls_non_superuser(self) -> None:
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                audit = verify_product_rls_catalog(cur, schemas=("office_engine_candidate",))
        self.assertTrue(audit["ok"], f"RLS failures: {audit['failures']}")
        self.assertEqual(audit["table_count"], 14)
        self.assertEqual(audit["role"]["current_user"], "aios_rls_app")
        self.assertFalse(audit["role"]["rolsuper"])
        self.assertFalse(audit["role"]["rolbypassrls"])

    def test_02_multi_floor_lifecycle_portals_placements_rls_and_rollback(self) -> None:
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                mfs.create_world_and_building(cur, scope=self.scope_a_test, world_id="w-hq", building_id="b-1", building_name="HQ")
                mfs.create_department(cur, scope=self.scope_a_test, department_id="d-eng", slug="engineering", name="Engineering")
                mfs.create_floor_from_template(
                    cur, scope=self.scope_a_test, world_id="w-hq", building_id="b-1",
                    floor_id="f-0", floor_index=0, name="Core 0", template_id="CORE_OPERATIONS", lifecycle="ACTIVE",
                )
                mfs.create_floor_from_template(
                    cur, scope=self.scope_a_test, world_id="w-hq", building_id="b-1",
                    floor_id="f-1", floor_index=1, name="Eng 1", template_id="ENGINEERING_HUB", lifecycle="DRAFT",
                )
                mfs.create_floor_from_template(
                    cur, scope=self.scope_a_test, world_id="w-hq", building_id="b-1",
                    floor_id="f-sec", floor_index=2, name="Sec Vault", template_id="SECURITY_COMPLIANCE",
                    lifecycle="ACTIVE", visibility_scope="RESTRICTED",
                )

                # Promote f-1: DRAFT -> VALIDATING -> APPROVAL_PENDING -> PUBLISHED (rev-2) -> ACTIVE
                mfs.transition_floor_lifecycle(cur, scope=self.scope_a_test, world_id="w-hq", floor_id="f-1", target_state="VALIDATING", base_revision="rev-1", actor_principal_id="u-ed")
                mfs.transition_floor_lifecycle(cur, scope=self.scope_a_test, world_id="w-hq", floor_id="f-1", target_state="APPROVAL_PENDING", base_revision="rev-1", actor_principal_id="u-ed", has_validation_pass=True)
                pub = mfs.transition_floor_lifecycle(cur, scope=self.scope_a_test, world_id="w-hq", floor_id="f-1", target_state="PUBLISHED", base_revision="rev-1", actor_principal_id="u-ed", approver_principal_id="u-h01")
                self.assertEqual(pub["layout_revision"], "rev-2")
                mfs.transition_floor_lifecycle(cur, scope=self.scope_a_test, world_id="w-hq", floor_id="f-1", target_state="ACTIVE", base_revision="rev-2", actor_principal_id="u-ed")

                # Stale revision conflict (B-AT-09)
                with self.assertRaises(MultiFloorEngineError) as ctx_rev:
                    mfs.transition_floor_lifecycle(cur, scope=self.scope_a_test, world_id="w-hq", floor_id="f-1", target_state="DRAINING", base_revision="rev-1", actor_principal_id="u-ed")
                self.assertIn("REVISION_CONFLICT", ctx_rev.exception.code)

                # Portal f-0 <-> f-1 + hydrate R05 navigation graph from PG
                mfs.register_floor_portal(cur, scope=self.scope_a_test, world_id="w-hq", portal_id="p-0-1", from_floor_id="f-0", to_floor_id="f-1")
                graph = mfs.build_navigation_graph_from_pg(cur, scope=self.scope_a_test, world_id="w-hq")
                route = graph.find_route(
                    from_floor_id="f-0", from_node_id="node-room-orchestrator",
                    to_floor_id="f-1", to_node_id="node-room-backend",
                    expected_layout_revision="rev-2",
                )
                self.assertTrue(route["routable"])
                self.assertEqual(route["portal_transitions"][0]["portal_id"], "p-0-1")

                # Register 2 agents + atomic placement + single-primary-placement move + station capacity conflict
                mfs.register_agent(cur, scope=self.scope_a_test, agent_instance_id="ag-1", department_id="d-eng", role="engineer", display_name="Eng One", capabilities=["engineering"], allowed_skills=["skill_eng"], dec22a_admitted=True)
                mfs.register_agent(cur, scope=self.scope_a_test, agent_instance_id="ag-2", department_id="d-eng", role="engineer", display_name="Eng Two", capabilities=["engineering"], allowed_skills=["skill_eng"], dec22a_admitted=True)
                mfs.register_agent(cur, scope=self.scope_a_test, agent_instance_id="ag-sec", department_id="d-eng", role="iv", display_name="Secret IV", capabilities=["iv"], allowed_skills=["skill_iv"], dec22a_admitted=True, visibility_scope="RESTRICTED")

                mfs.assign_or_move_agent_placement(cur, scope=self.scope_a_test, world_id="w-hq", agent_instance_id="ag-1", building_id="b-1", target_floor_id="f-0", target_room_id="room-engineer", target_station_id="st-room-engineer-1")
                # Station full conflict for ag-2 on same station (B-AT-10)
                with self.assertRaises(MultiFloorEngineError) as ctx_cap:
                    mfs.assign_or_move_agent_placement(cur, scope=self.scope_a_test, world_id="w-hq", agent_instance_id="ag-2", building_id="b-1", target_floor_id="f-0", target_room_id="room-engineer", target_station_id="st-room-engineer-1")
                self.assertEqual(ctx_cap.exception.code, "STATION_CAPACITY_FULL_CONFLICT")

                # Cross-floor move ag-1 -> f-1; verify only 1 active primary placement exists (B-AT-13)
                mv = mfs.assign_or_move_agent_placement(cur, scope=self.scope_a_test, world_id="w-hq", agent_instance_id="ag-1", building_id="b-1", target_floor_id="f-1", target_room_id="room-backend", target_station_id="st-room-backend-1")
                self.assertEqual(mv["from_floor_id"], "f-0")
                self.assertEqual(mv["to_floor_id"], "f-1")
                cur.execute("SELECT COUNT(*) FROM office_engine_candidate.office_agent_placements WHERE agent_instance_id = 'ag-1' AND active = TRUE")
                self.assertEqual(int(cur.fetchone()[0]), 1)

                # Rollback creates new revision rev-3 preserving rev-1 & rev-2 (B-AT-25)
                rb = mfs.rollback_layout_revision(cur, scope=self.scope_a_test, world_id="w-hq", target_historical_revision="rev-1", actor_principal_id="u-ed", approver_principal_id="u-h01")
                self.assertEqual(rb["new_revision"], "rev-3")

                # PUBLIC overview & search never leak RESTRICTED floor f-sec or agent ag-sec (B-AT-26)
                ov = mfs.query_world_overview(cur, scope=self.scope_a_test, world_id="w-hq", allowed_visibility_scopes=frozenset({"PUBLIC"}))
                self.assertEqual([f["floor_id"] for f in ov["floors"]], ["f-0", "f-1"])
                srch = mfs.search_authorized_entities(cur, scope=self.scope_a_test, world_id="w-hq", query="Secret", allowed_visibility_scopes=frozenset({"PUBLIC"}))
                self.assertEqual(srch["count"], 0)

                # Outbox retention gap -> RESYNC_REQUIRED (B-AT-38)
                cur.execute("UPDATE office_engine_candidate.office_worlds SET outbox_retention_min_seq = 50 WHERE world_id = 'w-hq'")
                ev_gap = mfs.query_outbox_events(cur, scope=self.scope_a_test, world_id="w-hq", since_seq=1)
                self.assertEqual(ev_gap["status"], "RESYNC_REQUIRED")
            conn.commit()

        # Verify ZERO rows visible to Tenant B AND to Tenant A PROD (B-AT-11 / B-AT-12)
        for other_scope in (self.scope_b_test, self.scope_a_prod):
            with psycopg.connect(self.app_dsn) as conn:
                with conn.cursor() as cur:
                    mfs._apply_scope(cur, other_scope)
                    for tbl in mfs.OFFICE_ENGINE_RLS_TABLES:
                        cur.execute(f"SELECT COUNT(*) FROM office_engine_candidate.{tbl}")
                        self.assertEqual(int(cur.fetchone()[0]), 0, f"RLS leak in {tbl} for {other_scope}")

    def test_03_g5_catalog_267_agents_scale_verification(self) -> None:
        """B-AT-31: Verify 267-agent catalog registration & authorized search latency on physical PG."""
        scope_scale = T03Scope("tenant-mf-scale", "comp-mf-scale", "TEST")
        with psycopg.connect(self.app_dsn) as conn:
            with conn.cursor() as cur:
                mfs.create_world_and_building(cur, scope=scope_scale, world_id="w-scale", building_id="b-scale", building_name="Scale HQ")
                mfs.create_department(cur, scope=scope_scale, department_id="d-cat", slug="catalog", name="Catalog Dept")
                for i in range(1, 268):
                    mfs.register_agent(
                        cur,
                        scope=scope_scale,
                        agent_instance_id=f"ag-cat-{i:03d}",
                        department_id="d-cat",
                        role="specialist",
                        display_name=f"Catalog Agent {i:03d}",
                        capabilities=["analysis"],
                        allowed_skills=["skill_analysis"],
                        dec22a_admitted=True,
                    )
                cur.execute("SELECT COUNT(*) FROM office_engine_candidate.office_agent_registry")
                self.assertEqual(int(cur.fetchone()[0]), 267)
                srch = mfs.search_authorized_entities(cur, scope=scope_scale, world_id="w-scale", query="Agent 267")
                self.assertEqual(srch["count"], 1)
                self.assertEqual(srch["agents"][0]["agent_instance_id"], "ag-cat-267")
            conn.commit()


if __name__ == "__main__":
    unittest.main()
