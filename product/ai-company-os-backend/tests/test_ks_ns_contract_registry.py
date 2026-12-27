"""Offline unit tests for KS-C1..C8 vs NS-C1..C8 Contract Namespace Registry."""
from __future__ import annotations

import unittest

from app.core.contracts import (
    ContractCollisionError,
    KS_NS_CONTRACTS,
    resolve_contract,
    verify_pinned_schemas_on_disk,
)


class KsNsContractRegistryTests(unittest.TestCase):
    def test_16_distinct_pins_and_unique_sha256_and_uris(self) -> None:
        self.assertEqual(len(KS_NS_CONTRACTS), 16)
        self.assertEqual(len({c.pin for c in KS_NS_CONTRACTS}), 16)
        self.assertEqual(len({c.historical_id for c in KS_NS_CONTRACTS}), 16)
        self.assertEqual(len({c.canonical_uri for c in KS_NS_CONTRACTS}), 16)
        self.assertEqual(len({c.sha256 for c in KS_NS_CONTRACTS}), 16)

    def test_bare_slot_labels_raise_collision_error(self) -> None:
        for slot in ("C1", "c1", "C2", "C8"):
            with self.assertRaisesRegex(ContractCollisionError, "ERR_SCHEMA_ID_COLLISION"):
                resolve_contract(slot)

    def test_cross_namespace_confusion_raises_collision_error(self) -> None:
        ks_c1 = resolve_contract("KS-C1", expected_namespace="ks", expected_contract_name="IdentityScope")
        ns_c1 = resolve_contract("NS-C1", expected_namespace="ns", expected_contract_name="EventEnvelope")
        self.assertNotEqual(ks_c1.canonical_uri, ns_c1.canonical_uri)
        self.assertNotEqual(ks_c1.sha256, ns_c1.sha256)

        with self.assertRaisesRegex(ContractCollisionError, "ERR_SCHEMA_ID_COLLISION"):
            resolve_contract("KS-C1", expected_contract_name="EventEnvelope")
        with self.assertRaisesRegex(ContractCollisionError, "ERR_SCHEMA_ID_COLLISION"):
            resolve_contract("NS-C1", expected_namespace="ks")

    def test_resolves_historical_id_and_canonical_uri_identically(self) -> None:
        by_pin = resolve_contract("NS-C7")
        by_hist = resolve_contract("urn:aicos:doc-spec-0099:C7-FinancialLedgerEntry:0.1.0-a0")
        by_uri = resolve_contract("urn:companyos:schema:ns:c7")
        self.assertEqual(by_pin, by_hist)
        self.assertEqual(by_pin, by_uri)
        self.assertEqual(by_pin.contract_name, "FinancialLedgerEntry")

    def test_all_16_recovered_schema_files_match_pinned_sha256_on_disk(self) -> None:
        report = verify_pinned_schemas_on_disk()
        self.assertEqual(report["total"], 16)
        self.assertEqual(report["verified"], 16)
        self.assertTrue(report["all_verified"], f"Schema mismatches: {report['mismatches']}")


if __name__ == "__main__":
    unittest.main()
