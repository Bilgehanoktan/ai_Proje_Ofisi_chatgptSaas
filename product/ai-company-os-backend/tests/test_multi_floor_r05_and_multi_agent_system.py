"""R05 & DEC-28B Multi-Floor Office Engine & Multi-Agent System Verification Suite.

Covers:
  - R05 Oracles: REC148-O01 (floor scope exactness), REC148-O02 (one-way door / obstacle denial),
    REC148-O03 (revision drift resync), REC148-O04 (unauthorized floor / missing asset license HOLD).
  - DEC-28B Acceptance: B-AT-02, B-AT-04, B-AT-05, B-AT-08, B-AT-09, B-AT-10, B-AT-13, B-AT-14,
    B-AT-15, B-AT-16, B-AT-17, B-AT-18, B-AT-22, B-AT-24, B-AT-26, B-AT-27, B-AT-33, B-AT-36, B-AT-38.
  - Multi-Agent Parallel-Wave DAG Orchestration: core_4 (G0) & multi_floor_company (G1, 6 agents / 3 floors),
    cross-floor OfficeFloorPortal handoffs, SoD QA enforcement, durable snapshot recovery,
    FastAPI HTTP endpoints, and live local Ollama (`qwen2.5-coder:3b`) when AIOS_LIVE_OLLAMA_TEST=1.
"""
from __future__ import annotations

import os
import unittest

from fastapi.testclient import TestClient

from app.api.multi_floor_office_router import reset_world_service_for_tests
from app.core.agent_runtime.execution_coordinator import AgentRunExecutionCoordinator
from app.engines.office_engine.multi_floor_graph import (
    DoorPortal,
    FloorGraphDefinition,
    MultiFloorEngineError,
    MultiFloorNavigationGraph,
    OfficeFloorPortal,
    PathEdge,
    PathNode,
    validate_floor_lifecycle_transition,
)
from app.main import app


class R05MultiFloorGraphOracleTests(unittest.TestCase):
    def _build_two_floor_graph(self, *, asset_license_verified: bool = True) -> MultiFloorNavigationGraph:
        rev = "rev-test-1"
        f0 = FloorGraphDefinition(
            floor_id="floor-0",
            layout_revision=rev,
            lifecycle="ACTIVE",
            width=6,
            height=6,
            nodes=(
                PathNode("floor-0", rev, "n-shared-name", 0, 0, room_id="room-a"),
                PathNode("floor-0", rev, "n-mid", 1, 0, room_id="corridor"),
                PathNode("floor-0", rev, "n-blocked", 2, 0, room_id="corridor", obstacle=True),
                PathNode("floor-0", rev, "n-lift", 1, 1, room_id="corridor"),
            ),
            edges=(
                PathEdge("floor-0", rev, "e-mid-lift", "n-mid", "n-lift", bidirectional=True),
                PathEdge("floor-0", rev, "e-blocked", "n-mid", "n-blocked", bidirectional=True, blocked_by_obstacle=True),
            ),
            doors=(
                DoorPortal("floor-0", rev, "d-oneway", "room-a", "corridor", "n-shared-name", "n-mid", direction="FORWARD_ONLY", open_state=True),
            ),
        )
        f1 = FloorGraphDefinition(
            floor_id="floor-1",
            layout_revision=rev,
            lifecycle="ACTIVE",
            width=6,
            height=6,
            nodes=(
                PathNode("floor-1", rev, "n-shared-name", 0, 0, room_id="room-a"),
                PathNode("floor-1", rev, "n-lift", 1, 1, room_id="corridor"),
            ),
            edges=(
                PathEdge("floor-1", rev, "e-lift-room", "n-lift", "n-shared-name", bidirectional=True),
            ),
        )
        f2_planned = FloorGraphDefinition(
            floor_id="floor-2",
            layout_revision=rev,
            lifecycle="PLANNED",
            width=6,
            height=6,
            nodes=(PathNode("floor-2", rev, "n-lift", 1, 1, room_id="corridor"),),
            edges=(),
        )
        portals = {
            "p-0-1": OfficeFloorPortal("w1", rev, "p-0-1", "floor-0", "floor-1", "n-lift", "n-lift", lifecycle="ACTIVE"),
            "p-1-2": OfficeFloorPortal("w1", rev, "p-1-2", "floor-1", "floor-2", "n-lift", "n-lift", lifecycle="ACTIVE"),
        }
        return MultiFloorNavigationGraph(
            world_id="w1",
            layout_revision=rev,
            asset_license_verified=asset_license_verified,
            floors={"floor-0": f0, "floor-1": f1, "floor-2": f2_planned},
            floor_portals=portals,
        )

    def test_rec148_o01_same_node_id_different_floors_distinct_scope(self) -> None:
        g = self._build_two_floor_graph()
        g.validate()
        res = g.find_route(
            from_floor_id="floor-0",
            from_node_id="n-shared-name",
            to_floor_id="floor-1",
            to_node_id="n-shared-name",
            expected_layout_revision="rev-test-1",
        )
        self.assertTrue(res["routable"])
        self.assertTrue(res["cross_floor"])
        self.assertEqual(len(res["portal_transitions"]), 1)
        self.assertEqual(res["portal_transitions"][0]["portal_id"], "p-0-1")
        self.assertEqual(res["steps"][0]["floor_id"], "floor-0")
        self.assertEqual(res["steps"][-1]["floor_id"], "floor-1")

    def test_rec148_o02_one_way_door_reverse_and_obstacle_denied(self) -> None:
        g = self._build_two_floor_graph()
        # Reverse traversal through FORWARD_ONLY door (n-mid -> n-shared-name on floor-0) must fail closed
        rev_res = g.find_route(
            from_floor_id="floor-0",
            from_node_id="n-mid",
            to_floor_id="floor-0",
            to_node_id="n-shared-name",
            expected_layout_revision="rev-test-1",
        )
        self.assertFalse(rev_res["routable"])
        self.assertEqual(rev_res["reason"], "NO_SAFE_ROUTE")
        self.assertEqual(rev_res["fallback"], "STATIC_LIST_OR_SAFE_SNAP")

        # Obstacle node unreachable
        with self.assertRaises(MultiFloorEngineError) as ctx:
            g.find_route(
                from_floor_id="floor-0",
                from_node_id="n-mid",
                to_floor_id="floor-0",
                to_node_id="n-blocked",
                expected_layout_revision="rev-test-1",
            )
        self.assertIn("GOAL_NODE_UNREACHABLE", ctx.exception.code)

    def test_rec148_o03_revision_drift_halts_and_requires_resync(self) -> None:
        g = self._build_two_floor_graph()
        with self.assertRaises(MultiFloorEngineError) as ctx:
            g.find_route(
                from_floor_id="floor-0",
                from_node_id="n-shared-name",
                to_floor_id="floor-1",
                to_node_id="n-shared-name",
                expected_layout_revision="rev-stale-0",
            )
        self.assertEqual(ctx.exception.code, "REVISION_DRIFT_RESYNC_REQUIRED")
        self.assertEqual(ctx.exception.status_code, 409)

    def test_rec148_o04_unauthorized_floor_and_missing_asset_license_hold(self) -> None:
        g = self._build_two_floor_graph()
        with self.assertRaises(MultiFloorEngineError) as ctx:
            g.find_route(
                from_floor_id="floor-0",
                from_node_id="n-shared-name",
                to_floor_id="floor-1",
                to_node_id="n-shared-name",
                expected_layout_revision="rev-test-1",
                authorized_floors=frozenset({"floor-0"}),
            )
        self.assertEqual(ctx.exception.code, "UNAUTHORIZED_FLOOR_DENY")
        self.assertEqual(ctx.exception.status_code, 403)

        # Planned floor is never routable (B-AT-17)
        with self.assertRaises(MultiFloorEngineError) as ctx_planned:
            g.find_route(
                from_floor_id="floor-1",
                from_node_id="n-lift",
                to_floor_id="floor-2",
                to_node_id="n-lift",
                expected_layout_revision="rev-test-1",
            )
        self.assertEqual(ctx_planned.exception.code, "ROUTE_BLOCKED_INACTIVE_FLOOR")

        # Missing asset license HOLD
        g_unlic = self._build_two_floor_graph(asset_license_verified=False)
        with self.assertRaises(MultiFloorEngineError) as ctx_lic:
            g_unlic.validate()
        self.assertEqual(ctx_lic.exception.code, "ASSET_LICENSE_HOLD")

    def test_b06_floor_lifecycle_forbids_validating_to_published_skip(self) -> None:
        with self.assertRaises(MultiFloorEngineError) as ctx:
            validate_floor_lifecycle_transition(
                current_state="VALIDATING",
                target_state="PUBLISHED",
                has_validation_pass=True,
                approver_principal_id="human-h01",
            )
        self.assertIn("FLOOR_LIFECYCLE_SKIP_DENY", ctx.exception.code)


class MultiFloorRouterAndMultiAgentSystemTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_world_service_for_tests()
        from app.api.company_session import company_session, CompanySession
        from app.api.ceo_command_router import get_ceo_service
        from unittest.mock import patch
        fixture = CompanySession(get_ceo_service(), "human-h01", 8, 256)
        self.enterContext(patch.dict(app.dependency_overrides, {company_session: lambda: fixture}))
        self.client = TestClient(app)

    def test_world_overview_hides_restricted_floor_and_search_never_leaks(self) -> None:
        """B-AT-16, B-AT-26, B-AT-33, B-AT-36: Public viewer never sees floor-sec or agent-iv-sec."""
        r = self.client.get("/api/v1/office/world/overview", headers={"X-AIOS-Auditor-Token": "forged-token"})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        fids = [f["floor_id"] for f in data["floors"]]
        self.assertEqual(fids, ["floor-0", "floor-1", "floor-2", "floor-3"])
        self.assertNotIn("floor-sec", fids)
        self.assertEqual(data["visible_agent_count"], 8)

        # Direct snapshot of restricted floor must fail closed (404)
        r_sec = self.client.get("/api/v1/office/floors/floor-sec/snapshot")
        self.assertEqual(r_sec.status_code, 404)

        # Search for hidden IV agent returns 0 matches (no name/count leakage)
        r_search = self.client.get("/api/v1/office/search", params={"q": "independent_verifier"})
        self.assertEqual(r_search.status_code, 200)
        self.assertEqual(r_search.json()["agent_count"], 0)

    def test_floor_lifecycle_and_cas_conflict_and_archive_guard(self) -> None:
        """B-AT-02, B-AT-08, B-AT-09, B-AT-24, B-AT-27."""
        # Create new DRAFT floor -> 0 auto agents
        r_cr = self.client.post(
            "/api/v1/office/floors",
            json={"floor_id": "floor-4", "name": "Kat 4 · Ürün", "template_id": "RESEARCH_PRODUCT"},
        )
        self.assertEqual(r_cr.status_code, 201)
        self.assertEqual(r_cr.json()["auto_agents_created"], 0)

        # Stale base_revision -> 409 REVISION_CONFLICT
        r_stale = self.client.post(
            "/api/v1/office/floors/floor-4/transition",
            json={"target_state": "VALIDATING", "base_revision": "rev-999"},
        )
        self.assertEqual(r_stale.status_code, 409)
        self.assertIn("REVISION_CONFLICT", r_stale.json()["reason"])

        # Step through DRAFT -> VALIDATING
        r1 = self.client.post(
            "/api/v1/office/floors/floor-4/transition",
            json={"target_state": "VALIDATING", "base_revision": "rev-1"},
        )
        self.assertEqual(r1.status_code, 200)

        # Direct VALIDATING -> PUBLISHED forbidden
        r_skip = self.client.post(
            "/api/v1/office/floors/floor-4/transition",
            json={"target_state": "PUBLISHED", "base_revision": "rev-1", "approver_principal_id": "human-h01"},
        )
        self.assertEqual(r_skip.status_code, 400)
        self.assertIn("FLOOR_LIFECYCLE_SKIP_DENY", r_skip.json()["reason"])

        # VALIDATING -> APPROVAL_PENDING -> PUBLISHED (requires approver + license) -> ACTIVE
        r2 = self.client.post(
            "/api/v1/office/floors/floor-4/transition",
            json={"target_state": "APPROVAL_PENDING", "base_revision": "rev-1", "has_validation_pass": True},
        )
        self.assertEqual(r2.status_code, 200)

        r_no_approver = self.client.post(
            "/api/v1/office/floors/floor-4/transition",
            json={"target_state": "PUBLISHED", "base_revision": "rev-1"},
        )
        self.assertEqual(r_no_approver.status_code, 403)

        r_no_lic = self.client.post(
            "/api/v1/office/floors/floor-4/transition",
            json={"target_state": "PUBLISHED", "base_revision": "rev-1", "approver_principal_id": "human-h01", "asset_license_verified": False},
        )
        self.assertEqual(r_no_lic.status_code, 403)
        self.assertIn("ASSET_LICENSE_HOLD", r_no_lic.json()["reason"])

        r3 = self.client.post(
            "/api/v1/office/floors/floor-4/transition",
            json={"target_state": "PUBLISHED", "base_revision": "rev-1", "approver_principal_id": "human-h01"},
        )
        self.assertEqual(r3.status_code, 200)
        new_rev = r3.json()["layout_revision"]
        self.assertEqual(new_rev, "rev-2")

        r4 = self.client.post(
            "/api/v1/office/floors/floor-4/transition",
            json={"target_state": "ACTIVE", "base_revision": new_rev},
        )
        self.assertEqual(r4.status_code, 200)

        # Archiving floor-0 with active agents must be blocked after draining (B-AT-24)
        r_drain = self.client.post(
            "/api/v1/office/floors/floor-0/transition",
            json={"target_state": "DRAINING", "base_revision": new_rev},
        )
        self.assertEqual(r_drain.status_code, 200)
        r_arch = self.client.post(
            "/api/v1/office/floors/floor-0/transition",
            json={"target_state": "ARCHIVED", "base_revision": new_rev},
        )
        self.assertEqual(r_arch.status_code, 409)
        self.assertEqual(r_arch.json()["reason"], "ACTIVE_PLACEMENTS_REQUIRE_REASSIGN_BEFORE_ARCHIVE")

    def test_department_agent_dec22a_and_cross_floor_placement_move(self) -> None:
        """B-AT-04, B-AT-05, B-AT-10, B-AT-13, B-AT-15, B-AT-17."""
        r_dep = self.client.post(
            "/api/v1/office/departments",
            json={"department_id": "dept-product", "slug": "product", "name": "Ürün Stratejisi"},
        )
        self.assertEqual(r_dep.status_code, 201)
        self.assertEqual(r_dep.json()["auto_agents_created"], 0)
        self.assertFalse(r_dep.json()["auto_budget_granted"])

        # Agent without DEC-22A admission rejected
        r_unadmitted = self.client.post(
            "/api/v1/office/agents",
            json={
                "agent_instance_id": "agent-unadmitted",
                "department_id": "dept-product",
                "role": "product_pm",
                "display_name": "PM",
                "dec22a_admitted": False,
            },
        )
        self.assertEqual(r_unadmitted.status_code, 403)
        self.assertEqual(r_unadmitted.json()["reason"], "DEC22A_ADMISSION_REQUIRED_HOLD")

        # Move agent-research-0 from floor-0 to free workstation on floor-1 via portal-lift-0-1
        r_move = self.client.post(
            "/api/v1/office/placements/move",
            json={
                "agent_instance_id": "agent-research-0",
                "target_floor_id": "floor-1",
                "target_room_id": "room-frontend",
                "target_station_id": "st-room-frontend-1",
            },
        )
        self.assertEqual(r_move.status_code, 200, r_move.text)
        md = r_move.json()
        self.assertEqual(md["from_floor_id"], "floor-0")
        self.assertEqual(md["to_floor_id"], "floor-1")
        self.assertFalse(md["grants_mutated"])
        self.assertFalse(md["run_started"])
        self.assertTrue(md["route"]["routable"])
        self.assertEqual(md["route"]["portal_transitions"][0]["portal_id"], "portal-lift-0-1")

        # Moving another agent into the SAME occupied station returns 409 STATION_CAPACITY_FULL_CONFLICT
        r_dup = self.client.post(
            "/api/v1/office/placements/move",
            json={
                "agent_instance_id": "agent-engineer-0",
                "target_floor_id": "floor-1",
                "target_room_id": "room-frontend",
                "target_station_id": "st-room-frontend-1",
            },
        )
        self.assertEqual(r_dup.status_code, 409)
        self.assertEqual(r_dup.json()["reason"], "STATION_CAPACITY_FULL_CONFLICT")

        # Moving to PLANNED floor-3 denied
        r_planned = self.client.post(
            "/api/v1/office/placements/move",
            json={
                "agent_instance_id": "agent-engineer-0",
                "target_floor_id": "floor-3",
                "target_room_id": "room-lab-alpha",
                "target_station_id": "st-room-lab-alpha-1",
            },
        )
        self.assertEqual(r_planned.status_code, 409)
        self.assertEqual(r_planned.json()["reason"], "TARGET_FLOOR_NOT_ACTIVE_DENY")

    def test_multi_agent_parallel_wave_multi_floor_mock_and_sod_qa(self) -> None:
        """Execute 6-agent 3-floor parallel-wave DAG workflow (mock) + verify portal handoffs, outbox & SoD QA."""
        # SoD violation: producer as QA reviewer denied
        r_sod = self.client.post(
            "/api/v1/office/multi-agent/execute",
            json={
                "user_request": "Çok katlı mimari özeti",
                "blueprint": "multi_floor_company",
                "mode": "mock",
                "qa_reviewer_id": "agent-orchestrator-0",
            },
        )
        self.assertEqual(r_sod.status_code, 400)
        self.assertEqual(r_sod.json()["reason"], "QA_SEPARATION_OF_DUTIES_DENY")

        # Valid 6-agent 3-floor parallel-wave execution
        r = self.client.post(
            "/api/v1/office/multi-agent/execute",
            json={
                "user_request": "Çok katlı çoklu ajan mimarisi için stratejik özet üret.",
                "blueprint": "multi_floor_company",
                "mode": "mock",
                "concurrent_run_quota": 3,
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["wave_count"], 4)
        self.assertEqual(data["waves"][1]["parallel_tasks"], 3)  # Wave 2 runs 3 agents in parallel across floor-0 & floor-1!
        self.assertEqual(data["floors_touched"], ["floor-0", "floor-1", "floor-2"])
        self.assertGreaterEqual(data["cross_floor_handoff_count"], 4)
        self.assertEqual(data["qa_verdict"]["verdict"], "PASS")
        self.assertTrue(data["qa_verdict"]["separation_of_duties_verified"])
        self.assertFalse(data["qa_verdict"]["iv_verified"])  # B-AT-22
        self.assertTrue(data["qa_verdict"]["human_approval_required"])
        self.assertFalse(data["all_real_local_model"])
        self.assertTrue(data["any_mock_used"])
        self.assertFalse(data["spend_allowed"])
        self.assertFalse(data["external_egress"])

        # Outbox events emitted and readable
        ev_r = self.client.get("/api/v1/office/events", params={"since_seq": 0})
        self.assertEqual(ev_r.status_code, 200)
        etypes = {e["event_type"] for e in ev_r.json()["events"]}
        self.assertTrue({"run.started", "portal.transit", "run.completed", "verification.decided"}.issubset(etypes))

        # Runs readback
        runs_r = self.client.get("/api/v1/office/multi-agent/runs")
        self.assertEqual(runs_r.status_code, 200)
        self.assertEqual(runs_r.json()["count"], 1)

        # Core 4 blueprint (G0) also passes
        r_g0 = self.client.post(
            "/api/v1/office/multi-agent/execute",
            json={"user_request": "Çekirdek 4 ajan kontrolü", "blueprint": "core_4", "mode": "mock"},
        )
        self.assertEqual(r_g0.status_code, 200, r_g0.text)
        self.assertEqual(r_g0.json()["floors_touched"], ["floor-0"])
        self.assertEqual(r_g0.json()["waves"][1]["parallel_tasks"], 2)

    @unittest.skipUnless(os.environ.get("AIOS_LIVE_OLLAMA_TEST") == "1", "AIOS_LIVE_OLLAMA_TEST!=1")
    def test_multi_agent_multi_floor_live_local_ollama_qwen(self) -> None:
        """Real local Ollama (`qwen2.5-coder:3b`) 6-agent 3-floor parallel-wave execution."""
        r = self.client.post(
            "/api/v1/office/multi-agent/execute",
            json={
                "user_request": "AI Company OS çok katlı mimarisi için 2 maddelik teknik değerlendirme yap.",
                "blueprint": "multi_floor_company",
                "mode": "ollama",
                "model_name": "qwen2.5-coder:3b",
                "concurrent_run_quota": 2,
                "max_output_tokens_per_stage": 48,
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertTrue(data["all_real_local_model"])
        self.assertFalse(data["any_mock_used"])
        self.assertEqual(data["floors_touched"], ["floor-0", "floor-1", "floor-2"])
        self.assertGreaterEqual(data["cross_floor_handoff_count"], 4)
        self.assertEqual(data["qa_verdict"]["verdict"], "PASS")
        self.assertGreater(data["total_tokens"], 0)
        self.assertFalse(data["spend_allowed"])


if __name__ == "__main__":
    unittest.main()
