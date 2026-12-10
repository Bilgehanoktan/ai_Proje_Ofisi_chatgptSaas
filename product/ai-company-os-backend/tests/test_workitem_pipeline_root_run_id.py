"""Targeted DEV tests for Scheduler root run_id == AgentRun Scope run_id in workitem_pipeline.py."""
from __future__ import annotations

import unittest

from app.core.agent_runtime.lifecycle import RunObservation, RunState, Scope
from app.core.orchestrator.workitem_pipeline import verify_scheduler_agent_root_run
from app.core.transaction.readback_review import inspect_workitem_authority_readback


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

    def test_canonical_authority_readback_rejects_missing_pins(self) -> None:
        review = inspect_workitem_authority_readback(
            None,  # type: ignore[arg-type]
            None,
            None,
            (),
            outcome_unknown=False,
        )
        self.assertEqual(review.reason, "WORKITEM_DRAFT_HOLD")
        self.assertFalse(review.structural_match)
        self.assertFalse(review.commit_allowed)


if __name__ == "__main__":
    unittest.main(verbosity=2)
