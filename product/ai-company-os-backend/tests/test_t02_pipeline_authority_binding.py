"""D0 cross-stage session / WorkItem identity regression; not live IAM or PG acceptance."""
from dataclasses import replace
import sys
import unittest

import test_t02_pipeline_binder_version as fixtures
from app.core.orchestrator import workitem_pipeline as pipeline
from app.core.transaction.readback_review import (
    ProjectRevisionPin, WorkTypeVersionPin, WorkTypeScopeBindingPin,
    WorkItemAuthorityPins, WorkItemReadbackPin, WorkItemRoleReadback,
    inspect_workitem_authority_readback,
)


class PipelineAuthorityBindingTests(unittest.TestCase):
    setUp = fixtures.BinderVersionTests.setUp
    _unexpected = fixtures.BinderVersionTests._unexpected
    _mem_builder = fixtures.BinderVersionTests._mem_builder

    def _provider(self, *, wrong_id=False, wrong_session=False, revoke=False, expire=False):
        def read(draft):
            s = draft.scope
            scope = (s.tenant_id, s.company_id, s.environment_id)
            anchor = pipeline._sha256_hex(
                f"{scope[0]}:{scope[1]}:{scope[2]}:{s.project_ref}:"
                f"{draft.plan_revision}:{draft.idempotency_key}:{s.principal_id}"
            )
            wid = 'wi-other' if wrong_id else f'wi-{anchor[7:19]}'
            refs = WorkItemAuthorityPins(
                ProjectRevisionPin(scope, s.project_ref, draft.project_revision, 'a'*64, draft.workowner_ref),
                WorkTypeVersionPin(draft.worktype, draft.worktype_version, draft.worktype_content_digest,
                                   draft.worktype_provenance_digest, 'pub-demo'),
                WorkTypeScopeBindingPin(scope, draft.worktype, draft.worktype_version,
                                        draft.worktype_content_digest, 'sb-v1', 'b'*64,
                                        'pub-demo', 'ent-demo', None),
            )
            pin = WorkItemReadbackPin(draft, wid, 'tx-demo', 1, 'c'*64,
                draft.worktype_content_digest, 'pub-demo', 'ent-demo', 'issuer-demo',
                'demo-other-session' if wrong_session else 'demo-session', 'authz-v1', 1, 1, refs)
            roles = tuple(WorkItemRoleReadback(role, wid if role == 'HEAD' else 'row-'+role,
                pin, 'ev-demo' if role in ('EVENT','OUTBOX') else None)
                for role in ('HEAD','EVENT','OUTBOX','FENCE','AUDIT','MUTATION'))
            self.assertTrue(inspect_workitem_authority_readback(draft, pin, pin, roles,
                            outcome_unknown=False).structural_match)
            if revoke:
                self.assertTrue(self.resolver.revoke_local('demo-session', expected_revision=1))
            if expire:
                self.resolver._clock = lambda: 200
            return pin, pin, roles, False
        return read

    def _denied(self, error, message, **flags):
        self.kwargs['authority_readback_provider'] = self._provider(**flags)
        self.kwargs['pg_persist_hook'] = self._unexpected
        with self.assertRaisesRegex(error, message):
            pipeline.run_connected_workitem_pipeline(**self.kwargs)
        self.assertFalse(self.kwargs['memory_db_path'].exists())

    def test_wrong_workitem_with_six_matching_roles_denied(self):
        self._denied(ValueError, '^WORKITEM_READBACK_ID_MISMATCH_HOLD$', wrong_id=True)

    def test_wrong_session_with_six_matching_roles_denied(self):
        self._denied(PermissionError, '^WORKITEM_READBACK_SESSION_MISMATCH_HOLD$', wrong_session=True)

    def test_session_revoked_during_readback_denied(self):
        self._denied(PermissionError, '^WORKITEM_PIPELINE_HUMAN_SESSION_CHANGED_HOLD$', revoke=True)

    def test_session_expired_during_readback_denied(self):
        self._denied(PermissionError, '^WORKITEM_PIPELINE_HUMAN_SESSION_CHANGED_HOLD$', expire=True)

    def test_matching_readback_keeps_pipeline_hold(self):
        self.kwargs['authority_readback_provider'] = self._provider()
        self.kwargs['memory_snapshot_builder'] = self._mem_builder
        result = pipeline.run_connected_workitem_pipeline(**self.kwargs)
        self.assertEqual(result.decision, 'HOLD')
        self.assertFalse(result.dispatch_allowed or result.grant_allowed or result.spend_allowed or result.retrieval_allowed)
        self.assertEqual(result.workitem_id, result.stages['E06_iam_ceo_command']['authority_readback_workitem_id'])
        self.assertFalse(result.stages['E06_iam_ceo_command']['commit_allowed'])


if __name__ == '__main__':
    def audit(event, args):
        if event.startswith('socket.') or event == 'subprocess.Popen':
            raise RuntimeError('external effect forbidden')
    sys.addaudithook(audit)
    unittest.main(verbosity=2)
