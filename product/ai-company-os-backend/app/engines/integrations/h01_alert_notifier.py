"""H01 Alert & Escalation Notifier (Telegram / Slack / Mobile Push / Local Log).

Routes critical company events (`APPROVAL_PENDING`, `AGENT_ERROR`, `BUDGET_WARNING`,
`SECURITY_HOLD`) with deduplication cooldown. Live external dispatch is disabled by default
(`live_dispatch_enabled=False`) so no accidental notifications leave the machine.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
import time
from typing import Callable
from urllib.parse import urlparse
import urllib.request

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
JsonPostFn = Callable[[str, dict[str, object], float], int]


def _default_json_post(url: str, payload: dict[str, object], timeout_seconds: float) -> int:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:  # nosec B310 (URL validated HTTPS-only)
        return int(getattr(resp, "status", resp.getcode()))


def _format_alert_text(msg: AlertMessage) -> str:
    return (
        f"[AI Company OS · {msg.severity}] {msg.title}\n"
        f"Olay: {msg.event_type} · ID: {msg.alert_id}\n"
        f"{msg.detail}"
    )


def build_telegram_sender_from_env(
    *,
    timeout_seconds: float = 6.0,
    post_fn: JsonPostFn | None = None,
) -> AlertSender | None:
    """Create a Telegram Bot API sender from env vars, or return None if unconfigured.

    Required env vars:
      - AICOS_TELEGRAM_BOT_TOKEN
      - AICOS_TELEGRAM_CHAT_ID
    """
    token = os.environ.get("AICOS_TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("AICOS_TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return None
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    sender_post = post_fn or _default_json_post

    def _send(msg: AlertMessage) -> bool:
        payload: dict[str, object] = {
            "chat_id": chat_id,
            "text": _format_alert_text(msg),
            "disable_web_page_preview": True,
        }
        try:
            status = sender_post(url, payload, timeout_seconds)
            return 200 <= status < 300
        except Exception:
            return False

    return _send


def build_slack_webhook_sender_from_env(
    *,
    timeout_seconds: float = 6.0,
    post_fn: JsonPostFn | None = None,
) -> AlertSender | None:
    """Create a Slack Incoming Webhook sender from env vars, or return None if unconfigured.

    Required env var:
      - AICOS_SLACK_WEBHOOK_URL (HTTPS only, hooks.slack.com)
    """
    webhook_url = os.environ.get("AICOS_SLACK_WEBHOOK_URL", "").strip()
    if not webhook_url:
        return None
    parsed = urlparse(webhook_url)
    host = (parsed.hostname or "").strip().lower()
    if parsed.scheme.lower() != "https" or host != "hooks.slack.com":
        raise AlertNotifierError("SLACK_WEBHOOK_URL_INVALID_HOST")
    sender_post = post_fn or _default_json_post

    def _send(msg: AlertMessage) -> bool:
        payload: dict[str, object] = {"text": _format_alert_text(msg)}
        try:
            status = sender_post(webhook_url, payload, timeout_seconds)
            return 200 <= status < 300
        except Exception:
            return False

    return _send


def build_env_alert_sender(
    *,
    timeout_seconds: float = 6.0,
    post_fn: JsonPostFn | None = None,
) -> AlertSender | None:
    """Build a multi-channel env-backed sender routing Telegram and Slack alerts."""
    routes: dict[str, AlertSender] = {}
    tg = build_telegram_sender_from_env(timeout_seconds=timeout_seconds, post_fn=post_fn)
    if tg is not None:
        routes["telegram"] = tg
    sl = build_slack_webhook_sender_from_env(timeout_seconds=timeout_seconds, post_fn=post_fn)
    if sl is not None:
        routes["slack"] = sl
    if not routes:
        return None

    def _dispatch(msg: AlertMessage) -> bool:
        handler = routes.get(msg.channel)
        if handler is None:
            return False
        return handler(msg)

    return _dispatch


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
