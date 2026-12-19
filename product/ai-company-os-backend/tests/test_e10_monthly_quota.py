"""E10-09 source regression: cursor doubles; physical PostgreSQL remains NOT_RUN."""
from datetime import date
import unittest
from unittest.mock import Mock, patch

from app.core.transaction.postgres_t03_workitem_store import T03Scope, T03StoreConflictError, T03StoreError
from app.core.platform import postgres_e10_platform_ops_store as p

DEC = date(2026, 12, 1)
JAN = date(2027, 1, 1)


class MonthlyQuotaTests(unittest.TestCase):
    def setUp(self):
        self.scope = T03Scope("t", "c", "e")
        guard = patch.object(p, "verify_t03_rls_context")
        guard.start()
        self.addCleanup(guard.stop)

    def consume(self, cur, amount):
        cur.connection.autocommit = False
        return p.consume_monthly_quota_atomic(cur, scope=self.scope, subscription_id="s", delta_micro_usd=amount,
                                              idempotency_key="k", provenance_digest="sha256:" + "a" * 64)

    def update(self, cur, cap):
        cur.connection.autocommit = False
        return p.upsert_subscription(cur, scope=self.scope, subscription_id="s", tier="D0_SANDBOX", max_projects=2, max_monthly_micro_usd=cap)

    def test_same_period_preserves_cap_and_uses_locked_balance(self):
        cur = Mock()
        cur.fetchone.side_effect = [(100, "ACTIVE", DEC, 40), (DEC,), None, ("k",), (70,)]
        out = self.consume(cur, 30)
        self.assertEqual((out["max_monthly_micro_usd"], out["monthly_consumed_micro_usd"], out["remaining_micro_usd"], out["quota_period_start"]), (100, 70, 30, "2026-12-01"))
        calls = cur.execute.call_args_list
        self.assertIn("FOR UPDATE", calls[0].args[0])
        self.assertEqual(calls[0].args[1], ("t", "c", "e", "s"))
        self.assertIn("clock_timestamp()", calls[1].args[0])
        self.assertNotIn("SET max_monthly_micro_usd", calls[4].args[0])
        self.assertEqual(calls[4].args[1], (DEC, 70, "t", "c", "e", "s"))

    def test_exact_balance_can_be_exhausted(self):
        cur = Mock(); cur.fetchone.side_effect = [(100, "ACTIVE", DEC, 90), (DEC,), None, ("k",), (100,)]
        self.assertEqual(self.consume(cur, 10)["remaining_micro_usd"], 0)

    def test_overdraw_has_no_update(self):
        cur = Mock(); cur.fetchone.side_effect = [(100, "ACTIVE", DEC, 90), (DEC,), None]
        with self.assertRaisesRegex(T03StoreConflictError, "MONTHLY_QUOTA_EXCEEDED"):
            self.consume(cur, 11)
        self.assertEqual(cur.execute.call_count, 3)

    def test_rollover_uses_new_month_but_not_old_balance_as_cap(self):
        cur = Mock(); cur.fetchone.side_effect = [(100, "ACTIVE", DEC, 95), (JAN,), None, ("k",), (DEC,), (20,)]
        out = self.consume(cur, 20)
        self.assertEqual((out["max_monthly_micro_usd"], out["remaining_micro_usd"], out["quota_period_start"]), (100, 80, "2027-01-01"))
        self.assertEqual(cur.execute.call_args.args[1], (JAN, 20, "t", "c", "e", "s"))

    def test_clock_regression_never_reopens_quota(self):
        cur = Mock(); cur.fetchone.side_effect = [(100, "ACTIVE", JAN, 95), (DEC,)]
        with self.assertRaisesRegex(T03StoreConflictError, "PERIOD_REGRESSION"):
            self.consume(cur, 1)
        self.assertEqual(cur.execute.call_count, 2)

    def test_legacy_quota_not_inferred(self):
        for row in ((35, "ACTIVE", None, None), (35, "ACTIVE", DEC, None), (35, "ACTIVE", None, 10)):
            with self.subTest(row=row):
                cur = Mock(); cur.fetchone.return_value = row
                with self.assertRaisesRegex(T03StoreConflictError, "LEGACY_QUOTA_RECONCILIATION_HOLD"):
                    self.consume(cur, 1)
                self.assertEqual(cur.execute.call_count, 1)

    def test_suspended_missing_and_bad_stored_state(self):
        for row, expected in ((None,"ACTIVE_SUBSCRIPTION_REQUIRED"), ((100,"SUSPENDED",DEC,10),"ACTIVE_SUBSCRIPTION_REQUIRED"), ((100,"ACTIVE",DEC,101),"STORED_QUOTA_INVALID")):
            with self.subTest(row=row):
                cur = Mock(); cur.fetchone.side_effect = [row,(DEC,),None]
                with self.assertRaisesRegex(T03StoreConflictError, expected):
                    self.consume(cur, 1)
                self.assertTrue(all("UPDATE platform_ops" not in c.args[0] for c in cur.execute.call_args_list))

    def test_invalid_delta_before_sql(self):
        for amount in (True, 1.0, -1, 2**63):
            cur = Mock()
            with self.assertRaises(T03StoreError): self.consume(cur, amount)
            cur.execute.assert_not_called()

    def test_cap_update_preserves_inactive_subscription(self):
        for state in ("SUSPENDED", "HOLD"):
            with self.subTest(state=state):
                cur = Mock()
                cur.fetchone.side_effect = [(100, state, DEC, 80), (DEC,), (80,)]
                result = self.update(cur, 150)
                self.assertEqual(result["status"], state)
                self.assertNotIn("status =", cur.execute.call_args.args[0])

    def test_explicit_status_change_requires_lifecycle_event(self):
        cur = Mock()
        cur.connection.autocommit = False
        cur.fetchone.side_effect = [(100, "SUSPENDED", DEC, 80), (JAN,)]
        with self.assertRaisesRegex(T03StoreConflictError, "LIFECYCLE_REQUIRED"):
            p.upsert_subscription(cur, scope=self.scope, subscription_id="s",
                                  tier="PILOT", max_projects=2,
                                  max_monthly_micro_usd=150, status="ACTIVE")
        self.assertEqual(cur.execute.call_count, 3)

    def test_upsert_does_not_replenish_same_period(self):
        cur = Mock(); cur.fetchone.side_effect = [(100,"ACTIVE",DEC,80),(DEC,),(80,)]
        out = self.update(cur, 150)
        self.assertEqual((out["monthly_consumed_micro_usd"],out["remaining_micro_usd"]),(80,70))
        self.assertIn("DO NOTHING", cur.execute.call_args_list[0].args[0])
        self.assertIn("FOR UPDATE", cur.execute.call_args_list[1].args[0])
        self.assertEqual(cur.execute.call_args.args[1][-6:], (DEC,80,"t","c","e","s"))

    def test_upsert_rejects_cap_below_used_and_legacy(self):
        for row, expected in (((100,"ACTIVE",DEC,80),"CAP_BELOW_CONSUMED"), ((20,"ACTIVE",None,None),"LEGACY_QUOTA_RECONCILIATION_HOLD")):
            cur = Mock(); cur.fetchone.side_effect = [row,(DEC,)]
            with self.assertRaisesRegex(T03StoreConflictError,expected): self.update(cur,50)
            self.assertTrue(all("UPDATE platform_ops" not in c.args[0] for c in cur.execute.call_args_list))

    def test_upsert_rollover_and_zero_cap(self):
        cur=Mock();cur.fetchone.side_effect=[(100,"ACTIVE",DEC,100),(JAN,),(DEC,),(0,)]
        out=self.update(cur,0)
        self.assertEqual((out["quota_period_start"],out["remaining_micro_usd"]),("2027-01-01",0))

    def test_missing_readback_is_hold(self):
        cur=Mock();cur.fetchone.side_effect=[(100,"ACTIVE",DEC,0),(DEC,),None,("k",),None]
        with self.assertRaisesRegex(T03StoreConflictError,"QUOTA_WRITE_HOLD"):self.consume(cur,1)

    def test_server_clock_invalid_is_hold(self):
        for clock in (None,(date(2026,12,2),),("2026-12-01",)):
            cur=Mock();cur.fetchone.side_effect=[(100,"ACTIVE",DEC,0),clock]
            with self.assertRaisesRegex(T03StoreConflictError,"SERVER_PERIOD_HOLD"):self.consume(cur,1)
            self.assertEqual(cur.execute.call_count,2)

    def test_bigint_boundary(self):
        maxint=2**63-1;cur=Mock();cur.fetchone.side_effect=[(maxint,"ACTIVE",DEC,maxint-1),(DEC,),None,("k",),(maxint,)]
        self.assertEqual(self.consume(cur,1)["remaining_micro_usd"],0)


if __name__ == "__main__":
    unittest.main()
