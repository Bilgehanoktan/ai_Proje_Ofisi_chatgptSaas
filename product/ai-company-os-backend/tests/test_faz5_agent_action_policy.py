"""Faz 5 — Authorized Agent Actions (APPROVE / REJECT / RETRY), Policy Engine & Evidence Verification tests."""
from __future__ import annotations

import hashlib
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.company_session import CompanySession, company_session
from app.core.orchestrator.ceo_command_engine import CeoCommandService
from app.api.multi_floor_office_router import reset_world_service_for_tests, router


def _make_digest(label: str) -> str:
    return f"sha256:{hashlib.sha256(label.encode('utf-8')).hexdigest()}"


class TestFaz5AgentActionPolicy(unittest.TestCase):
    def setUp(self) -> None:
        self.svc = reset_world_service_for_tests()
        app = FastAPI()
        app.include_router(router)
        self.ceo = CeoCommandService(world=self.svc)
        self.principal = "human-h01-approver"
        # Simulate an independently authenticated actor. Never infer it from the payload.
        app.dependency_overrides[company_session] = lambda: CompanySession(
            self.ceo, self.principal, 8, 256, workitem_id="synthetic-faz5", t1_dispatch_authorized=True,
        )
        self.client = TestClient(app)
        # Pick first public agent on floor-0
        self.agent_id = next(
            aid for aid, ag in self.svc.agents.items() if ag["visibility_scope"] == "PUBLIC"
        )
        self.rev = self.svc.active_revision

    def evidence(self) -> str:
        response = self.client.get("/api/v1/office/world/overview")
        self.assertEqual(response.status_code, 200)
        return response.json()["action_context"]["evidence_by_agent"][self.agent_id]

    def test_unauthenticated_action_and_dispatch_are_denied(self) -> None:
        app = FastAPI()
        app.include_router(router)
        with TestClient(app) as client:
            for endpoint in (f"agents/{self.agent_id}/approve", "multi-agent/execute"):
                response = client.post(f"/api/v1/office/{endpoint}", json={"actor_principal_id": self.principal})
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json()["detail"], "SESSION_REQUIRED")

    def test_operator_cannot_claim_h01_identity(self) -> None:
        self.svc.agents[self.agent_id]["operational_state"] = "APPROVAL_PENDING"
        self.principal = "human-operator-1"
        response = self.client.post(f"/api/v1/office/agents/{self.agent_id}/approve", json={
            "actor_principal_id": "human-h01-approver",
            "evidence_digest": _make_digest("operator-mismatch"),
            "expected_layout_revision": self.rev,
            "reason": "Synthetic identity mismatch",
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["reason"], "ACTOR_PRINCIPAL_MISMATCH_DENY")
        self.assertEqual(self.svc.agents[self.agent_id]["operational_state"], "APPROVAL_PENDING")

    def test_approve_requires_h01_and_approval_pending_and_valid_sha256(self) -> None:
        # IDLE agent cannot be approved (409)
        r_idle = self.client.post(
            f"/api/v1/office/agents/{self.agent_id}/approve",
            json={
                "actor_principal_id": "human-h01-approver",
                "evidence_digest": self.evidence(),
                "reason": "H01 approval check",
                "expected_layout_revision": self.rev,
            },
        )
        self.assertEqual(r_idle.status_code, 409)
        self.assertEqual(r_idle.json()["reason"], "AGENT_NOT_IN_APPROVAL_PENDING_STATE")

        # Move agent into APPROVAL_PENDING
        self.svc.agents[self.agent_id]["operational_state"] = "APPROVAL_PENDING"

        # Autonomous agent principal must be denied (403)
        pending_evidence = self.evidence()
        self.principal = "agent-orchestrator"
        r_bot = self.client.post(
            f"/api/v1/office/agents/{self.agent_id}/approve",
            json={
                "actor_principal_id": "agent-orchestrator",
                "evidence_digest": pending_evidence,
                "reason": "Self approval attempt",
                "expected_layout_revision": self.rev,
            },
        )
        self.assertEqual(r_bot.status_code, 403)

        # Operator cannot approve H01 decision (403)
        self.principal = "human-operator-1"
        r_op = self.client.post(
            f"/api/v1/office/agents/{self.agent_id}/approve",
            json={
                "actor_principal_id": "human-operator-1",
                "evidence_digest": pending_evidence,
                "reason": "Operator trying H01 approve",
                "expected_layout_revision": self.rev,
            },
        )
        self.assertEqual(r_op.status_code, 403)
        self.assertEqual(r_op.json()["reason"], "H01_APPROVER_ROLE_REQUIRED_DENY")

        # Malformed digest rejected (422)
        self.principal = "human-h01-approver"
        r_bad_digest = self.client.post(
            f"/api/v1/office/agents/{self.agent_id}/approve",
            json={
                "actor_principal_id": "human-h01-approver",
                "evidence_digest": "not-a-sha256",
                "reason": "Bad digest test",
                "expected_layout_revision": self.rev,
            },
        )
        self.assertEqual(r_bad_digest.status_code, 422)

        # Stale layout revision rejected (409)
        r_stale = self.client.post(
            f"/api/v1/office/agents/{self.agent_id}/approve",
            json={
                "actor_principal_id": "human-h01-approver",
                "evidence_digest": self.evidence(),
                "reason": "Stale revision check",
                "expected_layout_revision": "stale-rev-0",
            },
        )
        self.assertEqual(r_stale.status_code, 409)
        self.assertEqual(r_stale.json()["reason"], "STALE_LAYOUT_REVISION_CONFLICT")

        # Valid H01 approve succeeds (200) and produces decision_evidence_digest
        ev = self.evidence()
        r_ok = self.client.post(
            f"/api/v1/office/agents/{self.agent_id}/approve",
            json={
                "actor_principal_id": "human-h01-approver",
                "evidence_digest": ev,
                "reason": "Verified QA evidence and approved execution",
                "expected_layout_revision": self.rev,
            },
        )
        self.assertEqual(r_ok.status_code, 200)
        body = r_ok.json()
        self.assertEqual(body["outcome"], "ALLOWED")
        self.assertEqual(body["prior_state"], "APPROVAL_PENDING")
        self.assertEqual(body["next_state"], "RUNNING")
        self.assertTrue(body["decision_evidence_digest"].startswith("sha256:"))
        self.assertEqual(self.svc.agents[self.agent_id]["operational_state"], "RUNNING")

    def test_reject_and_retry_flow_with_operator_policy(self) -> None:
        self.svc.agents[self.agent_id]["operational_state"] = "APPROVAL_PENDING"

        self.principal = "human-ceo-primary"
        r_rej = self.client.post(
            f"/api/v1/office/agents/{self.agent_id}/reject",
            json={
                "actor_principal_id": "human-ceo-primary",
                "evidence_digest": self.evidence(),
                "reason": "Missing compliance signoff",
                "expected_layout_revision": self.rev,
            },
        )
        self.assertEqual(r_rej.status_code, 200)
        self.assertEqual(r_rej.json()["next_state"], "BLOCKED")

        # Operator can retry BLOCKED agent -> RUNNING
        self.principal = "human-operator-ops"
        r_retry = self.client.post(
            f"/api/v1/office/agents/{self.agent_id}/retry",
            json={
                "actor_principal_id": "human-operator-ops",
                "evidence_digest": self.evidence(),
                "reason": "Compliance signoff attached, retrying stage",
                "expected_layout_revision": self.rev,
            },
        )
        self.assertEqual(r_retry.status_code, 200)
        self.assertEqual(r_retry.json()["prior_state"], "BLOCKED")
        self.assertEqual(r_retry.json()["next_state"], "RUNNING")

    def test_dynamic_delegation_hierarchy_selects_specialists_and_enforces_sod(self) -> None:
        resp = self.client.post(
            "/api/v1/office/multi-agent/execute",
            json={
                "user_request": "Yeni API güvenliği, backend kod mimarisi ve uyum denetimi raporu hazırla",
                "mode": "mock",
                "blueprint": "dynamic_delegation",
                "qa_reviewer_id": "qa-independent-auditor",
            },
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["blueprint"], "dynamic_delegation")
        tree = body["delegation_tree"]
        self.assertEqual(tree["root_authority"], "H01 (İnsan CEO)")
        self.assertEqual(tree["orchestrator_id"], "agent-orchestrator-0")
        self.assertGreaterEqual(len(tree["delegated_specialists"]), 2)
        self.assertEqual(tree["independent_sod_qa_id"], "qa-independent-auditor")
        self.assertEqual(body["qa_verdict"]["verdict"], "PASS")
        self.assertTrue(body["qa_verdict"]["separation_of_duties_verified"])


if __name__ == "__main__":
    unittest.main()
