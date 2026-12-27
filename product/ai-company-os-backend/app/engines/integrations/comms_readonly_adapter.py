"""Read-Only Email & Calendar Adapter with H01-Gated Draft Proposals.

Agents may summarize incoming messages/events and prepare reply or meeting drafts,
but sending emails or creating external invites is strictly blocked (`send_allowed=False`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import time


class CommsAdapterError(ValueError):
    def __init__(self, code: str, decision: str = "DENY") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


@dataclass(frozen=True)
class DraftProposal:
    draft_id: str
    kind: str  # "email_reply" | "calendar_invite"
    subject: str
    body_preview: str
    recipient_label: str
    created_at_epoch: int
    send_allowed: bool = field(default=False, init=False)
    h01_approval_required: bool = field(default=True, init=False)
    status: str = field(default="PENDING_H01_APPROVAL", init=False)


class ReadOnlyCommsAdapter:
    """Draft-only email & calendar bridge with optional JSON persistence; outbound dispatch is always gated behind H01."""

    def __init__(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        max_drafts_per_session: int = 20,
        storage_path: str | Path | None = None,
    ) -> None:
        if not tenant_id or not agent_id:
            raise CommsAdapterError("COMMS_CONTEXT_INVALID")
        self.tenant_id = tenant_id
        self.agent_id = agent_id
        self.max_drafts_per_session = max_drafts_per_session
        self.storage_path = Path(storage_path) if storage_path is not None else None
        self.drafts: list[DraftProposal] = []
        self._load_persisted()

    def _load_persisted(self) -> None:
        if self.storage_path is None or not self.storage_path.is_file():
            return
        try:
            raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(raw, dict) or raw.get("tenant_id") != self.tenant_id:
            return
        items = raw.get("drafts")
        if not isinstance(items, list):
            return
        loaded: list[DraftProposal] = []
        for item in items[: self.max_drafts_per_session]:
            if not isinstance(item, dict):
                continue
            try:
                loaded.append(
                    DraftProposal(
                        draft_id=str(item["draft_id"]),
                        kind=str(item["kind"]),
                        subject=str(item["subject"]),
                        body_preview=str(item["body_preview"]),
                        recipient_label=str(item["recipient_label"]),
                        created_at_epoch=int(item["created_at_epoch"]),
                    )
                )
            except (KeyError, ValueError, TypeError):
                continue
        self.drafts = loaded

    def _persist(self) -> None:
        if self.storage_path is None:
            return
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "tenant_id": self.tenant_id,
            "agent_id": self.agent_id,
            "send_allowed": False,
            "h01_approval_required": True,
            "drafts": [
                {
                    "draft_id": d.draft_id,
                    "kind": d.kind,
                    "subject": d.subject,
                    "body_preview": d.body_preview,
                    "recipient_label": d.recipient_label,
                    "created_at_epoch": d.created_at_epoch,
                    "status": d.status,
                    "send_allowed": False,
                    "h01_approval_required": True,
                }
                for d in self.drafts
            ],
        }
        tmp = self.storage_path.with_suffix(self.storage_path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.storage_path)

    def list_drafts(self) -> list[DraftProposal]:
        return list(self.drafts)

    def prepare_email_reply_draft(self, *, recipient_label: str, subject: str, body: str) -> DraftProposal:
        return self._create_draft(kind="email_reply", recipient_label=recipient_label, subject=subject, body=body)

    def prepare_meeting_draft(self, *, attendee_label: str, title: str, agenda: str) -> DraftProposal:
        return self._create_draft(kind="calendar_invite", recipient_label=attendee_label, subject=title, body=agenda)

    def send_immediately(self, draft_id: str) -> None:
        """Unconditionally denied — outbound comms require human H01 release."""
        raise CommsAdapterError(f"COMMS_OUTBOUND_REQUIRES_H01:{draft_id}", decision="HOLD")

    def _create_draft(self, *, kind: str, recipient_label: str, subject: str, body: str) -> DraftProposal:
        if len(self.drafts) >= self.max_drafts_per_session:
            raise CommsAdapterError("COMMS_DRAFT_QUOTA_EXCEEDED")
        if not recipient_label.strip() or not subject.strip() or not body.strip():
            raise CommsAdapterError("COMMS_DRAFT_FIELD_EMPTY")
        now = int(time.time())
        seed = f"{self.tenant_id}:{self.agent_id}:{kind}:{subject}:{now}:{len(self.drafts)}"
        draft_id = "drf-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
        draft = DraftProposal(
            draft_id=draft_id,
            kind=kind,
            subject=subject.strip()[:200],
            body_preview=body.strip()[:2000],
            recipient_label=recipient_label.strip()[:160],
            created_at_epoch=now,
        )
        self.drafts.append(draft)
        self._persist()
        return draft
