"""D-01..D-04 Independent Authority Witness & Effect-Sink Guard (offline + PostgreSQL DDL).

Bu modul mevcut D0 SQLite referanslarini (intent_authority / effect_fence_reference)
bozmadan, uretim oncesi ayri yonetim alaninda calismaya hazir fail-closed bir
yetki, geri-sarma (restore replay) karantinasi ve effect-sink idempotency katmani saglar.

Not: Gercek dis witness sunucusu, KMS/HSM anahtar saklama veya canli PostgreSQL
baglantisi yapilandirilmadikca `external_custody_verified` ve `production_grant`
bilincli olarak False doner; sahte uretim onayi uretmez.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
from typing import Any

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_IDENT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$")


class GuardErrorCode(str, Enum):
    INVALID_INPUT = "GUARD_INVALID_INPUT"
    RECOVERY_READ_ONLY = "GUARD_RECOVERY_READ_ONLY"
    ROOT_CAS_CONFLICT = "GUARD_ROOT_CAS_CONFLICT"
    EPOCH_REGRESSION = "GUARD_EPOCH_REGRESSION"
    STALE_ROOT = "GUARD_STALE_ROOT"
    RESTORE_REPLAY_DETECTED = "GUARD_RESTORE_REPLAY_DETECTED"
    ALREADY_CONSUMED = "GUARD_ALREADY_CONSUMED"
    QUARANTINED_UNKNOWN = "GUARD_QUARANTINED_UNKNOWN"
    DOMAIN_MISMATCH = "GUARD_DOMAIN_MISMATCH"


class GuardViolation(ValueError):
    """Fail-closed violation raised before any side effect is allowed."""

    def __init__(self, code: GuardErrorCode, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        msg = f"{code.value}:{detail}" if detail else code.value
        super().__init__(msg)


def _require_sha256(value: Any, field_name: str) -> str:
    if type(value) is not str or not _SHA256_RE.fullmatch(value):
        raise GuardViolation(GuardErrorCode.INVALID_INPUT, field_name)
    return value


def _require_positive_int(value: Any, field_name: str) -> int:
    if type(value) is not int or not (0 < value < 2**63):
        raise GuardViolation(GuardErrorCode.INVALID_INPUT, field_name)
    return value


def _require_ident(value: Any, field_name: str) -> str:
    if type(value) is not str or not _IDENT_RE.fullmatch(value):
        raise GuardViolation(GuardErrorCode.INVALID_INPUT, field_name)
    return value


@dataclass(frozen=True)
class AuthorityRootState:
    witness_domain_id: str
    seq: int
    root_sha: str
    key_sha: str
    recovery_epoch: int

    def validate(self) -> None:
        _require_ident(self.witness_domain_id, "witness_domain_id")
        _require_positive_int(self.seq, "seq")
        _require_sha256(self.root_sha, "root_sha")
        _require_sha256(self.key_sha, "key_sha")
        _require_positive_int(self.recovery_epoch, "recovery_epoch")


@dataclass(frozen=True)
class EffectDispatchRequest:
    tenant_id: str
    company_id: str
    environment_id: str
    scope_sha: str
    binding_sha: str
    request_sha: str
    tx_ref: str
    expected_root_seq: int
    expected_root_sha: str
    expected_epoch: int
    external_witness_epoch: int
    effect_kind: str

    def validate(self) -> None:
        _require_ident(self.tenant_id, "tenant_id")
        _require_ident(self.company_id, "company_id")
        _require_ident(self.environment_id, "environment_id")
        _require_sha256(self.scope_sha, "scope_sha")
        _require_sha256(self.binding_sha, "binding_sha")
        _require_sha256(self.request_sha, "request_sha")
        _require_ident(self.tx_ref, "tx_ref")
        _require_positive_int(self.expected_root_seq, "expected_root_seq")
        _require_sha256(self.expected_root_sha, "expected_root_sha")
        _require_positive_int(self.expected_epoch, "expected_epoch")
        _require_positive_int(self.external_witness_epoch, "external_witness_epoch")
        _require_ident(self.effect_kind, "effect_kind")


@dataclass(frozen=True)
class GuardReceipt:
    status: str
    scope_sha: str
    binding_sha: str
    tx_ref: str
    root_seq: int
    root_sha: str
    recovery_epoch: int
    effect_kind: str
    retry_allowed: bool = field(default=False, init=False)
    external_custody_verified: bool = field(default=False, init=False)
    production_grant: bool = field(default=False, init=False)


@dataclass(frozen=True)
class QuarantineRecord:
    scope_sha: str
    tx_ref: str
    reason: str
    recovery_epoch: int
    root_seq: int


class IndependentAuthorityGuard:
    """In-memory deterministic state machine enforcing D-01..D-04 guard invariants.

    Same contract maps 1:1 to `authority_witness_candidate` PostgreSQL tables below.
    """

    def __init__(self, genesis: AuthorityRootState, *, external_custody_configured: bool = False) -> None:
        if type(genesis) is not AuthorityRootState:
            raise GuardViolation(GuardErrorCode.INVALID_INPUT, "genesis")
        genesis.validate()
        if genesis.seq != 1:
            raise GuardViolation(GuardErrorCode.INVALID_INPUT, "genesis_seq_must_be_1")
        self._domain_id = genesis.witness_domain_id
        self._roots: list[AuthorityRootState] = [genesis]
        self._consumed_scopes: set[str] = set()
        self._consumed_bindings: set[str] = set()
        self._consumed_txs: set[str] = set()
        self._quarantined: dict[str, QuarantineRecord] = {}
        self._recovery_read_only = False
        self._external_custody_configured = bool(external_custody_configured)
        self._last_external_epoch = genesis.recovery_epoch

    @property
    def head(self) -> AuthorityRootState:
        return self._roots[-1]

    @property
    def recovery_read_only(self) -> bool:
        return self._recovery_read_only

    def publish_root(self, expected: AuthorityRootState, new_root: AuthorityRootState) -> AuthorityRootState:
        """Advance monotonic root using strict CAS; rejects rollback, jump or domain drift."""
        if type(expected) is not AuthorityRootState or type(new_root) is not AuthorityRootState:
            raise GuardViolation(GuardErrorCode.INVALID_INPUT, "root_state")
        expected.validate()
        new_root.validate()
        if self._recovery_read_only:
            raise GuardViolation(GuardErrorCode.RECOVERY_READ_ONLY, "publish_blocked")
        if new_root.witness_domain_id != self._domain_id or expected.witness_domain_id != self._domain_id:
            raise GuardViolation(GuardErrorCode.DOMAIN_MISMATCH, new_root.witness_domain_id)
        current = self.head
        if current != expected:
            raise GuardViolation(GuardErrorCode.ROOT_CAS_CONFLICT, f"head_seq={current.seq}")
        if new_root.seq != current.seq + 1:
            raise GuardViolation(GuardErrorCode.ROOT_CAS_CONFLICT, f"expected_seq={current.seq + 1}")
        if new_root.recovery_epoch < current.recovery_epoch:
            raise GuardViolation(GuardErrorCode.EPOCH_REGRESSION, f"{new_root.recovery_epoch}<{current.recovery_epoch}")
        if any(r.root_sha == new_root.root_sha for r in self._roots):
            raise GuardViolation(GuardErrorCode.ROOT_CAS_CONFLICT, "duplicate_root_sha")
        self._roots.append(new_root)
        self._last_external_epoch = max(self._last_external_epoch, new_root.recovery_epoch)
        return new_root

    def check_restore_fence(self, external_witness_epoch: int, external_witness_seq: int) -> dict[str, Any]:
        """Detect D-04 all-store rollback when external witness is ahead of local state."""
        _require_positive_int(external_witness_epoch, "external_witness_epoch")
        _require_positive_int(external_witness_seq, "external_witness_seq")
        current = self.head
        if external_witness_epoch > current.recovery_epoch or external_witness_seq > current.seq:
            self._recovery_read_only = True
            self._last_external_epoch = max(self._last_external_epoch, external_witness_epoch)
            raise GuardViolation(
                GuardErrorCode.RESTORE_REPLAY_DETECTED,
                f"external=({external_witness_seq},{external_witness_epoch})>local=({current.seq},{current.recovery_epoch})",
            )
        return {
            "ok": True,
            "recovery_read_only": self._recovery_read_only,
            "local_seq": current.seq,
            "local_epoch": current.recovery_epoch,
            "external_witness_epoch": external_witness_epoch,
            "external_witness_seq": external_witness_seq,
        }

    def authorize_and_consume(self, req: EffectDispatchRequest) -> GuardReceipt:
        """Gate an effect request once-only before any external side effect."""
        if type(req) is not EffectDispatchRequest:
            raise GuardViolation(GuardErrorCode.INVALID_INPUT, "request")
        req.validate()
        if self._recovery_read_only:
            raise GuardViolation(GuardErrorCode.RECOVERY_READ_ONLY, req.scope_sha)
        current = self.head
        if req.external_witness_epoch > current.recovery_epoch:
            self._recovery_read_only = True
            self._last_external_epoch = max(self._last_external_epoch, req.external_witness_epoch)
            raise GuardViolation(
                GuardErrorCode.RESTORE_REPLAY_DETECTED,
                f"witness_epoch={req.external_witness_epoch}>local_epoch={current.recovery_epoch}",
            )
        if req.expected_epoch < current.recovery_epoch or req.external_witness_epoch < current.recovery_epoch:
            raise GuardViolation(GuardErrorCode.EPOCH_REGRESSION, f"current_epoch={current.recovery_epoch}")
        if req.expected_root_seq != current.seq or req.expected_root_sha != current.root_sha:
            raise GuardViolation(GuardErrorCode.STALE_ROOT, f"current_seq={current.seq}")
        if req.scope_sha in self._quarantined:
            raise GuardViolation(GuardErrorCode.QUARANTINED_UNKNOWN, req.scope_sha)
        if (
            req.scope_sha in self._consumed_scopes
            or req.binding_sha in self._consumed_bindings
            or req.tx_ref in self._consumed_txs
        ):
            raise GuardViolation(GuardErrorCode.ALREADY_CONSUMED, req.scope_sha)

        self._consumed_scopes.add(req.scope_sha)
        self._consumed_bindings.add(req.binding_sha)
        self._consumed_txs.add(req.tx_ref)
        return GuardReceipt(
            status="CONSUMED_SINGLE_USE",
            scope_sha=req.scope_sha,
            binding_sha=req.binding_sha,
            tx_ref=req.tx_ref,
            root_seq=current.seq,
            root_sha=current.root_sha,
            recovery_epoch=current.recovery_epoch,
            effect_kind=req.effect_kind,
        )

    def quarantine_ambiguous_effect(self, scope_sha: str, tx_ref: str, reason: str) -> QuarantineRecord:
        """Record permanent UNKNOWN quarantine on timeout/partition; forbids blind retry."""
        _require_sha256(scope_sha, "scope_sha")
        _require_ident(tx_ref, "tx_ref")
        if type(reason) is not str or not reason.strip():
            raise GuardViolation(GuardErrorCode.INVALID_INPUT, "reason")
        if scope_sha in self._quarantined:
            return self._quarantined[scope_sha]
        rec = QuarantineRecord(
            scope_sha=scope_sha,
            tx_ref=tx_ref,
            reason=reason.strip()[:240],
            recovery_epoch=self.head.recovery_epoch,
            root_seq=self.head.seq,
        )
        self._quarantined[scope_sha] = rec
        self._consumed_scopes.add(scope_sha)
        self._consumed_txs.add(tx_ref)
        return rec

    def build_readiness_report(self) -> dict[str, Any]:
        return {
            "witness_domain_id": self._domain_id,
            "head_seq": self.head.seq,
            "head_epoch": self.head.recovery_epoch,
            "recovery_read_only": self._recovery_read_only,
            "consumed_count": len(self._consumed_scopes),
            "quarantined_count": len(self._quarantined),
            "external_custody_status": "CONFIGURED_NOT_LIVE_VERIFIED" if self._external_custody_configured else "NOT_WIRED",
            "external_custody_verified": False,
            "production_grant": False,
            "summary_tr": (
                "D-01..D-04 fail-closed guard ve PostgreSQL DDL hazir; "
                "gercek dis witness / KMS anahtar saklama ve canli PostgreSQL dogrulamasi bekliyor."
            ),
        }


AUTHORITY_WITNESS_RLS_DDL = """
CREATE SCHEMA IF NOT EXISTS authority_witness_candidate;

CREATE TABLE IF NOT EXISTS authority_witness_candidate.authority_root_ledger (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    witness_domain_id TEXT NOT NULL,
    seq BIGINT NOT NULL CHECK (seq > 0),
    root_sha CHAR(64) NOT NULL UNIQUE,
    key_sha CHAR(64) NOT NULL,
    recovery_epoch BIGINT NOT NULL CHECK (recovery_epoch > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (witness_domain_id, seq)
);

CREATE TABLE IF NOT EXISTS authority_witness_candidate.effect_sink_consumptions (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    scope_sha CHAR(64) PRIMARY KEY,
    binding_sha CHAR(64) NOT NULL UNIQUE,
    tx_ref TEXT NOT NULL UNIQUE,
    request_sha CHAR(64) NOT NULL,
    effect_kind TEXT NOT NULL,
    root_seq BIGINT NOT NULL CHECK (root_seq > 0),
    root_sha CHAR(64) NOT NULL,
    recovery_epoch BIGINT NOT NULL CHECK (recovery_epoch > 0),
    consumed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS authority_witness_candidate.restore_quarantine_events (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    scope_sha CHAR(64) PRIMARY KEY,
    tx_ref TEXT NOT NULL UNIQUE,
    reason TEXT NOT NULL,
    root_seq BIGINT NOT NULL CHECK (root_seq > 0),
    recovery_epoch BIGINT NOT NULL CHECK (recovery_epoch > 0),
    quarantined_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE OR REPLACE FUNCTION authority_witness_candidate.reject_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'APPEND_ONLY_VIOLATION:%', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_root_ledger_no_update ON authority_witness_candidate.authority_root_ledger;
CREATE TRIGGER trg_root_ledger_no_update BEFORE UPDATE OR DELETE ON authority_witness_candidate.authority_root_ledger
    FOR EACH ROW EXECUTE FUNCTION authority_witness_candidate.reject_mutation();

DROP TRIGGER IF EXISTS trg_effect_sink_no_update ON authority_witness_candidate.effect_sink_consumptions;
CREATE TRIGGER trg_effect_sink_no_update BEFORE UPDATE OR DELETE ON authority_witness_candidate.effect_sink_consumptions
    FOR EACH ROW EXECUTE FUNCTION authority_witness_candidate.reject_mutation();

DROP TRIGGER IF EXISTS trg_quarantine_no_update ON authority_witness_candidate.restore_quarantine_events;
CREATE TRIGGER trg_quarantine_no_update BEFORE UPDATE OR DELETE ON authority_witness_candidate.restore_quarantine_events
    FOR EACH ROW EXECUTE FUNCTION authority_witness_candidate.reject_mutation();

ALTER TABLE authority_witness_candidate.authority_root_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE authority_witness_candidate.authority_root_ledger FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS product_rls_authority_root_ledger ON authority_witness_candidate.authority_root_ledger;
CREATE POLICY product_rls_authority_root_ledger ON authority_witness_candidate.authority_root_ledger
    USING (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')
        AND company_id = NULLIF(current_setting('app.company_id', true), '')
        AND environment_id = NULLIF(current_setting('app.environment_id', true), '')
    )
    WITH CHECK (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')
        AND company_id = NULLIF(current_setting('app.company_id', true), '')
        AND environment_id = NULLIF(current_setting('app.environment_id', true), '')
    );

ALTER TABLE authority_witness_candidate.effect_sink_consumptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE authority_witness_candidate.effect_sink_consumptions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS product_rls_effect_sink_consumptions ON authority_witness_candidate.effect_sink_consumptions;
CREATE POLICY product_rls_effect_sink_consumptions ON authority_witness_candidate.effect_sink_consumptions
    USING (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')
        AND company_id = NULLIF(current_setting('app.company_id', true), '')
        AND environment_id = NULLIF(current_setting('app.environment_id', true), '')
    )
    WITH CHECK (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')
        AND company_id = NULLIF(current_setting('app.company_id', true), '')
        AND environment_id = NULLIF(current_setting('app.environment_id', true), '')
    );

ALTER TABLE authority_witness_candidate.restore_quarantine_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE authority_witness_candidate.restore_quarantine_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS product_rls_restore_quarantine_events ON authority_witness_candidate.restore_quarantine_events;
CREATE POLICY product_rls_restore_quarantine_events ON authority_witness_candidate.restore_quarantine_events
    USING (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')
        AND company_id = NULLIF(current_setting('app.company_id', true), '')
        AND environment_id = NULLIF(current_setting('app.environment_id', true), '')
    )
    WITH CHECK (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')
        AND company_id = NULLIF(current_setting('app.company_id', true), '')
        AND environment_id = NULLIF(current_setting('app.environment_id', true), '')
    );
""".strip() + "\n"
