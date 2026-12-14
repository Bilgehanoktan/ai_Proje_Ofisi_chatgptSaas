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
"""


def _sha256_obj(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def compute_tzdb_deadline(due_local_iso: str, tz_name: str) -> dict[str, Any]:
    """WT-OBL-03: Compute authoritative UTC epoch and DST offset using IANA TZDB (zoneinfo).

    Explicitly rejects:
      - Spring-forward non-existent local times with ERR_TIMEZONE_GAP.
      - Fall-back ambiguous local times with ERR_TIMEZONE_FOLD_AMBIGUOUS.
    """
    if not tz_name or tz_name.upper() in ("LOCAL", "SYSTEM"):
        raise T03StoreError("OBL_03_EXPLICIT_IANA_TZ_REQUIRED")
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise T03StoreError(f"OBL_03_INVALID_IANA_TZ:{tz_name}") from exc
    try:
        naive = datetime.fromisoformat(due_local_iso)
    except ValueError as exc:
        raise T03StoreError("OBL_03_INVALID_ISO_DATETIME") from exc
    if naive.tzinfo is not None:
        raise T03StoreError("OBL_03_NAIVE_LOCAL_ISO_REQUIRED")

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
    if recurrence_days < 1:
        raise T03StoreError("OBL_06_RECURRENCE_DAYS_INVALID")
    base = compute_tzdb_deadline(due_local_iso, tz_name)
    next_naive = datetime.fromisoformat(due_local_iso) + timedelta(days=recurrence_days)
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
    if recurrence_days < 0:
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
    """WT-OBL-04: Generate fail-closed notification draft enforcing NO_SPEND / NO_BID / NO_EXTERNAL_EFFECT."""
    verify_t03_rls_context(cur)
    cur.execute(
        "SELECT legal_basis_ref, jurisdiction, tz_name, due_local_iso, due_utc_epoch, recurrence_days "
        "FROM worktype_obl_candidate.obligations "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND obligation_id = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, obligation_id),
    )
    row = cur.fetchone()
    if row is None:
        raise T03StoreError("OBL_04_NOT_FOUND")
    legal_basis, jur, tz_name, due_local, due_utc_epoch, rec_days = row
    next_cycle_utc = int((datetime.fromtimestamp(int(due_utc_epoch), tz=timezone.utc) + timedelta(days=int(rec_days))).timestamp()) if int(rec_days) > 0 else None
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
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND obligation_id = %s",
        (draft_digest, scope.tenant_id, scope.company_id, scope.environment_id, obligation_id),
    )
    return {
        **draft_payload,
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


def validate_obligation_applicability_r27(
    *,
    legal_basis_ref: str,
    jurisdiction: str,
    legal_source_provenance_sha256: str,
    applicability_status: str,
) -> dict[str, Any]:
    """WT-OBL-02: Enforce R27 applicability & legal provenance (fail-closed ERR_R27_APPLICABILITY_UNKNOWN)."""
    if (
        not legal_basis_ref
        or not jurisdiction
        or not legal_source_provenance_sha256.startswith("sha256:")
        or len(legal_source_provenance_sha256) != 71
        or applicability_status != "APPLICABLE"
    ):
        raise T03StoreError("ERR_R27_APPLICABILITY_UNKNOWN")
    return {
        "legal_basis_ref": legal_basis_ref,
        "jurisdiction": jurisdiction,
        "legal_source_provenance_sha256": legal_source_provenance_sha256,
        "applicability_status": "APPLICABLE",
        "decision": "HOLD",
        "external_effect_allowed": False,
    }


def validate_hob_expert_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """WT-OBL-01 & WT-OBL-04: Validate HOB expert input schema and enforce NO_SPEND / NO_BID boundary."""
    required = ("obligation_id", "expert_principal_id", "legal_basis_ref", "jurisdiction", "tz_name", "due_local_iso")
    for k in required:
        v = payload.get(k)
        if not isinstance(v, str) or not v.strip():
            raise T03StoreError(f"OBL_01_HOB_SCHEMA_MISSING:{k}")
    if payload.get("spend_allowed") is True or payload.get("bid_allowed") is True or payload.get("external_effect_allowed") is True:
        raise T03StoreError("OBL_04_NO_SPEND_NO_BID_VIOLATION")
    tz_check = compute_tzdb_deadline(payload["due_local_iso"], payload["tz_name"])
    return {
        "obligation_id": payload["obligation_id"],
        "expert_principal_id": payload["expert_principal_id"],
        "deadline": tz_check,
        "spend_allowed": False,
        "bid_allowed": False,
        "external_effect_allowed": False,
    }


def evaluate_obligation_escalation(
    *,
    obligation_id: str,
    due_utc_epoch: int,
    server_now_epoch: int,
    legal_iv_completed: bool,
) -> dict[str, Any]:
    """WT-OBL-06: Deterministic escalation level without external dispatch or legal decision authority."""
    if due_utc_epoch <= 0 or server_now_epoch <= 0:
        raise T03StoreError("OBL_06_EPOCH_INVALID")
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
