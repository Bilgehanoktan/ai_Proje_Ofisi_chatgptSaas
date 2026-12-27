"""Offline unit tests for document binary extraction & persistent comms drafts."""
from __future__ import annotations

import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from app.engines.integrations.comms_readonly_adapter import CommsAdapterError, ReadOnlyCommsAdapter
from app.engines.integrations.document_readonly_intake import ReadOnlyDocumentIntake


def _build_minimal_docx(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>",
        )
    return buf.getvalue()


def _build_minimal_xlsx(label: str, amount: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", f'<sst><si><t>{label}</t></si></sst>')
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet><sheetData><row r="1">'
            f'<c r="A1" t="s"><v>0</v></c>'
            f'<c r="B1"><v>{amount}</v></c>'
            f"</row></sheetData></worksheet>",
        )
    return buf.getvalue()


def _build_minimal_pdf(text: str) -> bytes:
    content = f"BT /F1 12 Tf 10 10 Td ({text}) Tj ET".encode("latin-1")
    return b"%PDF-1.4\n1 0 obj<<>>endobj\nstream\n" + content + b"\nendstream\n%%EOF"


class DocumentAndCommsPersistenceTests(unittest.TestCase):
    def test_document_intake_extracts_docx_xlsx_and_pdf_previews(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sozlesme.docx").write_bytes(_build_minimal_docx("Yillik Hizmet Sozlesmesi"))
            (root / "butce.xlsx").write_bytes(_build_minimal_xlsx("Toplam", "42500"))
            (root / "ozet.pdf").write_bytes(_build_minimal_pdf("Q4 Finans Ozeti"))

            intake = ReadOnlyDocumentIntake(tenant_id="t1", agent_id="res-1", allowed_root=root)

            rec_doc = intake.ingest_file("sozlesme.docx")
            self.assertIn("Yillik Hizmet Sozlesmesi", rec_doc.extracted_text_preview)

            rec_xls = intake.ingest_file("butce.xlsx")
            self.assertIn("Toplam | 42500", rec_xls.extracted_text_preview)

            rec_pdf = intake.ingest_file("ozet.pdf")
            self.assertIn("Q4 Finans Ozeti", rec_pdf.extracted_text_preview)

    def test_comms_adapter_persists_drafts_across_restarts_and_isolates_tenant(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "comms_drafts.json"
            first = ReadOnlyCommsAdapter(tenant_id="t1", agent_id="sales-1", storage_path=store)
            d1 = first.prepare_email_reply_draft(
                recipient_label="Finans Ekibi",
                subject="Q4 Teklif",
                body="H01 onayi icin taslaktir.",
            )
            self.assertTrue(store.is_file())

            reloaded = ReadOnlyCommsAdapter(tenant_id="t1", agent_id="sales-1", storage_path=store)
            self.assertEqual(len(reloaded.list_drafts()), 1)
            self.assertEqual(reloaded.list_drafts()[0].draft_id, d1.draft_id)
            self.assertFalse(reloaded.list_drafts()[0].send_allowed)

            other_tenant = ReadOnlyCommsAdapter(tenant_id="t2", agent_id="sales-1", storage_path=store)
            self.assertEqual(len(other_tenant.list_drafts()), 0)

            with self.assertRaisesRegex(CommsAdapterError, "COMMS_OUTBOUND_REQUIRES_H01"):
                reloaded.send_immediately(d1.draft_id)


if __name__ == "__main__":
    unittest.main()
