"""Physical PG16 first-membership race; call only in disposable CL06 D0 fixture DB.

The caller must supply the existing verified socket factory and a seeded ACTIVE
ORG unit in the fixture scope. No credentials, network setup, DDL or cleanup here.
Discard the disposable cluster after preserving the receipt.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

class _FirstReadBarrier:
    def __init__(self, cursor, barrier):
        self.cursor = cursor
        self.barrier = barrier
        self.first_read = False

    def execute(self, sql, params=()):
        self.first_read = "SELECT membership_revision FROM t02_iam_org_candidate.org_memberships" in sql
        return self.cursor.execute(sql, params)

    def fetchone(self):
        row = self.cursor.fetchone()
        if self.first_read:
            self.first_read = False
            if row is not None:
                raise AssertionError("Expected fresh synthetic membership")
            self.barrier.wait(timeout=15)
        return row


def run_first_membership_race(connect, *, scope, unit_id):
    """Two independent READ COMMITTED connections, first insert race, retry/readback.

    connect must be the existing verified CL06 factory for a disposable synthetic
    database, not a production or customer database. The successful writer commits
    only test data. The losing writer rolls back before a fresh transaction retries.
    """
    from app.core.transaction.postgres_t02_iam_org_store import grant_project_membership
    from app.core.transaction.postgres_t03_workitem_store import T03StoreConflictError, verify_t03_rls_context

    project_id = "race-" + uuid4().hex
    principal_id = "synthetic-" + uuid4().hex
    barrier = Barrier(2)

    def grant(cursor, role):
        return grant_project_membership(
            cursor, scope=scope, project_id=project_id, principal_id=principal_id,
            unit_id=unit_id, role_name=role, can_create_workitem=True,
            can_read_workitem=True,
        )

    def writer(role):
        conn = connect()
        try:
            pid = conn.info.backend_pid
            if type(pid) is not int or pid <= 0:
                raise RuntimeError("PG_BACKEND_PID_INVALID")
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                cur.execute("SET LOCAL lock_timeout = '10s'")
                cur.execute("SET LOCAL statement_timeout = '20s'")
                try:
                    result = grant(_FirstReadBarrier(cur, barrier), role)
                except T03StoreConflictError as exc:
                    conn.rollback()
                    if str(exc) != "T02_MEMBERSHIP_REVISION_CAS_CONFLICT":
                        raise
                    return {"outcome": "CONFLICT", "role": role, "backend_pid": pid}
                conn.commit()
                return {"outcome": "COMMITTED", "role": role, "receipt": result, "backend_pid": pid}
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(writer, "Reviewer")
        b = pool.submit(writer, "Engineer")
        results = [a.result(timeout=40), b.result(timeout=40)]
    if len({r["backend_pid"] for r in results}) != 2:
        raise AssertionError("WRITERS_NOT_DISTINCT")
    winners = [r for r in results if r["outcome"] == "COMMITTED"]
    losers = [r for r in results if r["outcome"] == "CONFLICT"]
    if len(winners) != 1 or len(losers) != 1:
        raise AssertionError("Exactly one first revision must commit")
    winner = winners[0]["receipt"]
    if winner["membership_revision"] != 1:
        raise AssertionError("First successful revision must be 1")
    conn = connect()
    try:
        with conn.cursor() as cur:
            verify_t03_rls_context(cur)
            def readback():
                cur.execute(
                    "SELECT role_name, membership_revision, membership_digest "
                    "FROM t02_iam_org_candidate.org_memberships WHERE tenant_id=%s "
                    "AND company_id=%s AND environment_id=%s AND project_id=%s AND principal_id=%s",
                    (scope.tenant_id, scope.company_id, scope.environment_id, project_id, principal_id),
                )
                return cur.fetchone()
            before = readback()
            if before != (winner["role_name"], 1, winner["org_membership_digest"]):
                raise AssertionError("Winner digest/role overwritten")
            retry = grant(cur, losers[0]["role"])
            after = readback()
            if (retry["membership_revision"] != 2
                    or retry["org_membership_digest"] == winner["org_membership_digest"]
                    or after != (retry["role_name"], 2, retry["org_membership_digest"])):
                raise AssertionError("Retry must persist revision 2 with matching digest")
            conn.commit()
        return {"classification": "ISOLATED_DEV_PHYSICAL_PG16_MEMBERSHIP_CAS", "results": results,
                "before": before, "after": after, "retry": retry, "status": "PASS",
                "reader_backend_pid": conn.info.backend_pid, "project_id": project_id,
                "principal_id": principal_id, "distinct_writer_backends": True}
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


# The existing CL06 probe owns the socket/path/role/password preflight.
# This entry point supplies it to the original race, not a second PG factory.
_REPO = Path(__file__).resolve().parents[3]
_PRODUCT_PINS = {
    "product/ai-company-os-backend/app/core/transaction/postgres_t02_iam_org_store.py": "f864535051eecc16a5df5eb18e40dac9f713e5ab",
    "product/ai-company-os-backend/tests/test_postgres_t02_t05_iam_org_ceo.py": "339cab7e378cc157ea17ed291b91ab1959577840",
    "product/ai-company-os-backend/app/core/transaction/postgres_t03_workitem_store.py": "6782ea39c09c543f2313feb4388503ba0cc4290c",
    "product/ai-company-os-backend/app/core/transaction/postgres_session.py": "47c055710b751de376c34b4f66fc9162eacbe71d",
    "product/ai-company-os-backend/app/core/transaction/port.py": "759ca143c81fa4acecc6ef6a8c6bef89ef8985d6",
    "product/ai-company-os-backend/app/core/iam_session.py": "f7ff04f47e237db68372f5fe927fc1a4c04c1c4d",
    "product/SOURCE_MANIFEST.json": "39bd7c16e7dc79dd63e62fdd3116fbbc545b3ccd",
    "tests/integration/cl06_d0/psycopg_connection_factory.py": "ad44a254aaf22dc0c703a0b80449a93ac26df022",
    "tests/integration/cl06_d0/cl06_product_admission_snapshot_probe.py": "ef5d0c60e6797c7698f1dc1efc41b27de6a4a446",
}


def _blob(path):
    raw = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def _verified_checkout(repo):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
    head = git("rev-parse", "HEAD")
    runner = "tests/integration/cl06_d0/postgres_t02_membership_race.py"
    for path in (*_PRODUCT_PINS, runner):
        actual = _blob(repo / path)
        if actual != git("rev-parse", f"HEAD:{path}") or (
            path in _PRODUCT_PINS and actual != _PRODUCT_PINS[path]
        ):
            raise ValueError("RACE_SOURCE_PIN_MISMATCH")
    return {"commit": head, "runner_blob": _blob(repo / runner), "source_blobs": dict(_PRODUCT_PINS)}


def _checked_connect(connect, spec):
    """Direct-login, socket-only, restricted role and forced RLS on every connection."""
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT current_database(), current_user, session_user, inet_server_addr(), "
                "current_setting('server_version_num'), current_setting('listen_addresses'), "
                "current_setting('password_encryption'), rolsuper, rolbypassrls, rolcreatedb, rolcreaterole "
                "FROM pg_catalog.pg_roles WHERE rolname=current_user"
            )
            expected = (spec.dbname, spec.user, spec.user, None, "160016", "", "scram-sha-256",
                        False, False, False, False)
            if cur.fetchone() != expected or conn.autocommit is not False or not conn.pgconn.used_password:
                raise ValueError("RACE_PG_CONTEXT_HOLD")
            cur.execute(
                "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
                "FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='t02_iam_org_candidate' AND c.relname IN ('org_units','org_memberships') "
                "ORDER BY c.relname"
            )
            if cur.fetchall() != [("org_memberships", True, True), ("org_units", True, True)]:
                raise ValueError("RACE_RLS_HOLD")
        conn.rollback()  # SET TRANSACTION must be the next transaction's first command.
        return conn
    except BaseException:
        conn.close()
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isolated-dev", action="store_true", required=True)
    for name in ("lock", "isolation-root", "socket-dir"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("lock-sha256", "database", "role", "tenant", "company", "environment", "unit-id"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--password-fd", type=int)
    args = parser.parse_args(argv)
    password = ""
    try:
        source = _verified_checkout(_REPO)
        if any(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", v) is None
               for v in (args.tenant, args.company, args.environment, args.unit_id)):
            raise ValueError("RACE_SCOPE_TOKEN_INVALID")
        sys.path.insert(0, str(_REPO / "product/ai-company-os-backend"))
        from app.core.transaction.postgres_t03_workitem_store import T03Scope
        from cl06_product_admission_snapshot_probe import preflight, password_from_owner
        from psycopg_connection_factory import build_cl06_psycopg_connect_factory

        spec = preflight(args)
        raw = args.lock.read_bytes()
        if hashlib.sha256(raw).hexdigest() != args.lock_sha256:
            raise ValueError("RACE_LOCK_CHANGED")
        lock = json.loads(raw)
        scope = T03Scope(args.tenant, args.company, args.environment)
        password = password_from_owner(args.password_fd)
        if not password:
            raise ValueError("EMPTY_PASSWORD")
        connect = build_cl06_psycopg_connect_factory(spec, password_provider=lambda: password, runtime_lock=lock)
    except Exception as exc:
        print(json.dumps({"status": "NOT_RUN", "stage": "preflight", "error_type": type(exc).__name__}))
        password = ""
        return 2
    try:
        result = run_first_membership_race(lambda: _checked_connect(connect, spec), scope=scope, unit_id=args.unit_id)
        result.update(source=source, lock_sha256=args.lock_sha256, database=spec.dbname, role=spec.user,
                      server_version_num="160016", socket_only=True, forced_org_rls=True,
                      protected_commit_ratified=False, independent_acceptance="HOLD")
        print(json.dumps(result, indent=2))
        return 0
    except BaseException as exc:
        # A transport error during commit is not a failed/no-effect transaction.
        print(json.dumps({"status": "FAIL", "stage": "execution", "error_type": type(exc).__name__,
                          "retry_allowed": False, "reconcile_before_any_retry": True}))
        return 1
    finally:
        password = ""


if __name__ == "__main__":
    raise SystemExit(main())
