"""Dedicated RLS-protected PostgreSQL storage for persistent AI CEO team queue jobs and steps.

Prevents `company_world.state` JSONB bloat and memory pressure during 267-role relays by storing
queue jobs in `company_team_queue_jobs`, append-only step outputs in `company_team_queue_steps`,
and queue lifecycle audit events in `company_team_queue_events` within the existing T02/T03
`company_session` transaction and RLS scope.
"""
from __future__ import annotations

import json
from typing import Any

TEAM_QUEUE_DDL = """
CREATE TABLE IF NOT EXISTS company_team_queue_jobs (
    tenant_id text NOT NULL,
    company_id text NOT NULL,
    environment_id text NOT NULL,
    project_id text NOT NULL,
    job_id text NOT NULL,
    owner_principal_id text NOT NULL,
    goal text NOT NULL,
    state text NOT NULL,
    version integer NOT NULL DEFAULT 1,
    profile_id text NOT NULL,
    pinned_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    plan_json jsonb,
    snapshot_json jsonb,
    requests_json jsonb NOT NULL DEFAULT '[]'::jsonb,
    models_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    portals_json jsonb NOT NULL DEFAULT '[]'::jsonb,
    spent_micro_usd bigint NOT NULL DEFAULT 0,
    budget_micro_usd bigint NOT NULL DEFAULT 0,
    done_steps integer NOT NULL DEFAULT 0,
    total_steps integer NOT NULL DEFAULT 0,
    issue text,
    decision_id text,
    created_at_ms bigint NOT NULL DEFAULT 0,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, job_id)
);
ALTER TABLE company_team_queue_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_team_queue_jobs FORCE ROW LEVEL SECURITY;
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'company_team_queue_jobs' AND policyname = 'company_scope'
    ) THEN
        CREATE POLICY company_scope ON company_team_queue_jobs USING (
            tenant_id = current_setting('app.tenant_id', true)
            AND company_id = current_setting('app.company_id', true)
            AND environment_id = current_setting('app.environment_id', true)
            AND project_id = current_setting('app.project_id', true)
        );
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS company_team_queue_steps (
    tenant_id text NOT NULL,
    company_id text NOT NULL,
    environment_id text NOT NULL,
    project_id text NOT NULL,
    job_id text NOT NULL,
    step_index integer NOT NULL,
    task_id text NOT NULL,
    run_id text NOT NULL,
    agent_instance_id text NOT NULL,
    department_id text NOT NULL,
    stage_kind text NOT NULL,
    model_name text NOT NULL,
    output_text text NOT NULL DEFAULT '',
    provenance_digest text NOT NULL DEFAULT '',
    result_digest text NOT NULL DEFAULT '',
    dispatch_receipt text NOT NULL DEFAULT '',
    input_tokens integer NOT NULL DEFAULT 0,
    output_tokens integer NOT NULL DEFAULT 0,
    estimated_cost_micro_usd bigint NOT NULL DEFAULT 0,
    record_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    wave_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, job_id, step_index),
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, job_id)
        REFERENCES company_team_queue_jobs(tenant_id, company_id, environment_id, project_id, job_id)
        ON DELETE CASCADE
);
ALTER TABLE company_team_queue_steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_team_queue_steps FORCE ROW LEVEL SECURITY;
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'company_team_queue_steps' AND policyname = 'company_scope'
    ) THEN
        CREATE POLICY company_scope ON company_team_queue_steps USING (
            tenant_id = current_setting('app.tenant_id', true)
            AND company_id = current_setting('app.company_id', true)
            AND environment_id = current_setting('app.environment_id', true)
            AND project_id = current_setting('app.project_id', true)
        );
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS company_team_queue_events (
    tenant_id text NOT NULL,
    company_id text NOT NULL,
    environment_id text NOT NULL,
    project_id text NOT NULL,
    job_id text NOT NULL,
    event_seq bigserial,
    event_kind text NOT NULL,
    actor_principal_id text NOT NULL,
    payload_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id, job_id, event_seq),
    FOREIGN KEY (tenant_id, company_id, environment_id, project_id, job_id)
        REFERENCES company_team_queue_jobs(tenant_id, company_id, environment_id, project_id, job_id)
        ON DELETE CASCADE
);
ALTER TABLE company_team_queue_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_team_queue_events FORCE ROW LEVEL SECURITY;
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'company_team_queue_events' AND policyname = 'company_scope'
    ) THEN
        CREATE POLICY company_scope ON company_team_queue_events USING (
            tenant_id = current_setting('app.tenant_id', true)
            AND company_id = current_setting('app.company_id', true)
            AND environment_id = current_setting('app.environment_id', true)
            AND project_id = current_setting('app.project_id', true)
        );
    END IF;
END $$;
"""

TERMINAL_STATES = frozenset({"COMPLETED", "CANCELLED", "REVISION_REQUIRED"})
MAX_HISTORY_ROWS = 40
COLLABORATION_EVENT_KINDS = frozenset({
    "DELEGATE",
    "HANDOFF",
    "REQUEST_SUPPORT",
    "DISCUSS",
    "REVIEW",
    "CHALLENGE",
    "ESCALATE",
    "RESUME",
})


def _json_or_none(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, allow_nan=False)


def _decode_json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, str):
        return json.loads(value)
    return value


class PostgresTeamQueueStore:
    """Cursor-scoped PostgreSQL store for durable team queue jobs and append-only steps."""

    @staticmethod
    def has_tables(cur: Any) -> bool:
        """Detect live psycopg connection with queue tables without touching unit-test MagicMocks."""
        if not type(cur).__module__.startswith("psycopg"):
            return False
        cur.execute("SELECT to_regclass('public.company_team_queue_jobs')")
        row = cur.fetchone()
        return bool(row and row[0])

    @staticmethod
    def load_jobs(
        cur: Any,
        key: tuple[str, str, str, str],
        *,
        include_steps_for_job_id: str | None = None,
    ) -> list[dict[str, Any]]:
        cur.execute(
            """SELECT job_id, owner_principal_id, goal, state, version, profile_id,
                      pinned_json, plan_json, snapshot_json, requests_json, models_json,
                      portals_json, spent_micro_usd, budget_micro_usd, done_steps, total_steps,
                      issue, decision_id, created_at_ms
               FROM company_team_queue_jobs
               WHERE (tenant_id, company_id, environment_id, project_id) = (%s, %s, %s, %s)
               ORDER BY created_at_ms ASC, job_id ASC""",
            key,
        )
        rows = cur.fetchall() or []
        steps_by_job: dict[str, tuple[list[dict[str, Any]], list[dict[str, Any]]]] = {}
        if include_steps_for_job_id:
            cur.execute(
                """SELECT step_index, record_json, wave_json
                   FROM company_team_queue_steps
                   WHERE (tenant_id, company_id, environment_id, project_id, job_id) = (%s, %s, %s, %s, %s)
                   ORDER BY step_index ASC""",
                (*key, include_steps_for_job_id),
            )
            recs: list[dict[str, Any]] = []
            waves: list[dict[str, Any]] = []
            for _idx, rec_raw, wave_raw in cur.fetchall() or []:
                recs.append(_decode_json(rec_raw, {}))
                waves.append(_decode_json(wave_raw, {}))
            steps_by_job[include_steps_for_job_id] = (recs, waves)

        jobs: list[dict[str, Any]] = []
        for row in rows:
            (
                job_id, owner, goal, state, version, profile_id,
                pinned_raw, plan_raw, snap_raw, reqs_raw, models_raw,
                portals_raw, spent, budget, done, total,
                issue, decision_id, created_ms,
            ) = row
            recs, waves = steps_by_job.get(job_id, ([], []))
            job: dict[str, Any] = {
                "id": job_id,
                "owner": owner,
                "goal": goal,
                "state": state,
                "version": int(version),
                "profile": profile_id,
                "pinned": _decode_json(pinned_raw, {}),
                "requests": _decode_json(reqs_raw, []),
                "models": _decode_json(models_raw, {}),
                "spent": int(spent),
                "budget": int(budget),
                "done": int(done),
                "total": int(total),
                "issue": issue,
                "decision_id": decision_id,
                "created": int(created_ms),
                "records": recs,
                "waves": waves,
            }
            if state not in TERMINAL_STATES:
                job["plan"] = _decode_json(plan_raw, None)
                job["snapshot"] = _decode_json(snap_raw, None)
                job["portals"] = _decode_json(portals_raw, [])
            job["collaboration_events"] = []
            jobs.append(job)
        if jobs:
            cur.execute(
                """SELECT job_id, event_kind, actor_principal_id, payload_json
                   FROM company_team_queue_events
                   WHERE (tenant_id, company_id, environment_id, project_id) = (%s, %s, %s, %s)
                   ORDER BY event_seq ASC""",
                key,
            )
            events_by_job: dict[str, list[dict[str, Any]]] = {}
            for ev_job_id, ev_kind, ev_actor, ev_payload_raw in cur.fetchall() or []:
                payload = _decode_json(ev_payload_raw, {})
                if not isinstance(payload, dict):
                    payload = {}
                verb = payload.get("verb") or ev_kind
                if verb not in COLLABORATION_EVENT_KINDS:
                    continue
                events_by_job.setdefault(ev_job_id, []).append({**payload, "verb": verb, "actor": payload.get("actor") or ev_actor})
            for job in jobs:
                job["collaboration_events"] = events_by_job.get(job["id"], [])[-40:]
        return jobs

    @staticmethod
    def save_jobs(
        cur: Any,
        key: tuple[str, str, str, str],
        jobs: list[dict[str, Any]],
        *,
        actor: str = "",
        route: str = "",
    ) -> None:
        for job in jobs:
            is_terminal = job.get("state") in TERMINAL_STATES
            plan_json = None if is_terminal else _json_or_none(job.get("plan"))
            snap_json = None if is_terminal else _json_or_none(job.get("snapshot"))
            portals_json = "[]" if is_terminal else json.dumps(job.get("portals") or [], allow_nan=False)
            cur.execute(
                """INSERT INTO company_team_queue_jobs (
                       tenant_id, company_id, environment_id, project_id, job_id,
                       owner_principal_id, goal, state, version, profile_id,
                       pinned_json, plan_json, snapshot_json, requests_json, models_json,
                       portals_json, spent_micro_usd, budget_micro_usd, done_steps, total_steps,
                       issue, decision_id, created_at_ms, updated_at
                   ) VALUES (
                       %s, %s, %s, %s, %s,
                       %s, %s, %s, %s, %s,
                       %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb,
                       %s::jsonb, %s, %s, %s, %s,
                       %s, %s, %s, clock_timestamp()
                   )
                   ON CONFLICT (tenant_id, company_id, environment_id, project_id, job_id) DO UPDATE SET
                       state = EXCLUDED.state,
                       version = EXCLUDED.version,
                       plan_json = EXCLUDED.plan_json,
                       snapshot_json = EXCLUDED.snapshot_json,
                       requests_json = EXCLUDED.requests_json,
                       models_json = EXCLUDED.models_json,
                       portals_json = EXCLUDED.portals_json,
                       spent_micro_usd = EXCLUDED.spent_micro_usd,
                       budget_micro_usd = EXCLUDED.budget_micro_usd,
                       done_steps = EXCLUDED.done_steps,
                       total_steps = EXCLUDED.total_steps,
                       issue = EXCLUDED.issue,
                       decision_id = EXCLUDED.decision_id,
                       updated_at = clock_timestamp()""",
                (
                    *key,
                    job["id"],
                    job["owner"],
                    job["goal"],
                    job["state"],
                    int(job["version"]),
                    job["profile"],
                    json.dumps(job.get("pinned") or {}, allow_nan=False),
                    plan_json,
                    snap_json,
                    json.dumps(job.get("requests") or [], allow_nan=False),
                    json.dumps(job.get("models") or {}, allow_nan=False),
                    portals_json,
                    int(job.get("spent", 0)),
                    int(job.get("budget", 0)),
                    int(job.get("done", 0)),
                    int(job.get("total", 0)),
                    job.get("issue"),
                    job.get("decision_id"),
                    int(job.get("created", 0)),
                ),
            )

            records = job.get("records") or []
            waves = job.get("waves") or []
            if records and not is_terminal:
                cur.execute(
                    """SELECT COALESCE(MAX(step_index), -1)
                       FROM company_team_queue_steps
                       WHERE (tenant_id, company_id, environment_id, project_id, job_id) = (%s, %s, %s, %s, %s)""",
                    (*key, job["id"]),
                )
                row = cur.fetchone()
                max_idx = int(row[0]) if row and row[0] is not None else -1
                for idx in range(max_idx + 1, len(records)):
                    rec = records[idx]
                    wave = waves[idx] if idx < len(waves) else {}
                    cur.execute(
                        """INSERT INTO company_team_queue_steps (
                               tenant_id, company_id, environment_id, project_id, job_id, step_index,
                               task_id, run_id, agent_instance_id, department_id, stage_kind, model_name,
                               output_text, provenance_digest, result_digest, dispatch_receipt,
                               input_tokens, output_tokens, estimated_cost_micro_usd, record_json, wave_json
                           ) VALUES (
                               %s, %s, %s, %s, %s, %s,
                               %s, %s, %s, %s, %s, %s,
                               %s, %s, %s, %s,
                               %s, %s, %s, %s::jsonb, %s::jsonb
                           )
                           ON CONFLICT (tenant_id, company_id, environment_id, project_id, job_id, step_index) DO NOTHING""",
                        (
                            *key,
                            job["id"],
                            idx,
                            str(rec.get("task_id", "")),
                            str(rec.get("run_id", "")),
                            str(rec.get("agent_instance_id", "")),
                            str(rec.get("department_id", "")),
                            str(rec.get("stage_kind", "")),
                            str(rec.get("model_name", "")),
                            str(rec.get("output_text", "")),
                            str(rec.get("provenance_digest", "")),
                            str(rec.get("result_digest", "")),
                            str(rec.get("dispatch_receipt", "")),
                            int(rec.get("input_tokens", 0) or 0),
                            int(rec.get("output_tokens", 0) or 0),
                            int(rec.get("estimated_cost_micro_usd", 0) or 0),
                            json.dumps(rec, allow_nan=False),
                            json.dumps(wave, allow_nan=False),
                        ),
                    )
            if is_terminal:
                cur.execute(
                    """DELETE FROM company_team_queue_steps
                       WHERE (tenant_id, company_id, environment_id, project_id, job_id) = (%s, %s, %s, %s, %s)""",
                    (*key, job["id"]),
                )

            pending_events = job.pop("_pending_events", None) or []
            for ev in pending_events:
                if not isinstance(ev, dict) or not ev.get("verb"):
                    continue
                cur.execute(
                    """INSERT INTO company_team_queue_events (
                           tenant_id, company_id, environment_id, project_id, job_id,
                           event_kind, actor_principal_id, payload_json
                       ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)""",
                    (
                        *key,
                        job["id"],
                        str(ev["verb"]),
                        str(ev.get("actor") or actor or job.get("owner", "")),
                        json.dumps(ev, allow_nan=False),
                    ),
                )

            if actor or route:
                cur.execute(
                    """INSERT INTO company_team_queue_events (
                           tenant_id, company_id, environment_id, project_id, job_id,
                           event_kind, actor_principal_id, payload_json
                       ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)""",
                    (
                        *key,
                        job["id"],
                        str(job.get("state", "UPDATED")),
                        actor or str(job.get("owner", "")),
                        json.dumps({"route": route, "version": job.get("version"), "done": job.get("done")}, allow_nan=False),
                    ),
                )

        # Keep at most MAX_HISTORY_ROWS jobs per project by pruning oldest terminal jobs
        cur.execute(
            """DELETE FROM company_team_queue_jobs
               WHERE (tenant_id, company_id, environment_id, project_id, job_id) IN (
                   SELECT tenant_id, company_id, environment_id, project_id, job_id
                   FROM company_team_queue_jobs
                   WHERE (tenant_id, company_id, environment_id, project_id) = (%s, %s, %s, %s)
                     AND state IN ('COMPLETED', 'CANCELLED', 'REVISION_REQUIRED')
                   ORDER BY created_at_ms DESC, job_id DESC
                   OFFSET %s
               )""",
            (*key, MAX_HISTORY_ROWS),
        )
