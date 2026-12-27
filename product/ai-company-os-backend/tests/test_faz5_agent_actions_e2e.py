"""Phase 2 / Faz 5 E2E Tests: Server-Authoritative action_context, Principal Authz & Agent Approve/Reject/Retry."""
from __future__ import annotations

import re
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.ceo_command_router import get_ceo_service, reset_ceo_service_for_tests
from app.api.company_session import CompanySession, company_session
from app.api.multi_floor_office_router import reset_world_service_for_tests
from app.main import app

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


class Faz5AgentActionsE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        reset_world_service_for_tests()
        reset_ceo_service_for_tests()
        self.ceo = get_ceo_service()
        self.fixture = CompanySession(self.ceo, "human-ceo-h01", 8, 256)
        self.enterContext(patch.dict(app.dependency_overrides, {company_session: lambda: self.fixture}))
        self.client = TestClient(app)

    def _overview(self) -> dict:
        r = self.client.get("/api/v1/office/world/overview")
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_01_world_overview_exposes_server_action_context_and_hides_restricted(self) -> None:
        ov = self._overview()
        ctx = ov.get("action_context")
        self.assertIsInstance(ctx, dict)
        self.assertEqual(ctx["actor_principal_id"], "human-ceo-h01")
        ev = ctx["evidence_by_agent"]
        self.assertEqual(len(ev), 8)
        self.assertNotIn("agent-iv-sec", ev)
        for digest in ev.values():
            self.assertRegex(digest, _SHA256_RE)

    def test_02_approve_reject_retry_full_e2e_lifecycle(self) -> None:
        world = self.ceo.world
        world.agents["agent-engineer-0"]["operational_state"] = "APPROVAL_PENDING"
        world.agents["agent-research-0"]["operational_state"] = "APPROVAL_PENDING"
        ov1 = self._overview()
        rev = ov1["active_revision"]
        ev1 = ov1["action_context"]["evidence_by_agent"]

        # 1) APPROVE: APPROVAL_PENDING -> RUNNING
        r_app = self.client.post(
            "/api/v1/office/agents/agent-engineer-0/approve",
            json={
                "actor_principal_id": "human-ceo-h01",
                "evidence_digest": ev1["agent-engineer-0"],
                "reason": "e2e_h01_approve_verified",
                "expected_layout_revision": rev,
            },
        )
        self.assertEqual(r_app.status_code, 200, r_app.text)
        b_app = r_app.json()
        self.assertEqual(b_app["outcome"], "ALLOWED")
        self.assertEqual(b_app["policy_verdict"], "ALLOW")
        self.assertEqual(b_app["prior_state"], "APPROVAL_PENDING")
        self.assertEqual(b_app["next_state"], "RUNNING")
        self.assertRegex(b_app["decision_evidence_digest"], _SHA256_RE)
        self.assertFalse(b_app["spend_allowed"])
        self.assertFalse(b_app["external_egress"])

        # 2) REJECT: APPROVAL_PENDING -> BLOCKED
        r_rej = self.client.post(
            "/api/v1/office/agents/agent-research-0/reject",
            json={
                "actor_principal_id": "human-ceo-h01",
                "evidence_digest": ev1["agent-research-0"],
                "reason": "e2e_h01_reject_verified",
                "expected_layout_revision": rev,
            },
        )
        self.assertEqual(r_rej.status_code, 200, r_rej.text)
        b_rej = r_rej.json()
        self.assertEqual(b_rej["prior_state"], "APPROVAL_PENDING")
        self.assertEqual(b_rej["next_state"], "BLOCKED")

        # 3) Old evidence digest cannot be replayed on RETRY (must read fresh action_context)
        r_stale_ev = self.client.post(
            "/api/v1/office/agents/agent-research-0/retry",
            json={
                "actor_principal_id": "human-ceo-h01",
                "evidence_digest": ev1["agent-research-0"],
                "reason": "e2e_retry_stale_digest",
                "expected_layout_revision": rev,
            },
        )
        self.assertEqual(r_stale_ev.status_code, 409)
        self.assertEqual(r_stale_ev.json()["reason"], "EVIDENCE_DIGEST_MISMATCH_DENY")

        # 4) RETRY with fresh server action_context: BLOCKED -> RUNNING
        ov2 = self._overview()
        ev2 = ov2["action_context"]["evidence_by_agent"]
        self.assertNotEqual(ev2["agent-research-0"], ev1["agent-research-0"])
        r_ret = self.client.post(
            "/api/v1/office/agents/agent-research-0/retry",
            json={
                "actor_principal_id": "human-ceo-h01",
                "evidence_digest": ev2["agent-research-0"],
                "reason": "e2e_h01_retry_verified",
                "expected_layout_revision": rev,
            },
        )
        self.assertEqual(r_ret.status_code, 200, r_ret.text)
        b_ret = r_ret.json()
        self.assertEqual(b_ret["prior_state"], "BLOCKED")
        self.assertEqual(b_ret["next_state"], "RUNNING")

    def test_03_fail_closed_principal_spoofing_stale_revision_and_state_guards(self) -> None:
        world = self.ceo.world
        world.agents["agent-engineer-0"]["operational_state"] = "APPROVAL_PENDING"
        ov = self._overview()
        rev = ov["active_revision"]
        digest = ov["action_context"]["evidence_by_agent"]["agent-engineer-0"]

        # Spoofed principal != session.principal -> 403
        r_spoof = self.client.post(
            "/api/v1/office/agents/agent-engineer-0/approve",
            json={
                "actor_principal_id": "human-h01-spoofed",
                "evidence_digest": digest,
                "reason": "spoofed_actor_attempt",
                "expected_layout_revision": rev,
            },
        )
        self.assertEqual(r_spoof.status_code, 403)
        self.assertEqual(r_spoof.json()["reason"], "ACTOR_PRINCIPAL_MISMATCH_DENY")

        # Stale layout revision -> 409
        r_rev = self.client.post(
            "/api/v1/office/agents/agent-engineer-0/approve",
            json={
                "actor_principal_id": "human-ceo-h01",
                "evidence_digest": digest,
                "reason": "stale_revision_attempt",
                "expected_layout_revision": "rev-999",
            },
        )
        self.assertEqual(r_rev.status_code, 409)
        self.assertEqual(r_rev.json()["reason"], "STALE_LAYOUT_REVISION_CONFLICT")

        # Invalid state (IDLE cannot be approved) -> 409
        idle_digest = ov["action_context"]["evidence_by_agent"]["agent-qa-0"]
        r_idle = self.client.post(
            "/api/v1/office/agents/agent-qa-0/approve",
            json={
                "actor_principal_id": "human-ceo-h01",
                "evidence_digest": idle_digest,
                "reason": "approve_idle_should_fail",
                "expected_layout_revision": rev,
            },
        )
        self.assertEqual(r_idle.status_code, 409)
        self.assertEqual(r_idle.json()["reason"], "AGENT_NOT_IN_APPROVAL_PENDING_STATE")

        # Restricted agent hidden under PUBLIC scope -> 404
        r_sec = self.client.post(
            "/api/v1/office/agents/agent-iv-sec/approve",
            json={
                "actor_principal_id": "human-ceo-h01",
                "evidence_digest": digest,
                "reason": "restricted_agent_probe",
                "expected_layout_revision": rev,
            },
        )
        self.assertEqual(r_sec.status_code, 404)
        self.assertEqual(r_sec.json()["reason"], "AGENT_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
