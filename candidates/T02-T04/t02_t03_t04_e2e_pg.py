"""Isolated DEV E2E Verification: T02 (Ed25519 IAM/ORG) -> T03 (A1 Physical Model) -> T04 (Protected Persistent TX)
on the CL-06 patched, non-root (uid=999/gid=999), socket-only (listen_addresses='', gosu chmod 0000) PostgreSQL 16.16.

Classification: ISOLATED_DEV_E2E_PROOF_NOT_PROTECTED_PROD_COMMIT.
"""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOTFS = Path("/var/tmp/cl06-clean-reextract-20261209/rootfs")
REPO = Path("/mnt/c/AIOS/ag-work-20261209")
SCHEMA_SQL = REPO / "candidates/T03-A1/01_t03_a1_schema.sql"
RLS_SQL = REPO / "candidates/T03-A1/02_t03_a1_rls.sql"
OUT_FILE = REPO / "evidence/antigravity-20261209/T02_T03_T04_E2E_PG16_RESULT_20261209.json"
PG_BIN = "/usr/lib/postgresql/16/bin"
PG_PORT = 55438


def sha256_hex(s: str) -> str:
    return "sha256:" + hashlib.sha256(s.encode("utf-8")).hexdigest()


# --- T02: Isolated DEV Ed25519 HUMAN IAM Session + ORG Membership Authority Chain ---
class DevEd25519Issuer:
    """Real Ed25519 signing/verification via openssl pkeyutl (isolated DEV keypair only)."""

    def __init__(self, workdir: Path):
        self.priv = workdir / "dev_iam_ed25519.pem"
        self.pub = workdir / "dev_iam_ed25519.pub.pem"
        subprocess.check_call(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(self.priv)], stderr=subprocess.DEVNULL)
        subprocess.check_call(["openssl", "pkey", "-in", str(self.priv), "-pubout", "-out", str(self.pub)], stderr=subprocess.DEVNULL)
        self.revoked_sessions: set[str] = set()

    def sign_session(self, payload: dict) -> dict:
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        with tempfile.NamedTemporaryFile(delete=False) as tf_in, tempfile.NamedTemporaryFile(delete=False) as tf_sig:
            tf_in.write(raw)
            in_path, sig_path = tf_in.name, tf_sig.name
        try:
            subprocess.check_call(
                ["openssl", "pkeyutl", "-sign", "-inkey", str(self.priv), "-rawin", "-in", in_path, "-out", sig_path],
                stderr=subprocess.DEVNULL,
            )
            sig_hex = Path(sig_path).read_bytes().hex()
        finally:
            os.unlink(in_path)
            os.unlink(sig_path)
        return {"payload": payload, "signature_hex": sig_hex}

    def verify_session(self, token: dict, *, expected_tenant: str, expected_company: str, now_ts: int) -> dict:
        payload = token["payload"]
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        sig = bytes.fromhex(token["signature_hex"])
        with tempfile.NamedTemporaryFile(delete=False) as tf_in, tempfile.NamedTemporaryFile(delete=False) as tf_sig:
            tf_in.write(raw)
            tf_sig.write(sig)
            in_path, sig_path = tf_in.name, tf_sig.name
        try:
            proc = subprocess.run(
                ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(self.pub), "-rawin", "-in", in_path, "-sigfile", sig_path],
                capture_output=True,
            )
            if proc.returncode != 0:
                raise PermissionError("T02_INVALID_ED25519_SIGNATURE")
        finally:
            os.unlink(in_path)
            os.unlink(sig_path)
        if payload.get("session_id") in self.revoked_sessions:
            raise PermissionError("T02_SESSION_REVOKED")
        if int(payload.get("exp", 0)) <= now_ts:
            raise PermissionError("T02_SESSION_EXPIRED")
        if payload.get("principal_kind") != "HUMAN":
            raise PermissionError("T02_NON_HUMAN_PRINCIPAL_DENIED")
        if payload.get("tenant_id") != expected_tenant or payload.get("company_id") != expected_company:
            raise PermissionError("T02_CROSS_TENANT_SCOPE_DENIED")
        if not payload.get("org_membership_active") or not str(payload.get("org_membership_digest", "")).startswith("sha256:"):
            raise PermissionError("T02_ORG_MEMBERSHIP_INVALID")
        return payload


# --- T04: Protected Persistent Transaction Chain (T02 -> T03 -> T04 Atomic 6-Role Write + Readback) ---
def t04_create_workitem_atomic(
    conn_factory,
    issuer: DevEd25519Issuer,
    token: dict,
    *,
    tenant_id: str,
    company_id: str,
    environment_id: str,
    project_id: str,
    project_revision_no: int,
    worktype_id: str,
    worktype_version: str,
    workitem_id: str,
    idempotency_key: str,
    now_ts: int,
    inject_fault_before_audit: bool = False,
) -> dict:
    # Step 1: T02 server-side Ed25519 IAM + ORG verification BEFORE opening any DB write
    verified = issuer.verify_session(token, expected_tenant=tenant_id, expected_company=company_id, now_ts=now_ts)

    creation_anchor = sha256_hex(f"{tenant_id}:{company_id}:{environment_id}:{project_id}:{project_revision_no}:{worktype_id}:{worktype_version}:{idempotency_key}")
    event_id = f"ev_{workitem_id}_1"
    tx_id = f"tx_{workitem_id}_1"
    payload_digest = sha256_hex(f"WORKITEM_CREATED:{workitem_id}:{creation_anchor}")
    fence_digest = sha256_hex(f"FENCE:{idempotency_key}:{workitem_id}")
    audit_digest = sha256_hex(f"AUDIT:{tx_id}:{verified['principal_id']}:{verified['session_id']}")

    with conn_factory() as conn:
        with conn.cursor() as cur:
            # Idempotent replay check
            existing = cur.execute(
                "SELECT workitem_id, creation_anchor, state, version FROM t03_a1_candidate.workitem_heads "
                "WHERE tenant_id=%s AND company_id=%s AND environment_id=%s AND project_id=%s AND idempotency_key=%s",
                (tenant_id, company_id, environment_id, project_id, idempotency_key),
            ).fetchone()
            if existing is not None:
                return {
                    "outcome": "IDEMPOTENT_REPLAY",
                    "workitem_id": existing[0],
                    "creation_anchor": existing[1],
                    "state": existing[2],
                    "version": existing[3],
                }

            # Atomic 5-table write-set inside single PostgreSQL transaction
            cur.execute(
                "INSERT INTO t03_a1_candidate.workitem_heads "
                "(tenant_id, company_id, environment_id, project_id, workitem_id, project_revision_no, "
                " worktype_id, worktype_version, request_kind, creation_anchor, idempotency_key, "
                " requester_principal_id, iam_session_id, org_membership_digest, state, version) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'HUMAN_WORKITEM_REQUEST',%s,%s,%s,%s,%s,'CREATED',1)",
                (tenant_id, company_id, environment_id, project_id, workitem_id, project_revision_no,
                 worktype_id, worktype_version, creation_anchor, idempotency_key,
                 verified["principal_id"], verified["session_id"], verified["org_membership_digest"]),
            )
            cur.execute(
                "INSERT INTO t03_a1_candidate.workitem_events "
                "(tenant_id, company_id, environment_id, project_id, workitem_id, seq_no, event_id, event_type, payload_digest) "
                "VALUES (%s,%s,%s,%s,%s,1,%s,'HUMAN_WORKITEM_CREATED',%s)",
                (tenant_id, company_id, environment_id, project_id, workitem_id, event_id, payload_digest),
            )
            cur.execute(
                "INSERT INTO t03_a1_candidate.workitem_outbox "
                "(tenant_id, company_id, environment_id, project_id, workitem_id, event_id, payload_digest, dispatched) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,FALSE)",
                (tenant_id, company_id, environment_id, project_id, workitem_id, event_id, payload_digest),
            )
            cur.execute(
                "INSERT INTO t03_a1_candidate.workitem_fences "
                "(tenant_id, company_id, environment_id, project_id, idempotency_key, fence_digest, workitem_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (tenant_id, company_id, environment_id, project_id, idempotency_key, fence_digest, workitem_id),
            )
            if inject_fault_before_audit:
                raise RuntimeError("INJECTED_T04_FAULT_BEFORE_AUDIT")
            cur.execute(
                "INSERT INTO t03_a1_candidate.workitem_audit "
                "(tenant_id, company_id, environment_id, project_id, workitem_id, tx_id, principal_id, iam_session_id, action, audit_digest) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'HUMAN_WORKITEM_CREATE',%s)",
                (tenant_id, company_id, environment_id, project_id, workitem_id, tx_id,
                 verified["principal_id"], verified["session_id"], audit_digest),
            )
        conn.commit()

    # Role 6: Fresh-connection authorized readback
    with conn_factory() as rconn:
        row = rconn.execute(
            "SELECT h.workitem_id, h.creation_anchor, h.iam_session_id, h.org_membership_digest, "
            "       (SELECT count(*) FROM t03_a1_candidate.workitem_events e WHERE e.workitem_id = h.workitem_id), "
            "       (SELECT count(*) FROM t03_a1_candidate.workitem_outbox o WHERE o.workitem_id = h.workitem_id), "
            "       (SELECT count(*) FROM t03_a1_candidate.workitem_fences f WHERE f.workitem_id = h.workitem_id), "
            "       (SELECT count(*) FROM t03_a1_candidate.workitem_audit a WHERE a.workitem_id = h.workitem_id) "
            "FROM t03_a1_candidate.workitem_heads h "
            "WHERE h.tenant_id=%s AND h.company_id=%s AND h.environment_id=%s AND h.project_id=%s AND h.workitem_id=%s",
            (tenant_id, company_id, environment_id, project_id, workitem_id),
        ).fetchone()
    assert row is not None and row[4:] == (1, 1, 1, 1), f"Readback mismatch: {row}"
    return {
        "outcome": "COMMITTED",
        "workitem_id": row[0],
        "creation_anchor": row[1],
        "iam_session_id": row[2],
        "org_membership_digest": row[3],
        "write_set_counts": {"events": row[4], "outbox": row[5], "fences": row[6], "audit": row[7]},
    }


def main() -> int:
    if os.environ.get("T0234_UNSHARE") != "1":
        env = os.environ.copy()
        env["T0234_UNSHARE"] = "1"
        return subprocess.call(["unshare", "--mount", "--net", "--", sys.executable, __file__], env=env)

    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    subprocess.check_call(["mount", "-t", "proc", "proc", str(ROOTFS / "proc")])
    subprocess.check_call(["mount", "--bind", "/dev", str(ROOTFS / "dev")])
    subprocess.check_call(["mount", "--bind", "/dev/shm", str(ROOTFS / "dev/shm")])

    pgdata = ROOTFS / "var/lib/postgresql/t0234_data"
    sockdir = ROOTFS / "run/postgresql"
    pgtmp = ROOTFS / "var/tmp/t0234_tmp"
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
                "PGDATA=/var/lib/postgresql/t0234_data",
                "TMPDIR=/var/tmp/t0234_tmp",
                "LC_ALL=C",
                "/bin/sh", "-c", cmd,
            ],
            capture_output=True, text=True, check=check,
        )

    run_pg(f"{PG_BIN}/initdb -D /var/lib/postgresql/t0234_data --username=postgres --auth=trust --encoding=UTF8 --locale=C")
    run_pg(
        f"{PG_BIN}/pg_ctl -D /var/lib/postgresql/t0234_data -l /var/tmp/t0234_tmp/pg.log "
        f"-o \"-c listen_addresses='' -c unix_socket_directories=/run/postgresql -c port={PG_PORT}\" start"
    )
    results = {}
    try:
        import psycopg

        def psql_exec(sql_text: str, dbname="postgres", user="postgres"):
            subprocess.run(
                ["psql", "-h", str(sockdir), "-p", str(PG_PORT), "-U", user, "-d", dbname, "-v", "ON_ERROR_STOP=1", "-q"],
                input=sql_text, text=True, check=True, capture_output=True,
            )

        psql_exec(
            "CREATE ROLE t03_run_a LOGIN NOSUPERUSER NOBYPASSRLS;"
            "CREATE ROLE t03_run_b LOGIN NOSUPERUSER NOBYPASSRLS;"
            "CREATE DATABASE aicos_d0_t03_a1;"
        )
        psql_exec(SCHEMA_SQL.read_text(encoding="utf-8"), dbname="aicos_d0_t03_a1")
        psql_exec(RLS_SQL.read_text(encoding="utf-8"), dbname="aicos_d0_t03_a1")
        psql_exec(
            "GRANT USAGE ON SCHEMA t03_a1_candidate TO t03_run_a, t03_run_b;"
            "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA t03_a1_candidate TO t03_run_a, t03_run_b;"
            "GRANT SELECT ON t03_a1_candidate.worktype_versions TO t03_run_a, t03_run_b;",
            dbname="aicos_d0_t03_a1",
        )

        # Publish immutable RESEARCH WorkTypeVersion as platform owner (postgres admin in isolated DEV)
        plan_digest = sha256_hex("RESEARCH_PLAN_V1")
        psql_exec(
            f"INSERT INTO t03_a1_candidate.worktype_versions (worktype_id, worktype_version, plan_digest, publication_owner_id, status) "
            f"VALUES ('RESEARCH', '1.0.0', '{plan_digest}', 'H01', 'PUBLISHED');",
            dbname="aicos_d0_t03_a1",
        )

        def conn_a():
            return psycopg.connect(host=str(sockdir), port=PG_PORT, user="t03_run_a", dbname="aicos_d0_t03_a1")

        def conn_b():
            return psycopg.connect(host=str(sockdir), port=PG_PORT, user="t03_run_b", dbname="aicos_d0_t03_a1")

        # Seed Project head + immutable revision 1 + scope binding for Tenant A
        rev_digest = sha256_hex("PRJ_A_REV_1")
        bind_digest = sha256_hex("BIND_PRJ_A_RESEARCH_1.0.0")
        with conn_a() as c:
            c.execute(
                "INSERT INTO t03_a1_candidate.project_heads (tenant_id, company_id, environment_id, project_id, current_revision, owner_principal_id, status) "
                "VALUES ('ten_a','cmp_a','DEV','prj_a',1,'human_h01','ACTIVE')"
            )
            c.execute(
                "INSERT INTO t03_a1_candidate.project_revisions (tenant_id, company_id, environment_id, project_id, revision_no, parent_revision_no, content_digest, author_principal_id) "
                "VALUES ('ten_a','cmp_a','DEV','prj_a',1,NULL,%s,'human_h01')",
                (rev_digest,),
            )
            c.execute(
                "INSERT INTO t03_a1_candidate.worktype_scope_bindings (tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, binding_digest, active, bound_by) "
                "VALUES ('ten_a','cmp_a','DEV','prj_a','RESEARCH','1.0.0',%s,TRUE,'human_h01')",
                (bind_digest,),
            )
            c.commit()

        # Setup T02 Ed25519 issuer
        with tempfile.TemporaryDirectory() as td:
            issuer = DevEd25519Issuer(Path(td))
            now_ts = 1800000000
            valid_token = issuer.sign_session({
                "session_id": "sess_h01_001",
                "principal_id": "human_h01",
                "principal_kind": "HUMAN",
                "tenant_id": "ten_a",
                "company_id": "cmp_a",
                "org_membership_active": True,
                "org_membership_digest": sha256_hex("ORG_H01_TEN_A_ACTIVE"),
                "exp": now_ts + 3600,
            })

            # 1. Immutability trigger test (T03)
            imm_blocked = False
            with conn_a() as c:
                try:
                    c.execute("UPDATE t03_a1_candidate.project_revisions SET author_principal_id='tamper' WHERE project_id='prj_a'")
                    c.commit()
                except psycopg.errors.ObjectNotInPrerequisiteState:
                    imm_blocked = True
                    c.rollback()
            assert imm_blocked
            results["t03_immutability_trigger"] = "PASS (UPDATE on project_revisions rejected SQLSTATE 55000)"

            # 2. T02 negative checks (forged, expired, revoked, AGENT, cross-tenant) -> 0 DB writes
            neg_cases = {}
            forged = {"payload": valid_token["payload"], "signature_hex": "00" * 64}
            expired = issuer.sign_session({**valid_token["payload"], "session_id": "sess_exp", "exp": now_ts - 10})
            agent_tok = issuer.sign_session({**valid_token["payload"], "session_id": "sess_ag", "principal_kind": "AGENT"})
            cross_tok = issuer.sign_session({**valid_token["payload"], "session_id": "sess_xb", "tenant_id": "ten_b"})
            revoked = issuer.sign_session({**valid_token["payload"], "session_id": "sess_rev"})
            issuer.revoked_sessions.add("sess_rev")
            for label, tok in [("forged", forged), ("expired", expired), ("agent_principal", agent_tok), ("cross_tenant", cross_tok), ("revoked", revoked)]:
                try:
                    t04_create_workitem_atomic(
                        conn_a, issuer, tok,
                        tenant_id="ten_a", company_id="cmp_a", environment_id="DEV",
                        project_id="prj_a", project_revision_no=1,
                        worktype_id="RESEARCH", worktype_version="1.0.0",
                        workitem_id=f"wi_neg_{label}", idempotency_key=f"idem_neg_{label}",
                        now_ts=now_ts,
                    )
                    raise AssertionError(f"Negative case {label} was not rejected!")
                except PermissionError as e:
                    neg_cases[label] = f"DENIED ({e})"
            with conn_a() as c:
                assert c.execute("SELECT count(*) FROM t03_a1_candidate.workitem_heads").fetchone()[0] == 0
            results["t02_negative_security_5_cases"] = {"status": "PASS", "cases": neg_cases, "db_rows_after": 0}

            # 3. T04 atomic rollback on fault injection -> 0 partial rows
            fault_caught = False
            try:
                t04_create_workitem_atomic(
                    conn_a, issuer, valid_token,
                    tenant_id="ten_a", company_id="cmp_a", environment_id="DEV",
                    project_id="prj_a", project_revision_no=1,
                    worktype_id="RESEARCH", worktype_version="1.0.0",
                    workitem_id="wi_fault_1", idempotency_key="idem_fault_1",
                    now_ts=now_ts, inject_fault_before_audit=True,
                )
            except RuntimeError:
                fault_caught = True
            assert fault_caught
            with conn_a() as c:
                counts = [c.execute(f"SELECT count(*) FROM t03_a1_candidate.{t}").fetchone()[0]
                          for t in ("workitem_heads", "workitem_events", "workitem_outbox", "workitem_fences", "workitem_audit")]
            assert counts == [0, 0, 0, 0, 0], f"Partial write leaked after rollback: {counts}"
            results["t04_atomic_rollback"] = "PASS (fault before audit rolled back all 5 tables to 0 rows)"

            # 4. T02 -> T03 -> T04 atomic 6-role commit + authorized readback
            commit_res = t04_create_workitem_atomic(
                conn_a, issuer, valid_token,
                tenant_id="ten_a", company_id="cmp_a", environment_id="DEV",
                project_id="prj_a", project_revision_no=1,
                worktype_id="RESEARCH", worktype_version="1.0.0",
                workitem_id="wi_001", idempotency_key="idem_001",
                now_ts=now_ts,
            )
            assert commit_res["outcome"] == "COMMITTED"
            results["t04_atomic_commit_and_readback"] = {"status": "PASS", "result": commit_res}

            # 5. Idempotent replay
            replay_res = t04_create_workitem_atomic(
                conn_a, issuer, valid_token,
                tenant_id="ten_a", company_id="cmp_a", environment_id="DEV",
                project_id="prj_a", project_revision_no=1,
                worktype_id="RESEARCH", worktype_version="1.0.0",
                workitem_id="wi_001_dup", idempotency_key="idem_001",
                now_ts=now_ts,
            )
            assert replay_res["outcome"] == "IDEMPOTENT_REPLAY" and replay_res["workitem_id"] == "wi_001"
            results["t04_idempotent_replay"] = {"status": "PASS", "result": replay_res}

            # 6. Concurrent same-idempotency_key race
            barrier = threading.Barrier(2)

            def racer(idx: int):
                barrier.wait(timeout=5)
                try:
                    return t04_create_workitem_atomic(
                        conn_a, issuer, valid_token,
                        tenant_id="ten_a", company_id="cmp_a", environment_id="DEV",
                        project_id="prj_a", project_revision_no=1,
                        worktype_id="RESEARCH", worktype_version="1.0.0",
                        workitem_id=f"wi_race_{idx}", idempotency_key="idem_race_1",
                        now_ts=now_ts,
                    )["outcome"]
                except psycopg.errors.UniqueViolation:
                    return "UNIQUE_VIOLATION_REJECTED"

            with ThreadPoolExecutor(max_workers=2) as ex:
                f1, f2 = ex.submit(racer, 1), ex.submit(racer, 2)
                r1, r2 = f1.result(timeout=10), f2.result(timeout=10)
            assert "COMMITTED" in (r1, r2) and sorted([r1, r2]).count("COMMITTED") == 1, f"Race failed: {(r1, r2)}"
            results["t04_concurrent_idempotency_race"] = {"status": "PASS", "outcomes": [r1, r2]}

            # 7. Tenant B RLS isolation across all 8 tenant-scoped tables
            with conn_b() as cb:
                b_counts = {
                    t: cb.execute(f"SELECT count(*) FROM t03_a1_candidate.{t}").fetchone()[0]
                    for t in ("project_heads", "project_revisions", "worktype_scope_bindings",
                              "workitem_heads", "workitem_events", "workitem_outbox", "workitem_fences", "workitem_audit")
                }
            assert all(v == 0 for v in b_counts.values()), f"RLS leak to Tenant B: {b_counts}"
            results["t03_t04_rls_tenant_b_isolation"] = {"status": "PASS", "tenant_b_visible_rows": b_counts}

        report = {
            "status": "PASS",
            "classification": "ISOLATED_DEV_E2E_PROOF_NOT_PROTECTED_PROD_COMMIT",
            "runtime": "Patched PostgreSQL 16.16, uid=999/gid=999, listen_addresses='', gosu chmod 0000",
            "tests": results,
        }
        OUT_FILE.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0
    finally:
        run_pg(f"{PG_BIN}/pg_ctl -D /var/lib/postgresql/t0234_data -m fast stop", check=False)


if __name__ == "__main__":
    sys.exit(main())
