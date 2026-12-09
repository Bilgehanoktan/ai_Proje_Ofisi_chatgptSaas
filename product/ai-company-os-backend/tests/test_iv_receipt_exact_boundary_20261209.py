"""D0 exact-value regressions for IV readback, never independent acceptance."""
from dataclasses import replace
from hashlib import sha256
from unittest import TestCase

from app.core.agent_runtime.lifecycle import Scope
from app.core.policy.iv_review import ArtifactPin, IVObservation, TrustPlane, inspect_iv
from app.core.policy.receipt_review import ReceiptPin, inspect_receipt


class _EqualText(str):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    __hash__ = str.__hash__


class _ArtifactSubclass(ArtifactPin):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False


class _ReceiptSubclass(ReceiptPin):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False


class ExactIVReceiptTests(TestCase):
    def setUp(self):
        self.raw = b'd0-result'
        self.scope = Scope('synthetic-tenant', 'synthetic-company', 'A0_SAMPLE_ONLY',
                           'sha256:' + 'a' * 64, 'research', 'demo-run', 'demo-agent', 'demo-principal')
        self.pin = ArtifactPin(self.scope, sha256(self.raw).hexdigest(), 1, 2, 3)
        qa, iv, release = (TrustPlane(*(f'{p}-{x}' for x in ('principal', 'root', 'admin', 'recovery')))
                           for p in ('qa', 'iv', 'release'))
        self.observation = IVObservation(self.pin, self.pin, qa, iv, release, 'receipt-1')
        self.receipt = ReceiptPin('receipt-1', self.pin, iv.principal_id, iv.root_id, 'key-1', 1,
                                  self.pin.artifact_digest, 10, 60, False)

    def _check(self, receipt, reference=None, current=None, observation=None):
        return inspect_receipt(observation or self.observation, current or self.pin, receipt,
                               receipt if reference is None else reference, self.raw, self.raw, 50, True)

    def test_exact_scope_and_artifact_pin(self):
        for pin in (replace(self.pin, artifact_digest=_EqualText('f' * 64)),
                    replace(self.pin, scope=replace(self.scope, tenant_id=_EqualText('wrong-tenant'))),
                    _ArtifactSubclass(self.scope, self.pin.artifact_digest, 2, 2, 3)):
            with self.subTest(pin=pin):
                self.assertEqual(inspect_iv(replace(self.observation, artifact=pin), self.pin).reason,
                                 'IV_ENVELOPE_INVALID')

    def test_exact_trust_plane_identity(self):
        iv = self.observation.iv
        for name in ('principal_id', 'root_id', 'admin_id', 'recovery_id'):
            with self.subTest(name=name):
                altered = replace(iv, **{name: _EqualText('different-id')})
                self.assertEqual(inspect_iv(replace(self.observation, iv=altered), self.pin).reason,
                                 'IV_ENVELOPE_INVALID')

    def test_exact_receipt_reference_and_signer(self):
        for name, value in (('receipt_id', _EqualText('other-receipt')),
                            ('signer_id', _EqualText('other-signer')),
                            ('issuer_root', _EqualText('other-root')),
                            ('key_id', _EqualText('other-key')),
                            ('readback_digest', _EqualText('f' * 64))):
            with self.subTest(name=name):
                bad = replace(self.receipt, **{name: value})
                self.assertEqual(self._check(bad, self.receipt).reason, 'IV_RECEIPT_REFERENCE_HOLD')

    def test_exact_receipt_record_type(self):
        bad = _ReceiptSubclass(**vars(replace(self.receipt, key_revision=2)))
        self.assertEqual(self._check(bad, self.receipt).reason, 'IV_RECEIPT_REFERENCE_HOLD')

    def test_exact_observation_receipt_ref(self):
        bad = replace(self.observation, receipt_ref=_EqualText('other-receipt'))
        self.assertEqual(self._check(self.receipt, observation=bad).reason, 'IV_ENVELOPE_INVALID')

    def test_positive_match_is_never_authority(self):
        result = self._check(self.receipt)
        self.assertTrue(result.structural_match)
        self.assertEqual(result.decision, 'INCONCLUSIVE')
        self.assertFalse(result.independent_proven or result.receipt_issued or result.release_ready)
