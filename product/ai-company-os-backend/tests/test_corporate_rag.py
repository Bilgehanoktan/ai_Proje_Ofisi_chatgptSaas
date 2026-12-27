"""Tests for Faz 21 #2 Corporate RAG indexing, tenant/department ACL, BM25 ranking & JSON persistence."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tempfile
import unittest

from app.engines.knowledge_engine.corporate_rag import CorporateRagIndex, RagAccessError


@dataclass(frozen=True)
class _FakeIntakeRecord:
    tenant_id: str
    filename: str
    relative_path: str
    byte_size: int
    sha256: str
    extracted_text_preview: str


class CorporateRagTests(unittest.TestCase):
    def test_requires_explicit_retrieval_authorization_fail_closed(self) -> None:
        idx = CorporateRagIndex()
        idx.index_document(
            tenant_id="tenant-a",
            department_slug="finance",
            doc_id="q4-budget",
            title="Q4 Bütçe Planı",
            text="Bulut GPU bütçe tavanı aylık 500 USD olarak kilitlenmiştir.",
        )
        with self.assertRaises(RagAccessError) as ctx:
            idx.search(
                tenant_id="tenant-a",
                allowed_departments=frozenset({"finance"}),
                query="bütçe tavanı",
                retrieval_authorized=False,
            )
        self.assertEqual(ctx.exception.code, "RAG_RETRIEVAL_NOT_AUTHORIZED_HOLD")
        self.assertEqual(ctx.exception.decision, "HOLD")

    def test_enforces_strict_tenant_and_department_isolation(self) -> None:
        idx = CorporateRagIndex()
        idx.index_document(
            tenant_id="tenant-a",
            department_slug="finance",
            doc_id="fin-1",
            title="Finans Politikası",
            text="Ödeme onayları yalnızca H01 İnsan CEO imzası ile yürütülür.",
        )
        idx.index_document(
            tenant_id="tenant-a",
            department_slug="legal",
            doc_id="leg-1",
            title="Hukuk Sözleşmesi",
            text="KVKK gizlilik maddesi ve ödeme onayları için denetim izi şarttır.",
        )
        idx.index_document(
            tenant_id="tenant-b",
            department_slug="finance",
            doc_id="fin-b",
            title="Diğer Şirket Bütçesi",
            text="Ödeme onayları başka kiracıya ait gizli veridir.",
        )

        # Finance-only scope on tenant-a must NOT see legal or tenant-b
        hits = idx.search(
            tenant_id="tenant-a",
            allowed_departments=frozenset({"finance"}),
            query="ödeme onayları",
            retrieval_authorized=True,
        )
        self.assertEqual([h.doc_id for h in hits], ["fin-1"])
        self.assertTrue(all(h.untrusted_source for h in hits))

        # Legal-only scope on tenant-a must see only leg-1
        legal_hits = idx.search(
            tenant_id="tenant-a",
            allowed_departments=frozenset({"legal"}),
            query="KVKK gizlilik",
            retrieval_authorized=True,
        )
        self.assertEqual([h.doc_id for h in legal_hits], ["leg-1"])

    def test_persists_across_restarts_and_bridges_intake_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "rag_index.json"
            idx1 = CorporateRagIndex(storage_path=store)
            fake_rec = _FakeIntakeRecord(
                tenant_id="tenant-a",
                filename="sirket_rehberi.docx",
                relative_path="docs/sirket_rehberi.docx",
                byte_size=4096,
                sha256="abcdef0123456789" * 4,
                extracted_text_preview="Çok katlı ofis protokolü: Kat 1 mühendislik, Kat 2 yönetişim ve uyum içindir.",
            )
            res = idx1.index_intake_record(fake_rec, department_slug="operations")
            self.assertEqual(res["chunk_count"], 1)

            # Reload from disk in a fresh instance
            idx2 = CorporateRagIndex(storage_path=store)
            hits = idx2.search(
                tenant_id="tenant-a",
                allowed_departments=frozenset({"operations"}),
                query="Kat 2 yönetişim",
                retrieval_authorized=True,
            )
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0].title, "sirket_rehberi.docx")
            ctx_text = CorporateRagIndex.format_context(hits)
            self.assertIn("SALT OKUNUR VERİ", ctx_text)
            self.assertIn("sirket_rehberi.docx", ctx_text)

    def test_idempotent_reindex_replaces_old_chunks(self) -> None:
        idx = CorporateRagIndex()
        idx.index_document(
            tenant_id="tenant-a",
            department_slug="engineering",
            doc_id="arch-1",
            title="Mimari",
            text="Eski sürüm SQLite kullanıyordu.",
        )
        idx.index_document(
            tenant_id="tenant-a",
            department_slug="engineering",
            doc_id="arch-1",
            title="Mimari",
            text="Yeni sürüm PostgreSQL 16 ve FORCE RLS kullanır.",
        )
        old_hits = idx.search(
            tenant_id="tenant-a",
            allowed_departments=frozenset({"engineering"}),
            query="SQLite",
            retrieval_authorized=True,
        )
        new_hits = idx.search(
            tenant_id="tenant-a",
            allowed_departments=frozenset({"engineering"}),
            query="PostgreSQL RLS",
            retrieval_authorized=True,
        )
        self.assertEqual(old_hits, [])
        self.assertEqual([h.doc_id for h in new_hits], ["arch-1"])


if __name__ == "__main__":
    unittest.main()
