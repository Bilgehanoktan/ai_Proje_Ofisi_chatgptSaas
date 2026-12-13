"""Opt-in canonical D0 probe adapted from PR61 0fb6292e, not an acceptance test.

Use a previously verified, running, disposable PG16.16 instance in a private
network/mount namespace. The owner provisions the seven original candidate SQL
files in an empty aicos_d0_* DB and a restricted SCRAM cl06_d0_* test role.
This script never starts PG, provisions roles, runs DDL, retries COMMIT, or
calls the protected transaction path. No runtime wiring or credentials stored.
The supplied lock hash and local isolation inputs must be owner-approved;
a matching candidate hash by itself does not establish approval/provenance.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

from psycopg_connection_factory import (
    CL06SocketConnectionSpec, PINNED_LIBPQ_VERSION, PINNED_PSYCOPG_VERSION,
    build_cl06_psycopg_connect_factory,
)

REPO = Path(__file__).resolve().parents[3]
BACKEND = REPO / "product/ai-company-os-backend"
OCI_SHA = "26f779c5f14daefe32b1bba52a7da9bd844f378491f76e1614a55190fc7a1665"
OCI_MANIFEST = "sha256:a83b371c10ea6aafaf247344cac7f404c5cf3bb6d0a46b4e53ac34c2f8ab1f7a"
SESSION_BLOB = "47c055710b751de376c34b4f66fc9162eacbe71d"
SQL_FILES = (
    "0192/candidate_event_outbox_fence.sql", "0193/candidate_run_head.sql",
    "0194/candidate_transition_roles.sql", "0195/candidate_admission_budget.sql",
    "0196L/candidate_lease_settlement.sql", "0203T/terminal_command_anchors.sql",
    "0204C/company_event_order.sql",
)


def require(condition, code):
    if not condition:
        raise ValueError(code)


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--isolated-dev", action="store_true", required=True)
    p.add_argument("--lock", type=Path, required=True)
    p.add_argument("--lock-sha256", required=True)
    p.add_argument("--isolation-root", type=Path, required=True)
    p.add_argument("--socket-dir", type=Path, required=True)
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--database", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--password-fd", type=int, help="Owner-custodied pipe FD; otherwise interactive hidden prompt")
    return p.parse_args()


def preflight(args):
    # No imports of product/driver or connections before explicit input validation.
    require(re.fullmatch(r"[0-9a-f]{64}", args.lock_sha256) is not None, "LOCK_HASH_FORMAT")
    raw = args.lock.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == args.lock_sha256, "LOCK_HASH_MISMATCH")
    lock = json.loads(raw)
    artifact = lock["raw_oci_artifact_delivery"]
    require(artifact["sha256"] == OCI_SHA and artifact["bytes"] == 163737600
            and artifact["rootfs_tree_sha256"] == "3cecf247ca9373ff608bf81eb76fbdfe663073cc45ea45dd58d39bda9b5d4c67",
            "OCI_ARTIFACT_MISMATCH")
    require(lock["oci_integrity"]["patched_manifest_digest"] == OCI_MANIFEST, "OCI_MANIFEST_MISMATCH")
    pg = lock["postgresql"]
    require(pg["version"] == "16.16-1.pgdg12+1" and pg["socket_only"] is True
            and pg["listen_addresses"] == "" and pg["runtime_uid"] == 999
            and pg["runtime_gid"] == 999 and pg["tcp_listeners_count"] == 0
            and pg["tcp6_listeners_count"] == 0, "PG_LOCK_PROFILE_MISMATCH")
    require(args.database.startswith("aicos_d0_") and args.role.startswith("cl06_d0_"), "NOT_D0_IDENTITY")
    require(args.isolation_root.is_absolute() and args.socket_dir.is_absolute(), "ABSOLUTE_PATH_REQUIRED")
    root = args.isolation_root.resolve(strict=True)
    sock = args.socket_dir.resolve(strict=True)
    require(root == args.isolation_root and sock == args.socket_dir and root != sock
            and sock.is_relative_to(root), "SOCKET_OUTSIDE_PRIVATE_ROOT")
    require(root.is_dir() and stat.S_IMODE(root.stat().st_mode) == 0o700, "ISOLATION_ROOT_NOT_PRIVATE")
    spec = CL06SocketConnectionSpec(sock, args.port, args.database, args.role)
    require(stat.S_ISSOCK((sock / f".s.PGSQL.{args.port}").lstat().st_mode), "NOT_UNIX_SOCKET")
    # Prevent libpq environmental/service overrides (especially PGHOSTADDR).
    require(not any(k.startswith("PG") for k in os.environ), "LIBPQ_ENV_OVERRIDE_PRESENT")
    session = (BACKEND / "app/core/transaction/postgres_session.py").read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(session)).encode() + b"\0" + session).hexdigest()
    require(blob == SESSION_BLOB, "CANONICAL_SESSION_BLOB_MISMATCH")
    return spec


def password_from_owner(fd):
    if fd is None:
        require(sys.stdin.isatty(), "PASSWORD_FD_OR_TTY_REQUIRED")
        return getpass.getpass("Disposable SCRAM password: ")
    require(fd >= 3 and stat.S_ISFIFO(os.fstat(fd).st_mode), "PASSWORD_FD_MUST_BE_PIPE")
    with os.fdopen(fd, "rb", closefd=True) as stream:
        raw = stream.read(1025)
    require(0 < len(raw) <= 1024, "INVALID_PASSWORD_LENGTH")
    return raw.decode("utf-8").rstrip("\n")


def seed_fixture(connect, spec, initials, members, budget, scope):
    """Seed only the empty preprovisioned fixture schema, using the test role."""
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), current_user, inet_server_addr(), "
                        "current_setting('server_version_num'), current_setting('listen_addresses'), "
                        "current_setting('password_encryption'), rolsuper, rolbypassrls, "
                        "rolcreatedb, rolcreaterole FROM pg_catalog.pg_roles WHERE rolname=current_user")
            require(cur.fetchone() == (spec.dbname, spec.user, None, "160016", "", "scram-sha-256",
                                       False, False, False, False), "PG_CONTEXT_HOLD")
            require(cur.fetchone() is None and conn.pgconn.used_password, "PASSWORD_AUTH_NOT_OBSERVED")
            # Actual SCRAM-only HBA and image/namespace provenance are owner preflight evidence.
            for table in ("run_heads", "sample_budgets", "company_run_membership", "company_stream_heads",
                          "events", "outbox", "fences", "company_event_order", "run_admissions",
                          "run_leases", "sample_reservations", "run_mutations", "run_audit",
                          "run_lease_renewals", "sample_settlements"):
                cur.execute(f"SELECT EXISTS (SELECT 1 FROM t1_candidate.{table})")
                require(cur.fetchone() == (False,), "FIXTURE_NOT_EMPTY")
            for r in initials:
                s = r.scope
                cur.execute("INSERT INTO t1_candidate.run_heads VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (*scope, s.plan_revision, s.task_id, s.run_id, s.agent_instance_id,
                             s.principal_id, r.state.value, r.version, r.attempt))
            cur.execute("INSERT INTO t1_candidate.sample_budgets VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (*scope, budget.budget_id, budget.revision, budget.currency, budget.limit_minor,
                         budget.outstanding_minor, budget.recognized_cost_minor, budget.unknown_cost,
                         budget.policy_epoch, budget.witness_epoch, budget.source_digest))
            for m in members:
                cur.execute("INSERT INTO t1_candidate.company_run_membership VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (*scope, *m.row()))
            cur.execute("INSERT INTO t1_candidate.company_stream_heads VALUES (%s,%s,%s,0)", scope)
        conn.commit()
    finally:
        conn.close()  # Never retry on seed/commit/close uncertainty; discard fixture via owner.


def run(args, spec, password):
    sys.path.insert(0, str(BACKEND / "tests"))
    sys.path.insert(0, str(BACKEND))
    import psycopg
    import test_admission_mapping_0195 as admission
    from app.core.agent_runtime.lifecycle import LeaseObservation, RunObservation, RunState, Scope
    from app.core.development_review.research_slice import RESEARCH_REVISION
    from app.core.event_store.company_coordination import Allocation, Member, Pool, SCOPE
    from app.core.event_store.plan_history_review import RunHistoryPin
    from app.core.event_store.postgres_snapshot import read_plan_snapshot
    from app.core.orchestrator.engine import canonical_plan
    from app.core.transaction.postgres_admission_mapping import ClaimSpec, commit_scheduled_admission
    from app.core.transaction.postgres_lifecycle_mapping import AdmissionBinding
    from app.core.transaction.postgres_transition_mapping import transaction_ref

    plan = json.loads((BACKEND / "fixtures/core.preview.json").read_text(encoding="utf-8"))["plan"]
    proj = canonical_plan(plan)
    require(proj["revision"] == RESEARCH_REVISION, "PLAN_REVISION_MISMATCH")
    project_id = "demo-research-project"
    initials = tuple(RunObservation(
        Scope(*SCOPE, RESEARCH_REVISION, t, "demo-run-" + t, "demo-agent-" + t, "demo-principal-" + t),
        RunState.QUEUED, 0, 0) for t in ("draft", "merge", "plan", "qa", "research"))
    before = next(r for r in initials if r.scope.task_id == "plan")
    lease = LeaseObservation(before.scope, "lease-plan", "grant-plan", 1, 0, 1, 2, 3, 20, 10)
    budget = admission.BUDGET
    claim = ClaimSpec(before, "admission-plan", lease, budget, 20, proj["digest"])
    intent = admission.intent_for(claim)
    binding = AdmissionBinding(claim, intent)
    members = tuple(Member(project_id, r.scope.plan_revision, r.scope.task_id, r.scope.run_id,
                           r.scope.agent_instance_id, r.scope.principal_id, r.version) for r in initials)
    pool = Pool(budget.budget_id, budget.currency, budget.limit_minor, budget.revision,
                budget.policy_epoch, budget.witness_epoch, budget.source_digest,
                (Allocation(project_id, budget.limit_minor),))
    initial_pins = tuple(RunHistoryPin(r, None, ()) for r in initials)
    post_pins = tuple(RunHistoryPin(r, binding if r.scope.task_id == "plan" else None, ()) for r in initials)
    lock_data = json.loads((Path(__file__).with_name("pg16_runtime_lock_candidate.json")).read_text(encoding="utf-8"))
    connect = build_cl06_psycopg_connect_factory(spec, password_provider=lambda: password, runtime_lock=lock_data)
    seed_fixture(connect, spec, initials, members, budget, SCOPE)

    connections, pids = [], []

    def tracked_connect():
        require(len(connections) < 2, "UNEXPECTED_CONNECTION")
        if connections:
            require(connections[0].closed, "WRITE_CONNECTION_NOT_CLOSED")
        conn = connect()
        connections.append(conn)
        pids.append(conn.info.backend_pid)
        return conn

    # Original product write/read calls; canonical transport owns COMMIT/close.
    receipt = commit_scheduled_admission(connect=tracked_connect, plan=plan, spec=claim, intent=intent,
                                        clock=lambda: admission.CLOCK, members=members, pool=pool,
                                        history=(), history_pins=initial_pins)
    require(len(connections) == 1 and connections[0].closed, "WRITE_CONNECTION_NOT_CLOSED")
    snapshot = read_plan_snapshot(tracked_connect, plan, RESEARCH_REVISION, post_pins)
    task = next((t for t in snapshot.tasks if t.task_id == "plan"), None)
    distinct = len(pids) == 2 and pids[0] != pids[1] and connections[0] is not connections[1]
    closed = len(connections) == 2 and all(c.closed for c in connections)
    exact = (receipt.transaction_ref == transaction_ref(intent) and receipt.request_digest == intent.request_digest
             and receipt.committed_version == 1 and snapshot.structural_match is True
             and snapshot.reason == "D0_PLAN_EXACT_REFERENCE_MATCH_ONLY" and snapshot.plan_revision == RESEARCH_REVISION
             and snapshot.event_count == 1 and snapshot.dispatch_allowed is False and snapshot.release_ready is False
             and task is not None and task.state == "ADMITTED" and task.version == 1 and task.event_count == 1)
    # inspect_plan_history validates the retained admission pin, including
    # the event identity and digest, rather than comparing a caller-only ID.
    result = {"status": "PASS" if distinct and closed and exact else "FAIL",
              "classification": "ISOLATED_DEV_D0_ONLY", "lock_sha256": args.lock_sha256,
              "oci_manifest": OCI_MANIFEST, "session_blob": SESSION_BLOB,
              "driver": {"psycopg": psycopg.__version__, "libpq": psycopg.pq.version(),
                         "pinned_psycopg": PINNED_PSYCOPG_VERSION, "pinned_libpq": PINNED_LIBPQ_VERSION},
              "database": spec.dbname, "role": spec.user, "write_backend_pid": pids[0],
              "readback_backend_pid": pids[1] if len(pids) == 2 else None,
              "distinct_connections_verified": distinct, "both_connections_closed": closed,
              "receipt": asdict(receipt), "snapshot": asdict(snapshot),
              "event_identity_verified_by_product_readback": exact,
              "credential_persisted": False}
    print(json.dumps(result, indent=2, default=str))
    return 0 if result["status"] == "PASS" else 1


def main():
    args = parse_args()
    try:
        spec = preflight(args)
        password = password_from_owner(args.password_fd)
        require(bool(password), "EMPTY_PASSWORD")
    except Exception as exc:
        reason = str(exc) if type(exc) is ValueError and re.fullmatch(r"[A-Z0-9_]+", str(exc)) else type(exc).__name__
        print(json.dumps({"status": "NOT_RUN", "stage": "preflight", "reason": reason}))
        return 2
    try:
        return run(args, spec, password)
    except BaseException as exc:
        # Preserve unknown COMMIT/close semantics; no automatic retry or cleanup deletion.
        print(json.dumps({"status": "FAIL", "stage": "execution", "error_type": type(exc).__name__,
                          "retry_allowed": False, "reconcile_before_any_retry": True}))
        return 1
    finally:
        password = ""


if __name__ == "__main__":
    raise SystemExit(main())
