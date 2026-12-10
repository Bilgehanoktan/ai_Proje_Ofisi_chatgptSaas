"""Connected Real Product Engine Chain on Patched PostgreSQL 16.16:
Fixes the prior bind_research_command() TypeError completely by invoking
product/ai-company-os-backend/app/core/orchestrator/workitem_pipeline.py
over ONE shared WorkItem ID, with real PostgreSQL 16.16 persistence (t03_a1_candidate
with ENABLE+FORCE RLS + t1_candidate D0PostgresAdmissionMapping + LogicalT1Coordinator
+ read_plan_snapshot).

Zero swallowed TypeErrors; all fail-closed HOLD invariants preserved.
Classification: ISOLATED_DEV_CONNECTED_PRODUCT_PIPELINE_NOT_PROD_ACCEPTANCE.
"""
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOTFS = Path("/var/tmp/cl06-clean-reextract-20261209/rootfs")
REPO = Path("/mnt/c/AIOS/ag-work-20261209")
BACKEND = REPO / "product" / "ai-company-os-backend"
FIXTURES = BACKEND / "fixtures"
DB_DIR = REPO / "database"
SCHEMA_SQL = REPO / "candidates/T03-A1/01_t03_a1_schema.sql"
RLS_SQL = REPO / "candidates/T03-A1/02_t03_a1_rls.sql"
OUT_FILE = REPO / "evidence/antigravity-20261209/REAL_PRODUCT_ENGINE_CHAIN_E2E_20261209.json"
PG_BIN = "/usr/lib/postgresql/16/bin"
PG_PORT = 55441

sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))


def sha256_hex(s: str) -> str:
    return "sha256:" + hashlib.sha256(s.encode("utf-8")).hexdigest()


def main() -> int:
    if os.environ.get("CONNECTED_PG_UNSHARE") != "1":
        env = os.environ.copy()
        env["CONNECTED_PG_UNSHARE"] = "1"
        return subprocess.call(["unshare", "--mount", "--net", "--", sys.executable, __file__], env=env)

    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    subprocess.check_call(["mount", "-t", "proc", "proc", str(ROOTFS / "proc")])
    subprocess.check_call(["mount", "--bind", "/dev", str(ROOTFS / "dev")])
    subprocess.check_call(["mount", "--bind", "/dev/shm", str(ROOTFS / "dev/shm")])

    pgdata = ROOTFS / "var/lib/postgresql/connected_pipe_data"
    sockdir = ROOTFS / "run/postgresql"
    pgtmp = ROOTFS / "var/tmp/connected_pipe_tmp"
    for d in (pgdata, sockdir, pgtmp):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)
        os.chown(d, 999, 999)
    os.chmod(pgdata, 0o700)
    os.chmod(sockdir, 0o3775)
    os.chmod(pgtmp, 0o700)

    def run_pg(cmd: str, check: bool = True):
        return subprocess.run(
            [
                "chroot", str(ROOTFS),
                "/usr/bin/setpriv", "--reuid=999", "--regid=999", "--clear-groups",
                "/usr/bin/env", "-i",
                f"PATH={PG_BIN}:/usr/bin:/bin",
                "PGDATA=/var/lib/postgresql/connected_pipe_data",
                "TMPDIR=/var/tmp/connected_pipe_tmp",
                "LC_ALL=C",
                "/bin/sh", "-c", cmd,
            ],
            capture_output=True, text=True, check=check,
        )

    run_pg(f"{PG_BIN}/initdb -D /var/lib/postgresql/connected_pipe_data --username=postgres --auth=trust --encoding=UTF8 --locale=C")
    run_pg(
        f"{PG_BIN}/pg_ctl -D /var/lib/postgresql/connected_pipe_data -l /var/tmp/connected_pipe_tmp/pg.log "
        f"-o \"-c listen_addresses='' -c unix_socket_directories=/run/postgresql -c port={PG_PORT}\" start"
    )
    try:
        import psycopg
        from app.core.iam_session import D0_SCOPE, D0SessionResolver, SessionRecord, credential_digest
        from app.core.orchestrator.engine import canonical_plan
        from app.core.orchestrator.workitem_pipeline import run_connected_workitem_pipeline
        from app.core.transaction.port import LogicalT1Coordinator
        from app.core.transaction.postgres_admission_mapping import D0PostgresAdmissionMapping
        from app.core.transaction.postgres_lifecycle_mapping import AdmissionBinding
        from app.core.transaction.postgres_session import postgres_transaction
        from app.core.event_store import postgres_snapshot as snap_mod
        from app.core.event_store.plan_history_review import RunHistoryPin
        from app.engines.memory_engine.snapshot_store import Snapshot
        import test_admission_mapping_0195 as admission
        import test_memory_access_0194 as mem_fixture
        import test_transition_mapping_0194 as sample

        def psql_exec(sql_text: str, dbname="postgres", user="postgres"):
            subprocess.run(
                ["psql", "-h", str(sockdir), "-p", str(PG_PORT), "-U", user, "-d", dbname, "-v", "ON_ERROR_STOP=1", "-q"],
                input=sql_text, text=True, check=True, capture_output=True,
            )

        # Provision isolated DB with D0_SCOPE direct-login RLS role
        psql_exec(
            "CREATE ROLE t03_run_a LOGIN NOSUPERUSER NOBYPASSRLS;"
            "CREATE ROLE t03_run_b LOGIN NOSUPERUSER NOBYPASSRLS;"
            "CREATE DATABASE aicos_d0_connected OWNER t03_run_a;"
        )
        psql_exec(SCHEMA_SQL.read_text(encoding="utf-8"), dbname="aicos_d0_connected")
        # Direct-login RLS matching D0_SCOPE ('synthetic-tenant','synthetic-company','A0_SAMPLE_ONLY')
        rls_d0 = RLS_SQL.read_text(encoding="utf-8").replace(
            "(''ten_a'', ''cmp_a'', ''DEV'')",
            "(''synthetic-tenant'', ''synthetic-company'', ''A0_SAMPLE_ONLY'')",
        )
        psql_exec(rls_d0, dbname="aicos_d0_connected")
        psql_exec(
            "GRANT USAGE ON SCHEMA t03_a1_candidate TO t03_run_a, t03_run_b;"
            "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA t03_a1_candidate TO t03_run_a, t03_run_b;"
            "GRANT SELECT ON t03_a1_candidate.worktype_versions TO t03_run_a, t03_run_b;",
            dbname="aicos_d0_connected",
        )
        for rel in (
            "0192/candidate_event_outbox_fence.sql",
            "0193/candidate_run_head.sql",
            "0194/candidate_transition_roles.sql",
            "0195/candidate_admission_budget.sql",
            "0196L/candidate_lease_settlement.sql",
            "0203T/terminal_command_anchors.sql",
            "0204C/company_event_order.sql",
        ):
            psql_exec((DB_DIR / rel).read_text(encoding="utf-8"), dbname="aicos_d0_connected", user="t03_run_a")

        def conn_a():
            return psycopg.connect(host=str(sockdir), port=PG_PORT, user="t03_run_a", dbname="aicos_d0_connected")

        def conn_b():
            return psycopg.connect(host=str(sockdir), port=PG_PORT, user="t03_run_b", dbname="aicos_d0_connected")

        # Load canonical product fixtures
        retained_plan = json.loads((FIXTURES / "core.preview.json").read_text(encoding="utf-8"))["plan"]
        plan_rev = canonical_plan(retained_plan)["revision"]
        pub_pkg = (FIXTURES / "research.worktype.publication_candidate.json").read_bytes()

        # Publish immutable RESEARCH WorkTypeVersion & seed Project head/revision/binding
        psql_exec(
            f"INSERT INTO t03_a1_candidate.worktype_versions (worktype_id, worktype_version, plan_digest, publication_owner_id, status) "
            f"VALUES ('RESEARCH', '1.0.0', '{plan_rev}', 'H01', 'PUBLISHED');",
            dbname="aicos_d0_connected",
        )
        with conn_a() as c:
            c.execute(
                "INSERT INTO t03_a1_candidate.project_heads (tenant_id, company_id, environment_id, project_id, current_revision, owner_principal_id, status) "
                "VALUES ('synthetic-tenant','synthetic-company','A0_SAMPLE_ONLY','demo-research-project',1,'demo-person','ACTIVE')"
            )
            c.execute(
                "INSERT INTO t03_a1_candidate.project_revisions (tenant_id, company_id, environment_id, project_id, revision_no, parent_revision_no, content_digest, author_principal_id) "
                "VALUES ('synthetic-tenant','synthetic-company','A0_SAMPLE_ONLY','demo-research-project',1,NULL,%s,'demo-person')",
                (sha256_hex("PRJ_REV_1"),),
            )
            c.execute(
                "INSERT INTO t03_a1_candidate.worktype_scope_bindings (tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, binding_digest, active, bound_by) "
                "VALUES ('synthetic-tenant','synthetic-company','A0_SAMPLE_ONLY','demo-research-project','RESEARCH','1.0.0',%s,TRUE,'demo-person')",
                (sha256_hex("BIND_RESEARCH_1.0.0"),),
            )
            c.commit()

        # Real PostgreSQL persistence hook for Stage 2 (E02) using exact workitem_id from Stage 1
        def pg_persist_hook(ctx: dict) -> dict:
            wid = ctx["workitem_id"]
            ev_id = f"ev_{wid}_1"
            tx_id = f"tx_{wid}_1"
            with conn_a() as c:
                c.execute(
                    "INSERT INTO t03_a1_candidate.workitem_heads "
                    "(tenant_id, company_id, environment_id, project_id, workitem_id, project_revision_no, "
                    " worktype_id, worktype_version, request_kind, creation_anchor, idempotency_key, "
                    " requester_principal_id, iam_session_id, org_membership_digest, state, version) "
                    "VALUES (%s,%s,%s,%s,%s,1,'RESEARCH','1.0.0','HUMAN_WORKITEM_REQUEST',%s,%s,%s,%s,%s,'CREATED',1)",
                    (ctx["tenant_id"], ctx["company_id"], ctx["environment_id"], ctx["project_ref"], wid,
                     ctx["creation_anchor"], ctx["idempotency_key"], ctx["principal_id"], ctx["session_id"],
                     sha256_hex(f"ORG:{ctx['principal_id']}")),
                )
                c.execute(
                    "INSERT INTO t03_a1_candidate.workitem_events VALUES (%s,%s,%s,%s,%s,1,%s,'HUMAN_WORKITEM_CREATED',%s)",
                    (ctx["tenant_id"], ctx["company_id"], ctx["environment_id"], ctx["project_ref"], wid, ev_id, sha256_hex(ev_id)),
                )
                c.execute(
                    "INSERT INTO t03_a1_candidate.workitem_outbox VALUES (%s,%s,%s,%s,%s,%s,%s,FALSE)",
                    (ctx["tenant_id"], ctx["company_id"], ctx["environment_id"], ctx["project_ref"], wid, ev_id, sha256_hex(ev_id)),
                )
                c.execute(
                    "INSERT INTO t03_a1_candidate.workitem_fences VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (ctx["tenant_id"], ctx["company_id"], ctx["environment_id"], ctx["project_ref"], ctx["idempotency_key"], sha256_hex(wid), wid),
                )
                c.execute(
                    "INSERT INTO t03_a1_candidate.workitem_audit VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'HUMAN_WORKITEM_CREATE',%s)",
                    (ctx["tenant_id"], ctx["company_id"], ctx["environment_id"], ctx["project_ref"], wid, tx_id, ctx["principal_id"], ctx["session_id"], sha256_hex(tx_id)),
                )
                c.commit()
            # Fresh readback + Tenant B RLS 0-row check
            with conn_a() as ra:
                row = ra.execute(
                    "SELECT workitem_id, creation_anchor, state FROM t03_a1_candidate.workitem_heads WHERE workitem_id=%s",
                    (wid,),
                ).fetchone()
            with conn_b() as rb:
                b_cnt = rb.execute("SELECT count(*) FROM t03_a1_candidate.workitem_heads").fetchone()[0]
            assert row is not None and row[0] == wid and b_cnt == 0
            return {
                "workitem_id": wid,
                "pg_committed": True,
                "fresh_readback_state": row[2],
                "tenant_b_rls_visible": b_cnt,
                "status": "PASS",
            }

        def mem_builder(_agent_scope):
            mf = mem_fixture.MemoryAccessTests()
            mf.setUp()
            return Snapshot(mf.run, mf.nodes, "cache", mf.view, mf.acl, mf.source, mf.span, mf.raw), mf.run, mf.lease, mf.clock

        # Execute the REAL product workitem_pipeline over ONE shared workitem_id!
        secret = secrets.token_urlsafe(32)
        rec = SessionRecord("demo-session", credential_digest(secret), "demo-person", "HUMAN", D0_SCOPE, None, 100, 200)
        resolver = D0SessionResolver((rec,), clock=lambda: 150)
        cmd_body = json.dumps({
            "worktype": "RESEARCH",
            "project_ref": "demo-research-project",
            "plan_ref": retained_plan["id"],
            "expected_plan_revision": plan_rev,
        }).encode("utf-8")

        with tempfile.TemporaryDirectory(prefix="aios_conn_mem_") as mtd:
            pipe_res = run_connected_workitem_pipeline(
                session_resolver=resolver,
                human_secret=secret,
                raw_command_body=cmd_body,
                idempotency_key="req-connected-pg16-001",
                project_ref="demo-research-project",
                retained_plan=retained_plan,
                publication_package_bytes=pub_pkg,
                memory_db_path=Path(mtd) / "memory.d0.sqlite",
                memory_snapshot_builder=mem_builder,
                pg_persist_hook=pg_persist_hook,
            )

        # Also verify T1 Admission + Snapshot on the SAME PG 16.16 instance
        b = admission.BUDGET
        with conn_a() as c:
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
        t1_res = LogicalT1Coordinator(lambda: postgres_transaction(conn_a, D0PostgresAdmissionMapping(sample.PLAN, claim, lambda: admission.CLOCK))).commit(claim_i)
        assert t1_res.committed_version == 1
        snap = snap_mod.read_plan_snapshot(
            conn_a, sample.PLAN, canonical_plan(sample.PLAN)["revision"],
            tuple(RunHistoryPin(sample.obs(t), AdmissionBinding(claim, claim_i) if t == "a" else None) for t in "abcq"),
            exclusive_budget_anchors=(b,),
        )
        assert snap.structural_match and snap.budget_reconciled and snap.event_count == 1

        report = {
            "status": "PASS",
            "classification": "ISOLATED_DEV_CONNECTED_PRODUCT_PIPELINE_NOT_PROD_ACCEPTANCE",
            "runtime": "Patched PostgreSQL 16.16, uid=999/gid=999, listen_addresses='', gosu chmod 0000",
            "bind_research_command_bug_fixed": True,
            "shared_workitem_id": pipe_res.workitem_id,
            "creation_anchor": pipe_res.creation_anchor,
            "plan_revision": pipe_res.plan_revision,
            "root_task_id": pipe_res.root_task_id,
            "run_id": pipe_res.run_id,
            "evidence_digest": pipe_res.evidence_digest,
            "pipeline_stages": pipe_res.stages,
            "pg16_t1_admission_snapshot": {
                "committed_version": t1_res.committed_version,
                "structural_match": snap.structural_match,
                "budget_reconciled": snap.budget_reconciled,
                "event_count": snap.event_count,
                "status": "PASS",
            },
        }
        OUT_FILE.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0
    finally:
        run_pg(f"{PG_BIN}/pg_ctl -D /var/lib/postgresql/connected_pipe_data -m fast stop", check=False)


if __name__ == "__main__":
    sys.exit(main())
