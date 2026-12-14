"""WT-XW1-01..WT-XW1-10: Safe OOXML Ingestion, Mapping Approval, Formula AST/DAG Cycle Check, Locale Decimal Semantics, Staging Reconciliation, CAS Durable Import, Post-Commit IV & Quarantine/Delivery Hold.

All tables live under `worktype_xw1_candidate` with `tenant_id` for PostgreSQL ENABLE+FORCE RLS.
Fail-closed boundaries preserved: prod_commit_ratified=False, release_allowed=False, customer_delivery_ratified=False.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import re
from typing import Any
import zipfile

from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    verify_t03_rls_context,
)

XW1_EXCEL_DDL = """
CREATE SCHEMA IF NOT EXISTS worktype_xw1_candidate;

CREATE TABLE IF NOT EXISTS worktype_xw1_candidate.workbooks (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    workbook_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    member_count INTEGER NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL CHECK (state IN (
        'INGESTED', 'MAPPING_APPROVED', 'STAGED', 'IMPORTED_D0', 'IV_VERIFIED_HOLD', 'QUARANTINE_HOLD', 'DELIVERY_HOLD'
    )),
    mapping_approved_by TEXT,
    mapping_digest TEXT,
    staged_row_count INTEGER,
    reconciliation_digest TEXT,
    iv_reviewer_id TEXT,
    prod_commit_ratified BOOLEAN NOT NULL DEFAULT FALSE CHECK (prod_commit_ratified = FALSE),
    release_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (release_allowed = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, workbook_id)
);

CREATE TABLE IF NOT EXISTS worktype_xw1_candidate.formula_graph (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    workbook_id TEXT NOT NULL,
    cell_ref TEXT NOT NULL,
    formula_text TEXT NOT NULL,
    deps_json TEXT NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, workbook_id, cell_ref)
);

CREATE TABLE IF NOT EXISTS worktype_xw1_candidate.staged_rows (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    workbook_id TEXT NOT NULL,
    row_index INTEGER NOT NULL,
    canonical_json TEXT NOT NULL,
    row_sha256 TEXT NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, workbook_id, row_index)
);
"""

_CELL_REF_RE = re.compile(r"\b([A-Z]{1,3}[1-9][0-9]{0,5})\b")
_FORBIDDEN_OOXML_EXTS = (".bin", ".vba", ".exe", ".dll", ".bat", ".ps1")
_MAX_UNCOMPRESSED_BYTES = 10 * 1024 * 1024  # 10 MiB ZIP-bomb cap


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _sha256_obj(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def validate_ooxml_package_safe(raw_bytes: bytes) -> dict[str, Any]:
    """WT-XW1-01: Safe OOXML admission — rejects non-ZIP, path traversal, macros (.bin/.vba), XXE DOCTYPE, and ZIP bombs."""
    if not raw_bytes or len(raw_bytes) > _MAX_UNCOMPRESSED_BYTES:
        raise T03StoreError("XW1_01_SIZE_REJECTED")
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise T03StoreError("XW1_01_INVALID_OOXML_ZIP") from exc

    total_uncompressed = 0
    names: list[str] = []
    with zf:
        for info in zf.infolist():
            name = info.filename
            if name.startswith("/") or ".." in name.split("/") or "\\" in name:
                raise T03StoreError("XW1_01_PATH_TRAVERSAL_REJECTED")
            lower = name.lower()
            if any(lower.endswith(ext) for ext in _FORBIDDEN_OOXML_EXTS) or "vbaproject" in lower:
                raise T03StoreError("XW1_01_MACRO_OR_BINARY_REJECTED")
            total_uncompressed += info.file_size
            if total_uncompressed > _MAX_UNCOMPRESSED_BYTES:
                raise T03StoreError("XW1_01_ZIP_BOMB_REJECTED")
            if lower.endswith(".xml") or lower.endswith(".rels"):
                content = zf.read(name)
                if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
                    raise T03StoreError("XW1_01_XXE_DOCTYPE_REJECTED")
            names.append(name)
    if "[Content_Types].xml" not in names:
        raise T03StoreError("XW1_01_MISSING_CONTENT_TYPES")
    return {"source_sha256": _sha256_bytes(raw_bytes), "member_count": len(names), "total_uncompressed_bytes": total_uncompressed}


def parse_formula_ast_and_check_cycles(formulas: dict[str, str]) -> dict[str, list[str]]:
    """WT-XW1-03: Extract formula dependency graph and reject circular references deterministically."""
    graph: dict[str, list[str]] = {}
    for cell, expr in formulas.items():
        if not expr.startswith("="):
            raise T03StoreError(f"XW1_03_INVALID_FORMULA:{cell}")
        deps = sorted({m.group(1) for m in _CELL_REF_RE.finditer(expr[1:].upper())})
        graph[cell.upper()] = deps

    # Standard 3-color DFS cycle detection
    color: dict[str, int] = {}

    def _dfs(node: str) -> None:
        color[node] = 1
        for dep in graph.get(node, ()):
            st = color.get(dep, 0)
            if st == 1:
                raise T03StoreConflictError(f"XW1_03_FORMULA_CYCLE_DETECTED:{node}->{dep}")
            if st == 0 and dep in graph:
                _dfs(dep)
        color[node] = 2

    for cell in sorted(graph):
        if color.get(cell, 0) == 0:
            _dfs(cell)
    return graph


def parse_locale_decimal(raw: str, *, locale: str = "tr-TR") -> Decimal:
    """WT-XW1-04: Exact finite Decimal; reject malformed or ambiguous grouping."""
    if type(raw) is not str or type(locale) is not str:
        raise T03StoreError("XW1_04_INVALID_NUMBER_TYPE")
    s = raw.strip()
    if locale in ("tr-TR", "de-DE"):
        group, decimal = ".", ","
    elif locale in ("en-US", "en-GB"):
        group, decimal = ",", "."
    else:
        raise T03StoreError(f"XW1_04_UNSUPPORTED_LOCALE:{locale}")
    g, d = re.escape(group), re.escape(decimal)
    if not re.fullmatch(rf"[+-]?(?:[0-9]+|[0-9]{{1,3}}(?:{g}[0-9]{{3}})+)(?:{d}[0-9]+)?", s):
        raise T03StoreError(f"XW1_04_INVALID_NUMBER:{raw}")
    try:
        value = Decimal(s.replace(group, "").replace(decimal, "."))
    except InvalidOperation as exc:
        raise T03StoreError(f"XW1_04_INVALID_NUMBER:{raw}") from exc
    if not value.is_finite():
        raise T03StoreError(f"XW1_04_INVALID_NUMBER:{raw}")
    return value


def parse_locale_date(raw: str, *, locale: str = "tr-TR", excel_epoch: str | None = None) -> str:
    """WT-XW1-04: Explicit locale or date-only Excel serial with a pinned epoch."""
    if type(raw) is not str or type(locale) is not str:
        raise T03StoreError("XW1_04_INVALID_DATE_TYPE")
    if locale not in ("tr-TR", "de-DE", "en-US", "en-GB"):
        raise T03StoreError(f"XW1_04_UNSUPPORTED_LOCALE:{locale}")
    if excel_epoch is not None and (type(excel_epoch) is not str or excel_epoch not in ("1900", "1904")):
        raise T03StoreError("XW1_04_INVALID_EXCEL_EPOCH")
    s = raw.strip()
    if re.fullmatch(r"[0-9]+", s):
        if excel_epoch is None:
            raise T03StoreError("XW1_04_EXCEL_EPOCH_REQUIRED")
        if len(s) > 7:
            raise T03StoreError("XW1_04_EXCEL_SERIAL_OUT_OF_RANGE")
        serial = int(s)
        if excel_epoch == "1900":
            # Excel's fictitious leap day cannot be represented as a real date.
            if serial == 60:
                raise T03StoreError("XW1_04_EXCEL_PHANTOM_DATE")
            if serial == 0:
                raise T03StoreError("XW1_04_EXCEL_SERIAL_OUT_OF_RANGE")
            origin = date(1899, 12, 31)
            offset = serial - (serial > 60)
        else:
            origin = date(1904, 1, 1)
            offset = serial
        try:
            return (origin + timedelta(days=offset)).isoformat()
        except OverflowError as exc:
            raise T03StoreError("XW1_04_EXCEL_SERIAL_OUT_OF_RANGE") from exc
    fmt = "%d.%m.%Y" if locale in ("tr-TR", "de-DE") else "%m/%d/%Y" if locale == "en-US" else "%Y-%m-%d"
    try:
        return datetime.strptime(s, fmt).date().isoformat()
    except ValueError as exc:
        raise T03StoreError(f"XW1_04_INVALID_DATE:{raw}") from exc


def detect_mapping_drift(
    cur: Any,
    *,
    scope: T03Scope,
    workbook_id: str,
    observed_column_mapping: dict[str, str],
    observed_formulas: dict[str, str],
) -> dict[str, Any]:
    """WT-XW1-02: Detect mapping/formula drift against approved mapping_digest."""
    verify_t03_rls_context(cur)
    cur.execute(
        "SELECT mapping_digest FROM worktype_xw1_candidate.workbooks "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, workbook_id),
    )
    row = cur.fetchone()
    if row is None or not row[0]:
        raise T03StoreError("XW1_02_MAPPING_NOT_FOUND")
    graph = parse_formula_ast_and_check_cycles(observed_formulas)
    obs_digest = _sha256_obj({"mapping": observed_column_mapping, "formulas": graph})
    if obs_digest != row[0]:
        raise T03StoreConflictError("XW1_02_MAPPING_DRIFT_DETECTED")
    # Equal dependency graphs do not prove equal formula contents.
    cur.execute(
        "SELECT cell_ref, formula_text FROM worktype_xw1_candidate.formula_graph "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, workbook_id),
    )
    if dict(cur.fetchall()) != observed_formulas:
        raise T03StoreConflictError("XW1_02_MAPPING_DRIFT_DETECTED")
    return {"workbook_id": workbook_id, "drift_detected": False, "mapping_digest": obs_digest}


def restore_xw1_from_quarantine(
    cur: Any,
    *,
    scope: T03Scope,
    workbook_id: str,
    iv_reviewer_id: str,
) -> dict[str, Any]:
    """WT-XW1-09: Restore to DELIVERY_HOLD only; review identity is not a release grant."""
    if type(iv_reviewer_id) is not str or not iv_reviewer_id.strip():
        raise T03StoreError("XW1_09_REVIEWER_ID_INVALID")
    verify_t03_rls_context(cur)
    cur.execute(
        "SELECT mapping_approved_by, state FROM worktype_xw1_candidate.workbooks "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, workbook_id),
    )
    row = cur.fetchone()
    if row is None or row[1] != "QUARANTINE_HOLD":
        raise T03StoreConflictError("XW1_09_QUARANTINE_STATE_REQUIRED")
    if row[0] == iv_reviewer_id:
        raise T03StoreConflictError("XW1_09_SEPARATION_OF_DUTIES_VIOLATION")
    cur.execute(
        "UPDATE worktype_xw1_candidate.workbooks "
        "SET state = 'DELIVERY_HOLD', iv_reviewer_id = %s, version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s "
        "RETURNING version",
        (iv_reviewer_id, scope.tenant_id, scope.company_id, scope.environment_id, workbook_id),
    )
    new_ver = int(cur.fetchone()[0])
    return {"workbook_id": workbook_id, "state": "DELIVERY_HOLD", "version": new_ver, "restored_from": "QUARANTINE_HOLD", "release_allowed": False}


def ingest_ooxml_workbook(
    cur: Any,
    *,
    scope: T03Scope,
    workbook_id: str,
    filename: str,
    raw_bytes: bytes,
) -> dict[str, Any]:
    """WT-XW1-01: Validate and persist OOXML workbook header under RLS."""
    verify_t03_rls_context(cur)
    meta = validate_ooxml_package_safe(raw_bytes)
    cur.execute(
        "INSERT INTO worktype_xw1_candidate.workbooks "
        "(tenant_id, company_id, environment_id, workbook_id, filename, source_sha256, member_count, version, state) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, 1, 'INGESTED')",
        (scope.tenant_id, scope.company_id, scope.environment_id, workbook_id, filename, meta["source_sha256"], meta["member_count"]),
    )
    return {"workbook_id": workbook_id, "state": "INGESTED", **meta}


def approve_xw1_mapping_and_formulas(
    cur: Any,
    *,
    scope: T03Scope,
    workbook_id: str,
    approver_principal_id: str,
    column_mapping: dict[str, str],
    formulas: dict[str, str],
) -> dict[str, Any]:
    """WT-XW1-02 & WT-XW1-03: Approve mapping and persist cycle-free formula dependency graph."""
    verify_t03_rls_context(cur)
    if type(approver_principal_id) is not str or not approver_principal_id.strip():
        raise T03StoreError("XW1_02_APPROVER_ID_INVALID")
    if not column_mapping:
        raise T03StoreError("XW1_02_EMPTY_MAPPING")
    graph = parse_formula_ast_and_check_cycles(formulas)
    mapping_digest = _sha256_obj({"mapping": column_mapping, "formulas": graph})
    cur.execute(
        "UPDATE worktype_xw1_candidate.workbooks "
        "SET state = 'MAPPING_APPROVED', mapping_approved_by = %s, mapping_digest = %s, version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s AND state = 'INGESTED' "
        "RETURNING version",
        (approver_principal_id, mapping_digest, scope.tenant_id, scope.company_id, scope.environment_id, workbook_id),
    )
    row = cur.fetchone()
    if row is None:
        raise T03StoreConflictError("XW1_02_INVALID_STATE_FOR_MAPPING")
    for cell, deps in graph.items():
        cur.execute(
            "INSERT INTO worktype_xw1_candidate.formula_graph "
            "(tenant_id, company_id, environment_id, workbook_id, cell_ref, formula_text, deps_json) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (scope.tenant_id, scope.company_id, scope.environment_id, workbook_id, cell, formulas[cell], json.dumps(deps)),
        )
    return {"workbook_id": workbook_id, "state": "MAPPING_APPROVED", "version": int(row[0]), "mapping_digest": mapping_digest, "formula_count": len(graph)}


def stage_and_reconcile_xw1_rows(
    cur: Any,
    *,
    scope: T03Scope,
    workbook_id: str,
    rows: list[dict[str, str]],
    numeric_columns: list[str],
    locale: str = "tr-TR",
    date_columns: tuple[str, ...] = (),
    excel_date_epoch: str | None = None,
) -> dict[str, Any]:
    """WT-XW1-04/05: Normalize declared numeric/date columns before staging any rows."""
    verify_t03_rls_context(cur)
    if not rows:
        raise T03StoreError("XW1_05_EMPTY_ROWS")
    if set(numeric_columns) & set(date_columns):
        raise T03StoreError("XW1_04_COLUMN_TYPE_CONFLICT")
    if excel_date_epoch is not None and (type(excel_date_epoch) is not str or excel_date_epoch not in ("1900", "1904")):
        raise T03StoreError("XW1_04_INVALID_EXCEL_EPOCH")
    normalized_rows: list[dict[str, str]] = []
    for r in rows:
        norm = dict(r)
        for col in numeric_columns:
            if col in norm:
                norm[col] = str(parse_locale_decimal(norm[col], locale=locale))
        for col in date_columns:
            if col not in norm:
                raise T03StoreError("XW1_04_DATE_COLUMN_MISSING")
            norm[col] = parse_locale_date(norm[col], locale=locale, excel_epoch=excel_date_epoch)
        normalized_rows.append(norm)

    for idx, norm in enumerate(normalized_rows, 1):
        row_json = json.dumps(norm, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        row_sha = _sha256_bytes(row_json.encode("ascii"))
        cur.execute(
            "INSERT INTO worktype_xw1_candidate.staged_rows "
            "(tenant_id, company_id, environment_id, workbook_id, row_index, canonical_json, row_sha256) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (scope.tenant_id, scope.company_id, scope.environment_id, workbook_id, idx, row_json, row_sha),
        )

    recon_digest = _sha256_obj({"row_count": len(normalized_rows), "rows": normalized_rows})
    cur.execute(
        "UPDATE worktype_xw1_candidate.workbooks "
        "SET state = 'STAGED', staged_row_count = %s, reconciliation_digest = %s, version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s AND state = 'MAPPING_APPROVED' "
        "RETURNING version",
        (len(normalized_rows), recon_digest, scope.tenant_id, scope.company_id, scope.environment_id, workbook_id),
    )
    row = cur.fetchone()
    if row is None:
        raise T03StoreConflictError("XW1_05_INVALID_STATE_FOR_STAGING")
    return {"workbook_id": workbook_id, "state": "STAGED", "version": int(row[0]), "staged_row_count": len(normalized_rows), "reconciliation_digest": recon_digest}


def commit_xw1_import_cas_d0(
    cur: Any,
    *,
    scope: T03Scope,
    workbook_id: str,
    expected_version: int,
) -> dict[str, Any]:
    """WT-XW1-06 & WT-XW1-07: CAS-protected durable D0 import (prod_commit_ratified=False)."""
    verify_t03_rls_context(cur)
    cur.execute(
        "UPDATE worktype_xw1_candidate.workbooks "
        "SET state = 'IMPORTED_D0', version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s "
        "  AND state = 'STAGED' AND version = %s "
        "RETURNING version, reconciliation_digest",
        (scope.tenant_id, scope.company_id, scope.environment_id, workbook_id, expected_version),
    )
    row = cur.fetchone()
    if row is None:
        raise T03StoreConflictError("XW1_07_CAS_VERSION_OR_STATE_CONFLICT")
    return {"workbook_id": workbook_id, "state": "IMPORTED_D0", "version": int(row[0]), "reconciliation_digest": row[1], "prod_commit_ratified": False}


def verify_xw1_postcommit_iv_and_quarantine(
    cur: Any,
    *,
    scope: T03Scope,
    workbook_id: str,
    iv_reviewer_id: str,
    quarantine: bool = False,
) -> dict[str, Any]:
    """WT-XW1-08, WT-XW1-09 & WT-XW1-10: Separation-of-duties postcommit IV + quarantine/delivery HOLD (release_allowed=False)."""
    verify_t03_rls_context(cur)
    cur.execute(
        "SELECT mapping_approved_by, state FROM worktype_xw1_candidate.workbooks "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, workbook_id),
    )
    row = cur.fetchone()
    if row is None or row[1] != "IMPORTED_D0":
        raise T03StoreConflictError("XW1_08_IMPORTED_STATE_REQUIRED")
    if row[0] == iv_reviewer_id:
        raise T03StoreConflictError("XW1_08_SEPARATION_OF_DUTIES_VIOLATION")

    target_state = "QUARANTINE_HOLD" if quarantine else "DELIVERY_HOLD"
    cur.execute(
        "UPDATE worktype_xw1_candidate.workbooks "
        "SET state = %s, iv_reviewer_id = %s, version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s "
        "RETURNING version",
        (target_state, iv_reviewer_id, scope.tenant_id, scope.company_id, scope.environment_id, workbook_id),
    )
    new_ver = int(cur.fetchone()[0])
    return {
        "workbook_id": workbook_id,
        "state": target_state,
        "version": new_ver,
        "iv_reviewer_id": iv_reviewer_id,
        "release_allowed": False,
        "customer_delivery_ratified": False,
    }
