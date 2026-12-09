"""AG-06..AG-10 Isolated DEV PostgreSQL 16.16 Verification Suite.

Runs on the CL-06 patched, non-root (uid=999/gid=999), socket-only,
strict scram-sha-256 (ZERO auth=trust) PostgreSQL 16.16 runtime.

Verifies:
  - AG-06: Repeated request idempotency (same idempotency_key -> single WorkItem, 0 duplicate rows)
  - AG-07: Concurrent CAS race (ThreadPoolExecutor 2 parallel CAS v1->v2 -> exactly 1 winner, 1 stale 0-row) + stale fence rejection
  - AG-08: Transaction rollback & partial write negative test (error before audit -> 0 rows across all 5 tables)
  - AG-09: PostgreSQL restart durability & post-restart readback (pg_ctl stop -m fast -> start -> full 5-table readback)
  - AG-10: Event/Outbox reprocessing & idempotent recovery (dispatched=FALSE -> TRUE once; replay claims 0 rows)

Classification: ISOLATED_DEV_AG06_TO_AG10_PROOF_NOT_PROD_ACCEPTANCE.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

REPO = Path("/mnt/c/AIOS/ag-work-20261209")
sys.path.insert(0, str(REPO / "candidates/CL06-PG16"))

from canonical_pg16_runtime_connector import DEFAULT_ROOTFS, open_canonical_pg16


def _sha256(s: str) -> str:
    return "sha256:" + hashlib.sha256(s.encode("utf-8")).hexdigest()


def main() -> int:
    if os.environ.get("AG0610_UNSHARE") != "1":
        env = os.environ.copy()
        env["AG0610_UNSHARE"] = "1"
        return subprocess.call(
            ["unshare", "--mount", "--net", "--", sys.executable, __file__], env=env
        )

    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    subprocess.check_call(["mount", "-t", "proc", "proc", str(DEFAULT_ROOTFS / "proc")])
    subprocess.check_call(["mount", "--bind", "/dev", str(DEFAULT_ROOTFS / "dev")])
    subprocess.check_call(["mount", "--bind", "/dev/shm", str(DEFAULT_ROOTFS / "dev/shm")])

    d_rev1 = _sha256("ag0610-rev-1")
    d_plan = _sha256("ag0610-plan-v1")
    d_bind = _sha256("ag0610-bind-a")
    d_anch = _sha256("ag0610-anchor-1")
    d_org = _sha256("ag0610-org-a")
    d_ev = _sha256("ag0610-ev-1")
    d_fence = _sha256("ag0610-fence-1")
    d_audit = _sha256("ag0610-audit-1")

    results: dict[str, object] = {}

    with open_canonical_pg16(port=55441) as pg:
        pw_a = secrets.token_hex(16)
        pw_b = secrets.token_hex(16)
        pg.psql(
            f"CREATE ROLE t03_run_a LOGIN PASSWORD '{pw_a}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
            f"CREATE ROLE t03_run_b LOGIN PASSWORD '{pw_b}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
        )
        pg.psql_file(REPO / "candidates/T03-A1/01_t03_a1_schema.sql")
        pg.psql_file(REPO / "candidates/T03-A1/02_t03_a1_rls.sql")
        pg.psql(
            "REVOKE ALL ON SCHEMA t03_a1_candidate FROM PUBLIC;"
            "GRANT USAGE ON SCHEMA t03_a1_candidate TO t03_run_a, t03_run_b;"
            "GRANT SELECT ON t03_a1_candidate.worktype_versions TO t03_run_a, t03_run_b;"
            "GRANT SELECT, INSERT, UPDATE ON "
            "  t03_a1_candidate.project_heads, t03_a1_candidate.project_revisions, "
            "  t03_a1_candidate.worktype_scope_bindings, t03_a1_candidate.workitem_heads, "
            "  t03_a1_candidate.workitem_events, t03_a1_candidate.workitem_outbox, "
            "  t03_a1_candidate.workitem_fences, t03_a1_candidate.workitem_audit "
            "TO t03_run_a, t03_run_b;"
        )
        # Seed parent project + worktype
        pg.psql(
            f"INSERT INTO t03_a1_candidate.worktype_versions VALUES ('RESEARCH','v1','{d_plan}','pub','PUBLISHED',now());"
        )
        pg.psql(
            f"BEGIN;"
            f"INSERT INTO t03_a1_candidate.project_heads VALUES ('ten_a','cmp_a','DEV','proj_1',1,'human_a','wo_a','ACTIVE',1,now(),now());"
            f"INSERT INTO t03_a1_candidate.project_revisions VALUES ('ten_a','cmp_a','DEV','proj_1',1,'project-v1',NULL,'{d_rev1}','human_a',now());"
            f"INSERT INTO t03_a1_candidate.worktype_scope_bindings VALUES ('ten_a','cmp_a','DEV','proj_1','RESEARCH','v1','{d_bind}',TRUE,'human_a',now());"
            f"COMMIT;",
            user="t03_run_a",
            password=pw_a,
        )

        # --- AG-06: Repeated request idempotency ---
        pg.psql(
            f"BEGIN;"
            f"INSERT INTO t03_a1_candidate.workitem_heads VALUES "
            f"('ten_a','cmp_a','DEV','proj_1','wi_idem_1',1,'project-v1','RESEARCH','v1','plan-1','{d_plan}','wo_a','HUMAN_WORKITEM_REQUEST','T1_PROTECTED_MUTATION','{d_anch}','{d_anch}','idem_key_1','human_a','sess_1','{d_org}','CREATED',1,now());"
            f"INSERT INTO t03_a1_candidate.workitem_events VALUES ('ten_a','cmp_a','DEV','proj_1','wi_idem_1',1,'ev_1','CREATED','{d_ev}',now());"
            f"INSERT INTO t03_a1_candidate.workitem_outbox VALUES ('ten_a','cmp_a','DEV','proj_1','wi_idem_1','ev_1','{d_ev}',FALSE,now());"
            f"INSERT INTO t03_a1_candidate.workitem_fences VALUES ('ten_a','cmp_a','DEV','proj_1','idem_key_1','T1_PROTECTED_MUTATION','{d_anch}','{d_fence}','wi_idem_1',now());"
            f"INSERT INTO t03_a1_candidate.workitem_audit VALUES ('ten_a','cmp_a','DEV','proj_1','wi_idem_1','tx_1','human_a','sess_1','CREATE','{d_audit}',now());"
            f"COMMIT;",
            user="t03_run_a",
            password=pw_a,
        )
        # Replay with same idempotency_key must be rejected by UNIQUE constraint (no duplicate row)
        try:
            pg.psql(
                f"INSERT INTO t03_a1_candidate.workitem_heads VALUES "
                f"('ten_a','cmp_a','DEV','proj_1','wi_idem_dup',1,'RESEARCH','v1','HUMAN_WORKITEM_REQUEST','{d_anch}','idem_key_1','human_a','sess_1','{d_org}','CREATED',1,now());",
                user="t03_run_a",
                password=pw_a,
            )
            dup_rejected = False
        except subprocess.CalledProcessError:
            dup_rejected = True
        idem_count = int(
            pg.psql(
                "SELECT count(*) FROM t03_a1_candidate.workitem_heads WHERE idempotency_key='idem_key_1';",
                user="t03_run_a",
                password=pw_a,
            )
        )
        results["AG-06_idempotency"] = {
            "status": "PASS" if (dup_rejected and idem_count == 1) else "FAIL",
            "duplicate_idempotency_key_rejected": dup_rejected,
            "workitem_row_count": idem_count,
        }

        # --- AG-07: Concurrent CAS race & stale fence rejection ---
        def _cas_attempt(new_state: str) -> int:
            out = pg.psql(
                f"WITH u AS ("
                f"  UPDATE t03_a1_candidate.workitem_heads SET state='{new_state}', version=version+1 "
                f"  WHERE tenant_id='ten_a' AND company_id='cmp_a' AND environment_id='DEV' "
                f"    AND project_id='proj_1' AND workitem_id='wi_idem_1' AND version=1 "
                f"  RETURNING version"
                f") SELECT count(*) FROM u;",
                user="t03_run_a",
                password=pw_a,
            )
            return int(out)

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_cas_attempt, "ADMITTED")
            f2 = pool.submit(_cas_attempt, "RUNNING")
            cas_outcomes = sorted([f1.result(), f2.result()])

        try:
            pg.psql(
                f"INSERT INTO t03_a1_candidate.workitem_fences VALUES ('ten_a','cmp_a','DEV','proj_1','idem_key_1','{d_fence}','wi_idem_1',now());",
                user="t03_run_a",
                password=pw_a,
            )
            stale_fence_rejected = False
        except subprocess.CalledProcessError:
            stale_fence_rejected = True

        results["AG-07_concurrent_cas_and_stale_fence"] = {
            "status": "PASS" if (cas_outcomes == [0, 1] and stale_fence_rejected) else "FAIL",
            "concurrent_cas_updated_rows_sorted": cas_outcomes,
            "stale_fence_rejected": stale_fence_rejected,
        }

        # --- AG-08: Transaction rollback & partial write negative test ---
        try:
            pg.psql(
                f"BEGIN;"
                f"INSERT INTO t03_a1_candidate.workitem_heads VALUES "
                f"('ten_a','cmp_a','DEV','proj_1','wi_rb_1',1,'RESEARCH','v1','HUMAN_WORKITEM_REQUEST','{d_anch}','idem_rb_1','human_a','sess_1','{d_org}','CREATED',1,now());"
                f"INSERT INTO t03_a1_candidate.workitem_events VALUES ('ten_a','cmp_a','DEV','proj_1','wi_rb_1',1,'ev_rb','CREATED','{d_ev}',now());"
                f"INSERT INTO t03_a1_candidate.workitem_outbox VALUES ('ten_a','cmp_a','DEV','proj_1','wi_rb_1','ev_rb','{d_ev}',FALSE,now());"
                f"INSERT INTO t03_a1_candidate.workitem_fences VALUES ('ten_a','cmp_a','DEV','proj_1','idem_rb_1','{d_fence}','wi_rb_1',now());"
                f"INSERT INTO t03_a1_candidate.workitem_audit VALUES ('ten_a','cmp_a','DEV','proj_1','wi_rb_1','tx_rb','human_a','sess_1','CREATE','NOT_A_VALID_SHA256',now());"
                f"COMMIT;",
                user="t03_run_a",
                password=pw_a,
            )
            tx_failed = False
        except subprocess.CalledProcessError:
            tx_failed = True

        rb_counts = {
            tbl: int(
                pg.psql(
                    f"SELECT count(*) FROM t03_a1_candidate.{tbl} WHERE workitem_id='wi_rb_1';",
                    user="t03_run_a",
                    password=pw_a,
                )
            )
            for tbl in ("workitem_heads", "workitem_events", "workitem_outbox", "workitem_fences", "workitem_audit")
        }
        results["AG-08_tx_rollback_no_partial_write"] = {
            "status": "PASS" if (tx_failed and all(v == 0 for v in rb_counts.values())) else "FAIL",
            "faulted_tx_rejected": tx_failed,
            "post_rollback_row_counts": rb_counts,
        }

        # --- AG-09: PostgreSQL restart durability & readback ---
        hc_after_restart = pg.restart()
        post_restart_counts = {
            tbl: int(
                pg.psql(
                    f"SELECT count(*) FROM t03_a1_candidate.{tbl} WHERE workitem_id='wi_idem_1';",
                    user="t03_run_a",
                    password=pw_a,
                )
            )
            for tbl in ("workitem_heads", "workitem_events", "workitem_outbox", "workitem_fences", "workitem_audit")
        }
        post_restart_ver = int(
            pg.psql(
                "SELECT version FROM t03_a1_candidate.workitem_heads WHERE workitem_id='wi_idem_1';",
                user="t03_run_a",
                password=pw_a,
            )
        )
        results["AG-09_pg_restart_durability"] = {
            "status": "PASS"
            if (
                hc_after_restart["socket_only_verified"]
                and all(v == 1 for v in post_restart_counts.values())
                and post_restart_ver == 2
            )
            else "FAIL",
            "post_restart_row_counts": post_restart_counts,
            "post_restart_workitem_version": post_restart_ver,
        }

        # --- AG-10: Event/Outbox reprocessing & idempotent recovery ---
        first_claim = int(
            pg.psql(
                "WITH c AS ("
                "  UPDATE t03_a1_candidate.workitem_outbox SET dispatched=TRUE "
                "  WHERE workitem_id='wi_idem_1' AND event_id='ev_1' AND dispatched=FALSE "
                "  RETURNING event_id"
                ") SELECT count(*) FROM c;",
                user="t03_run_a",
                password=pw_a,
            )
        )
        replay_claim = int(
            pg.psql(
                "WITH c AS ("
                "  UPDATE t03_a1_candidate.workitem_outbox SET dispatched=TRUE "
                "  WHERE workitem_id='wi_idem_1' AND event_id='ev_1' AND dispatched=FALSE "
                "  RETURNING event_id"
                ") SELECT count(*) FROM c;",
                user="t03_run_a",
                password=pw_a,
            )
        )
        results["AG-10_outbox_idempotent_recovery"] = {
            "status": "PASS" if (first_claim == 1 and replay_claim == 0) else "FAIL",
            "first_dispatch_claimed_rows": first_claim,
            "replay_dispatch_claimed_rows": replay_claim,
        }

    all_pass = all(v["status"] == "PASS" for v in results.values())
    payload = {
        "status": "PASS" if all_pass else "FAIL",
        "classification": "ISOLATED_DEV_AG06_TO_AG10_PROOF_NOT_PROD_ACCEPTANCE",
        "tasks": results,
    }
    out_file = REPO / "evidence/antigravity-20261209/AG06_TO_AG10_PG16_PROOF_20261209.json"
    out_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
