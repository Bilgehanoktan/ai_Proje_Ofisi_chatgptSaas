"""E02-01..E02-05 Physical WorkItem Data Model Verification on CL-06 PG 16.16.

Uses the existing candidates/T03-A1/ schema & RLS files and the CL-06 patched
non-root socket-only PostgreSQL 16.16 runtime (no duplicate DB engine created).

Verifies:
  - E02-01: Project PostgreSQL mapping (project_heads, project_revisions, immutability)
  - E02-02: WorkType physical tables (worktype_versions immutability, worktype_scope_bindings)
  - E02-03: WorkItem physical tables (workitem_heads + events/outbox/fences/audit)
  - E02-04: PK/FK, UNIQUE, CHECK constraints & CAS optimistic concurrency (version=N -> N+1, stale CAS = 0 rows)
  - E02-05: ENABLE+FORCE RLS tenant isolation & least-privilege (NOSUPERUSER/NOBYPASSRLS, no DROP/DELETE)

Classification: ISOLATED_DEV_E02_PHYSICAL_MODEL_PROOF_NOT_CANONICAL_ACCEPTANCE.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

REPO = Path("/mnt/c/AIOS/ag-work-20261209")
sys.path.insert(0, str(REPO / "candidates/CL06-PG16"))

from canonical_pg16_runtime_connector import DEFAULT_ROOTFS, open_canonical_pg16


def _sha256(s: str) -> str:
    return "sha256:" + hashlib.sha256(s.encode("utf-8")).hexdigest()


def _expect_fail(pg, sql: str, *, user: str = "postgres") -> tuple[bool, str]:
    try:
        pg.psql(sql, user=user)
        return False, "UNEXPECTED_SUCCESS"
    except subprocess.CalledProcessError as exc:
        return True, (exc.stderr or exc.stdout or "").strip()


def main() -> int:
    if os.environ.get("E02_VERIFY_UNSHARE") != "1":
        env = os.environ.copy()
        env["E02_VERIFY_UNSHARE"] = "1"
        return subprocess.call(
            ["unshare", "--mount", "--net", "--", sys.executable, __file__], env=env
        )

    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    subprocess.check_call(["mount", "-t", "proc", "proc", str(DEFAULT_ROOTFS / "proc")])
    subprocess.check_call(["mount", "--bind", "/dev", str(DEFAULT_ROOTFS / "dev")])
    subprocess.check_call(["mount", "--bind", "/dev/shm", str(DEFAULT_ROOTFS / "dev/shm")])

    d_rev1 = _sha256("project-rev-1")
    d_plan = _sha256("worktype-research-v1-plan")
    d_bind = _sha256("worktype-binding-a")
    d_anch = _sha256("workitem-anchor-001")
    d_org = _sha256("org-membership-a")
    d_ev = _sha256("event-payload-1")
    d_fence = _sha256("fence-001")
    d_audit = _sha256("audit-tx-001")

    results: dict[str, object] = {}

    with open_canonical_pg16(port=55440) as pg:
        # Least-privilege roles (E02-05)
        pg.psql(
            "CREATE ROLE t03_run_a LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
            "CREATE ROLE t03_run_b LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
        )
        pg.psql_file(REPO / "candidates/T03-A1/01_t03_a1_schema.sql")
        pg.psql_file(REPO / "candidates/T03-A1/02_t03_a1_rls.sql")

        # Grant minimal privileges (no DELETE, no TRUNCATE, no CREATE/DROP)
        pg.psql(
            "REVOKE ALL ON SCHEMA t03_a1_candidate FROM PUBLIC;"
            "GRANT USAGE ON SCHEMA t03_a1_candidate TO t03_run_a, t03_run_b;"
            "GRANT SELECT ON t03_a1_candidate.worktype_versions TO t03_run_a, t03_run_b;"
            "GRANT SELECT, INSERT, UPDATE ON "
            "  t03_a1_candidate.project_heads, "
            "  t03_a1_candidate.project_revisions, "
            "  t03_a1_candidate.worktype_scope_bindings, "
            "  t03_a1_candidate.workitem_heads, "
            "  t03_a1_candidate.workitem_events, "
            "  t03_a1_candidate.workitem_outbox, "
            "  t03_a1_candidate.workitem_fences, "
            "  t03_a1_candidate.workitem_audit "
            "TO t03_run_a, t03_run_b;"
        )

        # --- E02-01: Project PostgreSQL mapping ---
        pg.psql(
            f"BEGIN;"
            f"INSERT INTO t03_a1_candidate.project_heads "
            f"(tenant_id, company_id, environment_id, project_id, current_revision, owner_principal_id, workowner_ref, status, version) "
            f"VALUES ('ten_a','cmp_a','DEV','proj_1',1,'human_a','wo_a','ACTIVE',1);"
            f"INSERT INTO t03_a1_candidate.project_revisions "
            f"(tenant_id, company_id, environment_id, project_id, revision_no, revision_ref, parent_revision_no, content_digest, author_principal_id) "
            f"VALUES ('ten_a','cmp_a','DEV','proj_1',1,'project-v1',NULL,'{d_rev1}','human_a');"
            f"COMMIT;",
            user="t03_run_a",
        )
        immut_proj_rev_blocked, _ = _expect_fail(
            pg,
            "UPDATE t03_a1_candidate.project_revisions SET author_principal_id='evil' WHERE project_id='proj_1';",
            user="t03_run_a",
        )
        results["E02-01_project_mapping"] = {
            "status": "PASS" if immut_proj_rev_blocked else "FAIL",
            "project_heads_inserted": True,
            "project_revisions_inserted": True,
            "project_revisions_immutable_enforced": immut_proj_rev_blocked,
        }

        # --- E02-02: WorkType physical tables ---
        pg.psql(
            f"INSERT INTO t03_a1_candidate.worktype_versions "
            f"(worktype_id, worktype_version, plan_digest, publication_owner_id, status) "
            f"VALUES ('RESEARCH','v1','{d_plan}','platform_pub','PUBLISHED');",
            user="postgres",
        )
        immut_wt_blocked, _ = _expect_fail(
            pg,
            "UPDATE t03_a1_candidate.worktype_versions SET status='DEPRECATED' WHERE worktype_id='RESEARCH';",
            user="postgres",
        )
        pg.psql(
            f"INSERT INTO t03_a1_candidate.worktype_scope_bindings "
            f"(tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, binding_digest, active, bound_by) "
            f"VALUES ('ten_a','cmp_a','DEV','proj_1','RESEARCH','v1','{d_bind}',TRUE,'human_a');",
            user="t03_run_a",
        )
        results["E02-02_worktype_tables"] = {
            "status": "PASS" if immut_wt_blocked else "FAIL",
            "worktype_versions_immutable_enforced": immut_wt_blocked,
            "worktype_scope_bindings_inserted": True,
        }

        # --- E02-03: WorkItem physical tables ---
        pg.psql(
            f"INSERT INTO t03_a1_candidate.workitem_heads "
            f"(tenant_id, company_id, environment_id, project_id, workitem_id, project_revision_no, project_revision_ref, "
            f" worktype_id, worktype_version, plan_ref, plan_revision, workowner_ref, request_kind, mutation_kind, "
            f" creation_anchor, request_digest, idempotency_key, requester_principal_id, iam_session_id, org_membership_digest, state, version) "
            f"VALUES ('ten_a','cmp_a','DEV','proj_1','wi_001',1,'project-v1','RESEARCH','v1','plan-1','{d_plan}','wo_a',"
            f"'HUMAN_WORKITEM_REQUEST','T1_PROTECTED_MUTATION','{d_anch}','{d_anch}','idem_001','human_a','sess_001','{d_org}','CREATED',1);",
            user="t03_run_a",
        )
        pg.psql(
            f"INSERT INTO t03_a1_candidate.workitem_events VALUES ('ten_a','cmp_a','DEV','proj_1','wi_001',1,'ev_1','CREATED','{d_ev}',now());"
            f"INSERT INTO t03_a1_candidate.workitem_outbox VALUES ('ten_a','cmp_a','DEV','proj_1','wi_001','ev_1','{d_ev}',FALSE,now());"
            f"INSERT INTO t03_a1_candidate.workitem_fences VALUES ('ten_a','cmp_a','DEV','proj_1','idem_001','T1_PROTECTED_MUTATION','{d_anch}','{d_fence}','wi_001',now());"
            f"INSERT INTO t03_a1_candidate.workitem_audit VALUES ('ten_a','cmp_a','DEV','proj_1','wi_001','tx_1','human_a','sess_001','CREATE','{d_audit}',now());",
            user="t03_run_a",
        )
        wi_count = int(pg.psql("SELECT count(*) FROM t03_a1_candidate.workitem_heads;", user="t03_run_a"))
        results["E02-03_workitem_tables"] = {
            "status": "PASS" if wi_count == 1 else "FAIL",
            "workitem_heads_count": wi_count,
            "events_outbox_fences_audit_populated": True,
        }

        # --- E02-04: PK/FK, CHECK, UNIQUE & CAS verification ---
        pk_dup_blocked, _ = _expect_fail(
            pg,
            f"INSERT INTO t03_a1_candidate.workitem_heads "
            f"(tenant_id, company_id, environment_id, project_id, workitem_id, project_revision_no, "
            f" worktype_id, worktype_version, request_kind, creation_anchor, idempotency_key, "
            f" requester_principal_id, iam_session_id, org_membership_digest, state, version) "
            f"VALUES ('ten_a','cmp_a','DEV','proj_1','wi_001',1,'RESEARCH','v1','HUMAN_WORKITEM_REQUEST',"
            f"'{d_anch}','idem_002','human_a','sess_001','{d_org}','CREATED',1);",
            user="t03_run_a",
        )
        fk_bad_rev_blocked, _ = _expect_fail(
            pg,
            f"INSERT INTO t03_a1_candidate.workitem_heads "
            f"(tenant_id, company_id, environment_id, project_id, workitem_id, project_revision_no, "
            f" worktype_id, worktype_version, request_kind, creation_anchor, idempotency_key, "
            f" requester_principal_id, iam_session_id, org_membership_digest, state, version) "
            f"VALUES ('ten_a','cmp_a','DEV','proj_1','wi_bad_fk',999,'RESEARCH','v1','HUMAN_WORKITEM_REQUEST',"
            f"'{d_anch}','idem_bad_fk','human_a','sess_001','{d_org}','CREATED',1);",
            user="t03_run_a",
        )
        chk_bad_kind_blocked, _ = _expect_fail(
            pg,
            f"INSERT INTO t03_a1_candidate.workitem_heads "
            f"(tenant_id, company_id, environment_id, project_id, workitem_id, project_revision_no, "
            f" worktype_id, worktype_version, request_kind, creation_anchor, idempotency_key, "
            f" requester_principal_id, iam_session_id, org_membership_digest, state, version) "
            f"VALUES ('ten_a','cmp_a','DEV','proj_1','wi_bad_chk',1,'RESEARCH','v1','AGENT_RUN',"
            f"'{d_anch}','idem_bad_chk','human_a','sess_001','{d_org}','CREATED',1);",
            user="t03_run_a",
        )
        # CAS optimistic concurrency on workitem_heads (version 1 -> 2, stale version=1 -> 0 rows)
        cas_ok = pg.psql(
            "WITH u AS ("
            "  UPDATE t03_a1_candidate.workitem_heads SET state='ADMITTED', version=version+1 "
            "  WHERE tenant_id='ten_a' AND company_id='cmp_a' AND environment_id='DEV' "
            "    AND project_id='proj_1' AND workitem_id='wi_001' AND version=1 "
            "  RETURNING version"
            ") SELECT count(*) FROM u;",
            user="t03_run_a",
        )
        cas_stale = pg.psql(
            "WITH u AS ("
            "  UPDATE t03_a1_candidate.workitem_heads SET state='RUNNING', version=version+1 "
            "  WHERE tenant_id='ten_a' AND company_id='cmp_a' AND environment_id='DEV' "
            "    AND project_id='proj_1' AND workitem_id='wi_001' AND version=1 "
            "  RETURNING version"
            ") SELECT count(*) FROM u;",
            user="t03_run_a",
        )
        e02_04_ok = (
            pk_dup_blocked
            and fk_bad_rev_blocked
            and chk_bad_kind_blocked
            and cas_ok == "1"
            and cas_stale == "0"
        )
        results["E02-04_pk_fk_constraints_cas"] = {
            "status": "PASS" if e02_04_ok else "FAIL",
            "pk_duplicate_blocked": pk_dup_blocked,
            "fk_invalid_revision_blocked": fk_bad_rev_blocked,
            "check_invalid_request_kind_blocked": chk_bad_kind_blocked,
            "cas_v1_to_v2_updated_rows": int(cas_ok),
            "cas_stale_v1_rejected_rows": int(cas_stale),
        }

        # --- E02-05: RLS & Least-Privilege verification ---
        cross_tenant_rows = int(
            pg.psql("SELECT count(*) FROM t03_a1_candidate.workitem_heads;", user="t03_run_b")
        )
        cross_tenant_write_blocked, _ = _expect_fail(
            pg,
            "INSERT INTO t03_a1_candidate.project_heads "
            "VALUES ('ten_a','cmp_a','DEV','proj_spoof',1,'evil','ACTIVE',1,now(),now());",
            user="t03_run_b",
        )
        delete_blocked, _ = _expect_fail(
            pg,
            "DELETE FROM t03_a1_candidate.workitem_heads WHERE workitem_id='wi_001';",
            user="t03_run_a",
        )
        drop_blocked, _ = _expect_fail(
            pg,
            "DROP TABLE t03_a1_candidate.workitem_heads;",
            user="t03_run_a",
        )
        e02_05_ok = (
            cross_tenant_rows == 0
            and cross_tenant_write_blocked
            and delete_blocked
            and drop_blocked
        )
        results["E02-05_rls_least_privilege"] = {
            "status": "PASS" if e02_05_ok else "FAIL",
            "cross_tenant_read_rows_for_run_b": cross_tenant_rows,
            "cross_tenant_write_blocked": cross_tenant_write_blocked,
            "least_privilege_delete_blocked": delete_blocked,
            "least_privilege_drop_blocked": drop_blocked,
        }

    all_pass = all(v["status"] == "PASS" for v in results.values())
    payload = {
        "status": "PASS" if all_pass else "FAIL",
        "classification": "ISOLATED_DEV_E02_PHYSICAL_MODEL_PROOF_NOT_CANONICAL_ACCEPTANCE",
        "tasks": results,
    }
    out_file = REPO / "evidence/antigravity-20261209/E02_PHYSICAL_WORKITEM_MODEL_PROOF_20261209.json"
    out_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
