"""D0-only regression: exact budget observation types before comparisons."""
import unittest
from dataclasses import replace
from app.core.agent_runtime.lifecycle import Scope
from app.engines.budget_engine.reservation_review import (
    BudgetSnapshot, ReservationRequest, inspect_reservation, valid_budget,
)

class EqualString(str):
    def __eq__(self, other):
        return True
    def __ne__(self, other):
        return False

class EqualSnapshot(BudgetSnapshot):
    def __eq__(self, other):
        return True
    def __ne__(self, other):
        return False

class EqualRequest(ReservationRequest):
    pass

class BudgetExactBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.s = Scope('synthetic-tenant','synthetic-company','A0_SAMPLE_ONLY','sha256:'+'a'*64,'research','demo-run','demo-agent','demo-principal')
        self.b = BudgetSnapshot(self.s,'budget-1',1,'TRY',100,20,30,False,2,3,'a'*64)
        self.q = ReservationRequest(self.s,'budget-1',1,'TRY',25,'idem-1',2,3)

    def test_valid_capacity_remains_diagnostic_only(self):
        r=inspect_reservation(self.q,self.b,self.b)
        self.assertEqual(r.remaining_minor,25)
        self.assertTrue(r.structural_match)
        self.assertFalse(r.spend_allowed)
        self.assertFalse(r.reservation_created)

    def test_request_rejects_nonexact_references(self):
        for key,value in [('budget_id',EqualString('other')),('currency',EqualString('USD')),('idempotency_key',EqualString('other'))]:
            with self.subTest(key=key):
                self.assertEqual(inspect_reservation(replace(self.q,**{key:value}),self.b,self.b).reason,'BUDGET_REQUEST_INVALID')

    def test_snapshot_rejects_nonexact_references(self):
        for key,value in [('budget_id',EqualString('other')),('currency',EqualString('USD')),('source_digest',EqualString('b'*64))]:
            with self.subTest(key=key):
                bad=replace(self.b,**{key:value})
                self.assertFalse(valid_budget(bad))
                self.assertEqual(inspect_reservation(self.q,self.b,bad).reason,'BUDGET_REFERENCE_HOLD')

    def test_scope_rejects_nonexact_values(self):
        bad=replace(self.s,tenant_id=EqualString('other'))
        self.assertEqual(inspect_reservation(replace(self.q,scope=bad),self.b,self.b).reason,'BUDGET_REQUEST_INVALID')
        self.assertFalse(valid_budget(replace(self.b,scope=bad)))

    def test_snapshot_and_request_subclasses_rejected(self):
        b=EqualSnapshot(**{**vars(self.b),'limit_minor':1000})
        self.assertEqual(inspect_reservation(self.q,b,self.b).reason,'BUDGET_REFERENCE_HOLD')
        self.assertEqual(inspect_reservation(EqualRequest(**vars(self.q)),self.b,self.b).reason,'BUDGET_REQUEST_INVALID')

    def test_plain_mismatches_and_arithmetic_preserved(self):
        self.assertEqual(inspect_reservation(replace(self.q,currency='USD'),self.b,self.b).reason,'BUDGET_SCOPE_CAS_CURRENCY_EPOCH_HOLD')
        self.assertEqual(inspect_reservation(replace(self.q,amount_minor=51),self.b,self.b).reason,'BUDGET_LIMIT_HOLD')
        b=replace(self.b,unknown_cost=True)
        self.assertEqual(inspect_reservation(self.q,b,b).reason,'UNKNOWN_COST_HOLD')
        self.assertEqual(inspect_reservation(replace(self.q,amount_minor=True),self.b,self.b).reason,'BUDGET_REQUEST_INVALID')
