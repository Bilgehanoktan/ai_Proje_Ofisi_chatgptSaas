"""Unit & FastAPI HTTP tests for the 26 PLANNED modules (E10-08..17, WT-XW1-01..10, WT-OBL-01..06)."""
from __future__ import annotations

import base64
from decimal import Decimal
import io
import unittest
import zipfile

from fastapi.testclient import TestClient

from app.core.transaction.postgres_t03_workitem_store import T03StoreConflictError, T03StoreError
from app.engines.worktypes.postgres_obl_obligation_engine import compute_dst_aware_recurrence, compute_tzdb_deadline
from app.engines.worktypes.postgres_xw1_excel_engine import (
    parse_formula_ast_and_check_cycles,
    parse_locale_date,
    parse_locale_decimal,
    validate_ooxml_package_safe,
)
from app.main import app


def _make_ooxml(extra: dict[str, bytes] | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        for k, v in (extra or {}).items():
            zf.writestr(k, v)
    return buf.getvalue()


class Planned26ModuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_xw1_ooxml_safe_and_rejects_macro_xxe_traversal(self) -> None:
        good = validate_ooxml_package_safe(_make_ooxml())
        self.assertEqual(good["member_count"], 2)
        self.assertTrue(good["source_sha256"].startswith("sha256:"))

        with self.assertRaises(T03StoreError) as cm_macro:
            validate_ooxml_package_safe(_make_ooxml({"xl/vbaProject.bin": b"evil"}))
        self.assertIn("MACRO", str(cm_macro.exception))

        with self.assertRaises(T03StoreError) as cm_xxe:
            validate_ooxml_package_safe(_make_ooxml({"xl/sheet1.xml": b"<!DOCTYPE foo [<!ENTITY xxe SYSTEM 'file:///etc/passwd'>]><sheet/>"}))
        self.assertIn("XXE", str(cm_xxe.exception))

        with self.assertRaises(T03StoreError) as cm_trav:
            validate_ooxml_package_safe(_make_ooxml({"../escape.xml": b"<x/>"}))
        self.assertIn("PATH_TRAVERSAL", str(cm_trav.exception))

    def test_xw1_formula_ast_cycle_detection_and_locale_decimal(self) -> None:
        g = parse_formula_ast_and_check_cycles({"C1": "=A1+B1", "D1": "=C1*2"})
        self.assertEqual(g["C1"], ["A1", "B1"])
        self.assertEqual(g["D1"], ["C1"])

        with self.assertRaises(T03StoreConflictError) as cm_cyc:
            parse_formula_ast_and_check_cycles({"A1": "=B1+1", "B1": "=A1+1"})
        self.assertIn("CYCLE_DETECTED", str(cm_cyc.exception))

        self.assertEqual(parse_locale_decimal("1.234.567,89", locale="tr-TR"), Decimal("1234567.89"))
        self.assertEqual(parse_locale_decimal("1,234,567.89", locale="en-US"), Decimal("1234567.89"))

    def test_obl_tzdb_dst_deadline_and_invalid_tz_rejected(self) -> None:
        winter = compute_tzdb_deadline("2026-01-15T10:00:00", "Europe/Berlin")
        summer = compute_tzdb_deadline("2026-07-15T10:00:00", "Europe/Berlin")
        self.assertEqual(winter["dst_offset_seconds"], 0)
        self.assertEqual(summer["dst_offset_seconds"], 3600)

        tr = compute_tzdb_deadline("2026-12-13T18:00:00", "Europe/Istanbul")
        self.assertEqual(tr["dst_offset_seconds"], 0)

        with self.assertRaises(T03StoreError):
            compute_tzdb_deadline("2026-12-13T18:00:00", "LOCAL")

        # WT-OBL-03 mandatory negative tests: spring-forward gap & fall-back fold
        with self.assertRaises(T03StoreError) as cm_gap:
            compute_tzdb_deadline("2026-03-29T02:30:00", "Europe/Berlin")
        self.assertEqual(str(cm_gap.exception), "ERR_TIMEZONE_GAP")

        with self.assertRaises(T03StoreError) as cm_fold:
            compute_tzdb_deadline("2026-10-25T02:30:00", "Europe/Berlin")
        self.assertEqual(str(cm_fold.exception), "ERR_TIMEZONE_FOLD_AMBIGUOUS")

        rec = compute_dst_aware_recurrence("2026-03-20T10:00:00", "Europe/Berlin", 15)
        self.assertTrue(rec["dst_changed"])
        self.assertEqual(rec["base"]["dst_offset_seconds"], 0)
        self.assertEqual(rec["next"]["dst_offset_seconds"], 3600)

    def test_xw1_locale_date_parsing_and_studios_clock_guard(self) -> None:
        self.assertEqual(parse_locale_date("13.12.2026", locale="tr-TR"), "2026-12-13")
        self.assertEqual(parse_locale_date("12/13/2026", locale="en-US"), "2026-12-13")
        with self.assertRaises(T03StoreError):
            parse_locale_date("31.02.2026", locale="tr-TR")

        for dom in ("memory", "projects", "organization", "agents", "finance"):
            r = self.client.get(
                f"/api/v1/studios/{dom}?tenant_id=t&company_id=c&project_id=p&expected_issuer_ref=i&now_epoch=500",
                headers={"X-Session-Credential": "dGVuYW50LWEtaHVtYW4tY2VvLXNlY3JldC0zMmJ5dGU"},
            )
            self.assertEqual(r.status_code, 422, dom)
            self.assertEqual(r.json()["reason"], "CLIENT_CLOCK_FORBIDDEN")

    def test_fastapi_routes_xw1_and_obligation_http(self) -> None:
        b64 = base64.b64encode(_make_ooxml()).decode("ascii")
        r1 = self.client.post(
            "/api/v1/worktypes/xw1/validate",
            json={"ooxml_base64": b64, "formulas": {"C1": "=A1+B1"}, "locale": "tr-TR", "numbers": {"total": "12.345,67"}},
        )
        self.assertEqual(r1.status_code, 200)
        body1 = r1.json()
        self.assertEqual(body1["parsed_numbers"]["total"], "12345.67")
        self.assertFalse(body1["prod_commit_ratified"])
        self.assertFalse(body1["release_allowed"])

        r2 = self.client.post(
            "/api/v1/worktypes/obligation/deadline",
            json={"due_local_iso": "2026-07-15T10:00:00", "tz_name": "Europe/Berlin"},
        )
        self.assertEqual(r2.status_code, 200)
        body2 = r2.json()
        self.assertEqual(body2["dst_offset_seconds"], 3600)
        self.assertFalse(body2["spend_allowed"])
        self.assertFalse(body2["bid_allowed"])
        self.assertFalse(body2["external_effect_allowed"])


if __name__ == "__main__":
    unittest.main()
