"""Unit tests for PR-1: office_presentation_stream (redacted mode, NO_PROGRESS, SSE)."""
from __future__ import annotations

import asyncio
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from app.engines.office_engine.office_presentation_stream import (
        annotate_no_progress,
        format_sse_event,
        iter_office_sse_events,
        prepare_office_response,
        redact_office_payload,
    )
except ImportError:
    from office_presentation_stream import (
        annotate_no_progress,
        format_sse_event,
        iter_office_sse_events,
        prepare_office_response,
        redact_office_payload,
    )


class TestOfficePresentationStreamPR1(unittest.TestCase):
    def test_01_server_side_redaction_strips_sensitive_nested_fields(self) -> None:
        raw = {
            "seq": 12,
            "floor_id": "floor-1",
            "spend_allowed": False,
            "external_egress": False,
            "agents": [
                {
                    "agent_instance_id": "eng-01",
                    "department_id": "engineering",
                    "role": "Backend Engineer",
                    "status": "RUNNING",
                    "prompt": "Müşteri X gizli sözleşmesini analiz et",
                    "reply": "Sözleşme tutarı 450.000 TL",
                    "customer_name": "Acme Corp",
                    "rag_context": [{"document_text": "Gizli bilanço satırı"}],
                    "nested": {"user_request": "Gizli direktif", "safe_code": "OK"},
                }
            ],
        }

        redacted = redact_office_payload(raw)
        dumped = json.dumps(redacted, ensure_ascii=False)

        self.assertEqual(redacted["presentation_mode"], "private")
        self.assertTrue(redacted["redacted"])
        self.assertTrue(redacted["read_only_presentation"])
        self.assertEqual(redacted["authority_mode"], "READ_ONLY_PRESENTATION_NO_GRANT")

        # Sensitive values must never appear anywhere in the serialized payload.
        for forbidden in ("Müşteri X", "450.000", "Acme Corp", "Gizli bilanço", "Gizli direktif"):
            self.assertNotIn(forbidden, dumped)

        # Structural operational metadata must remain intact.
        agent = redacted["agents"][0]
        self.assertEqual(agent["agent_instance_id"], "eng-01")
        self.assertEqual(agent["department_id"], "engineering")
        self.assertEqual(agent["status"], "RUNNING")
        self.assertEqual(agent["nested"]["safe_code"], "OK")

    def test_02_no_progress_thresholds_and_action_first_sorting(self) -> None:
        now = 1_700_000_500.0
        payload = {
            "agents": [
                {
                    "agent_instance_id": "a-done",
                    "status": "ACCEPTED",
                    "last_event_ts": now - 9999,
                },
                {
                    "agent_instance_id": "a-working-ok",
                    "status": "RUNNING",
                    "last_event_ts": now - 45,
                },
                {
                    "agent_instance_id": "a-thinking-stalled",
                    "status": "THINKING",
                    "last_event_ts": now - 150,  # >= 120s -> stalled
                },
                {
                    "agent_instance_id": "a-tool-stalled",
                    "status": "RUNNING",
                    "last_event_ts": now - 350,  # >= 300s -> stalled
                },
                {
                    "agent_instance_id": "a-approval",
                    "status": "OWNER_PENDING_HOLD",
                    "last_event_ts": now - 10,
                },
            ]
        }

        annotated = annotate_no_progress(
            payload,
            now_ts=now,
            thinking_threshold_s=120.0,
            tool_threshold_s=300.0,
        )
        by_id = {a["agent_instance_id"]: a for a in annotated["agents"]}

        # RES-01: ACCEPTED must never be falsely flagged as stalled or mutated.
        self.assertEqual(by_id["a-done"]["status"], "ACCEPTED")
        self.assertFalse(by_id["a-done"]["no_progress"])
        self.assertEqual(by_id["a-done"]["triage_bucket"], "finished")

        # Thinking silent >= 120s -> THINKING_SILENT_TIMEOUT
        self.assertTrue(by_id["a-thinking-stalled"]["no_progress"])
        self.assertEqual(by_id["a-thinking-stalled"]["stall_reason"], "THINKING_SILENT_TIMEOUT")
        self.assertEqual(by_id["a-thinking-stalled"]["triage_bucket"], "needs_you")

        # Tool running >= 300s -> TOOL_EXECUTION_TIMEOUT
        self.assertTrue(by_id["a-tool-stalled"]["no_progress"])
        self.assertEqual(by_id["a-tool-stalled"]["stall_reason"], "TOOL_EXECUTION_TIMEOUT")

        # Active healthy run is not stalled
        self.assertFalse(by_id["a-working-ok"]["no_progress"])
        self.assertEqual(by_id["a-working-ok"]["triage_bucket"], "working")

        # Action-first sorting: needs_you (3) -> working (1) -> finished (1)
        buckets = [a["triage_bucket"] for a in annotated["agents"]]
        self.assertEqual(buckets, ["needs_you", "needs_you", "needs_you", "working", "finished"])

        summary = annotated["triage_summary"]
        self.assertEqual(summary["needs_you_count"], 3)
        self.assertEqual(summary["stalled_count"], 2)
        self.assertEqual(summary["working_count"], 1)
        self.assertEqual(summary["finished_count"], 1)

    def test_03_iso_timestamp_parsing_and_pipeline_helper(self) -> None:
        payload = {
            "agents": [
                {
                    "agent_instance_id": "iso-01",
                    "status": "THINKING",
                    "updated_at": "2026-12-27T17:00:00Z",
                    "prompt": "Gizli metin",
                }
            ]
        }
        # 2026-12-27T17:03:00Z = 180s later
        out = prepare_office_response(
            payload,
            redacted=True,
            now_ts=1798390980.0,
            thinking_threshold_s=120.0,
        )
        self.assertTrue(out["redacted"])
        self.assertNotIn("prompt", out["agents"][0])
        self.assertTrue(out["agents"][0]["no_progress"])

    def test_04_sse_stream_initial_resync_delta_and_redaction(self) -> None:
        state = {"len": 2}

        def fetch_resync() -> dict:
            return {
                "seq": state["len"],
                "agents": [
                    {"agent_instance_id": "a1", "status": "RUNNING", "prompt": "SECRET_1"}
                ],
            }

        def fetch_projection(since: int) -> dict:
            return {
                "seq": state["len"],
                "since": since,
                "agents": [
                    {"agent_instance_id": "a1", "status": "DONE", "reply": "SECRET_2"}
                ],
            }

        calls = {"n": 0}

        def get_len() -> int:
            calls["n"] += 1
            if calls["n"] >= 2:
                state["len"] = 3
            return state["len"]

        async def _collect() -> list[str]:
            frames: list[str] = []
            async for frame in iter_office_sse_events(
                fetch_projection=fetch_projection,
                fetch_resync=fetch_resync,
                get_outbox_len=get_len,
                is_disconnected=lambda: False,
                since_seq=0,
                redacted=True,
                poll_interval_s=0.01,
                heartbeat_interval_s=10.0,
                max_events=2,
            ):
                frames.append(frame)
            return frames

        frames = asyncio.run(_collect())
        self.assertEqual(len(frames), 2)
        self.assertIn("event: resync\n", frames[0])
        self.assertIn("id: 2\n", frames[0])
        self.assertNotIn("SECRET_1", frames[0])

        self.assertIn("event: projection\n", frames[1])
        self.assertIn("id: 3\n", frames[1])
        self.assertNotIn("SECRET_2", frames[1])

    def test_05_sse_frame_formatting(self) -> None:
        frame = format_sse_event(event="projection", data={"ok": True}, event_id=7, retry_ms=3000)
        self.assertEqual(
            frame,
            'id: 7\nretry: 3000\nevent: projection\ndata: {"ok":true}\n\n',
        )


if __name__ == "__main__":
    unittest.main()
