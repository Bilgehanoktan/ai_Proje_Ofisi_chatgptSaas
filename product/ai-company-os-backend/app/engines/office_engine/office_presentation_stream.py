"""PR-1: Server-side Private Presentation Redaction, No-Progress Stall Detection,
and Read-Only SSE Projection Stream for AI Company OS (Multi-Floor Office / Atrium).

Design guarantees:
- Pure Python stdlib (zero runtime dependencies).
- Fail-closed server-side redaction: sensitive prompts, replies, RAG snippets,
  and customer/document fields are stripped before leaving the server (RES-06).
- Read-only projection: never mutates Company Kernel acceptance states (RES-01).
- Deterministic stall detection (`no_progress`) aligned with local Ollama 120s
  and multi-step tool thresholds.
"""
from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timezone
import json
import time
from typing import Any, AsyncIterator, Callable, Iterable, Mapping

# Fields stripped on the server when presentation_mode == "private" (redacted=True).
# Matched case-insensitively against dict keys anywhere in the payload tree.
REDACTED_FIELD_NAMES: frozenset[str] = frozenset(
    {
        "user_request",
        "prompt",
        "prompts",
        "reply",
        "replies",
        "response",
        "responses",
        "output",
        "outputs",
        "summary",
        "content",
        "snippet",
        "message",
        "messages",
        "reason",
        "title",
        "session_title",
        "task_title",
        "directive",
        "directive_text",
        "document_text",
        "rag_context",
        "evidence_text",
        "customer_name",
        "client_name",
        "email",
        "phone",
        "secret",
        "token",
        "api_key",
        "cookie",
        "authorization",
    }
)

ACTIVE_THINKING_STATES: frozenset[str] = frozenset(
    {"THINKING", "PLANNING", "REASONING", "QUEUED_LLM"}
)
ACTIVE_TOOL_STATES: frozenset[str] = frozenset(
    {"RUNNING", "EXECUTING", "TOOL_RUNNING", "IN_PROGRESS", "WRITING_REPLY"}
)
NEEDS_YOU_STATES: frozenset[str] = frozenset(
    {
        "WAITING_FOR_YOU",
        "APPROVAL_PENDING",
        "OWNER_PENDING_HOLD",
        "HOLD",
        "NEEDS_APPROVAL",
        "NEEDS_YOU",
    }
)
FINISHED_STATES: frozenset[str] = frozenset(
    {"DONE", "ACCEPTED", "COMPLETED", "IDLE", "CANCELLED", "REJECTED", "ERROR"}
)

DEFAULT_THINKING_STALL_SECONDS: float = 120.0
DEFAULT_TOOL_STALL_SECONDS: float = 300.0


def _sanitize_value(value: Any, *, redacted_fields: frozenset[str]) -> Any:
    """Recursively strips sensitive keys so they never reach the browser DOM."""
    if isinstance(value, Mapping):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in redacted_fields:
                continue
            cleaned[str(key)] = _sanitize_value(item, redacted_fields=redacted_fields)
        return cleaned
    if isinstance(value, list):
        return [_sanitize_value(item, redacted_fields=redacted_fields) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_value(item, redacted_fields=redacted_fields) for item in value]
    return value


def redact_office_payload(
    payload: Mapping[str, Any],
    *,
    extra_redacted_fields: Iterable[str] = (),
) -> dict[str, Any]:
    """Return a deep-sanitized copy of an office payload for screen-share/kiosk mode."""
    fields = REDACTED_FIELD_NAMES | frozenset(f.lower() for f in extra_redacted_fields)
    sanitized = _sanitize_value(payload, redacted_fields=fields)
    if not isinstance(sanitized, dict):
        sanitized = {}
    sanitized["presentation_mode"] = "private"
    sanitized["redacted"] = True
    sanitized["read_only_presentation"] = True
    sanitized["authority_mode"] = "READ_ONLY_PRESENTATION_NO_GRANT"
    sanitized.setdefault("spend_allowed", False)
    sanitized.setdefault("external_egress", False)
    return sanitized


def _parse_timestamp_seconds(raw: Any) -> float | None:
    """Parse Unix epoch (int/float) or ISO-8601 UTC timestamp string into epoch seconds."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        # Handle millisecond epochs gracefully if > 1e12.
        return float(raw) / 1000.0 if raw > 1e12 else float(raw)
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            return None
    return None


def _extract_agent_state(item: Mapping[str, Any]) -> str:
    for key in ("status", "state", "runtime_state", "lifecycle"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip().upper()
    return "IDLE"


def _extract_last_activity_ts(item: Mapping[str, Any]) -> float | None:
    for key in ("last_event_ts", "last_activity_at", "updated_at", "started_at"):
        ts = _parse_timestamp_seconds(item.get(key))
        if ts is not None:
            return ts
    return None


def _triage_bucket(state: str, *, no_progress: bool) -> str:
    if state in NEEDS_YOU_STATES or no_progress:
        return "needs_you"
    if state in ACTIVE_THINKING_STATES or state in ACTIVE_TOOL_STATES:
        return "working"
    return "finished"


def annotate_no_progress(
    payload: Mapping[str, Any],
    *,
    now_ts: float | None = None,
    thinking_threshold_s: float = DEFAULT_THINKING_STALL_SECONDS,
    tool_threshold_s: float = DEFAULT_TOOL_STALL_SECONDS,
) -> dict[str, Any]:
    """Annotate active agent/session entries with non-mutating stall diagnostics
    and an action-first triage summary (`needs_you` -> `working` -> `finished`).

    Does not mutate Kernel acceptance or lifecycle fields (RES-01).
    """
    now = time.time() if now_ts is None else float(now_ts)
    result = copy.deepcopy(dict(payload))

    counts = {
        "needs_you": 0,
        "working": 0,
        "stalled": 0,
        "finished": 0,
    }
    bucket_rank = {"needs_you": 0, "working": 1, "finished": 2}

    def _inspect_collection(items: list[Any]) -> None:
        sortable = True
        for entry in items:
            if not isinstance(entry, dict):
                sortable = False
                continue
            state = _extract_agent_state(entry)
            last_ts = _extract_last_activity_ts(entry)
            elapsed_s = max(0.0, now - last_ts) if last_ts is not None else 0.0

            no_progress = False
            stall_reason: str | None = None

            if state in ACTIVE_THINKING_STATES and last_ts is not None:
                if elapsed_s >= thinking_threshold_s:
                    no_progress = True
                    stall_reason = "THINKING_SILENT_TIMEOUT"
            elif state in ACTIVE_TOOL_STATES and last_ts is not None:
                if elapsed_s >= tool_threshold_s:
                    no_progress = True
                    stall_reason = "TOOL_EXECUTION_TIMEOUT"

            bucket = _triage_bucket(state, no_progress=no_progress)
            entry["no_progress"] = no_progress
            entry["stalled_seconds"] = round(elapsed_s, 1) if no_progress else 0.0
            entry["stall_reason"] = stall_reason
            entry["triage_bucket"] = bucket

            counts[bucket] += 1
            if no_progress:
                counts["stalled"] += 1

        if sortable:
            items.sort(
                key=lambda x: (
                    bucket_rank.get(str(x.get("triage_bucket", "finished")), 2),
                    0 if x.get("no_progress") else 1,
                    str(x.get("agent_instance_id") or x.get("id") or ""),
                )
            )

    for collection_key in ("agents", "sessions", "placements", "runs"):
        val = result.get(collection_key)
        if isinstance(val, list):
            _inspect_collection(val)

    result["triage_summary"] = {
        "needs_you_count": counts["needs_you"],
        "working_count": counts["working"],
        "stalled_count": counts["stalled"],
        "finished_count": counts["finished"],
        "thinking_threshold_seconds": thinking_threshold_s,
        "tool_threshold_seconds": tool_threshold_s,
    }
    return result


def prepare_office_response(
    payload: Mapping[str, Any],
    *,
    redacted: bool = False,
    now_ts: float | None = None,
    thinking_threshold_s: float = DEFAULT_THINKING_STALL_SECONDS,
    tool_threshold_s: float = DEFAULT_TOOL_STALL_SECONDS,
) -> dict[str, Any]:
    """Pipeline helper: annotate stall/triage metadata, then redact if requested."""
    enriched = annotate_no_progress(
        payload,
        now_ts=now_ts,
        thinking_threshold_s=thinking_threshold_s,
        tool_threshold_s=tool_threshold_s,
    )
    if redacted:
        return redact_office_payload(enriched)
    enriched["presentation_mode"] = "standard"
    enriched["redacted"] = False
    return enriched


def format_sse_event(
    *,
    event: str,
    data: Mapping[str, Any],
    event_id: int | str | None = None,
    retry_ms: int | None = None,
) -> str:
    """Format a single standards-compliant Server-Sent Events frame."""
    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    if retry_ms is not None and retry_ms > 0:
        lines.append(f"retry: {int(retry_ms)}")
    lines.append(f"event: {event}")
    serialized = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    lines.append(f"data: {serialized}")
    return "\n".join(lines) + "\n\n"


def format_sse_keepalive() -> str:
    """SSE comment line to keep proxy/browser connections alive."""
    return ": keepalive\n\n"


def _extract_seq(snapshot: Mapping[str, Any], fallback: int) -> int:
    for key in ("seq", "latest_seq", "outbox_seq", "cursor"):
        val = snapshot.get(key)
        if isinstance(val, int) and val >= 0:
            return val
    return fallback


async def iter_office_sse_events(
    *,
    fetch_projection: Callable[[int], Mapping[str, Any]],
    fetch_resync: Callable[[], Mapping[str, Any]],
    get_outbox_len: Callable[[], int],
    is_disconnected: Callable[[], Any],
    since_seq: int = 0,
    redacted: bool = False,
    poll_interval_s: float = 1.0,
    heartbeat_interval_s: float = 15.0,
    thinking_threshold_s: float = DEFAULT_THINKING_STALL_SECONDS,
    tool_threshold_s: float = DEFAULT_TOOL_STALL_SECONDS,
    max_events: int | None = None,
) -> AsyncIterator[str]:
    """Read-only SSE generator for `/api/v1/office/stream`.

    Emits:
    - Initial `resync` frame when `since_seq == 0` or `since_seq > outbox_len`.
    - `projection` frames only when `outbox_len` advances.
    - `: keepalive` comments on idle intervals.
    """
    emitted = 0
    last_seq = max(0, int(since_seq))
    current_len = max(0, int(get_outbox_len()))

    if last_seq == 0 or last_seq > current_len:
        raw = fetch_resync()
        event_name = "resync"
    else:
        raw = fetch_projection(last_seq)
        event_name = "projection"

    prepared = prepare_office_response(
        raw,
        redacted=redacted,
        thinking_threshold_s=thinking_threshold_s,
        tool_threshold_s=tool_threshold_s,
    )
    last_seq = _extract_seq(prepared, current_len)
    yield format_sse_event(
        event=event_name,
        data=prepared,
        event_id=last_seq,
        retry_ms=3000,
    )
    emitted += 1
    if max_events is not None and emitted >= max_events:
        return

    last_emit_mono = time.monotonic()

    while True:
        disconnected = is_disconnected()
        if asyncio.iscoroutine(disconnected):
            disconnected = await disconnected
        if disconnected:
            return

        await asyncio.sleep(poll_interval_s)

        now_len = max(0, int(get_outbox_len()))
        if now_len < last_seq:
            # Outbox compacted/reset -> force resync.
            raw = fetch_resync()
            prepared = prepare_office_response(
                raw,
                redacted=redacted,
                thinking_threshold_s=thinking_threshold_s,
                tool_threshold_s=tool_threshold_s,
            )
            last_seq = _extract_seq(prepared, now_len)
            yield format_sse_event(event="resync", data=prepared, event_id=last_seq)
            emitted += 1
            last_emit_mono = time.monotonic()
        elif now_len > last_seq:
            raw = fetch_projection(last_seq)
            prepared = prepare_office_response(
                raw,
                redacted=redacted,
                thinking_threshold_s=thinking_threshold_s,
                tool_threshold_s=tool_threshold_s,
            )
            last_seq = _extract_seq(prepared, now_len)
            yield format_sse_event(event="projection", data=prepared, event_id=last_seq)
            emitted += 1
            last_emit_mono = time.monotonic()
        elif (time.monotonic() - last_emit_mono) >= heartbeat_interval_s:
            yield format_sse_keepalive()
            emitted += 1
            last_emit_mono = time.monotonic()

        if max_events is not None and emitted >= max_events:
            return
