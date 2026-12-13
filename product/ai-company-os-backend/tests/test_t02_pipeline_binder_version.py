"""T02 owner-review: D0 binder downgrade rejection, never real IAM acceptance."""
import functools
import json
from pathlib import Path
import secrets
import sys
import tempfile
import unittest
from unittest.mock import patch

from app.core.iam_session import D0_SCOPE, D0SessionResolver, SessionRecord, credential_digest
from app.core.orchestrator import workitem_pipeline as pipeline
from app.core.orchestrator.engine import canonical_plan


class BinderVersionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='t02_d0_')
        self.addCleanup(self.temp.cleanup)
        fixtures = Path(__file__).resolve().parents[1] / 'fixtures'
        plan = json.loads((fixtures / 'core.preview.json').read_bytes())['plan']
        revision = canonical_plan(plan)['revision']
        secret = secrets.token_urlsafe(32)
        self.resolver = D0SessionResolver((SessionRecord('demo-session', credential_digest(secret),
            'demo-person', 'HUMAN', D0_SCOPE, None, 100, 200),), clock=lambda: 150)
        self.kwargs = dict(session_resolver=self.resolver, human_secret=secret,
            raw_command_body=json.dumps(dict(worktype='RESEARCH', project_ref='demo-research-project',
                plan_ref=plan['id'], expected_plan_revision=revision)).encode(),
            idempotency_key='req-t02-binder-version', project_ref='demo-research-project',
            retained_plan=plan, publication_package_bytes=(fixtures / 'research.worktype.publication_candidate.json').read_bytes(),
            memory_db_path=Path(self.temp.name) / 'memory.d0.sqlite', memory_snapshot_builder=self._unexpected)

    def _unexpected(self, *args, **kwargs):
        self.fail('downstream engine unexpectedly reached')

    def test_legacy_binder_rejected_before_compiler(self):
        def legacy(body, key, *, max_body_bytes, project_ref, approved_revision, retained_plan):
            self.fail('legacy binder was invoked')
        with patch.object(pipeline, 'bind_research_command', legacy), patch.object(pipeline, 'canonical_plan') as compiler:
            with self.assertRaisesRegex(ValueError, '^WORKITEM_COMMAND_BINDER_VERSION_HOLD$'):
                pipeline.run_connected_workitem_pipeline(**self.kwargs)
            compiler.assert_not_called()

    def test_nondefault_deny_binder_rejected_before_compiler(self):
        def unsafe(body, key, *, max_body_bytes, project_ref, approved_revision, retained_plan, d0_review_only=True):
            self.fail('non-default-deny binder was invoked')
        with patch.object(pipeline, 'bind_research_command', unsafe), patch.object(pipeline, 'canonical_plan') as compiler:
            with self.assertRaisesRegex(ValueError, '^WORKITEM_COMMAND_BINDER_VERSION_HOLD$'):
                pipeline.run_connected_workitem_pipeline(**self.kwargs)
            compiler.assert_not_called()

    def test_revoked_d0_session_denied_before_compiler(self):
        self.assertTrue(self.resolver.revoke_local('demo-session', expected_revision=1))
        with patch.object(pipeline, 'canonical_plan') as compiler, patch.object(pipeline, 'bind_research_command') as binder:
            with self.assertRaisesRegex(PermissionError, '^WORKITEM_PIPELINE_HUMAN_SESSION_DENIED$'):
                pipeline.run_connected_workitem_pipeline(**self.kwargs)
            compiler.assert_not_called()
            binder.assert_not_called()
        self.assertFalse(self.kwargs['memory_db_path'].exists())

    def test_current_binder_explicit_d0_and_real_pipeline_hold(self):
        flags = []
        original = pipeline.bind_research_command
        @functools.wraps(original)
        def observe(*args, **kwargs):
            flags.append(kwargs.get('d0_review_only'))
            return original(*args, **kwargs)
        self.kwargs['memory_snapshot_builder'] = self._mem_builder
        with patch.object(pipeline, 'bind_research_command', observe):
            result = pipeline.run_connected_workitem_pipeline(**self.kwargs)
        self.assertEqual(flags, [True])
        self.assertEqual(result.decision, 'HOLD')
        self.assertFalse(result.dispatch_allowed or result.grant_allowed or result.spend_allowed or result.retrieval_allowed)
        self.assertFalse(result.stages['E06_iam_ceo_command']['commit_allowed'])
        for stage in result.stages.values():
            self.assertEqual(stage['workitem_id'], result.workitem_id)

    def _mem_builder(self, scope):
        from hashlib import sha256
        from app.core.agent_runtime.lifecycle import ClockSample, LeaseObservation, RunObservation, RunState
        from app.engines.knowledge_engine.provenance import ClaimSpan, SourceVersion
        from app.engines.memory_engine.retrieval import Node, TombstoneView
        from app.engines.memory_engine.runtime_binding import MemoryAclEntry, MemoryAclView
        from app.engines.memory_engine.snapshot_store import Snapshot
        run = RunObservation(scope, RunState.RUNNING, 3, 1)
        lease = LeaseObservation(scope, 'lease', 'grant', 1, 1, 1, 2, 4, 100, 80)
        clock = ClockSample(85, 2, 4, 10)
        raw = 'açık kaynak'.encode()
        source = SourceVersion(scope, 'source', 'v1', sha256(raw).hexdigest())
        span = ClaimSpan(source, 1, 3, sha256(raw[1:3]).hexdigest())
        nodes = (Node(scope, 'source', 'v1', source.raw_digest, ()),
            Node(scope, 'cache', 'v2', 'b' * 64, ('source',)), Node(scope, 'other', 'v1', 'c' * 64, ()))
        view = TombstoneView(scope, 5, 9, (), True)
        entries = tuple(MemoryAclEntry(n.node_id, n.revision, n.digest, 'ALLOW_READ') for n in nodes[:2])
        acl = MemoryAclView(scope, 3, 1, 2, 4, 5, 9, 7, True, entries)
        return Snapshot(run, nodes, 'cache', view, acl, source, span, raw), run, lease, clock


if __name__ == '__main__':
    def audit(event, args):
        if event.startswith('socket.') or event == 'subprocess.Popen':
            raise RuntimeError('external effect forbidden')
    sys.addaudithook(audit)
    unittest.main(verbosity=2)
