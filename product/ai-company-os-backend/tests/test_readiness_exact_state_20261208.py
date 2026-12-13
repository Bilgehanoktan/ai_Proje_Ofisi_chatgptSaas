"""E03-05: exact D0 state map, never worker admission or dispatch."""
from unittest import TestCase
from app.core.agent_runtime.lifecycle import RunState
from app.core.orchestrator.readiness import ready_tasks
from test_pinned_schedule_0220 import PLAN


def states():
    return {row['id']: RunState.QUEUED for row in PLAN['tasks']}


class InconsistentStates(dict):
    def __getitem__(self, key):
        if key == 'a':
            return RunState.SUCCEEDED
        return super().__getitem__(key)


class Alias(str):
    pass


class ExactReadinessTests(TestCase):
    def test_malformed_container_is_controlled_hold(self):
        for value in (None, [], tuple(states()), 'a'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, '^TASK_STATE_SET_MISMATCH$'):
                ready_tasks(PLAN, value)

    def test_inconsistent_mapping_cannot_forge_success(self):
        value = InconsistentStates(states())
        value['a'] = RunState.FAILED
        with self.assertRaisesRegex(ValueError, '^TASK_STATE_SET_MISMATCH$'):
            ready_tasks(PLAN, value)

    def test_nonexact_task_key_rejected(self):
        value = {Alias(k): v for k, v in states().items()}
        with self.assertRaisesRegex(ValueError, '^TASK_STATE_SET_MISMATCH$'):
            ready_tasks(PLAN, value)

    def test_missing_extra_and_untyped_state_rejected(self):
        for value in ({k: v for k, v in states().items() if k != 'a'},
                      {**states(), 'extra': RunState.QUEUED},
                      {**states(), 'a': 'SUCCEEDED'}):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, '^TASK_STATE_SET_MISMATCH$'):
                ready_tasks(PLAN, value)

    def test_dependency_order_and_human_iv_exclusion_preserved(self):
        self.assertEqual(ready_tasks(PLAN, states()), ('a',))
        self.assertEqual(ready_tasks(PLAN, {**states(), 'a': RunState.SUCCEEDED}), ('b',))
        self.assertEqual(ready_tasks(PLAN, {**states(), 'a': RunState.FAILED}), ())
        self.assertEqual(ready_tasks(PLAN, {**states(), 'a': RunState.SUCCEEDED,
                                            'b': RunState.SUCCEEDED, 'q': RunState.SUCCEEDED}), ())
