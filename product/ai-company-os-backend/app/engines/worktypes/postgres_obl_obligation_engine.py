"""WT-OBL-01..WT-OBL-06: Obligation Expert I/O Schema, Legal Basis Record, TZDB/DST Deadline Engine, Draft Notification (NO_SPEND/NO_BID), Legal/IV Release Gate & Continuity Isolation.

All tables live under `worktype_obl_candidate` with `tenant_id` for PostgreSQL ENABLE+FORCE RLS.
Fail-closed boundaries preserved: spend_allowed=False, bid_allowed=False, release_allowed=False, external_effect_allowed=False.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.transaction.postgres_product_rls import (
    PRODUCT_RLS_CATALOG,
    build_product_rls_ddl,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    verify_t03_rls_context,
)

OBL_ENGINE_DDL = """
CREATE SCHEMA IF NOT EXISTS worktype_obl_candidate;

CREATE TABLE IF NOT EXISTS worktype_obl_candidate.obligations (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    obligation_id TEXT NOT NULL,
    legal_basis_ref TEXT NOT NULL,
    jurisdiction TEXT NOT NULL,
    tz_name TEXT NOT NULL,
    due_local_iso TEXT NOT NULL,
    due_utc_epoch BIGINT NOT NULL,
    dst_offset_seconds INTEGER NOT NULL,
    recurrence_days INTEGER NOT NULL CHECK (recurrence_days >= 0),
    created_by_principal_id TEXT NOT NULL,
    legal_reviewer_id TEXT,
    iv_reviewer_id TEXT,
    state TEXT NOT NULL CHECK (state IN ('RECORDED', 'DRAFT_READY_HOLD', 'LEGAL_IV_HOLD')),
    draft_digest TEXT,
    spend_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (spend_allowed = FALSE),
    bid_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (bid_allowed = FALSE),
    release_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (release_allowed = FALSE),
    external_effect_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (external_effect_allowed = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, obligation_id)
);
""" + "\n" + build_product_rls_ddl(
    "worktype_obl_candidate", PRODUCT_RLS_CATALOG["worktype_obl_candidate"]
)


def _sha256_obj(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def compute_tzdb_deadline(due_local_iso: str, tz_name: str) -> dict[str, Any]:
    """WT-OBL-03: Compute authoritative UTC epoch and DST offset using IANA TZDB (zoneinfo).

    Explicitly rejects:
      - Spring-forward non-existent local times with ERR_TIMEZONE_GAP.
      - Fall-back ambiguous local times with ERR_TIMEZONE_FOLD_AMBIGUOUS.
    """
    if type(tz_name) is not str or not tz_name or tz_name.upper() in ("LOCAL", "SYSTEM"):
        raise T03StoreError("OBL_03_EXPLICIT_IANA_TZ_REQUIRED")
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise T03StoreError(f"OBL_03_INVALID_IANA_TZ:{tz_name}") from exc
    if type(due_local_iso) is not str or "T" not in due_local_iso and " " not in due_local_iso:
        raise T03StoreError("OBL_03_INVALID_ISO_DATETIME")
    try:
        naive = datetime.fromisoformat(due_local_iso)
    except ValueError as exc:
        raise T03StoreError("OBL_03_INVALID_ISO_DATETIME") from exc
    if naive.tzinfo is not None:
        raise T03StoreError("OBL_03_NAIVE_LOCAL_ISO_REQUIRED")
    if naive.microsecond != 0:
        raise T03StoreError("OBL_03_SUBSECOND_UNSUPPORTED")

    dt0 = naive.replace(tzinfo=tz, fold=0)
    dt1 = naive.replace(tzinfo=tz, fold=1)
    roundtrip = dt0.astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None)
    if roundtrip != naive:
        raise T03StoreError("ERR_TIMEZONE_GAP")
    if dt0.utcoffset() != dt1.utcoffset():
        raise T03StoreError("ERR_TIMEZONE_FOLD_AMBIGUOUS")

    utc_dt = dt0.astimezone(timezone.utc)
    dst_td = dt0.dst()
    dst_seconds = int(dst_td.total_seconds()) if dst_td is not None else 0
    return {
        "tz_name": tz_name,
        "due_local_iso": due_local_iso,
        "due_utc_iso": utc_dt.isoformat(),
        "due_utc_epoch": int(utc_dt.timestamp()),
        "dst_offset_seconds": dst_seconds,
    }


def compute_dst_aware_recurrence(due_local_iso: str, tz_name: str, recurrence_days: int) -> dict[str, Any]:
    """WT-OBL-03/06: Preserve wall-clock local time across DST boundaries and validate target against gap/fold."""
    if type(recurrence_days) is not int or recurrence_days < 1:
        raise T03StoreError("OBL_06_RECURRENCE_DAYS_INVALID")
    base = compute_tzdb_deadline(due_local_iso, tz_name)
    try:
        next_naive = datetime.fromisoformat(due_local_iso) + timedelta(days=recurrence_days)
    except OverflowError as exc:
        raise T03StoreError("OBL_06_RECURRENCE_DAYS_INVALID") from exc
    nxt = compute_tzdb_deadline(next_naive.isoformat(), tz_name)
    return {"base": base, "next": nxt, "dst_changed": base["dst_offset_seconds"] != nxt["dst_offset_seconds"]}


def register_obligation_record(
    cur: Any,
    *,
    scope: T03Scope,
    obligation_id: str,
    legal_basis_ref: str,
    jurisdiction: str,
    tz_name: str,
    due_local_iso: str,
    recurrence_days: int,
    created_by_principal_id: str,
) -> dict[str, Any]:
    """WT-OBL-01, WT-OBL-02 & WT-OBL-03: Validate expert I/O schema, record legal basis & TZDB/DST deadline under RLS."""
    verify_t03_rls_context(cur)
    if not obligation_id.strip() or not legal_basis_ref.strip() or not jurisdiction.strip():
        raise T03StoreError("OBL_01_SCHEMA_INVALID")
    if type(recurrence_days) is not int or not 0 <= recurrence_days <= 2**31 - 1:
        raise T03StoreError("OBL_06_RECURRENCE_INVALID")
    dl = compute_tzdb_deadline(due_local_iso, tz_name)
    cur.execute(
        "INSERT INTO worktype_obl_candidate.obligations "
        "(tenant_id, company_id, environment_id, obligation_id, legal_basis_ref, jurisdiction, "
        "tz_name, due_local_iso, due_utc_epoch, dst_offset_seconds, recurrence_days, created_by_principal_id, state) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'RECORDED')",
        (
            scope.tenant_id, scope.company_id, scope.environment_id, obligation_id,
            legal_basis_ref, jurisdiction, dl["tz_name"], dl["due_local_iso"],
            dl["due_utc_epoch"], dl["dst_offset_seconds"], recurrence_days, created_by_principal_id,
        ),
    )
    return {
        "obligation_id": obligation_id,
        "legal_basis_ref": legal_basis_ref,
        "jurisdiction": jurisdiction,
        "state": "RECORDED",
        "spend_allowed": False,
        "bid_allowed": False,
        "release_allowed": False,
        "external_effect_allowed": False,
        **dl,
    }


def generate_obligation_notification_draft(
    cur: Any,
    *,
    scope: T03Scope,
    obligation_id: str,
) -> dict[str, Any]:
    """WT-OBL-04/06: Draft and classify against the database clock; no dispatch or review authority."""
    verify_t03_rls_context(cur)
    if getattr(getattr(cur, "connection", None), "autocommit", False) is True:
        raise T03StoreError("OBL_04_TRANSACTION_REQUIRED")
    cur.execute(
        "SELECT legal_basis_ref, jurisdiction, tz_name, due_local_iso, due_utc_epoch, recurrence_days, state "
        "FROM worktype_obl_candidate.obligations "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND obligation_id = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, obligation_id),
    )
    row = cur.fetchone()
    if row is None:
        raise T03StoreError("OBL_04_NOT_FOUND")
    legal_basis, jur, tz_name, due_local, due_utc_epoch, rec_days, state = row
    if state not in ("RECORDED", "DRAFT_READY_HOLD"):
        raise T03StoreConflictError("OBL_04_DRAFT_STATE_HOLD")
    if type(rec_days) is not int or rec_days < 0 or type(due_utc_epoch) is not int:
        raise T03StoreError("OBL_06_STORED_DEADLINE_INVALID")
    current_deadline = compute_tzdb_deadline(due_local, tz_name)
    if current_deadline["due_utc_epoch"] != due_utc_epoch:
        raise T03StoreConflictError("OBL_06_STORED_DEADLINE_DRIFT")
    next_cycle_utc = None
    if rec_days > 0:
        recurrence = compute_dst_aware_recurrence(due_local, tz_name, rec_days)
        next_cycle_utc = recurrence["next"]["due_utc_epoch"]
    # Sample the database clock after the scoped row lock and deadline validation.
    cur.execute("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint", ())
    clock_row = cur.fetchone()
    if type(clock_row) is not tuple or len(clock_row) != 1 or type(clock_row[0]) is not int or clock_row[0] <= 0:
        raise T03StoreConflictError("OBL_06_SERVER_CLOCK_HOLD")
    # A persisted draft state or reviewer ID alone is not verified legal/QA authority.
    escalation = evaluate_obligation_escalation(
        obligation_id=obligation_id, due_utc_epoch=due_utc_epoch,
        server_now_epoch=clock_row[0], legal_iv_completed=False,
    )
    draft_payload = {
        "obligation_id": obligation_id,
        "legal_basis_ref": legal_basis,
        "jurisdiction": jur,
        "due_local_iso": due_local,
        "tz_name": tz_name,
        "next_cycle_utc_epoch": next_cycle_utc,
        "policy": "NO_SPEND_NO_BID_DRAFT_ONLY",
    }
    draft_digest = _sha256_obj(draft_payload)
    cur.execute(
        "UPDATE worktype_obl_candidate.obligations SET state = 'DRAFT_READY_HOLD', draft_digest = %s "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND obligation_id = %s "
        "AND state IN ('RECORDED', 'DRAFT_READY_HOLD') RETURNING state",
        (draft_digest, scope.tenant_id, scope.company_id, scope.environment_id, obligation_id),
    )
    if cur.fetchone() != ("DRAFT_READY_HOLD",):
        raise T03StoreConflictError("OBL_04_DRAFT_WRITE_HOLD")
    return {
        **draft_payload,
        "escalation": escalation,
        "server_now_epoch": clock_row[0],
        "draft_digest": draft_digest,
        "state": "DRAFT_READY_HOLD",
        "spend_allowed": False,
        "bid_allowed": False,
        "release_allowed": False,
        "external_effect_allowed": False,
    }


def record_obligation_legal_iv_review(
    cur: Any,
    *,
    scope: T03Scope,
    obligation_id: str,
    legal_reviewer_id: str,
    iv_reviewer_id: str,
) -> dict[str, Any]:
    """WT-OBL-05 & WT-OBL-06: Enforce distinct Legal & IV reviewers and preserve release/external-effect HOLD."""
    verify_t03_rls_context(cur)
    if legal_reviewer_id == iv_reviewer_id:
        raise T03StoreConflictError("OBL_05_SEPARATION_OF_DUTIES_VIOLATION")
    cur.execute(
        "SELECT created_by_principal_id, state FROM worktype_obl_candidate.obligations "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND obligation_id = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, obligation_id),
    )
    row = cur.fetchone()
    if row is None or row[1] != "DRAFT_READY_HOLD":
        raise T03StoreConflictError("OBL_05_DRAFT_REQUIRED")
    if row[0] in (legal_reviewer_id, iv_reviewer_id):
        raise T03StoreConflictError("OBL_05_CREATOR_CANNOT_SELF_REVIEW")

    cur.execute(
        "UPDATE worktype_obl_candidate.obligations "
        "SET legal_reviewer_id = %s, iv_reviewer_id = %s, state = 'LEGAL_IV_HOLD' "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND obligation_id = %s",
        (legal_reviewer_id, iv_reviewer_id, scope.tenant_id, scope.company_id, scope.environment_id, obligation_id),
    )
    return {
        "obligation_id": obligation_id,
        "legal_reviewer_id": legal_reviewer_id,
        "iv_reviewer_id": iv_reviewer_id,
        "state": "LEGAL_IV_HOLD",
        "release_allowed": False,
        "external_effect_allowed": False,
    }


def evaluate_obligation_escalation(
    *,
    obligation_id: str,
    due_utc_epoch: int,
    server_now_epoch: int,
    legal_iv_completed: bool,
) -> dict[str, Any]:
    """WT-OBL-06: Internal D0 escalation classification; no review or dispatch authority.

    The historical legal_iv_completed parameter means an already established legal/QA
    review status; it does not require a separate IV role or issue an approval.
    Only a server-side caller may supply its trusted clock/review context.
    """
    if type(obligation_id) is not str or not obligation_id.strip():
        raise T03StoreError("OBL_06_ID_INVALID")
    if (type(due_utc_epoch) is not int or type(server_now_epoch) is not int
            or due_utc_epoch <= 0 or server_now_epoch <= 0):
        raise T03StoreError("OBL_06_EPOCH_INVALID")
    if type(legal_iv_completed) is not bool:
        raise T03StoreError("OBL_06_REVIEW_STATUS_INVALID")
    remaining_seconds = due_utc_epoch - server_now_epoch
    if legal_iv_completed:
        level = "NONE_REVIEWED_HOLD"
    elif remaining_seconds <= 0:
        level = "CRITICAL_OVERDUE_HOLD"
    elif remaining_seconds <= 24 * 3600:
        level = "HIGH_24H_HOLD"
    elif remaining_seconds <= 72 * 3600:
        level = "MEDIUM_72H_HOLD"
    else:
        level = "NORMAL_MONITOR_HOLD"
    return {
        "obligation_id": obligation_id,
        "remaining_seconds": remaining_seconds,
        "escalation_level": level,
        "legal_decision_ratified": False,
        "external_notification_allowed": False,
        "spend_allowed": False,
        "bid_allowed": False,
    }


_KNOWN_JURISDICTIONS = frozenset({"TR", "EU", "US-FED", "UK"})
_KNOWN_ENTITY_REGIMES = frozenset({"CORPORATE", "SME", "REGULATED"})
_HOB_FORBIDDEN_EFFECT_KEYS = frozenset(
    {"spend_amount", "bid_amount", "bid_action", "auto_submit", "payment_instruction", "external_dispatch"}
)


def evaluate_legal_applicability_g01(
    *,
    jurisdiction: str,
    legal_basis_ref: str,
    entity_regime: str,
) -> dict[str, Any]:
    """WT-OBL-02 (G01): Fail-closed legal applicability gate returning ERR_R27_APPLICABILITY_UNKNOWN on ambiguity."""
    if (
        type(jurisdiction) is not str
        or jurisdiction not in _KNOWN_JURISDICTIONS
        or type(entity_regime) is not str
        or entity_regime not in _KNOWN_ENTITY_REGIMES
        or type(legal_basis_ref) is not str
        or not legal_basis_ref.strip()
        or "UNKNOWN" in legal_basis_ref.upper()
    ):
        raise T03StoreError("ERR_R27_APPLICABILITY_UNKNOWN")
    return {
        "jurisdiction": jurisdiction,
        "entity_regime": entity_regime,
        "legal_basis_ref": legal_basis_ref.strip(),
        "applicability_status": "APPLICABLE_D0_REVIEW_REQUIRED",
        "legal_advice_ratified": False,
    }


def validate_hob_input_schema(payload: dict[str, Any]) -> dict[str, Any]:
    """WT-OBL-01 (HOB Schema 1 — Input): Strict expert I/O input validation rejecting external-effect fields."""
    if type(payload) is not dict:
        raise T03StoreError("HOB_INPUT_SCHEMA_INVALID")
    forbidden_present = _HOB_FORBIDDEN_EFFECT_KEYS.intersection(payload.keys())
    if forbidden_present:
        raise T03StoreError(f"HOB_INPUT_FORBIDDEN_EFFECT_FIELD:{sorted(forbidden_present)[0]}")
    required = ("obligation_id", "legal_basis_ref", "jurisdiction", "entity_regime", "tz_name", "due_local_iso", "recurrence_days")
    for k in required:
        if k not in payload:
            raise T03StoreError(f"HOB_INPUT_MISSING_FIELD:{k}")
    for k in ("obligation_id", "legal_basis_ref", "jurisdiction", "entity_regime", "tz_name", "due_local_iso"):
        if type(payload[k]) is not str or not payload[k].strip():
            raise T03StoreError(f"HOB_INPUT_INVALID_STR:{k}")
    if type(payload["recurrence_days"]) is not int or payload["recurrence_days"] < 0 or payload["recurrence_days"] > 3660:
        raise T03StoreError("HOB_INPUT_INVALID_RECURRENCE")
    app_info = evaluate_legal_applicability_g01(
        jurisdiction=payload["jurisdiction"],
        legal_basis_ref=payload["legal_basis_ref"],
        entity_regime=payload["entity_regime"],
    )
    tz_info = compute_tzdb_deadline(payload["due_local_iso"], payload["tz_name"])
    return {
        "schema": "hob.input.v1",
        "valid": True,
        "applicability": app_info,
        "deadline": tz_info,
    }


def validate_hob_output_schema(payload: dict[str, Any]) -> dict[str, Any]:
    """WT-OBL-01/04/05 (HOB Schema 2 — Output): Enforces NO_SPEND_NO_BID_DRAFT_ONLY and release/effect HOLD."""
    if type(payload) is not dict:
        raise T03StoreError("HOB_OUTPUT_SCHEMA_INVALID")
    if payload.get("draft_mode") != "NO_SPEND_NO_BID_DRAFT_ONLY":
        raise T03StoreError("HOB_OUTPUT_NO_SPEND_NO_BID_VIOLATION")
    if payload.get("external_effect_allowed") is not False:
        raise T03StoreError("HOB_OUTPUT_EXTERNAL_EFFECT_FORBIDDEN")
    if payload.get("release_allowed") is not False:
        raise T03StoreError("HOB_OUTPUT_UNRATIFIED_RELEASE_FORBIDDEN")
    if type(payload.get("obligation_id")) is not str or not payload["obligation_id"].strip():
        raise T03StoreError("HOB_OUTPUT_OBLIGATION_ID_INVALID")
    return {"schema": "hob.output.v1", "valid": True}
