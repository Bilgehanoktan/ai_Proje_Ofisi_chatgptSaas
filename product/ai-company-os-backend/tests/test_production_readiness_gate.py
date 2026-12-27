"""Tests for Priority 3 Production Readiness Gate (16 KS/NS signoffs + external Witness/KMS proofs)."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from app.core.contracts.production_readiness_gate import (
    CANONICAL_CONTRACT_PINS,
    EXTERNAL_WITNESS_CRITERIA,
    ProductionReadinessGate,
    ReadinessGateError,
)

_VALID_SHA = "a" * 64


class ProductionReadinessGateTests(unittest.TestCase):
    def test_defaults_fail_closed_hold_pre_production(self) -> None:
        gate = ProductionReadinessGate()
        ev = gate.evaluate_gate()
        self.assertEqual(ev["verdict"], "HOLD_PRE_PRODUCTION")
        self.assertFalse(ev["production_grant"])
        self.assertFalse(ev["external_custody_verified"])
        self.assertFalse(ev["all_16_owners_approved"])
        self.assertEqual(ev["owner_signoffs_approved"], 0)
        self.assertEqual(ev["owner_signoffs_total"], 16)
        self.assertEqual(ev["witness_criteria_verified"], 0)
        self.assertEqual(ev["witness_criteria_total"], 4)

    def test_rejects_premature_h01_signoff_and_invalid_sha256(self) -> None:
        gate = ProductionReadinessGate()
        with self.assertRaises(ReadinessGateError) as bad_sha:
            gate.record_owner_signoff(
                pin="KS-C1",
                owner_principal_id="owner-kernel-01",
                evidence_sha256="not-a-sha256",
            )
        self.assertEqual(bad_sha.exception.code, "READINESS_INVALID_SHA256_DENY")

        with self.assertRaises(ReadinessGateError) as early_h01:
            gate.record_h01_final_signoff(
                h01_principal_id="human-ceo-h01",
                evidence_sha256=_VALID_SHA,
            )
        self.assertEqual(early_h01.exception.code, "READINESS_PREREQUISITES_INCOMPLETE_HOLD")
        self.assertEqual(early_h01.exception.decision, "HOLD")

    def test_grants_production_only_when_all_16_owners_4_witness_and_h01_verified_and_revokes_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "readiness.json"
            gate = ProductionReadinessGate(storage_path=store)

            # 15/16 owners + 4/4 witness is STILL HOLD
            for pin in CANONICAL_CONTRACT_PINS[:15]:
                gate.record_owner_signoff(
                    pin=pin,
                    owner_principal_id=f"owner-{pin.lower()}",
                    evidence_sha256=_VALID_SHA,
                    now_epoch=5_000_000,
                )
            for cid in EXTERNAL_WITNESS_CRITERIA:
                gate.record_witness_proof(
                    criterion_id=cid,
                    verifier_principal_id="sec-auditor-01",
                    witness_domain_id="witness-eu-central-1",
                    evidence_sha256=_VALID_SHA,
                    now_epoch=5_000_010,
                )

            mid = gate.evaluate_gate()
            self.assertTrue(mid["external_custody_verified"])
            self.assertFalse(mid["all_16_owners_approved"])
            self.assertFalse(mid["production_grant"])

            # Complete 16th owner signoff + H01 final signoff
            gate.record_owner_signoff(
                pin=CANONICAL_CONTRACT_PINS[15],
                owner_principal_id="owner-ns-c8",
                evidence_sha256=_VALID_SHA,
                now_epoch=5_000_020,
            )
            gate.record_h01_final_signoff(
                h01_principal_id="human-ceo-h01",
                evidence_sha256=_VALID_SHA,
                note="Tüm canlı kanıtlar doğrulandı.",
                now_epoch=5_000_030,
            )

            # Reload from disk and verify PRODUCTION_GRANT_READY
            gate2 = ProductionReadinessGate(storage_path=store)
            ready = gate2.evaluate_gate()
            self.assertEqual(ready["verdict"], "PRODUCTION_GRANT_READY")
            self.assertTrue(ready["production_grant"])
            self.assertEqual(ready["blocking_reasons"], [])

            # Revoking 1 owner signoff immediately drops production_grant back to False
            gate2.revoke_owner_signoff(pin="NS-C8", reason="Şema revizyonu gerekli")
            revoked = gate2.evaluate_gate()
            self.assertFalse(revoked["production_grant"])
            self.assertEqual(revoked["verdict"], "HOLD_PRE_PRODUCTION")
            self.assertFalse(revoked["h01_final_approved"])


if __name__ == "__main__":
    unittest.main()
