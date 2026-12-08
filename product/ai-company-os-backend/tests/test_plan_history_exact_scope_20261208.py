"""D0 plan-history boundary regression using disposable SQLite and existing SQL.
No PostgreSQL, live grant, dispatch or release proof.
"""
import sqlite3
import unittest
from dataclasses import replace
from pathlib import Path
from app.core.agent_runtime.lifecycle import Scope, RunObservation, RunState
from app.core.orchestrator.engine import canonical_plan
from app.core.event_store.plan_history_review import RunHistoryPin, inspect_plan_history

ROOT = Path(__file__).resolve().parents[3]
PLAN = {'id':'plan','worktype':'RESEARCH','tasks':[
    {'id':'a','label':'Research','role':'research','depends_on':[]},
    {'id':'q','label':'QA','role':'qa','depends_on':['a']},
    {'id':'v','label':'IV','role':'independent-verifier','depends_on':['q']},
    {'id':'h','label':'H01','role':'human-authority','depends_on':['v']}]}

class Alias(str):
    def __eq__(self, other): return True
    def __ne__(self, other): return False
    __hash__ = str.__hash__

class Cursor:
    def __init__(self, db): self.cursor = db.cursor(); self.calls = 0
    def execute(self, sql, params):
        self.calls += 1
        return self.cursor.execute(sql.replace('t1_candidate.','').replace('%s','?'), params)
    def fetchone(self): return self.cursor.fetchone()

class ExactPlanHistoryScopeTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:'); self.addCleanup(self.db.close)
        self.db.execute('PRAGMA foreign_keys=ON')
        for name in ('0192/candidate_event_outbox_fence.sql','0193/candidate_run_head.sql','0194/candidate_transition_roles.sql','0195/candidate_admission_budget.sql','0196L/candidate_lease_settlement.sql'):
            self.db.executescript((ROOT/'database'/name).read_text().replace('CREATE SCHEMA t1_candidate;','').replace('t1_candidate.',''))
        self.rev=canonical_plan(PLAN)['revision']
        self.pins=tuple(RunHistoryPin(RunObservation(Scope('synthetic-tenant','synthetic-company','A0_SAMPLE_ONLY',self.rev,t,'demo-'+t,'demo-agent','demo-principal'),RunState.QUEUED,0,0)) for t in ('a','q'))
        for pin in self.pins:
            s=pin.initial.scope
            self.db.execute('INSERT INTO run_heads VALUES (?,?,?,?,?,?,?,?,?,?,?)',(s.tenant_id,s.company_id,s.environment_id,s.plan_revision,s.task_id,s.run_id,s.agent_instance_id,s.principal_id,'QUEUED',0,0))
        self.db.commit(); self.db.execute('PRAGMA query_only=ON'); self.db.execute('BEGIN')
    def review(self,pins=None,revision=None):
        c=Cursor(self.db)
        result=inspect_plan_history(c,PLAN,self.rev if revision is None else revision,self.pins if pins is None else pins)
        return result,c.calls
    def change(self,**fields):
        pin=self.pins[0]; return (replace(pin,initial=replace(pin.initial,scope=replace(pin.initial.scope,**fields))),self.pins[1])
    def assert_hold(self, result):
        r,calls=result
        self.assertFalse(r.structural_match)
        self.assertEqual(r.tasks,())
        self.assertIsNone(r.event_count)
        self.assertFalse(r.dispatch_allowed)
        self.assertFalse(r.release_ready)
        self.assertEqual(calls,0)
    def test_exact_roster_stays_historical(self):
        r,calls=self.review(); self.assertTrue(r.structural_match); self.assertGreater(calls,0)
        self.assertEqual(r.event_count,0); self.assertFalse(r.dispatch_allowed); self.assertFalse(r.release_ready)
    def test_foreign_plain_tenant_denied(self): self.assert_hold(self.review(self.change(tenant_id='other-tenant')))
    def test_nonexact_tenant_company_environment_denied(self):
        for field,value in [('tenant_id','other-tenant'),('company_id','other-company'),('environment_id','other-env')]:
            with self.subTest(field=field): self.assert_hold(self.review(self.change(**{field:Alias(value)})))
    def test_nonexact_principal_and_agent_denied(self):
        for field,value in [('principal_id','demo-foreign-principal'),('agent_instance_id','demo-foreign-agent')]:
            with self.subTest(field=field): self.assert_hold(self.review(self.change(**{field:Alias(value)})))
    def test_nonexact_revision_denied(self): self.assert_hold(self.review(revision=Alias(self.rev)))
    def test_nonexact_scope_revision_denied(self): self.assert_hold(self.review(self.change(plan_revision=Alias('sha256:'+'f'*64))))
    def test_nonexact_run_and_task_denied(self):
        for field,value in [('run_id','demo-a'),('task_id','a')]:
            with self.subTest(field=field): self.assert_hold(self.review(self.change(**{field:Alias(value)})))

if __name__=='__main__': unittest.main()
