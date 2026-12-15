"""D0 snapshot/retry boundary regressions; no PostgreSQL or real provider."""
import json
import unittest
from copy import deepcopy
from app.core.agent_runtime.execution_coordinator import ExecutionCoordinatorError, DagTaskNode, AgentRunExecutionCoordinator
from app.core.agent_runtime.lifecycle import RunState
from tests import test_h01_runtime_boundaries_20261215 as previous


class RecoveryBoundaryTests(unittest.TestCase):
    setUp = previous.RuntimeBoundaryTests.setUp
    invoke = previous.RuntimeBoundaryTests.invoke
    skill = previous.RuntimeBoundaryTests.skill
    complete = previous.RuntimeBoundaryTests.complete
    deny = previous.RuntimeBoundaryTests.deny

    def restore(self, snapshot=None):
        return AgentRunExecutionCoordinator.recover_from_durable_state(json.loads(json.dumps(snapshot if snapshot is not None else self.coord.export_durable_state())), list(self.coord._nodes.values()))

    def test_recovery_preserves_invocation_and_skill_receipts(self):
        original = self.invoke()
        self.skill()
        event_count = self.coord.export_durable_state()['event_count']
        self.coord = self.restore()
        replay = self.invoke()
        self.assertTrue(replay['idempotent_replay'])
        self.assertEqual(replay['input_digest'], original['input_digest'])
        self.assertEqual(self.coord.export_durable_state()['event_count'], event_count)
        self.assertEqual(len(self.coord._runs_by_id['run-a'].skill_executions), 1)
        self.deny('MODEL_IDEMPOTENCY_CONFLICT_DENY', self.invoke, prompt_payload={'q': 'other'})
        self.complete()
        self.assertEqual(self.coord.export_durable_state()['event_count'], event_count + 1)

    def test_retry_limit_survives_restart(self):
        self.invoke(simulate_timeout=True)
        self.coord.retry_run(run_id='run-a', new_run_id='run-b', agent=self.agent, new_lease_fence=2)
        self.coord.start_run(run_id='run-b', lease_fence=2)
        self.invoke(run_id='run-b', lease_fence=2, simulate_timeout=True)
        self.coord = self.restore()
        self.deny('RETRY_LIMIT_EXCEEDED_DENY', self.coord.retry_run, run_id='run-b', new_run_id='run-c', agent=self.agent, new_lease_fence=3)
        self.deny('RETRY_SUPERSEDED_DENY', self.coord.retry_run, run_id='run-a', new_run_id='run-c', agent=self.agent, new_lease_fence=3)

    def test_unknown_cannot_cancel_or_redispatch_after_restart(self):
        self.coord.mark_unknown_outcome(run_id='run-a', lease_fence=1, reason='transport reset')
        self.coord = self.restore()
        self.deny('UNKNOWN_AUTO_RETRY_FORBIDDEN', self.coord.cancel_run, run_id='run-a')
        self.deny('DUPLICATE_DISPATCH_DENIED:task-a', self.coord.dispatch_run, run_id='run-b', task_id='task-a', agent=self.agent, lease_fence=2)
        self.assertEqual(self.coord._runs_by_id['run-a'].state, RunState.RUNNING)

    def test_completed_and_cancelled_task_cannot_dispatch_again(self):
        self.complete()
        self.coord = self.restore()
        self.deny('DUPLICATE_DISPATCH_DENIED:task-a', self.coord.dispatch_run, run_id='run-b', task_id='task-a', agent=self.agent, lease_fence=2)
        self.setUp()
        self.coord.cancel_run(run_id='run-a')
        self.deny('DUPLICATE_DISPATCH_DENIED:task-a', self.coord.dispatch_run, run_id='run-b', task_id='task-a', agent=self.agent, lease_fence=2)

    def test_legacy_or_malformed_snapshot_fails_closed(self):
        snapshot = self.coord.export_durable_state()
        legacy = deepcopy(snapshot)
        legacy.pop('snapshot_version', None)
        self.deny('RECOVERY_SNAPSHOT_VERSION_HOLD', self.restore, legacy)
        for key, value in [('lease_fence', True), ('unknown_outcome', 'false'), ('workitem_id', 'wrong'), ('retry_count', 2)]:
            with self.subTest(key=key):
                bad = deepcopy(snapshot)
                bad['runs']['run-a'][key] = value
                self.deny('RECOVERY_SNAPSHOT_INVALID_HOLD', self.restore, bad)
        bad = deepcopy(snapshot)
        bad['completed_tasks'] = ['task-a']
        self.deny('RECOVERY_SNAPSHOT_INVALID_HOLD', self.restore, bad)

    def test_snapshot_and_receipt_are_not_mutable_aliases(self):
        first = self.invoke()
        first['provenance']['real_provider_called'] = True
        self.assertFalse(self.invoke()['provenance']['real_provider_called'])
        snap = self.coord.export_durable_state()
        snap['runs']['run-a']['state'] = 'SUCCEEDED'
        self.assertEqual(self.coord._runs_by_id['run-a'].state, RunState.RUNNING)

    def test_duplicate_or_mutated_dag_rejected(self):
        node = self.coord._nodes['task-a']
        self.deny('DAG_DUPLICATE_TASK_DENY', self.coord.register_dag, [node, node])
        self.deny('DAG_CHANGE_AFTER_DISPATCH_HOLD', self.coord.register_dag, [DagTaskNode('task-a', 'other', 'research', frozenset({'research'}))])

    def test_valid_snapshot_json_roundtrip(self):
        self.invoke()
        self.complete()
        before = self.coord.export_durable_state()
        self.coord = self.restore()
        self.assertEqual(before, self.coord.export_durable_state())
        self.assertTrue(self.complete()['idempotent_replay'])


if __name__ == '__main__':
    unittest.main()
