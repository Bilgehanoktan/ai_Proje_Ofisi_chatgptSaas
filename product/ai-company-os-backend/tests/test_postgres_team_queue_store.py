"""Tests for dedicated RLS-protected PostgreSQL team queue store and step append isolation."""
from __future__ import annotations

import json
import unittest

from app.engines.office_engine.postgres_team_queue_store import (
    TEAM_QUEUE_DDL,
    PostgresTeamQueueStore,
)


class _FakePsycopgCursor:
    __module__ = "psycopg.cursor"

    def __init__(self, *, regclass_ok: bool = True) -> None:
        self.regclass_ok = regclass_ok
        self.calls: list[tuple[str, tuple | None]] = []
        self._next_row: tuple | None = None
        self._next_rows: list[tuple] = []

    def execute(self, sql: str, params=None) -> None:
        self.calls.append((sql, params))
        if "to_regclass" in sql:
            self._next_row = ("company_team_queue_jobs",) if self.regclass_ok else (None,)
        elif "COALESCE(MAX(step_index), -1)" in sql:
            self._next_row = (0,)
        elif "FROM company_team_queue_jobs" in sql:
            self._next_rows = [
                (
                    "job-1", "human-ceo-h01", "267 ajan hedefi", "READY", 2, "auto",
                    {"label": "Auto", "fast": "qwen2.5-coder:3b", "expert": "qwen2.5-coder:7b"},
                    {"custom_task_specs": []}, None, [], {"qwen2.5-coder:3b": 1}, [],
                    150, 120000, 1, 5, None, None, 1700000000000,
                )
            ]
        elif "FROM company_team_queue_steps" in sql:
            self._next_rows = [
                (0, {"task_id": "t1_ai_ceo_plan", "output_text": "Plan", "result_digest": "sha256:a"}, {"wave": 1})
            ]
        else:
            self._next_row = None
            self._next_rows = []

    def fetchone(self):
        return self._next_row

    def fetchall(self):
        return self._next_rows


class PostgresTeamQueueStoreTests(unittest.TestCase):
    def test_01_ddl_enforces_rls_and_project_scope(self) -> None:
        for table in ("company_team_queue_jobs", "company_team_queue_steps", "company_team_queue_events"):
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {table}", TEAM_QUEUE_DDL)
            self.assertIn(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY", TEAM_QUEUE_DDL)
            self.assertIn(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY", TEAM_QUEUE_DDL)
            self.assertIn(f"CREATE POLICY company_scope ON {table}", TEAM_QUEUE_DDL)

    def test_02_has_tables_skips_mock_cursors_and_detects_psycopg(self) -> None:
        from unittest.mock import MagicMock

        mock_cur = MagicMock()
        self.assertFalse(PostgresTeamQueueStore.has_tables(mock_cur))
        mock_cur.execute.assert_not_called()

        pg_cur = _FakePsycopgCursor(regclass_ok=True)
        self.assertTrue(PostgresTeamQueueStore.has_tables(pg_cur))
        pg_missing = _FakePsycopgCursor(regclass_ok=False)
        self.assertFalse(PostgresTeamQueueStore.has_tables(pg_missing))

    def test_03_load_jobs_hydrates_only_target_job_steps_and_save_appends_new_step(self) -> None:
        cur = _FakePsycopgCursor()
        key = ("ten_a", "cmp_a", "DEV", "local-ceo-company")

        # Without target job id, steps query is skipped (low memory footprint)
        jobs_light = PostgresTeamQueueStore.load_jobs(cur, key)
        self.assertEqual(len(jobs_light), 1)
        self.assertEqual(jobs_light[0]["records"], [])
        self.assertFalse(any("FROM company_team_queue_steps" in sql for sql, _ in cur.calls))

        # With target job id, only that job's steps load
        jobs_full = PostgresTeamQueueStore.load_jobs(cur, key, include_steps_for_job_id="job-1")
        self.assertEqual(len(jobs_full[0]["records"]), 1)
        self.assertEqual(jobs_full[0]["records"][0]["task_id"], "t1_ai_ceo_plan")

        # Save with step 0 already committed -> appends only step_index 1
        cur.calls.clear()
        job = dict(
            jobs_full[0],
            done=2,
            version=3,
            records=[
                {"task_id": "t1_ai_ceo_plan", "output_text": "Plan"},
                {"task_id": "t2_lead_eng_1", "output_text": "Lead output", "input_tokens": 50, "output_tokens": 40},
            ],
            waves=[{"wave": 1}, {"wave": 2}],
        )
        PostgresTeamQueueStore.save_jobs(cur, key, [job], actor="human-ceo-h01", route="/api/v1/ceo/ai-ceo/queue/dispatch")
        step_inserts = [p for sql, p in cur.calls if "INSERT INTO company_team_queue_steps" in sql]
        self.assertEqual(len(step_inserts), 1)
        self.assertEqual(step_inserts[0][5], 1)
        self.assertEqual(step_inserts[0][6], "t2_lead_eng_1")
        self.assertTrue(any("INSERT INTO company_team_queue_events" in sql for sql, _ in cur.calls))

    def test_05_pending_collaboration_events_persist_and_reload(self) -> None:
        cur = _FakePsycopgCursor()
        key = ("ten_a", "cmp_a", "DEV", "local-ceo-company")
        job = {
            "id": "job-ev",
            "owner": "human-ceo-h01",
            "goal": "8-verb event test",
            "state": "READY",
            "version": 1,
            "profile": "auto",
            "pinned": {},
            "requests": [],
            "models": {},
            "spent": 0,
            "budget": 40000,
            "done": 0,
            "total": 4,
            "created": 1700000000000,
            "_pending_events": [
                {"verb": "DELEGATE", "actor": "human-ceo-h01", "source": "ai_ceo", "target": "engineering"},
                {"verb": "REVIEW", "actor": "agent-1", "source": "engineering", "target": "research"},
            ],
        }
        PostgresTeamQueueStore.save_jobs(cur, key, [job], actor="human-ceo-h01", route="/dispatch")
        self.assertNotIn("_pending_events", job)
        ev_inserts = [p for sql, p in cur.calls if "INSERT INTO company_team_queue_events" in sql]
        self.assertEqual(len(ev_inserts), 3)
        self.assertEqual(ev_inserts[0][5], "DELEGATE")
        self.assertEqual(ev_inserts[1][5], "REVIEW")

    def test_04_snapshot_omit_team_queue_keeps_company_world_compact(self) -> None:
        from app.api.company_session import restore, snapshot
        from app.core.transaction.postgres_t03_workitem_store import T03Scope

        scope = T03Scope("ten_a", "cmp_a", "DEV")
        ceo = restore(None, scope)
        ceo.world.team_queue.append({"id": "job-big", "records": [{"output_text": "x" * 5000}]})
        raw_full = json.loads(snapshot(ceo))
        raw_compact = json.loads(snapshot(ceo, omit_team_queue=True))
        self.assertEqual(len(raw_full["world"]["team_queue"]), 1)
        self.assertEqual(raw_compact["world"]["team_queue"], [])


if __name__ == "__main__":
    unittest.main()
