"""Targeted DEV tests for Scheduler root run_id == AgentRun Scope run_id in workitem_pipeline.py."""
from __future__ import annotations

import unittest

from app.core.agent_runtime.lifecycle import RunObservation, RunState, Scope
from app.core.orchestrator.workitem_pipeline import (
    WorkItemReadbackObservation,
    verify_scheduler_agent_root_run,
    verify_workitem_readback_binding,
)


class WorkItemPipelineRootRunIdTests(unittest.TestCase):
    def _scope(self, task_id: str, run_id: str) -> Scope:
        return Scope(
            "tenant-demo",
            "company-demo",
            "DEV",
            "plan-v1",
            task_id,
            run_id,
            "demo-agent",
            "human-demo",
        )

    def test_same_root_run_id_matches_with_separate_task_id(self) -> None:
        root_run = "demo-wi-abc123"
        sched_obs = (
            RunObservation(self._scope("task-root", root_run), RunState.QUEUED, 0, 0),
            RunObservation(self._scope("task-child", root_run), RunState.QUEUED, 0, 0),
        )
        agent_scope = self._scope("task-root", root_run)
        verify_scheduler_agent_root_run(sched_obs, agent_scope)
        self.assertEqual(sched_obs[0].scope.run_id, agent_scope.run_id)
        self.assertEqual(sched_obs[0].scope.task_id, "task-root")
        self.assertEqual(sched_obs[1].scope.task_id, "task-child")

    def test_different_or_synthetic_run_id_is_rejected(self) -> None:
        root_run = "demo-wi-abc123"
        for bad_run in (f"{root_run}-task-root", "demo-wi-other999"):
            with self.subTest(bad_run=bad_run):
                sched_obs = (
                    RunObservation(self._scope("task-root", bad_run), RunState.QUEUED, 0, 0),
                )
                agent_scope = self._scope("task-root", root_run)
                with self.assertRaisesRegex(ValueError, "WORKITEM_SCHEDULER_AGENT_RUN_ID_MISMATCH"):
                    verify_scheduler_agent_root_run(sched_obs, agent_scope)

    def test_workitem_readback_binding_accepts_exact_match_and_rejects_drift(self) -> None:
        expected = {
            "workitem_id": "wi-abc123",
            "creation_anchor": "sha256:" + "a" * 64,
            "idempotency_key": "req-001",
            "plan_revision": "plan-v1",
            "root_task_id": "task-root",
            "run_id": "demo-wi-abc123",
        }
        good = WorkItemReadbackObservation(
            **expected,
            head_event_ref="evt-001",
            outbox_event_ref="evt-001",
            scope_binding_revision="sb-v1",
            scope_binding_digest="sha256:" + "b" * 64,
        )
        verify_workitem_readback_binding(expected, good)

        # Different request/idempotency_key rejected
        with self.assertRaisesRegex(ValueError, "WORKITEM_READBACK_IDENTITY_MISMATCH:idempotency_key"):
            verify_workitem_readback_binding(
                expected,
                WorkItemReadbackObservation(
                    **{**expected, "idempotency_key": "req-other"},
                    head_event_ref="evt-001",
                    outbox_event_ref="evt-001",
                    scope_binding_revision="sb-v1",
                    scope_binding_digest="sha256:" + "b" * 64,
                ),
            )

        # Cross-swapped HEAD/OUTBOX event ref rejected
        with self.assertRaisesRegex(ValueError, "WORKITEM_READBACK_EVENT_OUTBOX_MISMATCH"):
            verify_workitem_readback_binding(
                expected,
                WorkItemReadbackObservation(
                    **expected,
                    head_event_ref="evt-001",
                    outbox_event_ref="evt-002",
                    scope_binding_revision="sb-v1",
                    scope_binding_digest="sha256:" + "b" * 64,
                ),
            )

        # Missing ScopeBinding pin rejected
        with self.assertRaisesRegex(ValueError, "WORKITEM_READBACK_SCOPE_BINDING_MISSING"):
            verify_workitem_readback_binding(
                expected,
                WorkItemReadbackObservation(
                    **expected,
                    head_event_ref="evt-001",
                    outbox_event_ref="evt-001",
                    scope_binding_revision="",
                    scope_binding_digest="",
                ),
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
