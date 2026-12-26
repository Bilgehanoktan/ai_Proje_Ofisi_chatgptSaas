"""Read-Only Document Intake Adapter (PDF / XLSX / DOCX / CSV / MD / TXT).

Enforces:
  - Explicit allowed base directory & symlink/path-traversal rejection.
  - Strict extension allowlist and byte size cap.
  - SHA-256 provenance digest and quarantine flag (`qa_h01_review_required=True`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import time


class DocumentIntakeError(ValueError):
    def __init__(self, code: str, decision: str = "DENY") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


ALLOWED_EXTENSIONS = frozenset({".pdf", ".xlsx", ".docx", ".csv", ".md", ".txt"})


@dataclass(frozen=True)
class DocumentIntakeRecord:
    tenant_id: str
    agent_id: str
    relative_path: str
    extension: str
    byte_size: int
    content_sha256: str
    ingested_at_epoch: int
    read_only: bool = field(default=True, init=False)
    qa_h01_review_required: bool = field(default=True, init=False)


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

    def ingest_file(self, relative_path: str) -> DocumentIntakeRecord:
        path = self._resolve_safe(relative_path)
        ext = path.suffix.lower()
        if ext not in self.allowed_extensions:
            raise DocumentIntakeError(f"DOC_EXTENSION_DENY:{ext}")
        raw = path.read_bytes()
        if len(raw) > self.max_bytes:
            raise DocumentIntakeError("DOC_SIZE_LIMIT_EXCEEDED")
        digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        return DocumentIntakeRecord(
            tenant_id=self.tenant_id,
            agent_id=self.agent_id,
            relative_path=relative_path.replace("\\", "/"),
            extension=ext,
            byte_size=len(raw),
            content_sha256=digest,
            ingested_at_epoch=int(time.time()),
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
