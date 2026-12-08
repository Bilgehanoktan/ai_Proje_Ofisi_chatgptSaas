"""D0 Outbox evidence must use exact values before reference comparisons."""
import unittest
from dataclasses import replace
from app.core.agent_runtime.lifecycle import Scope, LeaseObservation, ClockSample
from app.core.event_store.outbox_review import Phase, OutboxObservation, inspect_outbox


class Alias(str):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    __hash__ = str.__hash__


class Foreign:
    def __eq__(self, other):
        raise AssertionError("unvalidated equality")

    def __ne__(self, other):
        raise AssertionError("unvalidated equality")


class OutboxExactBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.scope = Scope("synthetic-tenant", "synthetic-company", "A0_SAMPLE_ONLY",
                           "sha256:" + "a" * 64, "research", "demo-run",
                           "demo-agent", "demo-principal")
        self.lease = LeaseObservation(self.scope, "demo-lease", "demo-grant", 1, 1, 1, 2, 3, 60, 40)
        self.clock = ClockSample(50, 2, 3, 20)
        self.box = OutboxObservation(self.scope, "effect-1", "b" * 64, "event-1",
                                     "outbox-1", "commit-1", Phase.CLAIMED, 1,
                                     "demo-principal", "demo-lease", 1, 2, 3)

    def inspect(self, sample=None, expected=None, lease=None, reference=None, clock=None):
        result = inspect_outbox(self.box if sample is None else sample,
                                self.box if expected is None else expected,
                                self.lease if lease is None else lease,
                                self.lease if reference is None else reference,
                                self.clock if clock is None else clock)
        self.assertFalse(result.effect_allowed)
        self.assertFalse(result.retry_allowed)
        self.assertFalse(result.reconciled)
        return result

    def test_untrusted_sample_values(self):
        for k, v in (("effect_key", Alias("wrong-effect")), ("request_digest", Alias("c" * 64)),
                     ("claim_owner", Alias("demo-other")), ("lease_id", Alias("other-lease"))):
            with self.subTest(field=k):
                self.assertEqual(self.inspect(sample=replace(self.box, **{k: v})).reason,
                                 "OUTBOX_ENVELOPE_INVALID")

    def test_untrusted_expected_values(self):
        self.assertEqual(self.inspect(expected=replace(self.box, event_id=Alias("wrong-event"))).reason,
                         "OUTBOX_REFERENCE_MISMATCH")

    def test_scope_alias_and_foreign_equality(self):
        for v in (Alias("foreign-tenant"), Foreign()):
            with self.subTest(value=type(v)):
                sample = replace(self.box, scope=replace(self.scope, tenant_id=v))
                self.assertEqual(self.inspect(sample=sample).reason, "OUTBOX_ENVELOPE_INVALID")

    def test_untrusted_lease_and_reference(self):
        for k, v in (("lease_id", Alias("foreign-lease")), ("grant_id", Alias("foreign-grant")),
                     ("scope", replace(self.scope, principal_id=Alias("demo-other")))):
            with self.subTest(field=k):
                l = replace(self.lease, **{k: v})
                self.assertEqual(self.inspect(lease=l).classification, "UNKNOWN_HOLD")
                self.assertEqual(self.inspect(reference=l).classification, "UNKNOWN_HOLD")

    def test_untrusted_envelope_subclasses(self):
        class OutboxSubclass(OutboxObservation):
            pass
        class LeaseSubclass(LeaseObservation):
            pass
        class ClockSubclass(ClockSample):
            pass
        self.assertEqual(self.inspect(sample=OutboxSubclass(**vars(self.box))).reason,
                         "OUTBOX_ENVELOPE_INVALID")
        self.assertEqual(self.inspect(lease=LeaseSubclass(**vars(self.lease))).classification,
                         "UNKNOWN_HOLD")
        self.assertEqual(self.inspect(clock=ClockSubclass(**vars(self.clock))).reason,
                         "CLOCK_SAMPLE_INVALID")

    def test_valid_claim_and_uncertain_marker_remain_fail_closed(self):
        self.assertEqual(self.inspect().decision, "DENY")
        self.assertEqual(self.inspect(sample=replace(self.box, phase=Phase.ACK_LOST)).reason,
                         "NO_BLIND_RETRY_INDEPENDENT_READBACK_REQUIRED")


if __name__ == "__main__":
    unittest.main()
