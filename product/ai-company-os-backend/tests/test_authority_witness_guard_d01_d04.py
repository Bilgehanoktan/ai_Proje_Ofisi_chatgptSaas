"""Offline unit tests for D-01..D-04 IndependentAuthorityGuard & PostgreSQL DDL."""
from __future__ import annotations

import unittest

from app.core.transaction.authority_witness_guard import (
    AUTHORITY_WITNESS_RLS_DDL,
    AuthorityRootState,
    EffectDispatchRequest,
    GuardErrorCode,
    GuardViolation,
    IndependentAuthorityGuard,
)


def _sha(ch: str) -> str:
    return ch * 64


class AuthorityWitnessGuardTests(unittest.TestCase):
    def _genesis(self) -> AuthorityRootState:
        return AuthorityRootState(
            witness_domain_id="witness-main-1",
            seq=1,
            root_sha=_sha("a"),
            key_sha=_sha("1"),
            recovery_epoch=10,
        )

    def _req(
        self,
        *,
        scope: str = "b",
        binding: str = "c",
        tx: str = "tx-1",
        root_seq: int = 1,
        root_sha: str = "a",
        expected_epoch: int = 10,
        witness_epoch: int = 10,
    ) -> EffectDispatchRequest:
        return EffectDispatchRequest(
            tenant_id="ten-1",
            company_id="cmp-1",
            environment_id="prod",
            scope_sha=_sha(scope),
            binding_sha=_sha(binding),
            request_sha=_sha("d"),
            tx_ref=tx,
            expected_root_seq=root_seq,
            expected_root_sha=_sha(root_sha),
            expected_epoch=expected_epoch,
            external_witness_epoch=witness_epoch,
            effect_kind="external_payment",
        )

    def test_monotonic_root_cas_and_regressions(self) -> None:
        g = self._genesis()
        guard = IndependentAuthorityGuard(g)

        # Epoch regression rejected
        bad_epoch = AuthorityRootState("witness-main-1", 2, _sha("b"), _sha("1"), 9)
        with self.assertRaises(GuardViolation) as ctx:
            guard.publish_root(g, bad_epoch)
        self.assertEqual(ctx.exception.code, GuardErrorCode.EPOCH_REGRESSION)

        # Valid advance
        r2 = AuthorityRootState("witness-main-1", 2, _sha("b"), _sha("1"), 11)
        self.assertEqual(guard.publish_root(g, r2), r2)

        # Stale expected root CAS rejected
        r3_stale = AuthorityRootState("witness-main-1", 3, _sha("c"), _sha("1"), 12)
        with self.assertRaises(GuardViolation) as ctx2:
            guard.publish_root(g, r3_stale)
        self.assertEqual(ctx2.exception.code, GuardErrorCode.ROOT_CAS_CONFLICT)

        # Duplicate root hash rejected
        r3_dup = AuthorityRootState("witness-main-1", 3, _sha("a"), _sha("1"), 12)
        with self.assertRaises(GuardViolation) as ctx3:
            guard.publish_root(r2, r3_dup)
        self.assertEqual(ctx3.exception.code, GuardErrorCode.ROOT_CAS_CONFLICT)

    def test_single_use_consume_and_idempotency_rejection(self) -> None:
        guard = IndependentAuthorityGuard(self._genesis())
        receipt = guard.authorize_and_consume(self._req())
        self.assertEqual(receipt.status, "CONSUMED_SINGLE_USE")
        self.assertFalse(receipt.retry_allowed)
        self.assertFalse(receipt.external_custody_verified)
        self.assertFalse(receipt.production_grant)

        # Duplicate scope rejected
        with self.assertRaises(GuardViolation) as ctx_scope:
            guard.authorize_and_consume(self._req(scope="b", binding="e", tx="tx-2"))
        self.assertEqual(ctx_scope.exception.code, GuardErrorCode.ALREADY_CONSUMED)

        # Duplicate binding rejected
        with self.assertRaises(GuardViolation) as ctx_bind:
            guard.authorize_and_consume(self._req(scope="e", binding="c", tx="tx-2"))
        self.assertEqual(ctx_bind.exception.code, GuardErrorCode.ALREADY_CONSUMED)

        # Duplicate tx rejected
        with self.assertRaises(GuardViolation) as ctx_tx:
            guard.authorize_and_consume(self._req(scope="e", binding="f", tx="tx-1"))
        self.assertEqual(ctx_tx.exception.code, GuardErrorCode.ALREADY_CONSUMED)

    def test_d04_restore_replay_forces_recovery_read_only(self) -> None:
        guard = IndependentAuthorityGuard(self._genesis())
        with self.assertRaises(GuardViolation) as ctx:
            guard.authorize_and_consume(self._req(witness_epoch=11))
        self.assertEqual(ctx.exception.code, GuardErrorCode.RESTORE_REPLAY_DETECTED)
        self.assertTrue(guard.recovery_read_only)

        # Subsequent valid-looking request remains blocked
        with self.assertRaises(GuardViolation) as ctx2:
            guard.authorize_and_consume(self._req(scope="f", binding="0", tx="tx-9"))
        self.assertEqual(ctx2.exception.code, GuardErrorCode.RECOVERY_READ_ONLY)

    def test_restore_fence_check_detects_seq_rollback(self) -> None:
        guard = IndependentAuthorityGuard(self._genesis())
        with self.assertRaises(GuardViolation) as ctx:
            guard.check_restore_fence(external_witness_epoch=10, external_witness_seq=3)
        self.assertEqual(ctx.exception.code, GuardErrorCode.RESTORE_REPLAY_DETECTED)
        self.assertTrue(guard.recovery_read_only)

    def test_ambiguous_effect_quarantine_forbids_retry(self) -> None:
        guard = IndependentAuthorityGuard(self._genesis())
        rec = guard.quarantine_ambiguous_effect(_sha("9"), "tx-amb-1", "network_timeout_after_send")
        self.assertEqual(rec.scope_sha, _sha("9"))
        with self.assertRaises(GuardViolation) as ctx:
            guard.authorize_and_consume(self._req(scope="9", binding="8", tx="tx-amb-retry"))
        self.assertEqual(ctx.exception.code, GuardErrorCode.QUARANTINED_UNKNOWN)

    def test_readiness_report_is_honest(self) -> None:
        guard = IndependentAuthorityGuard(self._genesis())
        report = guard.build_readiness_report()
        self.assertEqual(report["external_custody_status"], "NOT_WIRED")
        self.assertFalse(report["external_custody_verified"])
        self.assertFalse(report["production_grant"])

    def test_postgres_ddl_enforces_force_rls_and_append_only(self) -> None:
        for table in (
            "authority_root_ledger",
            "effect_sink_consumptions",
            "restore_quarantine_events",
        ):
            self.assertIn(f"ALTER TABLE authority_witness_candidate.{table} ENABLE ROW LEVEL SECURITY;", AUTHORITY_WITNESS_RLS_DDL)
            self.assertIn(f"ALTER TABLE authority_witness_candidate.{table} FORCE ROW LEVEL SECURITY;", AUTHORITY_WITNESS_RLS_DDL)
            self.assertIn(f"BEFORE UPDATE OR DELETE ON authority_witness_candidate.{table}", AUTHORITY_WITNESS_RLS_DDL)
        self.assertIn("NULLIF(current_setting('app.tenant_id', true), '')", AUTHORITY_WITNESS_RLS_DDL)
        self.assertIn("NULLIF(current_setting('app.company_id', true), '')", AUTHORITY_WITNESS_RLS_DDL)
        self.assertIn("NULLIF(current_setting('app.environment_id', true), '')", AUTHORITY_WITNESS_RLS_DDL)


if __name__ == "__main__":
    unittest.main()
