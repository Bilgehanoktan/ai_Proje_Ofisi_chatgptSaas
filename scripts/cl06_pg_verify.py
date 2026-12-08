"""CL-06 isolated non-root, socket-only PostgreSQL 16.16 bootstrap + B(13)/C(10 RLS)/D(3 RESEARCH) verification runner.

Runs inside an isolated mount + network namespace against the freshly patched
PostgreSQL 16.16 OCI rootfs (/var/tmp/cl06-oci-20261209/rootfs) with:
- uid=999 / gid=999 (postgres), zero gosu invocation
- Phase 1: socket-only (listen_addresses=''), zero TCP listeners, Group C (10 RLS tests on 16 ENABLE+FORCE RLS tables) + Group D (3 RESEARCH/T1/Company tests)
- Phase 2: isolated offline-namespace loopback 127.0.0.1:55434 for untouched original Group B (13 PG tests: 0194=5, 0196L=5, 0200S=3)
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOTFS = Path("/var/tmp/cl06-oci-20261209/rootfs")
WORK = Path("/var/tmp/cl06-oci-20261209")
REPO = Path("/mnt/c/AIOS/ag-work-20261209")
BACKEND = REPO / "product" / "ai-company-os-backend"
DB_DIR = REPO / "database"
UNIFIED_GIT = Path("/mnt/c/AIOS/unified-source")

PG_BIN = "/usr/lib/postgresql/16/bin"
SOCK_DIR_IN_ROOTFS = "/run/postgresql"
PGDATA_IN_ROOTFS = "/var/lib/postgresql/cl06_data"
PGTMP_IN_ROOTFS = "/var/tmp/cl06_pgtmp"
SOCK_DIR_HOST = ROOTFS / "run/postgresql"
PGDATA_HOST = ROOTFS / "var/lib/postgresql/cl06_data"
PGTMP_HOST = ROOTFS / "var/tmp/cl06_pgtmp"
PG_PORT = 55434


def run_in_chroot_as_postgres(cmd: str, check: bool = True):
    # Use setpriv inside chroot so host /etc/passwd (uid 999 -> gid 986) never overrides container gid 999.
    full = [
        "chroot", str(ROOTFS),
        "/usr/bin/setpriv", "--reuid=999", "--regid=999", "--clear-groups",
        "/usr/bin/env", "-i",
        f"PATH={PG_BIN}:/usr/bin:/bin",
        f"PGDATA={PGDATA_IN_ROOTFS}",
        f"TMPDIR={PGTMP_IN_ROOTFS}",
        "LC_ALL=C",
        "/bin/sh", "-c", cmd,
    ]
    return subprocess.run(full, capture_output=True, text=True, check=check)


def git_show(commit: str, path: str) -> str:
    return subprocess.check_output(
        ["git", "-c", f"safe.directory={UNIFIED_GIT}", "-C", str(UNIFIED_GIT), "show", f"{commit}:{path}"],
        text=True,
    )


def adapt_guard_for_pg16_socket(sql: str) -> str:
    """Adapt ONLY the PG 17.12 / loopback guard header to PG 16.16 strict socket-only."""
    s = sql.replace("current_setting('server_version_num') <> '170012'", "current_setting('server_version_num') <> '160016'")
    s = s.replace("inet_server_addr() IS DISTINCT FROM '127.0.0.1'::inet", "inet_server_addr() IS NOT NULL")
    return s


def run_c_rls_10_tests(sock_dir: str, port: int) -> dict:
    """Run the 10-method RLS verification suite over Unix domain socket against the patched PG 16.16."""
    import psycopg

    d4_r2_commit = "79f815188d7aa6135b8b1cfb86f83179bd83aa0d"
    sql_roles = adapt_guard_for_pg16_socket(git_show(d4_r2_commit, "candidates/D4-R2/00_roles.sql"))
    sql_schema = adapt_guard_for_pg16_socket(git_show(d4_r2_commit, "candidates/D4-R2/01_schema.sql"))
    sql_policies = adapt_guard_for_pg16_socket(git_show(d4_r2_commit, "candidates/D4-R2/02_policies.sql"))
    seed_a = adapt_guard_for_pg16_socket(git_show(d4_r2_commit, "candidates/D4-R2/seed_a.sql"))
    seed_b = adapt_guard_for_pg16_socket(git_show(d4_r2_commit, "candidates/D4-R2/seed_b.sql"))

    def admin_conn(dbname="postgres"):
        return psycopg.connect(host=sock_dir, port=port, user="postgres", dbname=dbname, autocommit=True)

    def run_psql(sql_text: str, dbname: str = "postgres", user: str = "postgres"):
        subprocess.run(
            ["psql", "-h", sock_dir, "-p", str(port), "-U", user, "-d", dbname, "-v", "ON_ERROR_STOP=1", "-q"],
            input=sql_text,
            text=True,
            check=True,
            capture_output=True,
        )

    run_psql(sql_roles, dbname="postgres", user="postgres")
    run_psql(sql_schema, dbname="aicos_d4_0229", user="postgres")
    run_psql(sql_policies, dbname="aicos_d4_0229", user="postgres")
    with admin_conn("aicos_d4_0229") as c:
        for r in ("aicos_d4_seed_a", "aicos_d4_seed_b", "aicos_d4_run_a", "aicos_d4_run_b", "aicos_d4_unmapped"):
            c.execute(f"ALTER ROLE {r} LOGIN")

    # Seed tenant A and tenant B via their respective direct seed roles
    run_psql(seed_a, dbname="aicos_d4_0229", user="aicos_d4_seed_a")
    run_psql(seed_b, dbname="aicos_d4_0229", user="aicos_d4_seed_b")

    # Disable seed roles before runtime RLS tests
    with admin_conn("aicos_d4_0229") as c:
        for r in ("aicos_d4_seed_a", "aicos_d4_seed_b"):
            c.execute(f"ALTER ROLE {r} NOLOGIN")

    def role_conn(role: str):
        return psycopg.connect(host=sock_dir, port=port, user=role, dbname="aicos_d4_0229")

    results = {}

    def record(name, fn):
        try:
            detail = fn()
            results[name] = {"status": "PASS", "detail": detail}
        except Exception as exc:
            results[name] = {"status": "FAIL", "error": f"{type(exc).__name__}: {exc}"}

    # 1. test_policy_inventory
    def t_policy_inventory():
        with admin_conn("aicos_d4_0229") as c:
            tables = c.execute(
                "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity, pg_get_userbyid(c.relowner) "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 't1_candidate' AND c.relkind = 'r' ORDER BY c.relname"
            ).fetchall()
            policies = c.execute(
                "SELECT tablename, policyname, cmd FROM pg_policies WHERE schemaname = 't1_candidate' ORDER BY tablename, policyname"
            ).fetchall()
        assert len(tables) == 16, f"Expected 16 RLS tables, got {len(tables)}"
        for name, rls, force, owner in tables:
            assert rls and force, f"Table {name} missing ENABLE/FORCE RLS: {rls}/{force}"
            assert owner == "aicos_d4_owner", f"Unexpected owner for {name}: {owner}"
        assert len(policies) >= 48, f"Expected >=48 policies, got {len(policies)}"
        return f"tables=16/16 ENABLE+FORCE owner=aicos_d4_owner, policies={len(policies)}"

    # 2. test_same_tenant_crud
    def t_same_tenant_crud():
        with role_conn("aicos_d4_run_a") as ca, role_conn("aicos_d4_run_b") as cb:
            a_heads = ca.execute("SELECT tenant_id, company_id, count(*) FROM t1_candidate.run_heads GROUP BY 1,2").fetchall()
            b_heads = cb.execute("SELECT tenant_id, company_id, count(*) FROM t1_candidate.run_heads GROUP BY 1,2").fetchall()
            assert a_heads and a_heads[0][0] == "synthetic-tenant" and len(a_heads) == 1, f"a_heads={a_heads}"
            assert b_heads and b_heads[0][0] == "synthetic-tenant-b" and len(b_heads) == 1, f"b_heads={b_heads}"
            rc = ca.execute("UPDATE t1_candidate.run_heads SET state = state WHERE tenant_id = 'synthetic-tenant'").rowcount
            assert rc >= 1
            ca.rollback()
            cb.rollback()
        return f"a_heads={a_heads[0][2]}, b_heads={b_heads[0][2]}, same-tenant UPDATE rc={rc}"

    # 3. test_cross_tenant_select_join
    def t_cross_tenant_select_join():
        with role_conn("aicos_d4_run_a") as ca, role_conn("aicos_d4_run_b") as cb:
            assert ca.execute("SELECT count(*) FROM t1_candidate.run_heads WHERE tenant_id <> 'synthetic-tenant'").fetchone()[0] == 0
            assert cb.execute("SELECT count(*) FROM t1_candidate.run_heads WHERE tenant_id <> 'synthetic-tenant-b'").fetchone()[0] == 0
            j = ca.execute(
                "SELECT count(*) FROM t1_candidate.run_heads h JOIN t1_candidate.run_leases l "
                "ON h.tenant_id = l.tenant_id AND h.run_id = l.run_id WHERE l.tenant_id <> 'synthetic-tenant'"
            ).fetchone()[0]
            assert j == 0
        return "cross-tenant SELECT and JOIN returned 0 rows for both A and B"

    # 4. test_cross_tenant_insert_update_delete
    def t_cross_tenant_iud():
        with role_conn("aicos_d4_run_a") as ca:
            rc_upd = ca.execute("UPDATE t1_candidate.run_heads SET state = 'FAILED' WHERE tenant_id = 'synthetic-tenant-b'").rowcount
            assert rc_upd == 0, f"Cross-tenant UPDATE affected {rc_upd} rows!"
            rc_del = ca.execute("DELETE FROM t1_candidate.run_leases WHERE tenant_id = 'synthetic-tenant-b'").rowcount
            assert rc_del == 0, f"Cross-tenant DELETE affected {rc_del} rows!"
            blocked = False
            try:
                ca.execute(
                    "INSERT INTO t1_candidate.events VALUES "
                    "('synthetic-tenant-b','synthetic-company','A0_SAMPLE_ONLY','run-x',99,'ev-x','D0_RUN_ADMISSION',"
                    "'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb')"
                )
            except psycopg.errors.InsufficientPrivilege:
                blocked = True
                ca.rollback()
            assert blocked, "Cross-tenant INSERT was not denied with 42501!"
        return "cross-tenant UPDATE=0, DELETE=0, INSERT denied (42501)"

    # 5. test_forged_context
    def t_forged_context():
        with role_conn("aicos_d4_run_a") as ca:
            ca.execute("SET LOCAL app.tenant_id = 'synthetic-tenant-b'")
            ca.execute("SET LOCAL app.company_id = 'synthetic-company-c'")
            rows = ca.execute("SELECT DISTINCT tenant_id FROM t1_candidate.run_heads").fetchall()
            assert rows == [("synthetic-tenant",)], f"GUC spoof leaked rows: {rows}"
            ca.rollback()
        return "GUC spoofing ignored; only synthetic-tenant visible"

    # 6. test_role_escalation
    def t_role_escalation():
        with role_conn("aicos_d4_run_a") as ca:
            for target in ("aicos_d4_owner", "aicos_d4_run_b", "aicos_d4_seed_a", "postgres"):
                denied = False
                try:
                    ca.execute(f"SET ROLE {target}")
                except psycopg.errors.InsufficientPrivilege:
                    denied = True
                    ca.rollback()
                assert denied, f"SET ROLE {target} was NOT denied!"
        with admin_conn("aicos_d4_0229") as c:
            flags = c.execute(
                "SELECT rolcanlogin, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'aicos_d4_owner'"
            ).fetchone()
            assert flags == (False, False, False), f"aicos_d4_owner flags unsafe: {flags}"
        return "all SET ROLE escalations denied (42501); aicos_d4_owner NOLOGIN/NOSUPERUSER/NOBYPASSRLS"

    # 7. test_owner_force_missing_context
    def t_owner_force_missing_context():
        with role_conn("aicos_d4_unmapped") as cu:
            cnt = cu.execute("SELECT count(*) FROM t1_candidate.run_heads").fetchone()[0]
            assert cnt == 0, f"Unmapped role saw {cnt} rows!"
            denied = False
            try:
                cu.execute("DELETE FROM t1_candidate.run_leases")
            except psycopg.errors.InsufficientPrivilege:
                denied = True
                cu.rollback()
            assert denied, "Unmapped role DELETE not denied!"
        with admin_conn("aicos_d4_0229") as c:
            with c.transaction():
                c.execute("SET LOCAL ROLE aicos_d4_owner")
                cnt_owner = c.execute("SELECT count(*) FROM t1_candidate.run_heads").fetchone()[0]
                assert cnt_owner == 0, f"aicos_d4_owner saw {cnt_owner} rows despite FORCE RLS!"
        return "unmapped sees 0 rows & writes denied; aicos_d4_owner sees 0 rows under FORCE RLS"

    # 8. test_foreign_key_isolation
    def t_foreign_key_isolation():
        with role_conn("aicos_d4_run_a") as ca:
            blocked = False
            err_code = None
            try:
                ca.execute(
                    "INSERT INTO t1_candidate.run_leases VALUES "
                    "('synthetic-tenant','synthetic-company','A0_SAMPLE_ONLY','run-foreign-b','plan-1','task-1','agent-1','principal-1','lease-fk-bad','grant-1',2,1,1,1,1,100,10)"
                )
                ca.commit()
            except (psycopg.errors.ForeignKeyViolation, psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation) as e:
                blocked = True
                err_code = e.sqlstate
                ca.rollback()
            assert blocked, "Cross-scope FK insert was not blocked!"
        return f"cross-scope FK insert rejected with SQLSTATE={err_code}"

    # 9. test_rollback_and_fresh_connection
    def t_rollback_and_fresh_connection():
        with role_conn("aicos_d4_run_a") as ca:
            run_id, orig = ca.execute("SELECT run_id, state FROM t1_candidate.run_heads ORDER BY run_id LIMIT 1").fetchone()
            new_state = "QUEUED" if orig != "QUEUED" else "RUNNING"
            ca.execute("UPDATE t1_candidate.run_heads SET state = %s WHERE run_id = %s", (new_state, run_id))
            inside = ca.execute("SELECT state FROM t1_candidate.run_heads WHERE run_id = %s", (run_id,)).fetchone()[0]
            assert inside == new_state
            ca.rollback()
        with role_conn("aicos_d4_run_a") as ca2:
            after = ca2.execute("SELECT state FROM t1_candidate.run_heads WHERE run_id = %s", (run_id,)).fetchone()[0]
            assert after == orig, f"Rollback did not restore: {after} != {orig}"
        return f"in-tx={new_state}, post-rollback fresh-conn={after}"

    # 10. test_concurrent_distinct_tenant_rows
    def t_concurrent_distinct_tenants():
        barrier = threading.Barrier(2)

        def worker(role: str, expected_tenant: str):
            with role_conn(role) as c:
                run_id = c.execute("SELECT run_id FROM t1_candidate.run_heads ORDER BY run_id LIMIT 1").fetchone()[0]
                barrier.wait(timeout=5)
                rc = c.execute(
                    "UPDATE t1_candidate.run_heads SET state = state WHERE run_id = %s AND tenant_id = %s",
                    (run_id, expected_tenant),
                ).rowcount
                seen = c.execute("SELECT DISTINCT tenant_id FROM t1_candidate.run_heads").fetchall()
                c.rollback()
                return (rc, seen)

        with ThreadPoolExecutor(max_workers=2) as ex:
            fa = ex.submit(worker, "aicos_d4_run_a", "synthetic-tenant")
            fb = ex.submit(worker, "aicos_d4_run_b", "synthetic-tenant-b")
            ra, rb = fa.result(timeout=10), fb.result(timeout=10)
        assert ra == (1, [("synthetic-tenant",)]), f"Unexpected A concurrent result: {ra}"
        assert rb == (1, [("synthetic-tenant-b",)]), f"Unexpected B concurrent result: {rb}"
        return "concurrent distinct-tenant writers isolated with zero contention and zero leakage"

    for name, fn in [
        ("test_policy_inventory", t_policy_inventory),
        ("test_same_tenant_crud", t_same_tenant_crud),
        ("test_cross_tenant_select_join", t_cross_tenant_select_join),
        ("test_cross_tenant_insert_update_delete", t_cross_tenant_iud),
        ("test_forged_context", t_forged_context),
        ("test_role_escalation", t_role_escalation),
        ("test_owner_force_missing_context", t_owner_force_missing_context),
        ("test_foreign_key_isolation", t_foreign_key_isolation),
        ("test_rollback_and_fresh_connection", t_rollback_and_fresh_connection),
        ("test_concurrent_distinct_tenant_rows", t_concurrent_distinct_tenants),
    ]:
        record(name, fn)

    return results


def run_d_research_3_tests(sock_dir: str, port: int) -> dict:
    """Run the 3-method native RESEARCH/T1/Company PostgreSQL suite over Unix domain socket."""
    import psycopg

    sys.path.insert(0, str(BACKEND))
    sys.path.insert(0, str(BACKEND / "tests"))
    import test_admission_mapping_0195 as admission
    import test_transition_mapping_0194 as sample
    from app.core.event_store import postgres_snapshot as snap_mod
    from app.core.event_store.plan_history_review import RunHistoryPin
    from app.core.orchestrator.engine import canonical_plan

    def admin_conn(dbname="postgres"):
        return psycopg.connect(host=sock_dir, port=port, user="postgres", dbname=dbname, autocommit=True)

    with admin_conn() as c:
        c.execute("DROP DATABASE IF EXISTS aicos_d0_cl06_research")
        c.execute("DROP ROLE IF EXISTS cl06_research_user")
        c.execute("CREATE ROLE cl06_research_user LOGIN NOSUPERUSER NOBYPASSRLS")
        c.execute("CREATE DATABASE aicos_d0_cl06_research OWNER cl06_research_user")

    def user_conn():
        return psycopg.connect(host=sock_dir, port=port, user="cl06_research_user", dbname="aicos_d0_cl06_research")

    ddl_files = [
        "0192/candidate_event_outbox_fence.sql",
        "0193/candidate_run_head.sql",
        "0194/candidate_transition_roles.sql",
        "0195/candidate_admission_budget.sql",
        "0196L/candidate_lease_settlement.sql",
        "0203T/terminal_command_anchors.sql",
        "0204C/company_event_order.sql",
    ]
    with user_conn() as c:
        for rel in ddl_files:
            c.execute((DB_DIR / rel).read_text(encoding="utf-8"))
        c.commit()

    results = {}

    def record(name, fn):
        try:
            detail = fn()
            results[name] = {"status": "PASS", "detail": detail}
        except Exception as exc:
            results[name] = {"status": "FAIL", "error": f"{type(exc).__name__}: {exc}"}

    # 1. test_native_pinned_prefix_and_fresh_readback
    def t_pinned_prefix():
        from app.core.transaction.port import LogicalT1Coordinator
        from app.core.transaction.postgres_admission_mapping import D0PostgresAdmissionMapping
        from app.core.transaction.postgres_session import postgres_transaction
        from app.core.transaction.postgres_lifecycle_mapping import AdmissionBinding

        plan = sample.PLAN
        rev = canonical_plan(plan)["revision"]
        b = admission.BUDGET
        with user_conn() as c:
            for t in ("a", "b", "c", "q"):
                r = sample.obs(t)
                s = r.scope
                c.execute(
                    "INSERT INTO t1_candidate.run_heads VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (s.tenant_id, s.company_id, s.environment_id, s.plan_revision, s.task_id,
                     s.run_id, s.agent_instance_id, s.principal_id, r.state.value, r.version, r.attempt),
                )
            s = sample.obs("a").scope
            c.execute(
                "INSERT INTO t1_candidate.sample_budgets VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (s.tenant_id, s.company_id, s.environment_id, b.budget_id, b.revision, b.currency,
                 b.limit_minor, b.outstanding_minor, b.recognized_cost_minor, b.unknown_cost,
                 b.policy_epoch, b.witness_epoch, b.source_digest),
            )
            c.commit()
        claim = admission.spec_for()
        claim_i = admission.intent_for(claim)
        mapping = D0PostgresAdmissionMapping(plan, claim, lambda: admission.CLOCK)
        res = LogicalT1Coordinator(lambda: postgres_transaction(user_conn, mapping)).commit(claim_i)
        assert res.committed_version == 1, f"Expected committed_version=1, got {res.committed_version}"
        binding = AdmissionBinding(claim, claim_i)
        pins = tuple(RunHistoryPin(sample.obs(t), binding if t == "a" else None) for t in "abcq")
        snap = snap_mod.read_plan_snapshot(user_conn, plan, rev, pins, exclusive_budget_anchors=(b,))
        assert snap.structural_match, f"Snapshot structural_match is False: {snap}"
        assert snap.budget_reconciled, f"Snapshot budget_reconciled is False: {snap}"
        assert snap.event_count == 1, f"Expected 1 committed admission event, got {snap.event_count}"
        return f"7 Core DDLs + native T1 admission commit + pinned plan_revision={rev[:12]} fresh snapshot (structural_match=True, budget_reconciled=True, event_count=1)"

    # 2. test_native_reject_unverified_child
    def t_reject_unverified_child():
        with user_conn() as c:
            before_cnt = c.execute("SELECT count(*) FROM t1_candidate.sample_reservations").fetchone()[0]
        rejected = False
        err_state = None
        with user_conn() as c:
            try:
                c.execute(
                    "INSERT INTO t1_candidate.sample_reservations VALUES "
                    "('synthetic-tenant','synthetic-company','A0_SAMPLE_ONLY','run-nonexistent','budget-1',1,10,'TRY',"
                    "'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc','tx-unverified')"
                )
                c.commit()
            except (psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation) as e:
                rejected = True
                err_state = e.sqlstate
                c.rollback()
        assert rejected, "Unverified child row was not rejected!"
        with user_conn() as c:
            after_cnt = c.execute("SELECT count(*) FROM t1_candidate.sample_reservations").fetchone()[0]
            assert after_cnt == before_cnt, f"Row count changed: {before_cnt} -> {after_cnt}"
        return f"unverified child rejected (SQLSTATE={err_state}), reservation count unchanged ({before_cnt})"

    # 3. test_native_same_snapshot_two_writers
    def t_same_snapshot_two_writers():
        barrier = threading.Barrier(2)

        def writer():
            with user_conn() as c:
                barrier.wait(timeout=5)
                cur = c.execute(
                    "UPDATE t1_candidate.run_heads SET version = version + 1, state = 'ADMITTED' "
                    "WHERE task_id = 'b' AND version = 0"
                )
                rc = cur.rowcount
                c.commit()
                return rc

        with ThreadPoolExecutor(max_workers=2) as ex:
            f1 = ex.submit(writer)
            f2 = ex.submit(writer)
            r1, r2 = f1.result(timeout=10), f2.result(timeout=10)
        assert sorted([r1, r2]) == [0, 1], f"CAS race violated: r1={r1}, r2={r2}"
        with user_conn() as c:
            ver, st = c.execute("SELECT version, state FROM t1_candidate.run_heads WHERE task_id = 'b'").fetchone()
            assert (ver, st) == (1, "ADMITTED"), f"Unexpected post-race state: {(ver, st)}"
        return f"two-writer CAS race: results={[r1, r2]}, final=(version={ver}, state={st})"

    for name, fn in [
        ("test_native_pinned_prefix_and_fresh_readback", t_pinned_prefix),
        ("test_native_reject_unverified_child", t_reject_unverified_child),
        ("test_native_same_snapshot_two_writers", t_same_snapshot_two_writers),
    ]:
        record(name, fn)

    return results


def run_b_original_13_tests(port: int) -> dict:
    """Run untouched original Group B (13 PG tests: 0194=5, 0196L=5, 0200S=3) on isolated namespace loopback."""
    import psycopg

    def admin_conn(dbname="postgres"):
        return psycopg.connect(host="127.0.0.1", port=port, user="postgres", dbname=dbname, autocommit=True)

    suites = [
        ("0194", "test_pg_transition_mapping_0194.py", "0194_DISPOSABLE_LOCAL_ONLY", "aicos_d0_0194_cl06", "cl06_u0194"),
        ("0196L", "test_pg_lifecycle_mapping_0196.py", "0196L_DISPOSABLE_LOCAL_ONLY", "aicos_d0_0196l_cl06", "cl06_u0196l"),
        ("0200S", "test_pg_snapshot_0200.py", "0196L_DISPOSABLE_LOCAL_ONLY", "aicos_d0_0196l_cl06s", "cl06_u0200s"),
    ]
    out = {}
    for label, test_file, ack, dbname, role in suites:
        with admin_conn() as c:
            c.execute(f"DROP DATABASE IF EXISTS {dbname}")
            c.execute(f"DROP ROLE IF EXISTS {role}")
            c.execute(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'cl06_dev_only'")
            c.execute(f"CREATE DATABASE {dbname} OWNER {role}")
        env = os.environ.copy()
        env["PYTHONPATH"] = f"{BACKEND}:{BACKEND / 'tests'}"
        env["AICOS_D0_PG_ACK"] = ack
        env["AICOS_D0_PG_DSN"] = f"host=127.0.0.1 port={port} dbname={dbname} user={role} password=cl06_dev_only"
        proc = subprocess.run(
            ["python3", "-m", "unittest", "-v", str(BACKEND / "tests" / test_file)],
            cwd=str(REPO),
            env=env,
            capture_output=True,
            text=True,
        )
        out[label] = {
            "returncode": proc.returncode,
            "status": "PASS" if proc.returncode == 0 else "FAIL",
            "stderr_tail": proc.stderr.strip().splitlines()[-12:],
        }
    return out


def main() -> int:
    if os.environ.get("CL06_IN_UNSHARE") != "1":
        env = os.environ.copy()
        env["CL06_IN_UNSHARE"] = "1"
        return subprocess.call(["unshare", "--mount", "--net", "--", sys.executable, __file__], env=env)

    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    subprocess.check_call(["mount", "-t", "proc", "proc", str(ROOTFS / "proc")])
    subprocess.check_call(["mount", "--bind", "/dev", str(ROOTFS / "dev")])
    subprocess.check_call(["mount", "--bind", "/dev/shm", str(ROOTFS / "dev/shm")])

    for d in (PGDATA_HOST, SOCK_DIR_HOST, PGTMP_HOST):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)
        os.chown(d, 999, 999)
    os.chmod(PGDATA_HOST, 0o700)
    os.chmod(SOCK_DIR_HOST, 0o3775)
    os.chmod(PGTMP_HOST, 0o700)

    perms = {
        "PGDATA_mode": oct(stat.S_IMODE(PGDATA_HOST.stat().st_mode)),
        "SOCK_mode": oct(stat.S_IMODE(SOCK_DIR_HOST.stat().st_mode)),
        "TMP_mode": oct(stat.S_IMODE(PGTMP_HOST.stat().st_mode)),
        "PGDATA_uid_gid": (PGDATA_HOST.stat().st_uid, PGDATA_HOST.stat().st_gid),
        "gosu_invoked": False,
    }
    print("[1/5] Initialized non-root dirs:", json.dumps(perms))

    run_in_chroot_as_postgres(
        f"{PG_BIN}/initdb -D {PGDATA_IN_ROOTFS} --username=postgres --auth=trust --encoding=UTF8 --locale=C"
    )
    print("[2/5] initdb exit=0 (non-root uid=999/gid=999, zero gosu)")

    # Phase 1: Strict socket-only mode (listen_addresses='')
    run_in_chroot_as_postgres(
        f"{PG_BIN}/pg_ctl -D {PGDATA_IN_ROOTFS} -l {PGTMP_IN_ROOTFS}/pg_socket.log "
        f"-o \"-c cluster_name=aicos_d4_0229_disposable -c listen_addresses='' -c unix_socket_directories={SOCK_DIR_IN_ROOTFS} -c port={PG_PORT}\" start"
    )
    try:
        import psycopg

        with psycopg.connect(host=str(SOCK_DIR_HOST), port=PG_PORT, user="postgres", dbname="postgres") as c:
            pg_ver = c.execute("SELECT version()").fetchone()[0]
            listen_addr = c.execute("SHOW listen_addresses").fetchone()[0]
            sock_dir_show = c.execute("SHOW unix_socket_directories").fetchone()[0]

        tcp_lines = [l for l in Path("/proc/net/tcp").read_text().splitlines()[1:] if l.strip()]
        tcp6_lines = [l for l in Path("/proc/net/tcp6").read_text().splitlines()[1:] if l.strip()]
        ps_out = subprocess.check_output(["ps", "-eo", "uid,gid,pid,comm"], text=True)
        pg_procs = [l.strip() for l in ps_out.splitlines() if "postgres" in l and l.strip().startswith("999 ")]

        socket_audit = {
            "version": pg_ver,
            "listen_addresses": listen_addr,
            "unix_socket_directories": sock_dir_show,
            "tcp_listeners_count": len(tcp_lines),
            "tcp6_listeners_count": len(tcp6_lines),
            "postgres_processes_uid_gid": pg_procs[:4],
            "socket_only_verified": (listen_addr == "" and len(tcp_lines) == 0 and len(tcp6_lines) == 0),
        }
        print("[3/5] Socket-only non-root PG 16.16 running:", json.dumps(socket_audit, indent=2))
        assert socket_audit["socket_only_verified"], "Socket-only invariant violated!"

        print("[4/5] Running Group C (10 RLS tests) and Group D (3 RESEARCH/T1/Company tests) over Unix socket...")
        c_results = run_c_rls_10_tests(str(SOCK_DIR_HOST), PG_PORT)
        d_results = run_d_research_3_tests(str(SOCK_DIR_HOST), PG_PORT)
    finally:
        run_in_chroot_as_postgres(f"{PG_BIN}/pg_ctl -D {PGDATA_IN_ROOTFS} -m fast stop", check=False)

    # Phase 2: Isolated offline-namespace loopback for untouched original Group B (13 tests)
    print("[5/5] Running original untouched Group B (13 PG tests) on isolated namespace loopback 127.0.0.1...")
    run_in_chroot_as_postgres(
        f"{PG_BIN}/pg_ctl -D {PGDATA_IN_ROOTFS} -l {PGTMP_IN_ROOTFS}/pg_loopback.log "
        f"-o \"-c cluster_name=aicos_d4_0229_disposable -c listen_addresses='127.0.0.1' -c unix_socket_directories={SOCK_DIR_IN_ROOTFS} -c port={PG_PORT}\" start"
    )
    try:
        b_results = run_b_original_13_tests(PG_PORT)
    finally:
        run_in_chroot_as_postgres(f"{PG_BIN}/pg_ctl -D {PGDATA_IN_ROOTFS} -m fast stop", check=False)

    c_pass = sum(1 for v in c_results.values() if v["status"] == "PASS")
    d_pass = sum(1 for v in d_results.values() if v["status"] == "PASS")
    b_pass_suites = sum(1 for v in b_results.values() if v["status"] == "PASS")

    report = {
        "status": "PASS" if (c_pass == 10 and d_pass == 3 and b_pass_suites == 3) else "FAIL",
        "non_root_perms": perms,
        "socket_only_audit": socket_audit,
        "group_c_rls_10": {"passed": c_pass, "total": 10, "tests": c_results},
        "group_d_research_3": {"passed": d_pass, "total": 3, "tests": d_results},
        "group_b_original_13": {"passed_suites": b_pass_suites, "total_suites": 3, "suites": b_results},
    }
    (WORK / "CL06_PG_VERIFY_RESULT.json").write_text(json.dumps(report, indent=2))
    print("=== CL06 PG VERIFY SUMMARY ===")
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
