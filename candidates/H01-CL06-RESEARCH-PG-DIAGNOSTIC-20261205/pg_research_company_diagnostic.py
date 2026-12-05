"""Opt-in native PG diagnostic for existing RESEARCH/T1/company readback.
Not WorkItem, real authority, RLS or acceptance. No database creation.
Run only on a newly provisioned dedicated local aicos_d0_research_* database.
"""
import argparse
import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
from threading import Barrier
import unittest

MANIFEST = '117b88ef661eabf30b3f731a1f28a7ff5d0911c6'
ACK = 'CL06_RESEARCH_DISPOSABLE_LOCAL_ONLY'
EXTRA_DDL = {
    'database/0203T/terminal_command_anchors.sql': '0b5f9725f4020e4f41ec1a0090efa9cddc8a050f',
    'database/0204C/company_event_order.sql': 'edb2ef263204b89f88f172000ecb031428a027e4',
}
TABLES = ('company_event_order','company_stream_heads','company_run_membership',
          'terminal_command_anchors','sample_settlements','run_lease_renewals',
          'sample_reservations','run_admissions','sample_budgets','run_audit',
          'run_mutations','outbox','events','fences','run_leases','run_heads')


def check_scope(info, validate_info):
    return validate_info(info, 'aicos_d0_research_')


def diagnostic_connection_options(info):
    """Apply only after the original disposable DSN allowlist validates input."""
    return dict(info, hostaddr=info['host'], port=info.get('port', '5432'),
                sslmode='disable', gssencmode='disable',
                require_auth='scram-sha-256', channel_binding='disable',
                connect_timeout='3')


def suite(root, pg, dsn, dbname, ddl):
    # Reuse original fixture's intent/event constructors and T1 engine.
    import test_research_t1_integration_0225 as base
    from app.core.agent_runtime.lifecycle import Scope, RunObservation, RunState, ClockSample
    from app.core.development_review.research_slice import RESEARCH_REVISION
    from app.core.event_store.company_coordination import SCOPE, Member, Pool, Allocation, inspect_company
    from app.core.event_store.plan_history_review import RunHistoryPin, inspect_plan_history
    from app.core.event_store.history_readback import OrdinaryPin
    from app.core.transaction.postgres_admission_mapping import SampleBudget, commit_scheduled_admission
    from app.core.transaction.postgres_lifecycle_mapping import AdmissionBinding, D0AdmissionBoundTransitionMapping
    from app.core.transaction.postgres_session import postgres_transaction
    from app.core.transaction.port import LogicalT1Coordinator
    from app.core.event_store.company_coordination import CompanyCoordinatedMapping
    from types import SimpleNamespace
    from contextlib import closing

    class PGResearch(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            cls.guard = pg.connect(dsn, autocommit=True, connect_timeout=3)
            cls.addClassCleanup(cls.guard.close)
            row = cls.guard.execute('SELECT current_database(),rolsuper,rolbypassrls,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname=current_user').fetchone()
            if row != (dbname,False,False,False,False): raise PermissionError('RESEARCH_ROLE_HOLD')
            if cls.guard.execute('SHOW server_version_num').fetchone() != ('160016',): raise RuntimeError('RESEARCH_SERVER_VERSION_HOLD')
            if cls.guard.execute('SELECT pg_try_advisory_lock(1940194)').fetchone() != (True,): raise RuntimeError('RESEARCH_GUARD_BUSY')
            if cls.guard.execute("SELECT to_regnamespace('t1_candidate') IS NULL").fetchone() != (True,): raise RuntimeError('RESEARCH_SCHEMA_EXISTS_NO_TOUCH')
            with cls.guard.transaction():
                for sql in ddl: cls.guard.execute(sql, prepare=False)
            cls.addClassCleanup(cls.guard.execute, 'DROP SCHEMA t1_candidate CASCADE')

        def connect(self):
            db = pg.connect(dsn, connect_timeout=3)
            try:
                db.execute("SET LOCAL lock_timeout='3s'")
                db.execute("SET LOCAL statement_timeout='5s'")
                return db
            except BaseException:
                db.close(); raise

        def setUp(self):
            f = self.f = SimpleNamespace(plan=json.loads((root/'product/ai-company-os-backend/fixtures/core.preview.json').read_text(encoding='utf-8'))['plan'],project='demo-research-project',events=())
            f.initial=tuple(RunObservation(Scope(*SCOPE,RESEARCH_REVISION,t,'demo-run-'+t,'demo-agent-'+t,'demo-principal-'+t),RunState.QUEUED,0,0) for t in ('draft','merge','plan','qa','research'))
            f.members=tuple(Member(f.project,r.scope.plan_revision,r.scope.task_id,r.scope.run_id,r.scope.agent_instance_id,r.scope.principal_id,r.version) for r in f.initial)
            f.pool=Pool('sample-budget','USD',100,0,2,3,'a'*64,(Allocation(f.project,100),))
            self.root=next(r for r in f.initial if r.scope.task_id=='plan')
            self.budget=SampleBudget('sample-budget',0,'USD',100,0,0,False,2,3,'a'*64)
            self.clock=ClockSample(10,2,3,5)
            self.spec=self.spec_for(self.root); self.intent=self.admit_intent(self.spec)
            self.binding=AdmissionBinding(self.spec,self.intent); self.commands=()
            with closing(self.connect()) as db, db:
                db.execute('TRUNCATE '+','.join('t1_candidate.'+t for t in TABLES))
                for r in f.initial:
                    s=r.scope
                    db.execute('INSERT INTO t1_candidate.run_heads VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',(*SCOPE,s.plan_revision,s.task_id,s.run_id,s.agent_instance_id,s.principal_id,r.state.value,r.version,r.attempt))
                for m in f.members: db.execute('INSERT INTO t1_candidate.company_run_membership VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',(*SCOPE,*m.row()))
                db.execute('INSERT INTO t1_candidate.company_stream_heads VALUES (%s,%s,%s,0)',SCOPE)
                db.execute('INSERT INTO t1_candidate.sample_budgets VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',(*SCOPE,'sample-budget',0,'USD',100,0,0,False,2,3,'a'*64))

        spec_for=base.ResearchT1IntegrationTests.spec_for
        admit_intent=base.ResearchT1IntegrationTests.admit_intent
        event=base.ResearchT1IntegrationTests.event
        ordinary=base.ResearchT1IntegrationTests.ordinary

        def coordinator(self,mapping,event,unknown=False):
            if unknown: raise ValueError('REAL_UNKNOWN_NOT_INJECTED')
            wrapper=CompanyCoordinatedMapping(mapping,self.f.members,self.f.pool,self.f.events,event)
            return LogicalT1Coordinator(lambda:postgres_transaction(self.connect,wrapper))

        def pins(self):
            return tuple(RunHistoryPin(r,self.binding if r==self.root and self.f.events else None,self.commands if r==self.root else ()) for r in self.f.initial)

        def admission_args(self):
            return dict(connect=self.connect,plan=self.f.plan,spec=self.spec,intent=self.intent,clock=lambda:self.clock,members=self.f.members,pool=self.f.pool,history=self.f.events,history_pins=self.pins())

        def admit(self):
            receipt=commit_scheduled_admission(**self.admission_args())
            self.f.events+=(self.event(self.intent,'D0_RUN_ADMISSION',0,20),)
            return receipt

        def read(self,fn):
            with closing(pg.connect(dsn,connect_timeout=3)) as db, db:
                db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                with db.cursor() as c: return fn(c)

        def review(self):
            return self.read(lambda c:(inspect_plan_history(c,self.f.plan,RESEARCH_REVISION,self.pins(),exclusive_budget_anchors=(self.budget,)),inspect_company(c,self.f.members,self.f.pool,self.f.events)))

        def dump(self):
            return self.read(lambda c:tuple((t,tuple(sorted(c.execute('SELECT * FROM t1_candidate.'+t).fetchall(),key=repr))) for t in TABLES))

        def step(self,before,target):
            m=D0AdmissionBoundTransitionMapping(self.binding,self.spec.lease,lambda:replace(self.clock,now_tick=11))
            i,_,after=self.ordinary(before,target,mapping=m)
            self.commands+=(OrdinaryPin(i,before,target,self.spec.lease),)
            return after

        def test_native_pinned_prefix_and_fresh_readback(self):
            self.assertTrue(all(x.structural_match for x in self.review()))
            receipt=self.admit(); self.assertEqual(receipt.committed_version,1)
            running=self.step(replace(self.root,state=RunState.ADMITTED,version=1),RunState.RUNNING)
            self.step(running,RunState.VERIFYING)
            before=self.dump(); p,c=self.review()
            self.assertTrue(p.structural_match and p.budget_reconciled and c.structural_match)
            self.assertEqual((p.event_count,c.event_count,c.outstanding_minor),(3,3,20))
            self.assertFalse(p.dispatch_allowed or p.release_ready or c.independent_verified)
            self.assertEqual(self.dump(),before)

        def test_native_reject_unverified_child(self):
            before=self.dump(); child=next(r for r in self.f.initial if r.scope.task_id=='research'); spec=self.spec_for(child)
            args=self.admission_args(); args.update(spec=spec,intent=self.admit_intent(spec))
            with self.assertRaisesRegex(ValueError,'D0_SCHEDULE_PREDECESSOR_PROOF_HOLD'): commit_scheduled_admission(**args)
            self.assertEqual(self.dump(),before)

        def test_native_same_snapshot_two_writers(self):
            args=self.admission_args(); barrier=Barrier(2,timeout=5)
            def compete(_):
                barrier.wait()
                try: return ('COMMIT',commit_scheduled_admission(**args).committed_version)
                except ValueError as exc:
                    if str(exc) not in ('D0_COMPANY_ROW_HOLD','D0_COMPANY_PREIMAGE_HOLD'): raise
                    return ('HOLD',None)
            with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(compete,range(2)))
            self.assertCountEqual(results,[('COMMIT',1),('HOLD',None)])
            self.f.events+=(self.event(self.intent,'D0_RUN_ADMISSION',0,20),)
            p,c=self.review(); self.assertTrue(p.structural_match and p.budget_reconciled and c.structural_match)
            self.assertEqual((p.event_count,c.event_count,c.outstanding_minor),(1,1,20))

    return unittest.defaultTestLoader.loadTestsFromTestCase(PGResearch)


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--root',type=Path,required=True); ap.add_argument('--execute',action='store_true'); a=ap.parse_args()
    root=a.root.resolve()
    if not a.execute or os.environ.get('AICOS_CL06_RESEARCH_ACK')!=ACK:
        print('HOLD: explicit separate diagnostic opt-in required'); return 2
    if not sys.flags.isolated or not sys.dont_write_bytecode: raise ValueError('RESEARCH_ISOLATED_PYTHON_REQUIRED')
    # Check helpers before importing anything from the checkout.
    for name,pin in (('scripts/verify_product.py','dd414ebd0b65d8e9c3eec47fdeed03a00e5879e8'),('scripts/run_pg_acceptance_0215.py','7cde2a62eee46ce4e682451f82a1c6b3245cf94a')):
        path=root/name; raw=path.read_bytes()
        if path.resolve()!=path or hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=pin: raise ValueError('RESEARCH_HELPER_PIN_HOLD')
    sys.path.insert(0,str(root/'scripts'))
    from verify_product import verify
    from run_pg_acceptance_0215 import check_ddl, DDL_PINS, blob, validate_info
    verify(root,MANIFEST); check_ddl(root)
    for name,pin in EXTRA_DDL.items():
        path=root/name
        if path.resolve()!=path or blob(path.read_bytes())!=pin: raise ValueError('RESEARCH_DDL_PIN_HOLD')
    ddl=tuple((root/name).read_text(encoding='utf-8') for name in (*DDL_PINS,*EXTRA_DDL))
    raw_dsn=os.environ.pop('AICOS_CL06_RESEARCH_DSN','')
    for k in tuple(os.environ):
        if k.upper().startswith('PG'): del os.environ[k]
    os.environ.update(PGPASSFILE=os.devnull,PGSERVICEFILE=os.devnull,PGSSLMODE='disable',PSYCOPG_IMPL='python')
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    if sys.version_info[:3]!=(3,13,17) or psycopg.__version__!='3.3.9' or psycopg.pq.__impl__!='python' or psycopg.pq.version()!=180007: raise ValueError('RESEARCH_RUNTIME_PIN_HOLD')
    info=conninfo_to_dict(raw_dsn); dbname,_=check_scope(info,validate_info)
    dsn=make_conninfo(**diagnostic_connection_options(info))
    sys.path[:0]=[str(root/'product/ai-company-os-backend'),str(root/'product/ai-company-os-backend/tests')]
    with open(os.devnull,'w') as log:
        result=unittest.TextTestRunner(verbosity=0,stream=log).run(suite(root,psycopg,dsn,dbname,ddl))
    ok=result.wasSuccessful() and result.testsRun==3 and not result.skipped and not result.expectedFailures and not result.unexpectedSuccesses
    print(json.dumps(dict(status='D0_DIAGNOSTIC_PASS' if ok else 'HOLD',ran=result.testsRun,failures=len(result.failures),errors=len(result.errors),skips=len(result.skipped),rls='NOT_RUN',protected_workitem='HOLD',independent_acceptance='HOLD')))
    return 0 if ok else 1


if __name__=='__main__':
    try: sys.exit(main())
    except Exception: print('HOLD: preflight or diagnostic failed; inspect local evidence without sharing credentials'); sys.exit(1)
