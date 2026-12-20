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
    shared_departments: tuple[str, ...] = ()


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
                if rec.department not in allowed_departments and not (set(rec.shared_departments) & allowed_departments):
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

    def share_entry_with_department(
        self,
        *,
        tenant_id: str,
        entry_id: str,
        target_department: str,
        grant_active: bool,
    ) -> dict[str, Any]:
        """Authorize sharing of the latest version of an entry with another department."""
        if not grant_active:
            raise KnowledgeStoreError("KNOWLEDGE_SHARE_GRANT_DENIED", decision="DENY")
        if not target_department or not target_department.strip():
            raise KnowledgeStoreError("KNOWLEDGE_TARGET_DEPARTMENT_INVALID", decision="DENY")
        versions = self._records.get((tenant_id, entry_id))
        if not versions:
            raise KnowledgeStoreError("KNOWLEDGE_ENTRY_NOT_FOUND", decision="DENY")
        latest = versions[-1]
        shared = tuple(sorted(set(latest.shared_departments) | {target_department.strip()}))
        latest.shared_departments = shared
        return {"entry_id": entry_id, "version": latest.version, "shared_departments": list(shared)}

    def get_lineage(self, *, tenant_id: str, entry_id: str) -> dict[str, Any]:
        """Return full version, source workitem, and evidence digest lineage for an entry."""
        versions = self._records.get((tenant_id, entry_id), [])
        return {
            "tenant_id": tenant_id,
            "entry_id": entry_id,
            "version_count": len(versions),
            "versions": [
                {
                    "version": r.version,
                    "superseded": r.superseded,
                    "department": r.department,
                    "project_id": r.project_id,
                    "source_workitem_id": r.source_workitem_id,
                    "evidence_digest": r.evidence_digest,
                    "shared_departments": list(r.shared_departments),
                }
                for r in versions
            ],
        }

    def export_state(self) -> dict[str, Any]:
        """Export all versioned knowledge entries as JSON-serializable state."""
        rows = []
        for (_, _), versions in sorted(self._records.items()):
            for r in versions:
                rows.append({
                    "entry_id": r.entry_id,
                    "tenant_id": r.tenant_id,
                    "department": r.department,
                    "project_id": r.project_id,
                    "title": r.title,
                    "content": r.content,
                    "source_workitem_id": r.source_workitem_id,
                    "evidence_digest": r.evidence_digest,
                    "version": r.version,
                    "superseded": r.superseded,
                    "shared_departments": list(r.shared_departments),
                })
        return {"schema": 1, "entries": rows}

    def import_state(self, state: dict[str, Any] | None) -> int:
        """Restore knowledge records from persisted JSON/PostgreSQL state."""
        if not state or not isinstance(state.get("entries"), list):
            return 0
        self._records.clear()
        count = 0
        for item in state["entries"]:
            rec = KnowledgeRecord(
                entry_id=item["entry_id"],
                tenant_id=item["tenant_id"],
                department=item["department"],
                project_id=item["project_id"],
                title=item["title"],
                content=item["content"],
                source_workitem_id=item["source_workitem_id"],
                evidence_digest=item["evidence_digest"],
                version=int(item["version"]),
                superseded=bool(item["superseded"]),
                shared_departments=tuple(item.get("shared_departments") or ()),
            )
            self._records.setdefault((rec.tenant_id, rec.entry_id), []).append(rec)
            count += 1
        return count

    def persist_to_postgres(self, cur: Any, *, tenant_id: str) -> int:
        """Persist tenant knowledge entries into PostgreSQL using parameterized upserts."""
        cur.execute(
            "CREATE TABLE IF NOT EXISTS scoped_knowledge_entries ("
            "tenant_id TEXT NOT NULL, entry_id TEXT NOT NULL, version INT NOT NULL, "
            "department TEXT NOT NULL, project_id TEXT NOT NULL, title TEXT NOT NULL, "
            "content TEXT NOT NULL, source_workitem_id TEXT NOT NULL, evidence_digest TEXT NOT NULL, "
            "superseded BOOLEAN NOT NULL, shared_departments JSONB NOT NULL, "
            "PRIMARY KEY (tenant_id, entry_id, version))"
        )
        written = 0
        for (rec_tenant, _), versions in self._records.items():
            if rec_tenant != tenant_id:
                continue
            for r in versions:
                cur.execute(
                    "INSERT INTO scoped_knowledge_entries "
                    "(tenant_id, entry_id, version, department, project_id, title, content, "
                    "source_workitem_id, evidence_digest, superseded, shared_departments) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) "
                    "ON CONFLICT (tenant_id, entry_id, version) DO UPDATE SET "
                    "superseded=EXCLUDED.superseded, shared_departments=EXCLUDED.shared_departments",
                    (r.tenant_id, r.entry_id, r.version, r.department, r.project_id, r.title,
                     r.content, r.source_workitem_id, r.evidence_digest, r.superseded,
                     json.dumps(list(r.shared_departments))),
                )
                written += 1
        return written

    @staticmethod
    def ai_brain_acceptance_plan() -> dict[str, Any]:
        """Controlled AI-BRAIN integration & semantic retrieval acceptance plan (RAG off, SYNC-001 deferred)."""
        return {
            "rag_enabled": False,
            "sync_001_status": "DEFERRED",
            "retrieval_default_policy": "MEMORY_RETRIEVAL_HOLD",
            "privacy_boundaries": ["tenant_isolation", "department_allowlist", "no_unscoped_vector_leak"],
            "acceptance_gates": [
                "explicit_retrieval_authorization_required",
                "source_workitem_provenance_verified",
                "human_h01_signoff_before_rag_enablement",
            ],
        }
