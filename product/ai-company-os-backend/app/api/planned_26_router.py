"""FastAPI HTTP router exposing D0 endpoints for E10-08..17, WT-XW1-01..10, and WT-OBL-01..06.

Preserves P0 security rules (server-controlled clock, fail-closed boundaries) and D0 HOLD flags.
"""
from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.transaction.postgres_t03_workitem_store import T03StoreConflictError, T03StoreError
from app.engines.worktypes.postgres_obl_obligation_engine import compute_tzdb_deadline
from app.engines.worktypes.postgres_xw1_excel_engine import (
    parse_formula_ast_and_check_cycles,
    parse_locale_decimal,
    parse_locale_date,
    validate_ooxml_package_safe,
)

router = APIRouter(prefix="/api/v1/worktypes", tags=["planned-26-d0"])
_NO_STORE = {"Cache-Control": "no-store"}
# Explicit D0 HTTP workload limit; engine-internal DAG traversal stays iterative.
_MAX_HTTP_FORMULAS = 1024


def _exact_text_map(body: dict[str, Any], name: str) -> dict[str, str]:
    value = body.get(name, {})
    if type(value) is not dict or any(type(k) is not str or type(v) is not str for k, v in value.items()):
        raise T03StoreError(f"XW1_04_INVALID_TEXT_MAP:{name}")
    return value


@router.post("/xw1/validate")
def xw1_validate_ooxml_and_formulas(body: dict[str, Any]) -> JSONResponse:
    """WT-XW1-01/03/04: Safe OOXML admission, formula cycle check, and locale Decimal parsing."""
    if "now_epoch" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    try:
        raw_b64 = body.get("ooxml_base64", "")
        if type(raw_b64) is not str:
            raise T03StoreError("XW1_01_INVALID_BASE64_TYPE")
        locale = body.get("locale", "tr-TR")
        # Validate the requested locale even when all optional maps are empty.
        parse_locale_decimal("0", locale=locale)
        excel_epoch = body.get("excel_date_epoch")
        if "excel_date_epoch" in body and (type(excel_epoch) is not str or excel_epoch not in ("1900", "1904")):
            raise T03StoreError("XW1_04_INVALID_EXCEL_EPOCH")
        formulas = _exact_text_map(body, "formulas")
        if len(formulas) > _MAX_HTTP_FORMULAS:
            raise T03StoreError("XW1_03_FORMULA_GRAPH_TOO_DEEP")
        numbers = _exact_text_map(body, "numbers")
        dates = _exact_text_map(body, "dates")
        raw_bytes = base64.b64decode(raw_b64.encode("ascii"), validate=True) if raw_b64 else b""
        ooxml_meta = validate_ooxml_package_safe(raw_bytes)
        graph = parse_formula_ast_and_check_cycles(formulas)
        parsed_nums = {k: str(parse_locale_decimal(v, locale=locale)) for k, v in numbers.items()}
        parsed_dates = {k: parse_locale_date(v, locale=locale, excel_epoch=excel_epoch) for k, v in dates.items()}
        return JSONResponse(
            {
                "outcome": "XW1_VALIDATED_D0",
                "decision": "HOLD",
                "prod_commit_ratified": False,
                "release_allowed": False,
                "ooxml": ooxml_meta,
                "formula_graph": graph,
                "parsed_numbers": parsed_nums,
                **({"parsed_dates": parsed_dates} if "dates" in body else {}),
            },
            status_code=200,
            headers=_NO_STORE,
        )
    except T03StoreConflictError as exc:
        return JSONResponse({"outcome": "CONFLICT", "reason": str(exc)}, status_code=409, headers=_NO_STORE)
    except RecursionError:
        return JSONResponse({"outcome": "REJECTED", "reason": "XW1_03_FORMULA_GRAPH_TOO_DEEP"}, status_code=422, headers=_NO_STORE)
    except (T03StoreError, ValueError) as exc:
        return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)


@router.post("/obligation/deadline")
def obligation_compute_deadline(body: dict[str, Any]) -> JSONResponse:
    """WT-OBL-01/03/04: TZDB/DST deadline calculation with NO_SPEND / NO_BID / NO_EXTERNAL_EFFECT."""
    if "now_epoch" in body:
        return JSONResponse({"outcome": "REJECTED", "reason": "CLIENT_CLOCK_FORBIDDEN"}, status_code=422, headers=_NO_STORE)
    try:
        dl = compute_tzdb_deadline(body.get("due_local_iso", ""), body.get("tz_name", ""))
        return JSONResponse(
            {
                "outcome": "OBLIGATION_DEADLINE_COMPUTED_D0",
                "decision": "HOLD",
                "spend_allowed": False,
                "bid_allowed": False,
                "release_allowed": False,
                "external_effect_allowed": False,
                **dl,
            },
            status_code=200,
            headers=_NO_STORE,
        )
    except OverflowError:
        return JSONResponse({"outcome": "REJECTED", "reason": "OBL_03_DATETIME_OUT_OF_RANGE"}, status_code=422, headers=_NO_STORE)
    except T03StoreError as exc:
        return JSONResponse({"outcome": "REJECTED", "reason": str(exc)}, status_code=422, headers=_NO_STORE)
