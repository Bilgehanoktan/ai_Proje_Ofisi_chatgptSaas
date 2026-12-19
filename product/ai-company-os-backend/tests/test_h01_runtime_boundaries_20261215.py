"""Scoped D0 coordinator regression: no real authority or paid provider."""
import unittest
from dataclasses import replace

from app.core.agent_runtime.execution_coordinator import (
    AgentProfile, AgentRunExecutionCoordinator, DagTaskNode,
    ExecutionCoordinatorError, ModelProfileSpec,
)
from app.core.agent_runtime.lifecycle import RunState
from app.engines.model_gateway.provider_contract import ProviderKind


class RuntimeBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.coord = AgentRunExecutionCoordinator(tenant_id='tenant-a', project_id='project-a')
        self.agent = AgentProfile('agent-a', 'tenant-a', 'project-a', 'research', frozenset({'research'}), allowed_skills=frozenset({'summarize'}))
        self.coord.register_dag([DagTaskNode('task-a', 'wi-a', 'research', frozenset({'research'}), allowed_skills=frozenset({'summarize'}))])
        self.rec = self.coord.dispatch_run(run_id='run-a', task_id='task-a', agent=self.agent, lease_fence=1)
        self.coord.start_run(run_id='run-a', lease_fence=1)
        self.pin = 'sha256:' + 'a' * 64
        self.models = {'sample': ModelProfileSpec('sample', self.pin, ProviderKind.SAMPLE, frozenset({'reasoning'}), 10)}

    def invoke(self, **overrides):
        kwargs = dict(run_id='run-a', lease_fence=1, idempotency_key='key-a', agent=self.agent, model_registry=self.models, requested_profile_id='sample', expected_profile_pin=self.pin, required_model_capabilities=frozenset({'reasoning'}), available_budget_micro_usd=100, prompt_payload={'q': 'a'})
        kwargs.update(overrides)
        return self.coord.evaluate_model_invocation(**kwargs)

    def skill(self, agent=None):
        return self.coord.execute_skill_and_checkpoint_memory(run_id='run-a', lease_fence=1, agent=agent or self.agent, skill_id='summarize', skill_version='1', memory_metadata={'tenant_id': 'tenant-a', 'project_id': 'project-a'})

    def complete(self, fence=1):
        return self.coord.complete_run(run_id='run-a', lease_fence=fence, workitem_id='wi-a', result_payload={'ok': True})

    def deny(self, code, fn, *args, **kwargs):
        with self.assertRaises(ExecutionCoordinatorError) as cm:
            fn(*args, **kwargs)
        self.assertEqual(cm.exception.code, code)

    def test_terminal_replay_requires_fence(self):
        self.assertFalse(self.complete()['idempotent_replay'])
        self.deny('STALE_LEASE_FENCE_DENIED', self.complete, 2)
        self.assertTrue(self.complete()['idempotent_replay'])

    def test_unknown_blocks_terminal_and_skill(self):
        self.coord.mark_unknown_outcome(run_id='run-a', lease_fence=1, reason='transport reset')
        with self.subTest('terminal'):
            self.deny('UNKNOWN_AUTO_RETRY_FORBIDDEN', self.complete)
        with self.subTest('skill'):
            self.deny('UNKNOWN_AUTO_RETRY_FORBIDDEN', self.skill)
        self.assertEqual(self.rec.state, RunState.RUNNING)
        self.assertEqual(self.rec.skill_executions, [])

    def test_model_agent_substitution_denied(self):
        for agent in (replace(self.agent, agent_instance_id='other'), replace(self.agent, tenant_id='other'), replace(self.agent, project_id='other')):
            with self.subTest(agent=agent):
                self.deny('AGENT_RUN_BINDING_MISMATCH_DENY', self.invoke, agent=agent)
        self.assertEqual(self.rec.invocation_receipts, {})

    def test_skill_agent_substitution_denied(self):
        self.deny('AGENT_RUN_BINDING_MISMATCH_DENY', self.skill, replace(self.agent, agent_instance_id='other'))
        self.assertEqual(self.rec.skill_executions, [])

    def test_idempotency_conflict_no_new_receipt(self):
        original = self.invoke()
        for changes in ({'prompt_payload': {'q': 'b'}}, {'expected_profile_pin': 'sha256:'+'b'*64}, {'available_budget_micro_usd': 1}, {'simulate_timeout': True}):
            with self.subTest(changes=changes):
                self.deny('MODEL_IDEMPOTENCY_CONFLICT_DENY', self.invoke, **changes)
        replay = self.invoke()
        self.assertTrue(replay['idempotent_replay'])
        self.assertEqual(replay['input_digest'], original['input_digest'])
        self.assertEqual(len(self.rec.invocation_receipts), 1)

    def test_exact_fence_type(self):
        self.deny('STALE_LEASE_FENCE_DENIED', self.complete, True)
        self.deny('STALE_LEASE_FENCE_DENIED', self.invoke, lease_fence=1.0)

    def test_unknown_not_reopened_after_terminal(self):
        self.complete()
        self.deny('RUN_TERMINAL_UNKNOWN_DENY', self.coord.mark_unknown_outcome, run_id='run-a', lease_fence=1, reason='late')
        self.assertTrue(self.complete()['idempotent_replay'])

    def test_valid_sample_and_skill_no_real_effect(self):
        self.assertFalse(self.invoke()['authoritative_real_output'])
        self.assertFalse(self.skill()['retrieval_allowed'])
        self.assertEqual(self.complete()['state'], 'SUCCEEDED')

if __name__ == '__main__':
    unittest.main()
