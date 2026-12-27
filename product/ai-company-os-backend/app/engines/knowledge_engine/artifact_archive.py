"""Versioned Deliverable Artifact Archive with Tenant Isolation & H01 Approval Status.

Stores generated company outputs (market reports, proposals, tables) with SHA-256
integrity digests, incremental version numbers, and previous-version superseding.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import time


class ArtifactArchiveError(ValueError):
    pass


@dataclass(frozen=True)
class ArchivedArtifact:
    tenant_id: str
    artifact_id: str
    version: int
    title: str
    format_name: str
    content: str
    content_sha256: str
    created_by: str
    created_at_epoch: int
    superseded: bool = False
    h01_approved: bool = False


class VersionedArtifactArchive:
    """In-memory versioned archive enforcing tenant isolation and H01 sign-off."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], list[ArchivedArtifact]] = {}

    def save_version(
        self,
        *,
        tenant_id: str,
        artifact_id: str,
        title: str,
        format_name: str,
        content: str,
        created_by: str,
    ) -> ArchivedArtifact:
        if not tenant_id or not artifact_id or not title.strip() or not created_by:
            raise ArtifactArchiveError("ARCHIVE_FIELDS_INVALID")
        key = (tenant_id, artifact_id)
        existing = self._items.get(key, [])
        updated_existing = [replace(item, superseded=True) for item in existing]
        version = len(existing) + 1
        digest = "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()
        record = ArchivedArtifact(
            tenant_id=tenant_id,
            artifact_id=artifact_id,
            version=version,
            title=title.strip(),
            format_name=format_name.strip().lower(),
            content=content,
            content_sha256=digest,
            created_by=created_by,
            created_at_epoch=int(time.time()),
            superseded=False,
            h01_approved=False,
        )
        updated_existing.append(record)
        self._items[key] = updated_existing
        return record

    def approve_latest(self, *, tenant_id: str, artifact_id: str, approver_principal_id: str) -> ArchivedArtifact:
        if approver_principal_id != "human-ceo-h01":
            raise ArtifactArchiveError("ARCHIVE_APPROVER_MUST_BE_H01")
        key = (tenant_id, artifact_id)
        chain = self._items.get(key)
        if not chain:
            raise ArtifactArchiveError("ARCHIVE_NOT_FOUND")
        latest = replace(chain[-1], h01_approved=True)
        chain[-1] = latest
        return latest

    def get_latest(self, *, tenant_id: str, artifact_id: str) -> ArchivedArtifact | None:
        chain = self._items.get((tenant_id, artifact_id))
        return chain[-1] if chain else None

    def list_history(self, *, tenant_id: str, artifact_id: str) -> list[ArchivedArtifact]:
        return list(self._items.get((tenant_id, artifact_id), []))

    def list_all_latest(self, *, tenant_id: str) -> list[dict[str, object]]:
        items: list[dict[str, object]] = []
        for (tid, _aid), chain in self._items.items():
            if tid != tenant_id or not chain:
                continue
            latest = chain[-1]
            items.append({
                "artifact_id": latest.artifact_id,
                "version": latest.version,
                "version_count": len(chain),
                "title": latest.title,
                "format_name": latest.format_name,
                "content_preview": latest.content[:420],
                "content_sha256": latest.content_sha256,
                "created_by": latest.created_by,
                "created_at_epoch": latest.created_at_epoch,
                "h01_approved": latest.h01_approved,
            })
        items.sort(key=lambda r: int(r["created_at_epoch"]), reverse=True)
        return items
