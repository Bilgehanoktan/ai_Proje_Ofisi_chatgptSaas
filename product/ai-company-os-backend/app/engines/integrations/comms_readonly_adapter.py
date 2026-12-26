"""Read-Only Email & Calendar Adapter with H01-Gated Draft Proposals.

Agents may summarize incoming messages/events and prepare reply or meeting drafts,
but sending emails or creating external invites is strictly blocked (`send_allowed=False`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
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
    """Draft-only email & calendar bridge; outbound dispatch is always gated behind H01."""

    def __init__(self, *, tenant_id: str, agent_id: str, max_drafts_per_session: int = 20) -> None:
        if not tenant_id or not agent_id:
            raise CommsAdapterError("COMMS_CONTEXT_INVALID")
        self.tenant_id = tenant_id
        self.agent_id = agent_id
        self.max_drafts_per_session = max_drafts_per_session
        self.drafts: list[DraftProposal] = []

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
        return draft
