"""Mounted D0 HTTP -> CEO service transaction integration (database doubles)."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api import research_workitem_router as route
from app.api import ceo_workitem_service as service
from app.core.transaction import postgres_e01_e02_e10_domain_store as domain

SHA = 'sha256:' + 'a' * 64


class Cursor:
    def __init__(self, conn):
        self.conn = conn
        self.result = None

    def execute(self, sql, params):
        self.conn.trace.append(('sql', sql))
        self.result = (self.conn.plan_state, SHA)
        if 'FOR SHARE' in sql:
            self.conn.plan_lock = True

    def fetchone(self):
        return self.result

    def close(self):
        self.conn.trace.append('cursor_close')


class Connection:
    def __init__(self):
        self.autocommit = False
        self.trace = []
        self.plan_state = 'APPROVED'
        self.plan_lock = False
        self.commit_failure = False

    def cursor(self):
        self.trace.append('cursor')
        return Cursor(self)

    def rollback(self):
        self.trace.append('rollback')
        self.plan_lock = False

    def commit(self):
        self.trace.append('commit')
        if self.commit_failure:
            raise RuntimeError('commit interrupted')
        self.plan_lock = False

    def close(self):
        self.trace.append('connection_close')


class TestResearchTransactionIntegration(unittest.TestCase):
    def setUp(self):
        self.conn = Connection()
        self.context = SimpleNamespace(issuer_ref='issuer', authz_revision='authz-v1',
                                       principal_id='human', session_id='session', org_membership_digest=SHA)
        self.receipt = SimpleNamespace(workitem_id='wi', event_id='ev', version=1, idempotent_replay=False)
        self.body = dict(tenant_id='t', company_id='c', environment_id='d0', expected_issuer_ref='issuer',
                         project_id='proj', workitem_id='wi', project_revision_no=1, project_revision_ref='project-v1',
                         worktype_version='1.0.0', binding_revision='sb-v1', publish_ref='pub', entitlement_ref='ent',
                         plan_ref='plan', plan_revision=SHA, workowner_ref='owner', idempotency_key='key',
                         event_id='ev', tx_id='tx')
        self.enterContext(patch.object(route, '_open_research_pg_conn', return_value=self.conn))
        self.clock = self.enterContext(patch.object(route, '_server_now_epoch', side_effect=[100, 101]))
        self.first_auth = self.enterContext(patch.object(route, 'authorize_human_action_for_write', side_effect=self.auth))
        self.enterContext(patch.object(domain, 'verify_t03_rls_context', return_value={}))
        self.binding = self.enterContext(
            patch.object(
                route,
                'verify_and_lock_scope_binding_for_write',
                return_value={'binding_digest': SHA, 'active': True},
            )
        )
        self.persist = self.enterContext(patch.object(service, 'authorize_and_persist_workitem_atomic', side_effect=self.write))
        app = FastAPI()
        app.include_router(route.router)
        self.client = TestClient(app)

    def auth(self, cur, **kwargs):
        self.conn.trace.append('auth')
        return self.context

    def write(self, cur, **kwargs):
        self.conn.trace.append('persist')
        if not self.conn.plan_lock or 'rollback' in self.conn.trace:
            raise AssertionError('plan/authorization transaction released before persistence')
        if kwargs['now_epoch'] != 101:
            raise AssertionError('server clock not refreshed')
        cmd = kwargs['command']
        if (cmd.requester_principal_id, cmd.iam_session_id, cmd.org_membership_digest) != ('human', 'session', SHA):
            raise AssertionError('authority not derived from session')
        return self.context, self.receipt

    def post(self):
        return self.client.post('/api/v1/research/workitems', json=self.body,
                                headers={'X-Session-Credential': 'test-credential'})

    def test_post_preserves_transaction_and_hold(self):
        res = self.post()
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()['decision'], 'HOLD')
        self.assertFalse(res.json()['protected_commit_ratified'])
        self.assertFalse(res.json()['dispatch_allowed'])
        self.assertNotIn('rollback', self.conn.trace)
        self.assertLess(self.conn.trace.index('auth'), self.conn.trace.index('persist'))
        self.assertLess(self.conn.trace.index('persist'), self.conn.trace.index('commit'))
        self.assertEqual(self.conn.trace.count('commit'), 1)
        self.binding.assert_called_once()

    def test_missing_plan_rejected_before_persist(self):
        self.body.pop('plan_ref')
        res = self.post()
        self.assertEqual(res.status_code, 422)
        self.assertEqual(res.json()['reason'], 'E01_PLAN_REF_INVALID')
        self.persist.assert_not_called()
        self.assertIn('rollback', self.conn.trace)

    def test_stale_plan_rollback(self):
        self.conn.plan_state = 'SUPERSEDED'
        res = self.post()
        self.assertEqual(res.status_code, 409)
        self.persist.assert_not_called()
        self.assertIn('rollback', self.conn.trace)

    def test_revoked_binding_rollback(self):
        self.binding.side_effect = route.T03StoreConflictError('E01_SCOPE_BINDING_REVOKED')
        res = self.post()
        self.assertEqual(res.status_code, 409)
        self.persist.assert_not_called()
        self.assertIn('rollback', self.conn.trace)

    def test_client_binding_pin_forbidden(self):
        self.body['binding_revision_sha256'] = SHA
        res = self.post()
        self.assertEqual(res.status_code, 422)
        self.assertEqual(res.json()['reason'], 'CLIENT_BINDING_PIN_FORBIDDEN')
        self.persist.assert_not_called()

    def test_denied_session_no_plan_or_persist(self):
        self.first_auth.side_effect = route.T02AuthzDeniedError('T02_AUTHZ_DENIED')
        res = self.post()
        self.assertEqual(res.status_code, 403)
        self.assertFalse(any(isinstance(x, tuple) for x in self.conn.trace))
        self.persist.assert_not_called()

    def test_autocommit_denied_before_cursor(self):
        self.conn.autocommit = True
        res = self.post()
        self.assertEqual(res.status_code, 403)
        self.assertEqual(self.conn.trace, ['connection_close'])
        self.persist.assert_not_called()

    def test_invalid_command_releases_locks(self):
        self.body.pop('workitem_id')
        res = self.post()
        self.assertEqual(res.status_code, 422)
        self.assertIn('rollback', self.conn.trace)
        self.assertFalse(self.conn.plan_lock)
        self.persist.assert_not_called()

    def test_commit_error_unknown_no_retry(self):
        self.conn.commit_failure = True
        res = self.post()
        self.assertEqual((res.status_code, res.json()['outcome']), (503, 'UNKNOWN'))
        self.assertEqual(self.conn.trace.count('commit'), 1)
        self.assertNotIn('rollback', self.conn.trace)

    def test_read_only_plan_check_unchanged(self):
        scope = route.T03Scope('t', 'c', 'd0')
        domain.verify_approved_plan_current(self.conn.cursor(), scope=scope, project_id='proj',
                                            plan_ref='plan', plan_revision=SHA)
        self.assertFalse(self.conn.plan_lock)


if __name__ == '__main__':
    unittest.main()
