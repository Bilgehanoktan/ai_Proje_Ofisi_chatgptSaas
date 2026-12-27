"""Read-Only Document Intake Adapter (PDF / XLSX / DOCX / CSV / MD / TXT).

Enforces:
  - Explicit allowed base directory & symlink/path-traversal rejection.
  - Strict extension allowlist and byte size cap.
  - SHA-256 provenance digest and quarantine flag (`qa_h01_review_required=True`).
  - Bounded stdlib-only text preview extraction for PDF / XLSX / DOCX / CSV / MD / TXT.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import io
from pathlib import Path
import re
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib


class DocumentIntakeError(ValueError):
    def __init__(self, code: str, decision: str = "DENY") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


ALLOWED_EXTENSIONS = frozenset({".pdf", ".xlsx", ".docx", ".csv", ".md", ".txt"})
_MAX_ZIP_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
_PDF_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
_PDF_PAREN_STR_RE = re.compile(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)")


@dataclass(frozen=True)
class DocumentIntakeRecord:
    tenant_id: str
    agent_id: str
    relative_path: str
    extension: str
    byte_size: int
    content_sha256: str
    ingested_at_epoch: int
    extracted_text_preview: str = ""
    read_only: bool = field(default=True, init=False)
    qa_h01_review_required: bool = field(default=True, init=False)


def _safe_zip_read(zf: zipfile.ZipFile, member: str, remaining_budget: int) -> tuple[bytes, int]:
    info = zf.getinfo(member)
    if info.file_size > remaining_budget:
        raise DocumentIntakeError("DOC_ZIP_BOMB_GUARD_DENY")
    data = zf.read(member)
    return data, remaining_budget - len(data)


def _extract_docx_text(raw: bytes, max_chars: int) -> str:
    budget = _MAX_ZIP_UNCOMPRESSED_BYTES
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        xml_bytes, _ = _safe_zip_read(zf, "word/document.xml", budget)
    root = ET.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for p in root.iter():
        if not (p.tag.endswith("}p") or p.tag == "p"):
            continue
        texts = [t.text for t in p.iter() if (t.tag.endswith("}t") or t.tag == "t") and t.text]
        if texts:
            paragraphs.append("".join(texts).strip())
        if sum(len(x) for x in paragraphs) >= max_chars:
            break
    return "\n".join(paragraphs)[:max_chars].strip()


def _extract_xlsx_text(raw: bytes, max_chars: int) -> str:
    budget = _MAX_ZIP_UNCOMPRESSED_BYTES
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        names = set(zf.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_bytes, budget = _safe_zip_read(zf, "xl/sharedStrings.xml", budget)
            ss_root = ET.fromstring(ss_bytes)
            for si in ss_root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    parts = [t.text for t in si.iter() if (t.tag.endswith("}t") or t.tag == "t") and t.text]
                    shared.append("".join(parts))
        sheet_names = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        rows_out: list[str] = []
        for sn in sheet_names[:5]:
            s_bytes, budget = _safe_zip_read(zf, sn, budget)
            s_root = ET.fromstring(s_bytes)
            for row in s_root.iter():
                if not (row.tag.endswith("}row") or row.tag == "row"):
                    continue
                vals: list[str] = []
                for c in row:
                    if not (c.tag.endswith("}c") or c.tag == "c"):
                        continue
                    cell_type = c.attrib.get("t", "")
                    v_text = ""
                    for child in c:
                        if child.tag.endswith("}v") or child.tag == "v":
                            v_text = child.text or ""
                            break
                        if child.tag.endswith("}is") or child.tag == "is":
                            v_text = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t") or t.tag == "t")
                            break
                    if cell_type == "s" and v_text.isdigit():
                        idx = int(v_text)
                        if 0 <= idx < len(shared):
                            vals.append(shared[idx])
                    elif v_text:
                        vals.append(v_text)
                if vals:
                    rows_out.append(" | ".join(vals))
                if sum(len(x) for x in rows_out) >= max_chars:
                    return "\n".join(rows_out)[:max_chars].strip()
    return "\n".join(rows_out)[:max_chars].strip()


def _extract_pdf_text(raw: bytes, max_chars: int) -> str:
    # Optional pypdf when installed; otherwise pure-stdlib PDF BT..ET stream fallback.
    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]

        reader = PdfReader(io.BytesIO(raw))
        chunks: list[str] = []
        for page in reader.pages[:20]:
            chunks.append(page.extract_text() or "")
            if sum(len(c) for c in chunks) >= max_chars:
                break
        text = "\n".join(chunks).strip()[:max_chars]
        if text:
            return text
    except Exception:
        pass

    extracted: list[str] = []
    total = 0
    for match in _PDF_STREAM_RE.finditer(raw):
        stream_data = match.group(1)
        try:
            decoded = zlib.decompress(stream_data)
        except Exception:
            decoded = stream_data
        if b"BT" not in decoded or b"ET" not in decoded:
            continue
        for str_m in _PDF_PAREN_STR_RE.finditer(decoded):
            part = str_m.group(1).replace(rb"\(", b"(").replace(rb"\)", b")").replace(rb"\\", b"\\")
            txt = part.decode("latin-1", errors="ignore").strip()
            if txt:
                extracted.append(txt)
                total += len(txt) + 1
                if total >= max_chars:
                    return " ".join(extracted)[:max_chars].strip()
    return " ".join(extracted)[:max_chars].strip()


def extract_text_preview(raw: bytes, extension: str, *, max_chars: int = 8000) -> str:
    """Extract a bounded read-only text preview from PDF/XLSX/DOCX/CSV/MD/TXT bytes."""
    ext = extension.lower().strip()
    if max_chars <= 0:
        return ""
    try:
        if ext in (".txt", ".md", ".csv"):
            return raw.decode("utf-8", errors="replace").strip()[:max_chars]
        if ext == ".docx":
            return _extract_docx_text(raw, max_chars)
        if ext == ".xlsx":
            return _extract_xlsx_text(raw, max_chars)
        if ext == ".pdf":
            return _extract_pdf_text(raw, max_chars)
    except DocumentIntakeError:
        raise
    except Exception:
        return ""
    return ""


class ReadOnlyDocumentIntake:
    """Fail-closed local document metadata & text-preview intake scoped to an approved root."""

    def __init__(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        allowed_root: str | Path,
        max_bytes: int = 10 * 1024 * 1024,
        allowed_extensions: frozenset[str] = ALLOWED_EXTENSIONS,
    ) -> None:
        if not tenant_id or not agent_id:
            raise DocumentIntakeError("DOC_CONTEXT_INVALID")
        if max_bytes <= 0:
            raise DocumentIntakeError("DOC_LIMIT_INVALID")
        root = Path(allowed_root).resolve()
        self.tenant_id = tenant_id
        self.agent_id = agent_id
        self.allowed_root = root
        self.max_bytes = max_bytes
        self.allowed_extensions = frozenset(e.lower() for e in allowed_extensions)

    def _resolve_safe(self, relative_path: str) -> Path:
        if type(relative_path) is not str or not relative_path.strip():
            raise DocumentIntakeError("DOC_PATH_INVALID")
        rel = Path(relative_path)
        if rel.is_absolute() or ".." in rel.parts:
            raise DocumentIntakeError("DOC_PATH_TRAVERSAL_DENY")
        candidate = self.allowed_root / rel
        if candidate.is_symlink():
            raise DocumentIntakeError("DOC_SYMLINK_DENY")
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self.allowed_root)
        except ValueError as exc:
            raise DocumentIntakeError("DOC_OUTSIDE_ALLOWED_ROOT_DENY") from exc
        if not resolved.exists() or not resolved.is_file():
            raise DocumentIntakeError("DOC_NOT_FOUND")
        return resolved

    def ingest_file(
        self,
        relative_path: str,
        *,
        extract_text: bool = True,
        max_preview_chars: int = 8000,
    ) -> DocumentIntakeRecord:
        path = self._resolve_safe(relative_path)
        ext = path.suffix.lower()
        if ext not in self.allowed_extensions:
            raise DocumentIntakeError(f"DOC_EXTENSION_DENY:{ext}")
        raw = path.read_bytes()
        if len(raw) > self.max_bytes:
            raise DocumentIntakeError("DOC_SIZE_LIMIT_EXCEEDED")
        digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        preview = extract_text_preview(raw, ext, max_chars=max_preview_chars) if extract_text else ""
        return DocumentIntakeRecord(
            tenant_id=self.tenant_id,
            agent_id=self.agent_id,
            relative_path=relative_path.replace("\\", "/"),
            extension=ext,
            byte_size=len(raw),
            content_sha256=digest,
            ingested_at_epoch=int(time.time()),
            extracted_text_preview=preview,
        )


def sanitize_inline_attachments(
    attachments: list[dict[str, object]],
    *,
    max_files: int = 3,
    max_chars_per_file: int = 4000,
    allowed_extensions: frozenset[str] = ALLOWED_EXTENSIONS,
) -> list[dict[str, object]]:
    """Validate and sanitize inline read-only attachments passed with a CEO directive."""
    if not isinstance(attachments, list):
        raise DocumentIntakeError("DOC_ATTACHMENTS_INVALID")
    if len(attachments) > max_files:
        raise DocumentIntakeError("DOC_ATTACHMENT_COUNT_EXCEEDED")

    sanitized: list[dict[str, object]] = []
    for item in attachments:
        if not isinstance(item, dict):
            raise DocumentIntakeError("DOC_ATTACHMENT_ITEM_INVALID")
        raw_name = item.get("filename", "")
        if type(raw_name) is not str or not raw_name.strip() or len(raw_name) > 180:
            raise DocumentIntakeError("DOC_FILENAME_INVALID")
        cleaned_name = raw_name.strip()
        if "/" in cleaned_name or "\\" in cleaned_name or ".." in cleaned_name:
            raise DocumentIntakeError("DOC_PATH_TRAVERSAL_DENY")
        ext = Path(cleaned_name).suffix.lower()
        if ext not in allowed_extensions:
            raise DocumentIntakeError(f"DOC_EXTENSION_DENY:{ext}")

        raw_content = item.get("content_excerpt", "")
        if type(raw_content) is not str:
            raise DocumentIntakeError("DOC_CONTENT_INVALID")
        excerpt = raw_content.strip()[:max_chars_per_file]
        byte_size = item.get("byte_size")
        if type(byte_size) is not int or byte_size < 0:
            byte_size = len(excerpt.encode("utf-8"))
        digest = "sha256:" + hashlib.sha256(f"{cleaned_name}:{excerpt}".encode("utf-8")).hexdigest()
        sanitized.append({
            "filename": cleaned_name,
            "extension": ext,
            "byte_size": byte_size,
            "content_excerpt": excerpt,
            "content_sha256": digest,
            "read_only": True,
            "qa_h01_review_required": True,
        })
    return sanitized


def format_attachments_context(records: list[dict[str, object]]) -> str:
    """Build a compact read-only prompt context block from sanitized attachment records."""
    if not records:
        return ""
    lines: list[str] = []
    for rec in records:
        fname = str(rec.get("filename", "belge"))
        ext = str(rec.get("extension", ""))
        excerpt = str(rec.get("content_excerpt", "")).strip()
        if excerpt:
            lines.append(f"- [{fname} ({ext}, salt-okunur)]: {excerpt[:1200]}")
        else:
            lines.append(f"- [{fname} ({ext}, salt-okunur)]: (İkili belge üst verisi eklendi; tam metin çıkarımı yerel dosya taraması gerektirir)")
    return "\n".join(lines)
