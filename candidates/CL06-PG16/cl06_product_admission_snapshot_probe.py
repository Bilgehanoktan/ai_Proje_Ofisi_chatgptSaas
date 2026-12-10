"""Isolated DEV CL-06 product-path verification on real PG 16.16 + psycopg 3.3.2 / libpq 180007.

Executes the real product chain over two separate dedicated Unix-socket SCRAM connections:
  1) Write: app.core.transaction.postgres_admission_mapping.commit_scheduled_admission()
  2) Readback: app.core.event_store.postgres_snapshot.read_plan_snapshot()

Database name starts with 'aicos_d0_' as enforced by read_plan_snapshot().
Role is non-superuser, nobypassrls, SCRAM-SHA-256 authenticated over Unix domain socket only.
No secrets are logged or persisted. No migration, no protected COMMIT bypass, no PROD.
"""
from __future__ import annotations

from dataclasses import asdict, replace
import json
from pathlib import Path
import secrets
import subprocess
import sys

REPO = Path("/mnt/c/AIOS/ag-work-20261209")
BACKEND = REPO / "product/ai-company-os-backend"
sys.path.insert(0, str(REPO / "candidates/CL06-PG16"))
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))

import psycopg  # type: ignore[import-not-found]
import test_admission_mapping_0195 as admission
from app.core.agent_runtime.lifecycle import LeaseObservation, RunObservation, RunState, Scope
from app.core.development_review.research_slice import RESEARCH_REVISION
from app.core.event_store.company_coordination import Allocation, Member, Pool, SCOPE
from app.core.event_store.plan_history_review import RunHistoryPin
from app.core.event_store.postgres_snapshot import read_plan_snapshot
from app.core.orchestrator.engine import canonical_plan
from app.core.transaction.postgres_admission_mapping import ClaimSpec, commit_scheduled_admission
from app.core.transaction.postgres_lifecycle_mapping import AdmissionBinding
from canonical_pg16_runtime_connector import open_canonical_pg16
from psycopg_connection_factory import (
    CL06SocketConnectionSpec,
    PINNED_LIBPQ_VERSION,
    PINNED_PSYCOPG_VERSION,
    build_cl06_psycopg_connect_factory,
)

SQL_FILES = (
    "0192/candidate_event_outbox_fence.sql",
    "0193/candidate_run_head.sql",
    "0194/candidate_transition_roles.sql",
    "0195/candidate_admission_budget.sql",
    "0196L/candidate_lease_settlement.sql",
    "0203T/terminal_command_anchors.sql",
    "0204C/company_event_order.sql",
)


def main() -> int:
    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    dbname = "aicos_d0_cl06_product"
    role_name = "cl06_d0_product_rw"
    role_pw = secrets.token_hex(24)

    plan = json.loads((BACKEND / "fixtures/core.preview.json").read_text(encoding="utf-8"))["plan"]
    proj = canonical_plan(plan)
    assert proj["revision"] == RESEARCH_REVISION

    project_id = "demo-research-project"
    initials = tuple(
        RunObservation(
            Scope(*SCOPE, RESEARCH_REVISION, t, "demo-run-" + t, "demo-agent-" + t, "demo-principal-" + t),
            RunState.QUEUED,
            0,
            0,
        )
        for t in ("draft", "merge", "plan", "qa", "research")
    )
    before = next(r for r in initials if r.scope.task_id == "plan")
    lease = LeaseObservation(before.scope, "lease-plan", "grant-plan", 1, 0, 1, 2, 3, 20, 10)
    budget = admission.BUDGET
    spec = ClaimSpec(before, "admission-plan", lease, budget, 20, proj["digest"])
    intent = admission.intent_for(spec)
    binding = AdmissionBinding(spec, intent)
    members = tuple(
        Member(
            project_id,
            r.scope.plan_revision,
            r.scope.task_id,
            r.scope.run_id,
            r.scope.agent_instance_id,
            r.scope.principal_id,
            r.version,
        )
        for r in initials
    )
    pool = Pool(
        budget.budget_id,
        budget.currency,
        budget.limit_minor,
        budget.revision,
        budget.policy_epoch,
        budget.witness_epoch,
        budget.source_digest,
        (Allocation(project_id, budget.limit_minor),),
    )

    initial_pins = tuple(RunHistoryPin(r, None, ()) for r in initials)
    post_admission_pins = tuple(
        RunHistoryPin(r, binding if r.scope.task_id == "plan" else None, ()) for r in initials
    )

    try:
        with open_canonical_pg16() as pg:
            assert pg._base_abs is not None
            sock_dir = pg._base_abs / "sock"

            # Provision disposable aicos_d0_ database and restricted non-superuser SCRAM role
            pg.psql(f"CREATE DATABASE {dbname};")
            pg.psql(
                f"CREATE ROLE {role_name} LOGIN PASSWORD '{role_pw}' "
                f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
            )
            pg.psql(f"GRANT CONNECT ON DATABASE {dbname} TO {role_name};")

            # Load the 7 canonical D0 SQL candidate files into the disposable DB
            for rel in SQL_FILES:
                pg.psql_file(REPO / "database" / rel, dbname=dbname)

            pg.psql(f"GRANT USAGE ON SCHEMA t1_candidate TO {role_name};", dbname=dbname)
            pg.psql(
                f"GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA t1_candidate TO {role_name};",
                dbname=dbname,
            )

            # Seed initial fixture rows as superuser before product-path write
            setup_spec = CL06SocketConnectionSpec(
                socket_dir=sock_dir, port=pg.port, dbname=dbname, user="postgres"
            )
            setup_conn = build_cl06_psycopg_connect_factory(
                setup_spec, password_provider=lambda: pg.superuser_password
            )()
            try:
                with setup_conn.cursor() as cur:
                    for r in initials:
                        s = r.scope
                        cur.execute(
                            "INSERT INTO t1_candidate.run_heads VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (
                                *SCOPE,
                                s.plan_revision,
                                s.task_id,
                                s.run_id,
                                s.agent_instance_id,
                                s.principal_id,
                                r.state.value,
                                r.version,
                                r.attempt,
                            ),
                        )
                    cur.execute(
                        "INSERT INTO t1_candidate.sample_budgets VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            *SCOPE,
                            budget.budget_id,
                            budget.revision,
                            budget.currency,
                            budget.limit_minor,
                            budget.outstanding_minor,
                            budget.recognized_cost_minor,
                            budget.unknown_cost,
                            budget.policy_epoch,
                            budget.witness_epoch,
                            budget.source_digest,
                        ),
                    )
                    for m in members:
                        cur.execute(
                            "INSERT INTO t1_candidate.company_run_membership VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (*SCOPE, *m.row()),
                        )
                    cur.execute(
                        "INSERT INTO t1_candidate.company_stream_heads VALUES (%s,%s,%s,0)",
                        SCOPE,
                    )
                setup_conn.commit()
            finally:
                setup_conn.close()

            # Build real pinned psycopg 3.3.2 / libpq 180007 factory for restricted SCRAM role
            prod_spec = CL06SocketConnectionSpec(
                socket_dir=sock_dir, port=pg.port, dbname=dbname, user=role_name
            )
            base_connect = build_cl06_psycopg_connect_factory(
                prod_spec, password_provider=lambda: role_pw
            )

            observed_pids: list[int] = []

            def tracked_connect():
                conn = base_connect()
                observed_pids.append(conn.info.backend_pid)
                return conn

            # 1) Product WRITE path: commit_scheduled_admission()
            receipt = commit_scheduled_admission(
                connect=tracked_connect,
                plan=plan,
                spec=spec,
                intent=intent,
                clock=lambda: admission.CLOCK,
                members=members,
                pool=pool,
                history=(),
                history_pins=initial_pins,
            )

            # 2) Product READBACK path on SEPARATE fresh connection: read_plan_snapshot()
            snapshot = read_plan_snapshot(
                tracked_connect,
                plan,
                RESEARCH_REVISION,
                post_admission_pins,
            )

            distinct_conns = len(observed_pids) == 2 and observed_pids[0] != observed_pids[1]
            plan_task = next((t for t in snapshot.tasks if t.task_id == "plan"), None)
            plan_task_dict = asdict(plan_task) if plan_task is not None else None
            result = {
                "status": "PASS"
                if (
                    distinct_conns
                    and snapshot.structural_match is True
                    and snapshot.plan_revision == RESEARCH_REVISION
                    and snapshot.dispatch_allowed is False
                    and snapshot.release_ready is False
                    and plan_task is not None
                    and receipt.transaction_ref is not None
                )
                else "FAIL",
                "driver": {
                    "psycopg_version": psycopg.__version__,
                    "pinned_psycopg_version": PINNED_PSYCOPG_VERSION,
                    "libpq_version": psycopg.pq.version(),
                    "pinned_libpq_version": PINNED_LIBPQ_VERSION,
                },
                "database": dbname,
                "role": role_name,
                "write_backend_pid": observed_pids[0] if len(observed_pids) >= 1 else None,
                "readback_backend_pid": observed_pids[1] if len(observed_pids) >= 2 else None,
                "distinct_connections_verified": distinct_conns,
                "commit_scheduled_admission_receipt": asdict(receipt),
                "read_plan_snapshot_result": {
                    "reason": snapshot.reason,
                    "structural_match": snapshot.structural_match,
                    "plan_revision": snapshot.plan_revision,
                    "event_count": snapshot.event_count,
                    "dispatch_allowed": snapshot.dispatch_allowed,
                    "release_ready": snapshot.release_ready,
                    "root_plan_task": plan_task_dict,
                },
                "credential_persisted": False,
            }
    finally:
        role_pw = ""

    print(json.dumps(result, indent=2, default=str))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
