"""T03/T04 D0 regression split from T0234 candidate; no live publication or commit."""
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
import json
import unittest

from app.core.orchestrator.engine import canonical_plan
from app.core.orchestrator.research_command_review import bind_research_command, bind_research_publication_draft, ResearchCommandError
from app.core.transaction.review import WorkItemScopeDraft, inspect_workitem_request, LogicalIntent, Operation
from app.core.agent_runtime.lifecycle import Scope
from app.core.transaction.port import LogicalT1Coordinator

D0_SCOPE = ('synthetic-tenant', 'synthetic-company', 'A0_SAMPLE_ONLY')

class WrongString(str):
    def __eq__(self, other):
        return True
    def __ne__(self, other):
        return False
    def startswith(self, *args, **kwargs):
        return True
    __hash__ = str.__hash__

class ExactBoundary(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((Path(__file__).resolve().parents[1]/'fixtures/core.preview.json').read_text(encoding='utf-8'))['plan']
        self.rev = canonical_plan(self.plan)['revision']
        self.project = 'demo-research-project'
        self.scope = WorkItemScopeDraft(*D0_SCOPE, self.project, 'demo-human')
        self.raw = json.dumps(dict(worktype='RESEARCH',project_ref=self.project,plan_ref=self.plan['id'],expected_plan_revision=self.rev)).encode()
    def bind(self, **kwargs):
        args=dict(max_body_bytes=4096, project_ref=self.project,approved_revision=self.rev,retained_plan=self.plan,idempotency_key='request-1',d0_review_only=True)
        args.update(kwargs)
        return bind_research_command(self.raw, **args)
    def draft(self):
        return self.bind().to_workitem_draft(self.scope,project_revision='project-v1',worktype_version='research-v1',workowner_ref='demo-owner')
    def test_t03_server_reference_exact(self):
        for kwargs in (dict(project_ref=WrongString('wrong-project')),dict(approved_revision=WrongString('wrong')),dict(idempotency_key=WrongString('request-1'))):
            with self.subTest(kwargs=kwargs), self.assertRaises(ResearchCommandError):
                self.bind(**kwargs)
    def test_t03_draft_scope_exact(self):
        for k in ('tenant_id','company_id','environment_id','project_ref','principal_id'):
            with self.subTest(field=k):
                v=WrongString('wrong')
                r=inspect_workitem_request(replace(self.draft(),scope=replace(self.scope,**{k:v})))
                self.assertFalse(r.structural_match)
                self.assertEqual(r.decision,'DENY')
    def test_t03_draft_reference_exact(self):
        d=self.draft()
        for k in ('project_revision','worktype_version','workowner_ref','plan_ref','plan_revision','plan_digest','idempotency_key'):
            with self.subTest(field=k):
                r=inspect_workitem_request(replace(d,**{k:WrongString(getattr(d,k))}))
                self.assertFalse(r.structural_match)
        r=inspect_workitem_request(replace(d,worktype_content_digest=WrongString('a'*64),worktype_provenance_digest='b'*64))
        self.assertFalse(r.structural_match)
    def test_t03_publication_binding_exact(self):
        package=(Path(__file__).resolve().parents[1]/'fixtures/research.worktype.publication_candidate.json').read_bytes()
        for k in ('project_ref','plan_ref','plan_revision','plan_digest','root_task_id','idempotency_key'):
            b=self.bind()
            with self.subTest(field=k),self.assertRaises(ResearchCommandError):
                bind_research_publication_draft(replace(b,**{k:WrongString(getattr(b,k))}),package,self.plan,self.scope,project_revision='project-v1',workowner_ref='demo-owner')
    def test_t03_valid_draft_remains_hold(self):
        r=inspect_workitem_request(self.draft());self.assertTrue(r.structural_match);self.assertEqual(r.decision,'HOLD');self.assertFalse(r.committed or r.commit_allowed or r.dispatch_allowed)
    def test_t04_protected_coordinator_no_connection(self):
        connect,mapping=Mock(),Mock()
        c=LogicalT1Coordinator.for_protected_postgres(connect,mapping)
        scope=Scope(*D0_SCOPE,self.rev,'plan','demo-run','demo-agent','demo-principal')
        intent=LogicalIntent(scope,Operation.STATE_MUTATION,0,'a'*64,'effect','key','grant','lease',None,1,1)
        with self.assertRaisesRegex(PermissionError,'T1_STRICT_COMMIT_EXPIRY_UNPROVEN_HOLD'):
            c.commit(intent)
        connect.assert_not_called();self.assertEqual(mapping.mock_calls,[])
        self.assertFalse(c.review_workitem_request(self.draft()).commit_allowed)
        connect.assert_not_called();self.assertEqual(mapping.mock_calls,[])
if __name__=='__main__':unittest.main()
