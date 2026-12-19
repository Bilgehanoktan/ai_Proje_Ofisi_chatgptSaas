"""D0 deadline drift regressions; no physical PostgreSQL or original G02 oracle."""
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03StoreError, T03StoreConflictError
from app.engines.worktypes import postgres_obl_obligation_engine as o

class Cur:
    def __init__(self,row=None,clock=(1773997200,),write=("DRAFT_READY_HOLD",)): self.rows=iter((row,clock,write)); self.calls=[]
    def execute(self,sql,params): self.calls.append((sql,params))
    def fetchone(self): return next(self.rows)

class OblBoundary(unittest.TestCase):
    scope=T03Scope("t","c","d")
    local='2026-03-20T10:00:00'; zone='Europe/Berlin'
    def setUp(self):
        p=patch.object(o,"verify_t03_rls_context",return_value={"current_user":"d0"})
        p.start(); self.addCleanup(p.stop)
    def row(self,delta=0,days=0):
        return ('basis','TR',self.zone,self.local,o.compute_tzdb_deadline(self.local,self.zone)['due_utc_epoch']+delta,days,'RECORDED')
    def test_nonrecurring_drift_no_write(self):
        cur=Cur(self.row(delta=1))
        with self.assertRaisesRegex(T03StoreConflictError,'STORED_DEADLINE_DRIFT'): o.generate_obligation_notification_draft(cur,scope=self.scope,obligation_id='o')
        self.assertEqual(len(cur.calls),1)
    def test_nonrecurring_valid(self):
        due=self.row()[4]
        for delta,level in ((0,'CRITICAL_OVERDUE_HOLD'),(1,'HIGH_24H_HOLD'),(86400,'HIGH_24H_HOLD'),(86401,'MEDIUM_72H_HOLD'),(259200,'MEDIUM_72H_HOLD'),(259201,'NORMAL_MONITOR_HOLD')):
            cur=Cur(self.row(),clock=(due-delta,)); out=o.generate_obligation_notification_draft(cur,scope=self.scope,obligation_id='o')
            self.assertEqual(len(cur.calls),3); self.assertIsNone(out['next_cycle_utc_epoch']); self.assertFalse(out['external_effect_allowed'])
            self.assertIn('FOR UPDATE',cur.calls[0][0]); self.assertIn('clock_timestamp()',cur.calls[1][0]); self.assertIn('RETURNING state',cur.calls[2][0])
            self.assertEqual(out['escalation']['escalation_level'],level); self.assertEqual(out['server_now_epoch'],due-delta)
            self.assertFalse(out['escalation']['external_notification_allowed']); self.assertFalse(out['escalation']['legal_decision_ratified'])
        for clock in (None, (True,), (0,), ('1',)):
            cur=Cur(self.row(),clock=clock)
            with self.assertRaisesRegex(T03StoreConflictError,'SERVER_CLOCK_HOLD'): o.generate_obligation_notification_draft(cur,scope=self.scope,obligation_id='o')
            self.assertEqual(len(cur.calls),2)
        cur=Cur(self.row()[:-1]+('LEGAL_IV_HOLD',))
        with self.assertRaisesRegex(T03StoreConflictError,'DRAFT_STATE_HOLD'): o.generate_obligation_notification_draft(cur,scope=self.scope,obligation_id='o')
        self.assertEqual(len(cur.calls),1)
        cur=Cur(self.row(),write=None)
        with self.assertRaisesRegex(T03StoreConflictError,'DRAFT_WRITE_HOLD'): o.generate_obligation_notification_draft(cur,scope=self.scope,obligation_id='o')
        self.assertEqual(len(cur.calls),3)
    def test_recurring_drift_no_write(self):
        cur=Cur(self.row(delta=1,days=15))
        with self.assertRaisesRegex(T03StoreConflictError,'STORED_DEADLINE_DRIFT'): o.generate_obligation_notification_draft(cur,scope=self.scope,obligation_id='o')
        self.assertEqual(len(cur.calls),1)
    def test_recurrence_spring(self):
        cur=Cur(self.row(days=15)); out=o.generate_obligation_notification_draft(cur,scope=self.scope,obligation_id='o'); self.assertEqual(out['next_cycle_utc_epoch'],int(datetime(2026,4,4,8,tzinfo=timezone.utc).timestamp())); self.assertFalse(out['release_allowed'])
    def test_gap_fold(self):
        for local,err in [('2026-03-29T02:30:00','ERR_TIMEZONE_GAP'),('2026-10-25T02:30:00','ERR_TIMEZONE_FOLD_AMBIGUOUS')]:
            with self.subTest(local=local),self.assertRaisesRegex(T03StoreError,err): o.compute_tzdb_deadline(local,self.zone)
    def test_subsecond_rejected(self):
        with self.assertRaisesRegex(T03StoreError,'SUBSECOND_UNSUPPORTED'): o.compute_tzdb_deadline('2026-03-20T10:00:00.500',self.zone)
    def test_stored_types(self):
        for v in (True,1.5,-1,'1'):
            cur=Cur(self.row(days=v))
            with self.subTest(v=v),self.assertRaisesRegex(T03StoreError,'STORED_DEADLINE_INVALID'): o.generate_obligation_notification_draft(cur,scope=self.scope,obligation_id='o')
            self.assertEqual(len(cur.calls),1)
    def test_register_recurrence_type_bounds(self):
        for v in (True,1.5,-1,2**31,'1'):
            cur=Cur()
            with self.subTest(v=v),self.assertRaisesRegex(T03StoreError,'RECURRENCE_INVALID'): o.register_obligation_record(cur,scope=self.scope,obligation_id='o',legal_basis_ref='basis',jurisdiction='TR',tz_name=self.zone,due_local_iso=self.local,recurrence_days=v,created_by_principal_id='p')
            self.assertEqual(cur.calls,[])
    def test_register_valid(self):
        cur=Cur(); out=o.register_obligation_record(cur,scope=self.scope,obligation_id='o',legal_basis_ref='basis',jurisdiction='TR',tz_name=self.zone,due_local_iso=self.local,recurrence_days=0,created_by_principal_id='p'); self.assertEqual(len(cur.calls),1); self.assertFalse(out['release_allowed'])

if __name__=='__main__': unittest.main(verbosity=2)
