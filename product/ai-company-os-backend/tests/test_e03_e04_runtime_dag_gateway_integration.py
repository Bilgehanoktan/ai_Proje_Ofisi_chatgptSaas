"""E03-06/E03-08 & E04-07/E04-09/E04-10 + Skill/Memory integration tests.

Covers all mandatory scenarios from the 2026-12-14 Antigravity execution plan:
  - Cyclic DAG, incomplete prerequisite, wrong agent/role/capability, stale lease,
    duplicate dispatch, cancel, retry, restart recovery, UNKNOWN no-auto-retry
  - Authorized DEV AgentRun, unauthorized/revoked agent, invalid model capability/profile,
    insufficient budget HOLD, provider timeout controlled error, invalid fallback DENY,
    idempotent repeated invocation, WorkItem/AgentRun result binding, synthetic output isolation,
    and Skill/Memory metadata-only checkpoint (retrieval_allowed=False).
"""
from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.core.agent_runtime.execution_coordinator import (
    AgentProfile,
    AgentRunExecutionCoordinator,
    DagTaskNode,
    ExecutionCoordinatorError,
    ModelProfileSpec,
)
from app.core.agent_runtime.lifecycle import RunState
from app.engines.model_gateway.provider_contract import ProviderKind
from app.main import app


class E03E04RuntimeDagGatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.coord = AgentRunExecutionCoordinator(tenant_id="tenant-a", project_id="proj-1")
        self.nodes = [
            DagTaskNode(
                task_id="t-research",
                workitem_id="wi-100",
                required_role="research",
                required_capabilities=frozenset({"web_synthesis"}),
                depends_on=(),
                allowed_skills=frozenset({"research.summarize"}),
            ),
            DagTaskNode(
                task_id="t-draft",
                workitem_id="wi-100",
                required_role="engineer",
                required_capabilities=frozenset({"report_draft"}),
                depends_on=("t-research",),
                allowed_skills=frozenset({"doc.draft"}),
            ),
        ]
        self.research_agent = AgentProfile(
            agent_instance_id="agent-res-1",
            tenant_id="tenant-a",
            project_id="proj-1",
            role="research",
            capabilities=frozenset({"web_synthesis"}),
            grant_active=True,
            allowed_skills=frozenset({"research.summarize"}),
        )
        self.engineer_agent = AgentProfile(
            agent_instance_id="agent-eng-1",
            tenant_id="tenant-a",
            project_id="proj-1",
            role="engineer",
            capabilities=frozenset({"report_draft"}),
            grant_active=True,
            allowed_skills=frozenset({"doc.draft"}),
        )
        self.models = {
            "sample-research-v1": ModelProfileSpec(
                profile_id="sample-research-v1",
                profile_pin="sha256:" + "a" * 64,
                provider=ProviderKind.SAMPLE,
                capabilities=frozenset({"reasoning", "json"}),
                estimated_cost_micro_usd=250,
            ),
            "sample-fallback-v1": ModelProfileSpec(
                profile_id="sample-fallback-v1",
                profile_pin="sha256:" + "b" * 64,
                provider=ProviderKind.SAMPLE,
                capabilities=frozenset({"reasoning", "json"}),
                estimated_cost_micro_usd=200,
            ),
            "external-paid-v1": ModelProfileSpec(
                profile_id="external-paid-v1",
                profile_pin="sha256:" + "c" * 64,
                provider=ProviderKind.OPENAI,
                capabilities=frozenset({"reasoning", "json"}),
                estimated_cost_micro_usd=500,
            ),
        }

    def test_e03_08_cyclic_dag_and_incomplete_prerequisite_denied(self) -> None:
        cyclic = [
            DagTaskNode("a", "wi-1", "research", frozenset(), depends_on=("b",)),
            DagTaskNode("b", "wi-1", "research", frozenset(), depends_on=("a",)),
        ]
        with self.assertRaises(ExecutionCoordinatorError) as cm:
            self.coord.register_dag(cyclic)
        self.assertIn("DAG_CYCLE_DETECTED", cm.exception.code)

        self.coord.register_dag(self.nodes)
        with self.assertRaises(ExecutionCoordinatorError) as cm2:
            self.coord.dispatch_run(run_id="run-draft-early", task_id="t-draft", agent=self.engineer_agent, lease_fence=1)
        self.assertIn("DAG_PREREQUISITE_INCOMPLETE", cm2.exception.code)

    def test_e03_06_wrong_agent_duplicate_dispatch_stale_lease_and_cancel(self) -> None:
        self.coord.register_dag(self.nodes)
        # Wrong role/capability agent
        with self.assertRaises(ExecutionCoordinatorError) as cm_role:
            self.coord.dispatch_run(run_id="run-bad-role", task_id="t-research", agent=self.engineer_agent, lease_fence=1)
        self.assertIn("AGENT_ROLE_MISMATCH_DENY", cm_role.exception.code)

        # Valid dispatch
        rec = self.coord.dispatch_run(run_id="run-1", task_id="t-research", agent=self.research_agent, lease_fence=10)
        self.assertEqual(rec.state, RunState.ADMITTED)

        # Duplicate dispatch on same task denied
        with self.assertRaises(ExecutionCoordinatorError) as cm_dup:
            self.coord.dispatch_run(run_id="run-1-dup", task_id="t-research", agent=self.research_agent, lease_fence=11)
        self.assertIn("DUPLICATE_DISPATCH_DENIED", cm_dup.exception.code)

        # Stale lease rejected
        with self.assertRaises(ExecutionCoordinatorError) as cm_stale:
            self.coord.start_run(run_id="run-1", lease_fence=9)
        self.assertEqual(cm_stale.exception.code, "STALE_LEASE_FENCE_DENIED")

        # Cancel stops execution and is idempotent
        self.coord.cancel_run(run_id="run-1")
        self.coord.cancel_run(run_id="run-1")
        with self.assertRaises(ExecutionCoordinatorError) as cm_can:
            self.coord.start_run(run_id="run-1", lease_fence=10)
        self.assertEqual(cm_can.exception.code, "RUN_ALREADY_CANCELLED_DENY")

    def test_e04_07_09_10_full_authorized_dev_chain_idempotency_and_restart_recovery(self) -> None:
        self.coord.register_dag(self.nodes)
        self.coord.dispatch_run(run_id="run-10", task_id="t-research", agent=self.research_agent, lease_fence=1)
        self.coord.start_run(run_id="run-10", lease_fence=1)

        # First invocation
        r1 = self.coord.evaluate_model_invocation(
            run_id="run-10",
            lease_fence=1,
            idempotency_key="inv-k1",
            agent=self.research_agent,
            model_registry=self.models,
            requested_profile_id="sample-research-v1",
            expected_profile_pin="sha256:" + "a" * 64,
            required_model_capabilities=frozenset({"reasoning"}),
            available_budget_micro_usd=1000,
            prompt_payload={"query": "ai market"},
        )
        self.assertEqual(r1["outcome"], "DEV_SAMPLE_INVOCATION_RECEIPT")
        self.assertTrue(r1["synthetic_output"])
        self.assertFalse(r1["authoritative_real_output"])
        self.assertFalse(r1["idempotent_replay"])

        # Repeated invocation returns same receipt without duplicate effect
        r2 = self.coord.evaluate_model_invocation(
            run_id="run-10",
            lease_fence=1,
            idempotency_key="inv-k1",
            agent=self.research_agent,
            model_registry=self.models,
            requested_profile_id="sample-research-v1",
            expected_profile_pin="sha256:" + "a" * 64,
            required_model_capabilities=frozenset({"reasoning"}),
            available_budget_micro_usd=1000,
            prompt_payload={"query": "ai market"},
        )
        self.assertTrue(r2["idempotent_replay"])
        self.assertEqual(r2["input_digest"], r1["input_digest"])

        # Skill + Memory metadata-only checkpoint
        chk = self.coord.execute_skill_and_checkpoint_memory(
            run_id="run-10",
            lease_fence=1,
            agent=self.research_agent,
            skill_id="research.summarize",
            skill_version="1.0.0",
            memory_metadata={"tenant_id": "tenant-a", "project_id": "proj-1", "snapshot_rev": 1},
        )
        self.assertFalse(chk["retrieval_allowed"])
        self.assertTrue(chk["checkpoint_digest"].startswith("sha256:"))

        # Unauthorized skill & cross-tenant memory denied
        with self.assertRaises(ExecutionCoordinatorError) as cm_sk:
            self.coord.execute_skill_and_checkpoint_memory(
                run_id="run-10",
                lease_fence=1,
                agent=self.research_agent,
                skill_id="forbidden.shell",
                skill_version="1.0.0",
                memory_metadata={"tenant_id": "tenant-a", "project_id": "proj-1"},
            )
        self.assertIn("SKILL_PERMISSION_DENIED", cm_sk.exception.code)

        with self.assertRaises(ExecutionCoordinatorError) as cm_mem:
            self.coord.execute_skill_and_checkpoint_memory(
                run_id="run-10",
                lease_fence=1,
                agent=self.research_agent,
                skill_id="research.summarize",
                skill_version="1.0.0",
                memory_metadata={"tenant_id": "tenant-b", "project_id": "proj-1"},
            )
        self.assertEqual(cm_mem.exception.code, "MEMORY_SCOPE_MISMATCH_DENY")

        # Result binding rejects wrong workitem_id, accepts matching idempotently
        with self.assertRaises(ExecutionCoordinatorError) as cm_wi:
            self.coord.complete_run(run_id="run-10", lease_fence=1, workitem_id="wi-wrong", result_payload={"ok": True})
        self.assertEqual(cm_wi.exception.code, "RESULT_WORKITEM_MISMATCH_DENY")

        c1 = self.coord.complete_run(run_id="run-10", lease_fence=1, workitem_id="wi-100", result_payload={"ok": True})
        c2 = self.coord.complete_run(run_id="run-10", lease_fence=1, workitem_id="wi-100", result_payload={"ok": True})
        self.assertFalse(c1["idempotent_replay"])
        self.assertTrue(c2["idempotent_replay"])

        # Restart recovery preserves completed task and unlocks dependent t-draft
        snap = self.coord.export_durable_state()
        recovered = AgentRunExecutionCoordinator.recover_from_durable_state(snap, self.nodes)
        draft_rec = recovered.dispatch_run(run_id="run-20", task_id="t-draft", agent=self.engineer_agent, lease_fence=2)
        self.assertEqual(draft_rec.state, RunState.ADMITTED)

    def test_e04_negative_matrix_budget_timeout_fallback_revoked_and_unknown(self) -> None:
        self.coord.register_dag(self.nodes)
        self.coord.dispatch_run(run_id="run-neg", task_id="t-research", agent=self.research_agent, lease_fence=1)
        self.coord.start_run(run_id="run-neg", lease_fence=1)

        # Invalid profile pin -> DENY
        with self.assertRaises(ExecutionCoordinatorError) as cm_pin:
            self.coord.evaluate_model_invocation(
                run_id="run-neg", lease_fence=1, idempotency_key="k-pin", agent=self.research_agent,
                model_registry=self.models, requested_profile_id="sample-research-v1",
                expected_profile_pin="sha256:" + "0" * 64, required_model_capabilities=frozenset({"reasoning"}),
                available_budget_micro_usd=1000, prompt_payload={"q": 1},
            )
        self.assertEqual(cm_pin.exception.code, "INVALID_MODEL_PROFILE_OR_PIN_DENY")

        # Wrong model capability -> DENY
        with self.assertRaises(ExecutionCoordinatorError) as cm_cap:
            self.coord.evaluate_model_invocation(
                run_id="run-neg", lease_fence=1, idempotency_key="k-cap", agent=self.research_agent,
                model_registry=self.models, requested_profile_id="sample-research-v1",
                expected_profile_pin="sha256:" + "a" * 64, required_model_capabilities=frozenset({"vision"}),
                available_budget_micro_usd=1000, prompt_payload={"q": 1},
            )
        self.assertEqual(cm_cap.exception.code, "MODEL_CAPABILITY_MISMATCH_DENY")

        # Insufficient budget -> HOLD
        with self.assertRaises(ExecutionCoordinatorError) as cm_bud:
            self.coord.evaluate_model_invocation(
                run_id="run-neg", lease_fence=1, idempotency_key="k-bud", agent=self.research_agent,
                model_registry=self.models, requested_profile_id="sample-research-v1",
                expected_profile_pin="sha256:" + "a" * 64, required_model_capabilities=frozenset({"reasoning"}),
                available_budget_micro_usd=100, prompt_payload={"q": 1},
            )
        self.assertEqual(cm_bud.exception.code, "INSUFFICIENT_BUDGET_HOLD")
        self.assertEqual(cm_bud.exception.decision, "HOLD")

        # Invalid fallback (external paid provider) -> DENY
        with self.assertRaises(ExecutionCoordinatorError) as cm_fb:
            self.coord.evaluate_model_invocation(
                run_id="run-neg", lease_fence=1, idempotency_key="k-fb", agent=self.research_agent,
                model_registry=self.models, requested_profile_id="sample-research-v1",
                expected_profile_pin="sha256:" + "a" * 64, required_model_capabilities=frozenset({"reasoning"}),
                available_budget_micro_usd=1000, prompt_payload={"q": 1},
                simulate_timeout=True, fallback_profile_id="external-paid-v1",
            )
        self.assertEqual(cm_fb.exception.code, "INVALID_FALLBACK_PROFILE_DENY")

        # Revoked grant -> DENY
        revoked = AgentProfile(
            agent_instance_id="agent-res-1", tenant_id="tenant-a", project_id="proj-1",
            role="research", capabilities=frozenset({"web_synthesis"}), grant_active=False,
        )
        with self.assertRaises(ExecutionCoordinatorError) as cm_rev:
            self.coord.evaluate_model_invocation(
                run_id="run-neg", lease_fence=1, idempotency_key="k-rev", agent=revoked,
                model_registry=self.models, requested_profile_id="sample-research-v1",
                expected_profile_pin="sha256:" + "a" * 64, required_model_capabilities=frozenset({"reasoning"}),
                available_budget_micro_usd=1000, prompt_payload={"q": 1},
            )
        self.assertEqual(cm_rev.exception.code, "AGENT_GRANT_REVOKED_DENY")

        # Provider timeout without fallback -> controlled error + safe retry allowed
        tout = self.coord.evaluate_model_invocation(
            run_id="run-neg", lease_fence=1, idempotency_key="k-to", agent=self.research_agent,
            model_registry=self.models, requested_profile_id="sample-research-v1",
            expected_profile_pin="sha256:" + "a" * 64, required_model_capabilities=frozenset({"reasoning"}),
            available_budget_micro_usd=1000, prompt_payload={"q": 1}, simulate_timeout=True,
        )
        self.assertEqual(tout["outcome"], "PROVIDER_TIMEOUT_CONTROLLED_ERROR")
        retried = self.coord.retry_run(run_id="run-neg", new_run_id="run-neg-r2", agent=self.research_agent, new_lease_fence=2)
        self.assertEqual(retried.retry_count, 1)

        # UNKNOWN outcome forbids unsafe automatic retry
        self.coord.start_run(run_id="run-neg-r2", lease_fence=2)
        self.coord.mark_unknown_outcome(run_id="run-neg-r2", lease_fence=2, reason="TRANSPORT_RESET_AT_COMMIT")
        with self.assertRaises(ExecutionCoordinatorError) as cm_unk:
            self.coord.retry_run(run_id="run-neg-r2", new_run_id="run-neg-r3", agent=self.research_agent, new_lease_fence=3)
        self.assertEqual(cm_unk.exception.code, "UNKNOWN_AUTO_RETRY_FORBIDDEN")

    def test_fastapi_runtime_coordinate_consumer_wiring(self) -> None:
        client = TestClient(app)
        pin = "sha256:" + "a" * 64
        payload = {
            "tenant_id": "tenant-a",
            "project_id": "proj-1",
            "workitem_id": "wi-200",
            "task_id": "t1",
            "run_id": "run-http-1",
            "nodes": [
                {
                    "task_id": "t1",
                    "required_role": "research",
                    "required_capabilities": ["web_synthesis"],
                    "depends_on": [],
                }
            ],
            "agent": {
                "agent_instance_id": "ag-1",
                "role": "research",
                "capabilities": ["web_synthesis"],
            },
            "model": {
                "profile_id": "sample-v1",
                "profile_pin": pin,
                "expected_profile_pin": pin,
                "provider": "SAMPLE",
                "capabilities": ["reasoning"],
                "required_capabilities": ["reasoning"],
                "estimated_cost_micro_usd": 200,
            },
            "prompt_payload": {"q": "status"},
        }
        r = client.post("/api/v1/worktypes/runtime/coordinate", json=payload)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["outcome"], "RUNTIME_COORDINATED_D0")
        self.assertTrue(body["invocation_receipt"]["synthetic_output"])
        self.assertFalse(body["invocation_receipt"]["authoritative_real_output"])

        # Client-supplied authority override -> 422
        bad_auth = dict(payload, available_budget_micro_usd=999999)
        r_bad = client.post("/api/v1/worktypes/runtime/coordinate", json=bad_auth)
        self.assertEqual(r_bad.status_code, 422)
        self.assertEqual(r_bad.json()["reason"], "CLIENT_AUTHORITY_OVERRIDE_FORBIDDEN")

        # Server-side budget cap (1000) exceeded -> 409 HOLD
        over_budget = dict(payload)
        over_budget["model"] = dict(payload["model"], estimated_cost_micro_usd=2500)
        r_hold = client.post("/api/v1/worktypes/runtime/coordinate", json=over_budget)
        self.assertEqual(r_hold.status_code, 409)
        self.assertEqual(r_hold.json()["reason"], "INSUFFICIENT_BUDGET_HOLD")


if __name__ == "__main__":
    unittest.main()
