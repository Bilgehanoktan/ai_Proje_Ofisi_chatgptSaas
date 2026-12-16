"""E10-09 D0 receipt/history unit tests, not physical PostgreSQL."""
from datetime import date
import unittest
from unittest.mock import Mock, patch
from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03StoreError
from app.core.platform import postgres_e10_platform_ops_store as p

DEC, JAN = date(2026, 12, 1), date(2027, 1, 1)
PROOF = 'sha256:' + 'a'*64

class QuotaReceiptTests(unittest.TestCase):
    def setUp(self):
        self.scope=T03Scope('t','c','e')
        guard=patch.object(p,'verify_t03_rls_context'); guard.start(); self.addCleanup(guard.stop)
    def cursor(self, *rows):
        c=Mock(); c.connection.autocommit=False; c.fetchone.side_effect=rows; return c
    def consume(self,c,**kw):
        args=dict(scope=self.scope, subscription_id='s', delta_micro_usd=20, idempotency_key='k', provenance_digest=PROOF)
        args.update(kw); return p.consume_monthly_quota_atomic(c,**args)
    def upsert(self,c,**kw):
        args=dict(scope=self.scope, subscription_id='s', tier='D0_SANDBOX', max_projects=2, max_monthly_micro_usd=120)
        args.update(kw); return p.upsert_subscription(c,**args)
    def statements(self,c): return [x.args[0] for x in c.execute.call_args_list]
    def digest(self,delta=20,proof=PROOF): return p._sha256_obj(['E10_09_D0_V1','t','c','e','s','k',delta,proof])
    def no_update(self,c): self.assertFalse(any(x.startswith('UPDATE ') for x in self.statements(c)))
    def test_consume_and_receipt(self):
        c=self.cursor((100,'ACTIVE',DEC,30),(DEC,),None,('k',),(50,));out=self.consume(c)
        self.assertEqual((out['remaining_micro_usd'],out['replayed']),(50,False))
        self.assertIn('FOR UPDATE',self.statements(c)[0]);self.assertIn('ON CONFLICT DO NOTHING',self.statements(c)[3]);self.assertEqual(c.execute.call_args_list[3].args[1],('t','c','e','k','s',self.digest(),20,DEC,100,50))
    def test_replay_after_month_change(self):
        c=self.cursor((100,'ACTIVE',DEC,30),(JAN,),('s',self.digest(),20,DEC,100,30));out=self.consume(c)
        self.assertEqual((out['quota_period_start'],out['remaining_micro_usd'],out['replayed']),('2026-12-01',70,True));self.assertEqual(len(self.statements(c)),3)
    def test_changed_provenance(self):
        c=self.cursor((100,'ACTIVE',DEC,30),(DEC,),('s',self.digest(),20,DEC,100,30))
        with self.assertRaisesRegex(T03StoreError,'IDEMPOTENCY_CONFLICT'): self.consume(c,provenance_digest='sha256:'+'b'*64)
        self.no_update(c)
    def test_changed_amount(self):
        c=self.cursor((100,'ACTIVE',DEC,30),(DEC,),('s',self.digest(),20,DEC,100,30))
        with self.assertRaisesRegex(T03StoreError,'IDEMPOTENCY_CONFLICT'): self.consume(c,delta_micro_usd=21)
        self.no_update(c)
    def test_changed_subscription(self):
        c=self.cursor((100,'ACTIVE',DEC,30),(DEC,),('s',self.digest(),20,DEC,100,30))
        with self.assertRaisesRegex(T03StoreError,'IDEMPOTENCY_CONFLICT'): self.consume(c,subscription_id='other')
        self.no_update(c)
    def test_receipt_unique_race(self):
        c=self.cursor((100,'ACTIVE',DEC,30),(DEC,),None,None)
        with self.assertRaisesRegex(T03StoreError,'IDEMPOTENCY_CONFLICT'): self.consume(c)
        self.no_update(c)
    def test_rollover_history(self):
        c=self.cursor((100,'ACTIVE',DEC,95),(JAN,),None,('k',),(DEC,),(20,));out=self.consume(c)
        self.assertEqual((out['monthly_consumed_micro_usd'],out['remaining_micro_usd']),(20,80));self.assertEqual(c.execute.call_args_list[4].args[1],('t','c','e','s',DEC,100,95));self.assertEqual(c.execute.call_args.args[1],(JAN,20,'t','c','e','s'))
    def test_archive_conflict(self):
        c=self.cursor((100,'ACTIVE',DEC,95),(JAN,),None,('k',),None)
        with self.assertRaisesRegex(T03StoreError,'PERIOD_HISTORY_CONFLICT'): self.consume(c)
        self.no_update(c)
    def test_overdraw(self):
        c=self.cursor((100,'ACTIVE',DEC,90),(DEC,),None)
        with self.assertRaisesRegex(T03StoreError,'MONTHLY_QUOTA_EXCEEDED'): self.consume(c)
        self.assertEqual(len(self.statements(c)),3)
    def test_legacy(self):
        c=self.cursor((40,'ACTIVE',None,None))
        with self.assertRaisesRegex(T03StoreError,'LEGACY_QUOTA'): self.consume(c)
        self.no_update(c)
    def test_clock_regression(self):
        c=self.cursor((100,'ACTIVE',JAN,20),(DEC,))
        with self.assertRaisesRegex(T03StoreError,'PERIOD_REGRESSION'): self.consume(c)
        self.no_update(c)
    def test_bad_inputs(self):
        for kw in (dict(delta_micro_usd=True),dict(idempotency_key=None),dict(provenance_digest='x'),dict(subscription_id=' ')):
            c=self.cursor()
            with self.assertRaises(T03StoreError): self.consume(c,**kw)
            c.execute.assert_not_called()
    def test_autocommit(self):
        c=self.cursor();c.connection.autocommit=True
        with self.assertRaisesRegex(T03StoreError,'TRANSACTION_REQUIRED'): self.consume(c)
        c.execute.assert_not_called()
    def test_bad_receipt(self):
        c=self.cursor((100,'ACTIVE',DEC,30),(DEC,),('s',self.digest(),20,DEC,100,10))
        with self.assertRaisesRegex(T03StoreError,'RECEIPT_INVALID'): self.consume(c)
        self.no_update(c)
    def test_write_readback_failure(self):
        c=self.cursor((100,'ACTIVE',DEC,30),(DEC,),None,('k',),None)
        with self.assertRaisesRegex(T03StoreError,'QUOTA_WRITE_HOLD'): self.consume(c)
    def test_suspended(self):
        c=self.cursor((100,'SUSPENDED',DEC,30),(DEC,),None)
        with self.assertRaisesRegex(T03StoreError,'ACTIVE_SUBSCRIPTION_REQUIRED'): self.consume(c)
        self.no_update(c)
    def test_upsert_preserves_usage(self):
        c=self.cursor((100,'ACTIVE',DEC,30),(DEC,),(30,));out=self.upsert(c)
        self.assertEqual(out['remaining_micro_usd'],90);self.assertEqual(len(self.statements(c)),4)
    def test_upsert_rollover_archives_old_cap(self):
        c=self.cursor((100,'ACTIVE',DEC,95),(JAN,),(DEC,),(0,));out=self.upsert(c)
        self.assertEqual(out['remaining_micro_usd'],120);self.assertEqual(c.execute.call_args_list[3].args[1],('t','c','e','s',DEC,100,95))
    def test_upsert_rejects_cap_below_usage(self):
        c=self.cursor((100,'ACTIVE',DEC,95),(DEC,))
        with self.assertRaisesRegex(T03StoreError,'CAP_BELOW_CONSUMED'): self.upsert(c,max_monthly_micro_usd=90)
        self.no_update(c)

if __name__=='__main__': unittest.main(verbosity=2)
