"""Faz 7F: Signed Webhook Infrastructure (HMAC-SHA256, replay protection, loopback-only default)."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import time
from typing import Any, Callable
from urllib.parse import urlparse

from .github_readonly_adapter import IntegrationError

_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


def sign_webhook_payload(secret: str, timestamp: int, payload_bytes: bytes) -> str:
    if not secret or type(timestamp) is not int:
        raise IntegrationError("WEBHOOK_SIGN_INPUT_INVALID", decision="DENY")
    msg = f"{timestamp}.".encode("ascii") + payload_bytes
    return "sha256=" + hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_webhook_signature(
    *,
    secret: str,
    timestamp: int,
    payload_bytes: bytes,
    signature: str,
    now_epoch: int,
    max_skew_seconds: int = 300,
) -> bool:
    if abs(now_epoch - timestamp) > max_skew_seconds:
        return False
    expected = sign_webhook_payload(secret, timestamp, payload_bytes)
    return hmac.compare_digest(expected, signature)


@dataclass
class WebhookSubscription:
    subscription_id: str
    tenant_id: str
    target_url: str
    secret: str
    active: bool = True


class WebhookDispatcher:
    """Delivers signed events to loopback targets (or injected transport) with replay & revocation guards."""

    def __init__(self, *, sender: Callable[[str, bytes, dict[str, str]], int] | None = None) -> None:
        self._subscriptions: dict[str, WebhookSubscription] = {}
        self._delivered_ids: set[tuple[str, str]] = set()
        self._sender = sender
        self.audit_log: list[dict[str, Any]] = []

    def register(self, sub: WebhookSubscription) -> None:
        parsed = urlparse(sub.target_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in ("http", "https") or host not in _LOOPBACK:
            raise IntegrationError("WEBHOOK_EXTERNAL_EGRESS_HOLD", decision="HOLD")
        self._subscriptions[sub.subscription_id] = sub

    def revoke(self, subscription_id: str) -> None:
        sub = self._subscriptions.get(subscription_id)
        if sub is None:
            raise IntegrationError("WEBHOOK_SUBSCRIPTION_NOT_FOUND", decision="DENY")
        sub.active = False

    def deliver(
        self,
        *,
        subscription_id: str,
        delivery_id: str,
        event_type: str,
        payload: dict[str, Any],
        now_epoch: int | None = None,
    ) -> dict[str, Any]:
        sub = self._subscriptions.get(subscription_id)
        if sub is None or not sub.active:
            raise IntegrationError("INTEGRATION_REVOKED_DENY", decision="DENY")
        if (subscription_id, delivery_id) in self._delivered_ids:
            return {"delivery_id": delivery_id, "status": "DUPLICATE_IGNORED", "idempotent_replay": True}

        ts = int(time.time()) if now_epoch is None else now_epoch
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        sig = sign_webhook_payload(sub.secret, ts, raw)
        headers = {
            "Content-Type": "application/json",
            "X-AIOS-Delivery": delivery_id,
            "X-AIOS-Event": event_type,
            "X-AIOS-Timestamp": str(ts),
            "X-AIOS-Signature": sig,
        }
        if self._sender is None:
            raise IntegrationError("WEBHOOK_SENDER_NOT_CONFIGURED_HOLD", decision="HOLD")
        status_code = self._sender(sub.target_url, raw, headers)
        if not 200 <= status_code < 300:
            raise IntegrationError(f"WEBHOOK_DELIVERY_FAILED:{status_code}", decision="HOLD")

        self._delivered_ids.add((subscription_id, delivery_id))
        record = {
            "subscription_id": subscription_id,
            "tenant_id": sub.tenant_id,
            "delivery_id": delivery_id,
            "event_type": event_type,
            "status_code": status_code,
            "signature": sig,
            "idempotent_replay": False,
        }
        self.audit_log.append(record)
        return record
