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
""" + "\n" + build_product_rls_ddl(
    "worktype_xw1_candidate", PRODUCT_RLS_CATALOG["worktype_xw1_candidate"]
)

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
            if "externallinks/" in lower or "externallink" in lower:
                raise T03StoreError("XW1_01_EXTERNAL_LINK_REJECTED")
            total_uncompressed += info.file_size
            if total_uncompressed > _MAX_UNCOMPRESSED_BYTES:
                raise T03StoreError("XW1_01_ZIP_BOMB_REJECTED")
            if lower.endswith(".xml") or lower.endswith(".rels"):
                content = zf.read(name)
                if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
                    raise T03StoreError("XW1_01_XXE_DOCTYPE_REJECTED")
                if lower.endswith(".rels") and b'targetmode="external"' in content.lower():
                    raise T03StoreError("XW1_01_EXTERNAL_LINK_REJECTED")
            names.append(name)
    if "[Content_Types].xml" not in names:
        raise T03StoreError("XW1_01_MISSING_CONTENT_TYPES")
    return {"source_sha256": _sha256_bytes(raw_bytes), "member_count": len(names), "total_uncompressed_bytes": total_uncompressed}


_FORBIDDEN_FORMULA_FUNCS = frozenset({"WEBSERVICE", "HYPERLINK", "IMPORTXML", "IMPORTDATA", "INDIRECT", "OFFSET", "EVAL"})
_ALLOWED_FORMULA_FUNCS = frozenset({"SUM", "MIN", "MAX", "COUNT", "IF", "ABS", "ROUND"})
_FORMULA_TOKEN_RE = re.compile(
    r'\s*(?:'
    r'(?P<STRING>"(?:""|[^"])*")'
    r'|(?P<RANGE>\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,5}:\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,5})'
    r'|(?P<NUMBER>(?:[0-9]+\.[0-9]+|[0-9]+)(?:[eE][+-]?[0-9]+)?)'
    r'|(?P<IDENT>\$?[A-Za-z_][A-Za-z0-9_.$]*)'
    r'|(?P<OP><>|<=|>=|[+\-*/=<>])'
    r'|(?P<LPAREN>\()'
    r'|(?P<RPAREN>\))'
    r'|(?P<COMMA>,)'
    r'|(?P<BAD>.)'
    r')'
)
_CELL_EXACT_RE = re.compile(r"^\$?([A-Z]{1,3})\$?([1-9][0-9]{0,5})$")
_MAX_RANGE_CELLS = 1024


def _col_to_num(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def _num_to_col(num: int) -> str:
    out: list[str] = []
    while num > 0:
        num, rem = divmod(num - 1, 26)
        out.append(chr(ord("A") + rem))
    return "".join(reversed(out))


def _expand_cell_range(rng: str) -> list[str]:
    start_s, end_s = rng.upper().split(":", 1)
    m1 = _CELL_EXACT_RE.match(start_s)
    m2 = _CELL_EXACT_RE.match(end_s)
    if not m1 or not m2:
        raise T03StoreError(f"XW1_03_INVALID_RANGE:{rng}")
    c1, r1 = _col_to_num(m1.group(1)), int(m1.group(2))
    c2, r2 = _col_to_num(m2.group(1)), int(m2.group(2))
    c_lo, c_hi = min(c1, c2), max(c1, c2)
    r_lo, r_hi = min(r1, r2), max(r1, r2)
    if c_hi > 16384:
        raise T03StoreError(f"XW1_03_INVALID_RANGE:{rng}")
    if (c_hi - c_lo + 1) * (r_hi - r_lo + 1) > _MAX_RANGE_CELLS:
        raise T03StoreError(f"XW1_03_RANGE_TOO_LARGE:{rng}")
    return [f"{_num_to_col(c)}{r}" for c in range(c_lo, c_hi + 1) for r in range(r_lo, r_hi + 1)]


def parse_formula_ast(expr: str) -> dict[str, Any]:
    """WT-XW1-03: True recursive-descent tokenizer & AST parser (strings never leak as cell refs)."""
    if type(expr) is not str or not expr.startswith("=") or len(expr.strip()) <= 1 or len(expr) > 4096:
        raise T03StoreError("XW1_03_INVALID_FORMULA")
    tokens: list[tuple[str, str]] = []
    pos = 1
    body = expr.rstrip()
    while pos < len(body):
        m = _FORMULA_TOKEN_RE.match(body, pos)
        if not m or m.end() == pos:
            raise T03StoreError(f"XW1_03_FORMULA_SYNTAX_ERROR:pos={pos}")
        kind = m.lastgroup or "BAD"
        val = m.group(kind)
        if kind == "BAD":
            raise T03StoreError(f"XW1_03_FORMULA_SYNTAX_ERROR:char={val}")
        tokens.append((kind, val))
        if len(tokens) > 128:
            raise T03StoreError("XW1_03_FORMULA_SYNTAX_ERROR:token_limit")
        pos = m.end()
    if not tokens:
        raise T03StoreError("XW1_03_FORMULA_SYNTAX_ERROR:empty")

    idx = 0
    deps: set[str] = set()

    def peek() -> tuple[str, str] | None:
        return tokens[idx] if idx < len(tokens) else None

    def consume(expected: str | None = None) -> tuple[str, str]:
        nonlocal idx
        if idx >= len(tokens):
            raise T03StoreError("XW1_03_FORMULA_SYNTAX_ERROR:unexpected_eof")
        tok = tokens[idx]
        if expected is not None and tok[0] != expected:
            raise T03StoreError(f"XW1_03_FORMULA_SYNTAX_ERROR:expected={expected},got={tok[0]}")
        idx += 1
        return tok

    def parse_cmp() -> dict[str, Any]:
        node = parse_add()
        while (t := peek()) is not None and t[0] == "OP" and t[1] in ("=", "<>", "<", "<=", ">", ">="):
            op = consume()[1]
            node = {"type": "binop", "op": op, "left": node, "right": parse_add()}
        return node

    def parse_add() -> dict[str, Any]:
        node = parse_mul()
        while (t := peek()) is not None and t[0] == "OP" and t[1] in ("+", "-"):
            op = consume()[1]
            node = {"type": "binop", "op": op, "left": node, "right": parse_mul()}
        return node

    def parse_mul() -> dict[str, Any]:
        node = parse_unary()
        while (t := peek()) is not None and t[0] == "OP" and t[1] in ("*", "/"):
            op = consume()[1]
            node = {"type": "binop", "op": op, "left": node, "right": parse_unary()}
        return node

    def parse_unary() -> dict[str, Any]:
        if (t := peek()) is not None and t[0] == "OP" and t[1] in ("+", "-"):
            op = consume()[1]
            return {"type": "unary", "op": op, "operand": parse_unary()}
        return parse_primary()

    def parse_primary() -> dict[str, Any]:
        t = peek()
        if t is None:
            raise T03StoreError("XW1_03_FORMULA_SYNTAX_ERROR:missing_operand")
        kind, val = t
        if kind == "NUMBER":
            consume()
            return {"type": "number", "value": val}
        if kind == "STRING":
            consume()
            return {"type": "string", "value": val[1:-1].replace('""', '"')}
        if kind == "RANGE":
            consume()
            cells = _expand_cell_range(val)
            deps.update(cells)
            return {"type": "range", "ref": val.upper().replace("$", ""), "cells": cells}
        if kind == "LPAREN":
            consume("LPAREN")
            inner = parse_cmp()
            consume("RPAREN")
            return inner
        if kind == "IDENT":
            consume()
            upper = val.upper()
            if (nxt := peek()) is not None and nxt[0] == "LPAREN":
                if upper in _FORBIDDEN_FORMULA_FUNCS:
                    raise T03StoreError(f"XW1_03_FORBIDDEN_FORMULA_FUNCTION:{upper}")
                if upper not in _ALLOWED_FORMULA_FUNCS:
                    raise T03StoreError(f"XW1_03_FORMULA_UNSUPPORTED:{upper}")
                consume("LPAREN")
                args: list[dict[str, Any]] = []
                if (p := peek()) is not None and p[0] != "RPAREN":
                    args.append(parse_cmp())
                    while (p2 := peek()) is not None and p2[0] == "COMMA":
                        consume("COMMA")
                        args.append(parse_cmp())
                consume("RPAREN")
                return {"type": "call", "func": upper, "args": args}
            m_cell = _CELL_EXACT_RE.match(upper)
            if m_cell and _col_to_num(m_cell.group(1)) <= 16384:
                ref = f"{m_cell.group(1)}{m_cell.group(2)}"
                deps.add(ref)
                return {"type": "cell", "ref": ref}
            if upper in ("TRUE", "FALSE"):
                return {"type": "bool", "value": upper == "TRUE"}
            raise T03StoreError(f"XW1_03_FORMULA_SYNTAX_ERROR:unknown_ident={val}")
        raise T03StoreError(f"XW1_03_FORMULA_SYNTAX_ERROR:unexpected={kind}")

    ast_root = parse_cmp()
    if idx != len(tokens):
        raise T03StoreError(f"XW1_03_FORMULA_SYNTAX_ERROR:trailing={tokens[idx][1]}")
    return {"ast": ast_root, "dependencies": sorted(deps)}


def formula_strongly_connected_components(graph: dict[str, list[str]]) -> list[list[str]]:
    """Iterative Tarjan SCC over formula cells; non-formula references are leaves."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    active: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []

    def enter(node: str) -> None:
        index[node] = low[node] = len(index)
        active.append(node)
        on_stack.add(node)

    for root in sorted(graph):
        if root in index:
            continue
        enter(root)
        frames = [(root, iter(graph[root]))]
        while frames:
            node, edges = frames[-1]
            dep = next(edges, None)
            if dep is not None:
                if dep not in graph:
                    continue
                if dep not in index:
                    enter(dep)
                    frames.append((dep, iter(graph[dep])))
                elif dep in on_stack:
                    low[node] = min(low[node], index[dep])
                continue
            frames.pop()
            if frames:
                parent = frames[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component: list[str] = []
                while True:
                    member = active.pop()
                    on_stack.remove(member)
                    component.append(member)
                    if member == node:
                        break
                components.append(sorted(component))
    return sorted(components)


def parse_formula_ast_and_check_cycles(formulas: dict[str, str]) -> dict[str, list[str]]:
    """WT-XW1-03: Parse formulas with true AST parser, extract dependency graph, and reject cycles deterministically."""
    if type(formulas) is not dict:
        raise T03StoreError("XW1_03_INVALID_FORMULA_MAP")
    graph: dict[str, list[str]] = {}
    for cell, expr in formulas.items():
        match = _CELL_EXACT_RE.fullmatch(cell.upper()) if type(cell) is str else None
        if not match or _col_to_num(match.group(1)) > 16384:
            raise T03StoreError("XW1_03_INVALID_FORMULA_CELL")
        ref = f"{match.group(1)}{match.group(2)}"
        if ref in graph:
            raise T03StoreConflictError(f"XW1_03_DUPLICATE_FORMULA_CELL:{ref}")
        parsed = parse_formula_ast(expr)
        graph[ref] = parsed["dependencies"]

    for component in formula_strongly_connected_components(graph):
        if len(component) > 1 or component[0] in graph[component[0]]:
            raise T03StoreConflictError("XW1_03_FORMULA_CYCLE_DETECTED:" + ",".join(component))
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
    observed_formulas = {cell.upper().replace("$", ""): expr for cell, expr in observed_formulas.items()}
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
    formulas = {cell.upper().replace("$", ""): expr for cell, expr in formulas.items()}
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
    """WT-XW1-04/05: Normalize all declared cells; claim staging state before inserting rows. Caller owns the transaction."""
    verify_t03_rls_context(cur)
    if type(rows) is not list or not rows:
        raise T03StoreError("XW1_05_EMPTY_ROWS")
    if type(locale) is not str or locale not in ("tr-TR", "de-DE", "en-US", "en-GB"):
        raise T03StoreError("XW1_04_UNSUPPORTED_LOCALE")
    if (type(numeric_columns) is not list or type(date_columns) not in (tuple, list)
            or any(type(col) is not str or not col.strip() for col in (*numeric_columns, *date_columns))):
        raise T03StoreError("XW1_04_COLUMN_SCHEMA_INVALID")
    if len(set(numeric_columns)) != len(numeric_columns) or len(set(date_columns)) != len(date_columns):
        raise T03StoreError("XW1_04_DUPLICATE_COLUMN")
    if set(numeric_columns) & set(date_columns):
        raise T03StoreError("XW1_04_COLUMN_TYPE_CONFLICT")
    if excel_date_epoch is not None and (type(excel_date_epoch) is not str or excel_date_epoch not in ("1900", "1904")):
        raise T03StoreError("XW1_04_INVALID_EXCEL_EPOCH")
    if getattr(getattr(cur, "connection", None), "autocommit", False) is True:
        raise T03StoreError("XW1_05_TRANSACTION_REQUIRED")
    normalized_rows: list[dict[str, str]] = []
    for r in rows:
        if type(r) is not dict or any(type(k) is not str or not k.strip() or type(v) is not str for k, v in r.items()):
            raise T03StoreError("XW1_05_ROW_SCHEMA_INVALID")
        norm = dict(r)
        for col in numeric_columns:
            if col not in norm:
                raise T03StoreError("XW1_04_NUMERIC_COLUMN_MISSING")
            norm[col] = str(parse_locale_decimal(norm[col], locale=locale))
        for col in date_columns:
            if col not in norm:
                raise T03StoreError("XW1_04_DATE_COLUMN_MISSING")
            norm[col] = parse_locale_date(norm[col], locale=locale, excel_epoch=excel_date_epoch)
        normalized_rows.append(norm)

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
    for idx, norm in enumerate(normalized_rows, 1):
        row_json = json.dumps(norm, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        row_sha = _sha256_bytes(row_json.encode("ascii"))
        cur.execute(
            "INSERT INTO worktype_xw1_candidate.staged_rows "
            "(tenant_id, company_id, environment_id, workbook_id, row_index, canonical_json, row_sha256) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (scope.tenant_id, scope.company_id, scope.environment_id, workbook_id, idx, row_json, row_sha),
        )

    return {"workbook_id": workbook_id, "state": "STAGED", "version": int(row[0]), "staged_row_count": len(normalized_rows), "reconciliation_digest": recon_digest}


def commit_xw1_import_cas_d0(
    cur: Any,
    *,
    scope: T03Scope,
    workbook_id: str,
    expected_version: int,
) -> dict[str, Any]:
    """WT-XW1-06/07: scoped staged readback before D0 CAS; caller owns the transaction."""
    verify_t03_rls_context(cur)
    if type(workbook_id) is not str or not workbook_id.strip():
        raise T03StoreError("XW1_07_WORKBOOK_ID_INVALID")
    if type(expected_version) is not int or not 1 <= expected_version < 2**31 - 1:
        raise T03StoreError("XW1_07_EXPECTED_VERSION_INVALID")
    if getattr(getattr(cur, "connection", None), "autocommit", False) is True:
        raise T03StoreError("XW1_07_TRANSACTION_REQUIRED")
    key = (scope.tenant_id, scope.company_id, scope.environment_id, workbook_id)
    cur.execute(
        "SELECT state, version, staged_row_count, reconciliation_digest "
        "FROM worktype_xw1_candidate.workbooks "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s FOR UPDATE",
        key,
    )
    header = cur.fetchone()
    if (type(header) is not tuple or len(header) != 4 or header[0] != "STAGED"
            or type(header[1]) is not int or header[1] != expected_version):
        raise T03StoreConflictError("XW1_07_CAS_VERSION_OR_STATE_CONFLICT")
    count, digest = header[2:]
    if (type(count) is not int or count < 1 or type(digest) is not str
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
        raise T03StoreConflictError("XW1_07_STAGED_HEADER_INVALID")
    cur.execute(
        "SELECT row_index, canonical_json, row_sha256 FROM worktype_xw1_candidate.staged_rows "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s "
        "ORDER BY row_index FOR UPDATE",
        key,
    )
    rows = []
    for idx, record in enumerate(cur.fetchall(), 1):
        if (type(record) is not tuple or len(record) != 3 or type(record[0]) is not int
                or record[0] != idx or type(record[1]) is not str or type(record[2]) is not str):
            raise T03StoreConflictError("XW1_07_STAGED_ROW_INVALID")
        raw, row_digest = record[1:]
        try:
            decoded = json.loads(raw)
            if (type(decoded) is not dict or any(type(k) is not str or not k.strip()
                    or type(v) is not str for k, v in decoded.items())):
                raise ValueError("invalid row shape")
            canonical = json.dumps(decoded, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
            if raw != canonical or _sha256_bytes(canonical.encode("ascii")) != row_digest:
                raise ValueError("row drift")
        except (ValueError, TypeError, RecursionError) as exc:
            raise T03StoreConflictError("XW1_07_STAGED_ROW_DIGEST_MISMATCH") from exc
        rows.append(decoded)
    if len(rows) != count or _sha256_obj({"row_count": len(rows), "rows": rows}) != digest:
        raise T03StoreConflictError("XW1_07_RECONCILIATION_DRIFT")
    cur.execute(
        "UPDATE worktype_xw1_candidate.workbooks "
        "SET state = 'IMPORTED_D0', version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workbook_id = %s "
        "AND state = 'STAGED' AND version = %s AND staged_row_count = %s AND reconciliation_digest = %s "
        "RETURNING version, reconciliation_digest",
        (*key, expected_version, count, digest),
    )
    row = cur.fetchone()
    if (type(row) is not tuple or len(row) != 2 or type(row[0]) is not int
            or row[0] != expected_version + 1 or row[1] != digest):
        raise T03StoreConflictError("XW1_07_CAS_VERSION_OR_STATE_CONFLICT")
    return {"workbook_id": workbook_id, "state": "IMPORTED_D0", "version": row[0],
            "reconciliation_digest": digest, "prod_commit_ratified": False}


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
