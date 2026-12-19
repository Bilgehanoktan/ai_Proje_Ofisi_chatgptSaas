"""Alan 13: Tenant & Department Scoped Knowledge Store with Versioned Provenance Retrieval.

Invariants:
  - Fail-closed by default: retrieval requires explicit `retrieval_authorized=True`; otherwise
    raises `MEMORY_RETRIEVAL_HOLD` (preserving AI-BRAIN / RAG-off default policy).
  - Strict tenant & department isolation: cross-tenant or unauthorized department reads never return rows.
  - Version & conflict management: superseding an entry marks the older version `superseded=True`
    and excludes stale versions from default retrieval while preserving full history.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any


class KnowledgeStoreError(ValueError):
    def __init__(self, code: str, decision: str = "HOLD") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


@dataclass
class KnowledgeRecord:
    entry_id: str
    tenant_id: str
    department: str
    project_id: str
    title: str
    content: str
    source_workitem_id: str
    evidence_digest: str
    version: int = 1
    superseded: bool = False


class ScopedKnowledgeStore:
    def __init__(self) -> None:
        self._records: dict[tuple[str, str], list[KnowledgeRecord]] = {}

    def store_entry(
        self,
        *,
        tenant_id: str,
        department: str,
        project_id: str,
        entry_id: str,
        title: str,
        content: str,
        source_workitem_id: str,
    ) -> dict[str, Any]:
        for name, val in (
            ("tenant_id", tenant_id),
            ("department", department),
            ("project_id", project_id),
            ("entry_id", entry_id),
            ("title", title),
            ("content", content),
            ("source_workitem_id", source_workitem_id),
        ):
            if type(val) is not str or not val.strip():
                raise KnowledgeStoreError(f"KNOWLEDGE_FIELD_INVALID:{name}", decision="DENY")

        key = (tenant_id, entry_id)
        history = self._records.setdefault(key, [])
        for old in history:
            old.superseded = True
        version = len(history) + 1
        digest = "sha256:" + hashlib.sha256(
            json.dumps(
                {
                    "tenant_id": tenant_id,
                    "department": department,
                    "entry_id": entry_id,
                    "version": version,
                    "content": content,
                    "source_workitem_id": source_workitem_id,
                },
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
            ).encode("ascii")
        ).hexdigest()
        rec = KnowledgeRecord(
            entry_id=entry_id,
            tenant_id=tenant_id,
            department=department,
            project_id=project_id,
            title=title,
            content=content,
            source_workitem_id=source_workitem_id,
            evidence_digest=digest,
            version=version,
            superseded=False,
        )
        history.append(rec)
        return {
            "entry_id": entry_id,
            "version": version,
            "evidence_digest": digest,
            "superseded_previous": version > 1,
        }

    def search_entries(
        self,
        *,
        tenant_id: str,
        allowed_departments: frozenset[str],
        query: str,
        retrieval_authorized: bool = False,
        include_superseded: bool = False,
    ) -> list[dict[str, Any]]:
        if not retrieval_authorized:
            raise KnowledgeStoreError("MEMORY_RETRIEVAL_HOLD", decision="HOLD")
        if not tenant_id or not allowed_departments or type(query) is not str or not query.strip():
            raise KnowledgeStoreError("KNOWLEDGE_QUERY_INVALID", decision="DENY")

        terms = [t.lower() for t in query.split() if t.strip()]
        hits: list[dict[str, Any]] = []
        for (rec_tenant, _), versions in self._records.items():
            if rec_tenant != tenant_id:
                continue
            for rec in versions:
                if rec.department not in allowed_departments:
                    continue
                if rec.superseded and not include_superseded:
                    continue
                haystack = f"{rec.title} {rec.content}".lower()
                if any(t in haystack for t in terms):
                    hits.append({
                        "entry_id": rec.entry_id,
                        "department": rec.department,
                        "project_id": rec.project_id,
                        "title": rec.title,
                        "content": rec.content,
                        "version": rec.version,
                        "superseded": rec.superseded,
                        "source_workitem_id": rec.source_workitem_id,
                        "evidence_digest": rec.evidence_digest,
                    })
        hits.sort(key=lambda x: (x["entry_id"], -x["version"]))
        return hits

    def delete_tenant_data(self, *, tenant_id: str) -> int:
        keys = [k for k in self._records if k[0] == tenant_id]
        for k in keys:
            del self._records[k]
        return len(keys)
