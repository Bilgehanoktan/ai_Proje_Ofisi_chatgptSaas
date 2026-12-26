"""H01 Alert & Escalation Notifier (Telegram / Slack / Mobile Push / Local Log).

Routes critical company events (`APPROVAL_PENDING`, `AGENT_ERROR`, `BUDGET_WARNING`,
`SECURITY_HOLD`) with deduplication cooldown. Live external dispatch is disabled by default
(`live_dispatch_enabled=False`) so no accidental notifications leave the machine.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import time
from typing import Callable

ALLOWED_CHANNELS = frozenset({"local_log", "telegram", "slack", "mobile_push"})
ALLOWED_SEVERITIES = frozenset({"INFO", "WARNING", "CRITICAL"})


class AlertNotifierError(ValueError):
    pass


@dataclass(frozen=True)
class AlertMessage:
    alert_id: str
    event_type: str
    severity: str
    channel: str
    title: str
    detail: str
    created_at_epoch: int
    dispatched_live: bool


AlertSender = Callable[[AlertMessage], bool]


class H01AlertNotifier:
    """Deduplicating alert router with opt-in live external delivery."""

    def __init__(
        self,
        *,
        default_channel: str = "local_log",
        cooldown_seconds: int = 300,
        live_dispatch_enabled: bool = False,
        sender: AlertSender | None = None,
    ) -> None:
        if default_channel not in ALLOWED_CHANNELS:
            raise AlertNotifierError(f"ALERT_CHANNEL_INVALID:{default_channel}")
        if cooldown_seconds < 0:
            raise AlertNotifierError("ALERT_COOLDOWN_INVALID")
        self.default_channel = default_channel
        self.cooldown_seconds = cooldown_seconds
        self.live_dispatch_enabled = bool(live_dispatch_enabled)
        self._sender = sender
        self._last_sent_by_key: dict[str, int] = {}
        self.history: list[AlertMessage] = []

    def notify(
        self,
        *,
        event_type: str,
        severity: str,
        title: str,
        detail: str,
        channel: str | None = None,
        now_epoch: int | None = None,
    ) -> AlertMessage | None:
        sev = severity.upper().strip()
        chan = (channel or self.default_channel).lower().strip()
        if sev not in ALLOWED_SEVERITIES:
            raise AlertNotifierError(f"ALERT_SEVERITY_INVALID:{sev}")
        if chan not in ALLOWED_CHANNELS:
            raise AlertNotifierError(f"ALERT_CHANNEL_INVALID:{chan}")
        now = int(time.time()) if now_epoch is None else int(now_epoch)
        dedup_key = f"{chan}:{event_type}:{title.strip()}"
        last_at = self._last_sent_by_key.get(dedup_key)
        if last_at is not None and (now - last_at) < self.cooldown_seconds:
            return None

        alert_id = "alr-" + hashlib.sha256(f"{dedup_key}:{now}".encode("utf-8")).hexdigest()[:12]
        dispatched = False
        if self.live_dispatch_enabled and chan != "local_log" and self._sender is not None:
            probe = AlertMessage(
                alert_id=alert_id,
                event_type=event_type,
                severity=sev,
                channel=chan,
                title=title.strip()[:160],
                detail=detail.strip()[:1000],
                created_at_epoch=now,
                dispatched_live=True,
            )
            dispatched = bool(self._sender(probe))

        msg = AlertMessage(
            alert_id=alert_id,
            event_type=event_type,
            severity=sev,
            channel=chan,
            title=title.strip()[:160],
            detail=detail.strip()[:1000],
            created_at_epoch=now,
            dispatched_live=dispatched,
        )
        self._last_sent_by_key[dedup_key] = now
        self.history.append(msg)
        return msg
