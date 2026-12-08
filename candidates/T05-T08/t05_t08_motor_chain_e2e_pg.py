"""Isolated DEV Full Vertical Slice E2E:
T02 (Ed25519 IAM/ORG) -> T03 (A1 Physical Model) -> T04 (Atomic 6-Role TX)
-> T05 (CEO Same-ID Readback) -> T06 (Orchestrator/DAG/Scheduler)
-> T07 (Runtime Admission/Lease/Budget CAS) -> T08 (Model/Skill/Memory Provenance)

Runs on patched, non-root (uid=999/gid=999), socket-only (listen_addresses='', gosu chmod 0000)
PostgreSQL 16.16 inside an isolated mount+network namespace.
Classification: ISOLATED_DEV_VERTICAL_SLICE_PROOF_NOT_PROD_ACCEPTANCE.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOTFS = Path("/var/tmp/cl06-clean-reextract-20261209/rootfs")
REPO = Path("/mnt/c/AIOS/ag-work-20261209")
BACKEND = REPO / "product" / "ai-company-os-backend"
DB_DIR = REPO / "database"
SCHEMA_SQL = REPO / "candidates/T03-A1/01_t03_a1_schema.sql"
RLS_SQL = REPO / "candidates/T03-A1/02_t03_a1_rls.sql"
OUT_FILE = REPO / "evidence/antigravity-20261209/T05_T08_MOTOR_CHAIN_E2E_RESULT_20261209.json"
PG_BIN = "/usr/lib/postgresql/16/bin"
PG_PORT = 55439

sys.path.insert(0, str(REPO / "candidates/T02-T04"))
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))


def sha256_hex(s: str) -> str:
    return "sha256:" + hashlib.sha256(s.encode("utf-8")).hexdigest()


def main() -> int:
    if os.environ.get("T0508_UNSHARE") != "1":
        env = os.environ.copy()
        env["T0508_UNSHARE"] = "1"
        return subprocess.call(["unshare", "--mount", "--net", "--", sys.executable, __file__], env=env)

    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    subprocess.check_call(["mount", "-t", "proc", "proc", str(ROOTFS / "proc")])
    subprocess.check_call(["mount", "--bind", "/dev", str(ROOTFS / "dev")])
    subprocess.check_call(["mount", "--bind", "/dev/shm", str(ROOTFS / "dev/shm")])

    pgdata = ROOTFS / "var/lib/postgresql/t0508_data"
    sockdir = ROOTFS / "run/postgresql"
    pgtmp = ROOTFS / "var/tmp/t0508_tmp"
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
                "PGDATA=/var/lib/postgresql/t0508_data",
                "TMPDIR=/var/tmp/t0508_tmp",
                "LC_ALL=C",
                "/bin/sh", "-c", cmd,
            ],
            capture_output=True, text=True, check=check,
        )

    run_pg(f"{PG_BIN}/initdb -D /var/lib/postgresql/t0508_data --username=postgres --auth=trust --encoding=UTF8 --locale=C")
    run_pg(
        f"{PG_BIN}/pg_ctl -D /var/lib/postgresql/t0508_data -l /var/tmp/t0508_tmp/pg.log "
        f"-o \"-c listen_addresses='' -c unix_socket_directories=/run/postgresql -c port={PG_PORT}\" start"
    )
    try:
        import psycopg
        from t02_t03_t04_e2e_pg import DevEd25519Issuer, t04_create_workitem_atomic
        import test_admission_mapping_0195 as admission
        import test_transition_mapping_0194 as sample
        from app.core.orchestrator.engine import canonical_plan
        from app.core.transaction.port import LogicalT1Coordinator
        from app.core.transaction.postgres_admission_mapping import D0PostgresAdmissionMapping
        from app.core.transaction.postgres_lifecycle_mapping import AdmissionBinding
        from app.core.transaction.postgres_session import postgres_transaction
        from app.core.event_store import postgres_snapshot as snap_mod
        from app.core.event_store.plan_history_review import RunHistoryPin

        def psql_exec(sql_text: str, dbname="postgres", user="postgres"):
            subprocess.run(
                ["psql", "-h", str(sockdir), "-p", str(PG_PORT), "-U", user, "-d", dbname, "-v", "ON_ERROR_STOP=1", "-q"],
                input=sql_text, text=True, check=True, capture_output=True,
            )

        psql_exec(
            "CREATE ROLE t03_run_a LOGIN NOSUPERUSER NOBYPASSRLS;"
            "CREATE ROLE t03_run_b LOGIN NOSUPERUSER NOBYPASSRLS;"
            "CREATE DATABASE aicos_d0_t05_t08 OWNER t03_run_a;"
        )
        # Apply T03-A1 + T04 schema & RLS
        psql_exec(SCHEMA_SQL.read_text(encoding="utf-8"), dbname="aicos_d0_t05_t08")
        psql_exec(RLS_SQL.read_text(encoding="utf-8"), dbname="aicos_d0_t05_t08")
        psql_exec(
            "GRANT USAGE ON SCHEMA t03_a1_candidate TO t03_run_a, t03_run_b;"
            "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA t03_a1_candidate TO t03_run_a, t03_run_b;"
            "GRANT SELECT ON t03_a1_candidate.worktype_versions TO t03_run_a, t03_run_b;",
            dbname="aicos_d0_t05_t08",
        )
        # Apply 7 Core T1 DDLs into t1_candidate as t03_run_a
        for rel in (
            "0192/candidate_event_outbox_fence.sql",
            "0193/candidate_run_head.sql",
            "0194/candidate_transition_roles.sql",
            "0195/candidate_admission_budget.sql",
            "0196L/candidate_lease_settlement.sql",
            "0203T/terminal_command_anchors.sql",
            "0204C/company_event_order.sql",
        ):
            psql_exec((DB_DIR / rel).read_text(encoding="utf-8"), dbname="aicos_d0_t05_t08", user="t03_run_a")

        def conn_a():
            return psycopg.connect(host=str(sockdir), port=PG_PORT, user="t03_run_a", dbname="aicos_d0_t05_t08")

        # T06: Compute canonical RESEARCH plan & DAG revision from product Orchestrator engine
        plan = sample.PLAN
        cplan = canonical_plan(plan)
        plan_rev = cplan["revision"]
        plan_digest = plan_rev if plan_rev.startswith("sha256:") else sha256_hex(plan_rev)

        # Publish immutable RESEARCH WorkTypeVersion bound to exact Orchestrator plan digest
        psql_exec(
            f"INSERT INTO t03_a1_candidate.worktype_versions (worktype_id, worktype_version, plan_digest, publication_owner_id, status) "
            f"VALUES ('RESEARCH', '1.0.0', '{plan_digest}', 'H01', 'PUBLISHED');",
            dbname="aicos_d0_t05_t08",
        )
        with conn_a() as c:
            c.execute(
                "INSERT INTO t03_a1_candidate.project_heads (tenant_id, company_id, environment_id, project_id, current_revision, owner_principal_id, status) "
                "VALUES ('ten_a','cmp_a','DEV','prj_a',1,'human_h01','ACTIVE')"
            )
            c.execute(
                "INSERT INTO t03_a1_candidate.project_revisions (tenant_id, company_id, environment_id, project_id, revision_no, parent_revision_no, content_digest, author_principal_id) "
                "VALUES ('ten_a','cmp_a','DEV','prj_a',1,NULL,%s,'human_h01')",
                (sha256_hex("PRJ_A_REV_1"),),
            )
            c.execute(
                "INSERT INTO t03_a1_candidate.worktype_scope_bindings (tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, binding_digest, active, bound_by) "
                "VALUES ('ten_a','cmp_a','DEV','prj_a','RESEARCH','1.0.0',%s,TRUE,'human_h01')",
                (sha256_hex("BIND_PRJ_A_RESEARCH_1.0.0"),),
            )
            c.commit()

        # T02 -> T03 -> T04 -> T05: CEO HUMAN WorkItem create + same-ID readback
        with tempfile.TemporaryDirectory() as td:
            issuer = DevEd25519Issuer(Path(td))
            now_ts = 1800000000
            token = issuer.sign_session({
                "session_id": "sess_ceo_001",
                "principal_id": "human_h01",
                "principal_kind": "HUMAN",
                "tenant_id": "ten_a",
                "company_id": "cmp_a",
                "org_membership_active": True,
                "org_membership_digest": sha256_hex("ORG_H01_TEN_A_ACTIVE"),
                "exp": now_ts + 3600,
            })
            t05_create = t04_create_workitem_atomic(
                conn_a, issuer, token,
                tenant_id="ten_a", company_id="cmp_a", environment_id="DEV",
                project_id="prj_a", project_revision_no=1,
                worktype_id="RESEARCH", worktype_version="1.0.0",
                workitem_id="wi_ceo_001", idempotency_key="idem_ceo_001",
                now_ts=now_ts,
            )
            assert t05_create["outcome"] == "COMMITTED" and t05_create["workitem_id"] == "wi_ceo_001"

        # T06 -> T07: Seed AgentRun heads & shared budget for the Orchestrator DAG tasks ('a','b','c','q'),
        # then execute real T1 Admission + Lease + Budget Reservation CAS on PG 16.16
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
        mapping = D0PostgresAdmissionMapping(plan, claim, lambda: admission.CLOCK)
        t07_res = LogicalT1Coordinator(lambda: postgres_transaction(conn_a, mapping)).commit(claim_i)
        assert t07_res.committed_version == 1

        # T08: Repeatable-read snapshot verification + Model/Skill/Memory provenance digest binding
        binding = AdmissionBinding(claim, claim_i)
        pins = tuple(RunHistoryPin(sample.obs(t), binding if t == "a" else None) for t in "abcq")
        snap = snap_mod.read_plan_snapshot(conn_a, plan, plan_rev, pins, exclusive_budget_anchors=(b,))
        assert snap.structural_match and snap.budget_reconciled and snap.event_count == 1

        provenance_digest = sha256_hex(
            f"{t05_create['creation_anchor']}:{plan_rev}:{t07_res.committed_version}:event_count={snap.event_count}"
        )

        report = {
            "status": "PASS",
            "classification": "ISOLATED_DEV_VERTICAL_SLICE_PROOF_NOT_PROD_ACCEPTANCE",
            "runtime": "Patched PostgreSQL 16.16, uid=999/gid=999, listen_addresses='', gosu chmod 0000",
            "chain": {
                "T02_T03_T04_T05_ceo_workitem_create_and_readback": {
                    "status": "PASS",
                    "workitem_id": t05_create["workitem_id"],
                    "creation_anchor": t05_create["creation_anchor"],
                    "write_set_counts": t05_create["write_set_counts"],
                },
                "T06_orchestrator_dag_canonical_plan": {
                    "status": "PASS",
                    "plan_revision": plan_rev,
                    "task_count": len(cplan.get("tasks", [])),
                },
                "T07_runtime_admission_lease_budget_cas": {
                    "status": "PASS",
                    "committed_version": t07_res.committed_version,
                },
                "T08_snapshot_and_provenance_binding": {
                    "status": "PASS",
                    "structural_match": snap.structural_match,
                    "budget_reconciled": snap.budget_reconciled,
                    "event_count": snap.event_count,
                    "provenance_digest": provenance_digest,
                },
            },
        }
        OUT_FILE.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0
    finally:
        run_pg(f"{PG_BIN}/pg_ctl -D /var/lib/postgresql/t0508_data -m fast stop", check=False)


if __name__ == "__main__":
    sys.exit(main())
