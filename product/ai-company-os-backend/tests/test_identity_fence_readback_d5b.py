"""Original D5-B read-only boundary with canonical legacy RootPin; no IAM or signed execution."""
from dataclasses import replace
from unittest import TestCase
from app.core.agent_runtime.lifecycle import Scope
from app.core.event_store.company_coordination import Member
from app.core.iam_session import D0_SCOPE
from app.core.transaction.intent_authority import RootPin
from app.core.transaction.review import LogicalIntent, Operation
from app.core.transaction.identity_binding import Binding, Review
from app.core.transaction.intent_identity import derive_request
from app.core.transaction.identity_fence_review import IdentityReadback, readback_digest, inspect_at_fence


class D5BReadbackTests(TestCase):
    def setUp(self):
        self.root = RootPin('a'*64, 'b'*64, 1)
        s = Scope(*D0_SCOPE, 'sha256:'+'c'*64, 'task', 'demo-run', 'demo-agent', 'demo-principal')
        self.intent = LogicalIntent(s, Operation.STATE_MUTATION, 5, 'd'*64, 'effect', 'idem', 'grant', 'lease', None, 1, 2)
        self.member = Member('project', s.plan_revision, s.task_id, s.run_id, s.agent_instance_id, s.principal_id, 0)
        req = derive_request(self.intent, self.member, D0_SCOPE, s.principal_id)
        binding = Binding(req, s.principal_id, 1, 1, 1, 1, '1'*64, '2'*64, '3'*64, '4'*64, 'demo_role', 'db', 'cluster', 500, True)
        self.initial = IdentityReadback(self.member, D0_SCOPE, s.principal_id, binding, self.root, 300)
        self.sha = readback_digest(self.intent, self.initial)

    def review(self, **changes):
        return inspect_at_fence(**(dict(intent=self.intent, initial=self.initial, expected_sha=self.sha,
            expected_root=self.root, read_latest=lambda: self.initial) | changes))

    def assert_denied(self, result):
        self.assertIs(type(result), Review)
        self.assertFalse(result.structural_match)
        self.assertEqual(result.decision, 'HOLD')
        self.assertFalse(result.commit_allowed or result.dispatch_allowed or result.retry_allowed)

    def test_exact_match_stays_hold(self):
        r = self.review(read_latest=lambda: replace(self.initial, tick=301))
        self.assertTrue(r.structural_match)
        self.assertEqual(r.decision, 'HOLD')
        self.assertFalse(r.commit_allowed or r.dispatch_allowed or r.retry_allowed)

    def test_reference_mismatch_does_not_call_reader(self):
        calls = []
        def never():
            calls.append(True)
            return self.initial
        self.assert_denied(self.review(expected_sha='f'*64, read_latest=never))
        self.assertEqual(calls, [])

    def test_root_drift(self):
        self.assert_denied(self.review(read_latest=lambda: replace(self.initial, root=RootPin('f'*64, 'b'*64, 2))))

    def test_clock_regression_and_expiry(self):
        for tick in (299, 500):
            self.assert_denied(self.review(read_latest=lambda: replace(self.initial, tick=tick)))

    def test_principal_and_member_drift(self):
        for sample in (replace(self.initial, principal='other'), replace(self.initial, member=replace(self.member, project_id='other'))):
            self.assert_denied(self.review(read_latest=lambda: sample))

    def test_role_drift(self):
        self.assert_denied(self.review(read_latest=lambda: replace(self.initial, binding=replace(self.initial.binding, role_revision=2))))

    def test_intent_drift(self):
        self.assert_denied(self.review(intent=replace(self.intent, expected_version=6)))

    def test_reader_failure_and_malformed_observation(self):
        def unavailable(): raise OSError('unavailable')
        self.assert_denied(self.review(read_latest=unavailable))
        self.assert_denied(self.review(read_latest=lambda: object()))
