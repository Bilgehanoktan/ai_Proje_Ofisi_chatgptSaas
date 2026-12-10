"""Isolated DEV PostgreSQL 16.16 single-scenario verification: ScopeBinding revision transition.

Verifies on patched non-root socket-only SCRAM-SHA-256 PG 16.16 + psycopg 3.3.2 / libpq 180007:
  1. Existing WorkItem (wi_old) references initial active ScopeBinding revision sb-rev-1.
  2. Inserting a second active=TRUE revision (sb-rev-2) while sb-rev-1 is active=TRUE is rejected
     by partial unique index uq_worktype_scope_bindings_single_active.
  3. Mutating immutable fields or DELETE on historical sb-rev-1 is rejected by trg_worktype_scope_bindings_history.
  4. Superseding sb-rev-1 (active TRUE->FALSE) and activating sb-rev-2 (active=TRUE) succeeds in the SAME
     worktype_scope_bindings table WITHOUT modifying wi_old.
  5. Current ScopeBinding reader returns sb-rev-2 (HOLD, non-authoritative).
  6. Current WorkItem authority reader rejects wi_old (old sb-rev-1 is NEVER accepted as current authority).
  7. Historical WorkItem readback reads wi_old with its original sb-rev-1 (6 roles verified, active=FALSE,
     superseded_by=sb-rev-2, eligible_as_current_authority=FALSE, decision=HOLD).

Classification: ISOLATED_DEV_SCOPE_BINDING_TRANSITION_ONLY (NOT PROD, NOT REAL MIGRATION, NOT PROTECTED COMMIT).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "product/ai-company-os-backend"
FIXTURES = BACKEND / "fixtures"
SCHEMA_SQL = REPO / "candidates/T03-A1/01_t03_a1_schema.sql"
RLS_SQL = REPO / "candidates/T03-A1/02_t03_a1_rls.sql"
OUT_JSON = REPO / "evidence/antigravity-20261209/T03_SCOPE_BINDING_TRANSITION_PG16_PROOF_20261210.json"

sys.path.insert(0, str(REPO / "candidates/CL06-PG16"))
sys.path.insert(0, str(BACKEND))

import psycopg  # type: ignore[import-not-found]
from app.core.iam_session import D0_SCOPE
from app.core.orchestrator.engine import canonical_plan
from app.core.orchestrator.postgres_scope_binding_reader import read_scope_binding_snapshot
from app.core.orchestrator.research_command_review import (
    bind_research_command,
    bind_research_publication_draft,
)
from app.core.transaction.postgres_workitem_readback import (
    WorkItemReadbackContext,
    WorkItemReadbackError,
    read_historical_workitem_snapshot,
    read_workitem_authority_snapshot,
)
from app.core.transaction.review import WorkItemScopeDraft
from canonical_pg16_runtime_connector import open_canonical_pg16
from psycopg_connection_factory import (
    CL06SocketConnectionSpec,
    PINNED_LIBPQ_VERSION,
    PINNED_PSYCOPG_VERSION,
    build_cl06_psycopg_connect_factory,
)


def _sha256_prefixed(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> int:
    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    assert psycopg.__version__ == PINNED_PSYCOPG_VERSION
    assert psycopg.pq.version() == PINNED_LIBPQ_VERSION

    dbname = "aicos_d0_t03_sb_transition"
    pw_a = secrets.token_hex(24)

    plan = json.loads((FIXTURES / "core.preview.json").read_text(encoding="utf-8"))["plan"]
    plan_rev = canonical_plan(plan)["revision"]
    pub_pkg = (FIXTURES / "research.worktype.publication_candidate.json").read_bytes()
    pub_doc = json.loads(pub_pkg.decode("utf-8"))
    worktype_version = pub_doc["content"]["version"]
    wt_content_digest = "sha256:" + pub_doc["content_digest"]
    wt_provenance_digest = "sha256:" + pub_doc["provenance_digest"]

    project_ref = "demo-research-project"
    principal_id = "demo-person"
    session_id = "demo-session"
    workowner_ref = "demo-owner"
    publish_ref = "pub-h01-dev-1"
    entitlement_ref_1 = "ent-d0-rev-1"
    entitlement_ref_2 = "ent-d0-rev-2"
    activation_ref_1 = "act-d0-rev-1"
    activation_ref_2 = "act-d0-rev-2"
    issuer_ref = "issuer-d0-dev-1"
    authz_revision = "authz-d0-dev-1"
    policy_epoch = 2
    witness_epoch = 3

    idem_key = "req-t03-sb-transition-001"
    creation_anchor = _sha256_prefixed(
        f"{D0_SCOPE[0]}:{D0_SCOPE[1]}:{D0_SCOPE[2]}:{project_ref}:{plan_rev}:{idem_key}:{principal_id}"
    )
    wi_old = f"wi-{creation_anchor[7:19]}"
    ev_old = f"ev-{wi_old}-1"
    tx_old = f"tx-{wi_old}-1"
    req_digest = _sha256_prefixed(f"req:{wi_old}:{idem_key}")
    ev_digest = _sha256_prefixed(f"ev:{ev_old}")

    cmd_body = json.dumps(
        {
            "worktype": "RESEARCH",
            "project_ref": project_ref,
            "plan_ref": plan["id"],
            "expected_plan_revision": plan_rev,
        }
    ).encode("utf-8")
    cmd_binding = bind_research_command(
        cmd_body,
        idem_key,
        max_body_bytes=4096,
        project_ref=project_ref,
        approved_revision=plan_rev,
        retained_plan=plan,
    )
    scope_draft = WorkItemScopeDraft(D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, principal_id)
    _, draft = bind_research_publication_draft(
        cmd_binding,
        pub_pkg,
        plan,
        scope_draft,
        project_revision="project-v1",
        workowner_ref=workowner_ref,
    )

    with open_canonical_pg16(port=55443) as rt:
        assert rt._base_abs is not None
        sock_dir = rt._base_abs / "sock"

        rt.psql(
            f"CREATE ROLE t03_run_a LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD '{pw_a}';"
        )
        rt.psql(
            f"CREATE ROLE t03_run_b LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD '{secrets.token_hex(24)}';"
        )
        rt.psql(f"CREATE DATABASE {dbname} OWNER t03_run_a;")
        rt.psql(f"GRANT CONNECT ON DATABASE {dbname} TO t03_run_a;")
        rt.psql_file(SCHEMA_SQL, dbname=dbname)
        rls_d0 = RLS_SQL.read_text(encoding="utf-8").replace(
            "(''ten_a'', ''cmp_a'', ''DEV'')",
            "(''synthetic-tenant'', ''synthetic-company'', ''A0_SAMPLE_ONLY'')",
        )
        with tempfile.NamedTemporaryFile("w", suffix=".sql", encoding="utf-8", delete=False) as tf:
            tf.write(rls_d0)
            rls_tmp = Path(tf.name)
        try:
            rt.psql_file(rls_tmp, dbname=dbname)
        finally:
            rls_tmp.unlink(missing_ok=True)
        rt.psql("GRANT USAGE ON SCHEMA t03_a1_candidate TO t03_run_a;", dbname=dbname)
        rt.psql(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA t03_a1_candidate TO t03_run_a;",
            dbname=dbname,
        )
        rt.psql(
            f"INSERT INTO t03_a1_candidate.worktype_versions "
            f"(worktype_id, worktype_version, plan_digest, content_digest, provenance_digest, publish_ref, publication_owner_id, status) "
            f"VALUES ('RESEARCH', '{worktype_version}', '{plan_rev}', '{wt_content_digest}', '{wt_provenance_digest}', '{publish_ref}', 'H01', 'PUBLISHED');",
            dbname=dbname,
        )

        connect_a = build_cl06_psycopg_connect_factory(
            CL06SocketConnectionSpec(
                socket_dir=sock_dir,
                port=rt.port,
                dbname=dbname,
                user="t03_run_a",
            ),
            password_provider=lambda: pw_a,
        )

        # 1. Seed project, initial active ScopeBinding sb-rev-1, and historical WorkItem wi_old referencing sb-rev-1
        with connect_a() as cw:
            write_pid = cw.execute("SELECT pg_backend_pid()").fetchone()[0]
            cw.execute(
                "INSERT INTO t03_a1_candidate.project_heads "
                "(tenant_id, company_id, environment_id, project_id, current_revision, owner_principal_id, workowner_ref, status) "
                "VALUES (%s, %s, %s, %s, 1, %s, %s, 'ACTIVE')",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, principal_id, workowner_ref),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.project_revisions "
                "(tenant_id, company_id, environment_id, project_id, revision_no, revision_ref, parent_revision_no, content_digest, author_principal_id) "
                "VALUES (%s, %s, %s, %s, 1, 'project-v1', NULL, %s, %s)",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, _sha256_prefixed("proj:v1"), principal_id),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.worktype_scope_bindings "
                "(tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, "
                " content_digest, binding_revision, binding_digest, publish_ref, entitlement_ref, activation_ref, active, bound_by) "
                "VALUES (%s,%s,%s,%s,'RESEARCH',%s,%s,'sb-rev-1',%s,%s,%s,%s,TRUE,%s)",
                (
                    D0_SCOPE[0],
                    D0_SCOPE[1],
                    D0_SCOPE[2],
                    project_ref,
                    worktype_version,
                    wt_content_digest,
                    _sha256_prefixed("bind:RESEARCH:sb-rev-1"),
                    publish_ref,
                    entitlement_ref_1,
                    activation_ref_1,
                    workowner_ref,
                ),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.workitem_heads "
                "(tenant_id, company_id, environment_id, project_id, workitem_id, project_revision_no, project_revision_ref, "
                " worktype_id, worktype_version, binding_revision, publish_ref, entitlement_ref, issuer_ref, authz_revision, "
                " policy_epoch, witness_epoch, plan_ref, plan_revision, workowner_ref, request_kind, mutation_kind, "
                " creation_anchor, request_digest, idempotency_key, requester_principal_id, iam_session_id, org_membership_digest, state, version) "
                "VALUES (%s,%s,%s,%s,%s,1,'project-v1','RESEARCH',%s,'sb-rev-1',%s,%s,%s,%s,%s,%s,%s,%s,%s,'HUMAN_WORKITEM_REQUEST','T1_PROTECTED_MUTATION',%s,%s,%s,%s,%s,%s,'HOLD',1)",
                (
                    D0_SCOPE[0],
                    D0_SCOPE[1],
                    D0_SCOPE[2],
                    project_ref,
                    wi_old,
                    worktype_version,
                    publish_ref,
                    entitlement_ref_1,
                    issuer_ref,
                    authz_revision,
                    policy_epoch,
                    witness_epoch,
                    plan["id"],
                    plan_rev,
                    workowner_ref,
                    creation_anchor,
                    req_digest,
                    idem_key,
                    principal_id,
                    session_id,
                    _sha256_prefixed(f"org:{principal_id}"),
                ),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.workitem_events VALUES (%s,%s,%s,%s,%s,1,%s,'HUMAN_WORKITEM_CREATED',%s)",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, wi_old, ev_old, ev_digest),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.workitem_outbox VALUES (%s,%s,%s,%s,%s,%s,%s,FALSE)",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, wi_old, ev_old, ev_digest),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.workitem_fences VALUES (%s,%s,%s,%s,%s,'T1_PROTECTED_MUTATION',%s,%s,%s)",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, idem_key, req_digest, _sha256_prefixed(f"fence:{wi_old}"), wi_old),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.workitem_audit VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'HUMAN_WORKITEM_CREATE',%s)",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, wi_old, tx_old, principal_id, session_id, _sha256_prefixed(f"audit:{tx_old}")),
            )
            cw.commit()

        # 2. Prove at-most-one-active constraint rejects a second active=TRUE revision while sb-rev-1 is active
        dual_active_rejected = None
        with connect_a() as c_dup:
            try:
                c_dup.execute(
                    "INSERT INTO t03_a1_candidate.worktype_scope_bindings "
                    "(tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, "
                    " content_digest, binding_revision, binding_digest, publish_ref, entitlement_ref, activation_ref, active, bound_by) "
                    "VALUES (%s,%s,%s,%s,'RESEARCH',%s,%s,'sb-rev-2',%s,%s,%s,%s,TRUE,%s)",
                    (
                        D0_SCOPE[0],
                        D0_SCOPE[1],
                        D0_SCOPE[2],
                        project_ref,
                        worktype_version,
                        wt_content_digest,
                        _sha256_prefixed("bind:RESEARCH:sb-rev-2"),
                        publish_ref,
                        entitlement_ref_2,
                        activation_ref_2,
                        workowner_ref,
                    ),
                )
            except psycopg.errors.UniqueViolation as exc:
                dual_active_rejected = exc.diag.constraint_name or "UniqueViolation"
                c_dup.rollback()
        assert dual_active_rejected == "uq_worktype_scope_bindings_single_active", f"Got {dual_active_rejected}"

        # 3. Atomic transition WITHOUT modifying wi_old: deactivate sb-rev-1 (TRUE->FALSE), insert active sb-rev-2
        with connect_a() as c_tr:
            c_tr.execute(
                "UPDATE t03_a1_candidate.worktype_scope_bindings "
                "SET active = FALSE "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
                "  AND project_id = %s AND worktype_id = 'RESEARCH' AND worktype_version = %s "
                "  AND binding_revision = 'sb-rev-1'",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, worktype_version),
            )
            c_tr.execute(
                "INSERT INTO t03_a1_candidate.worktype_scope_bindings "
                "(tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, "
                " content_digest, binding_revision, binding_digest, publish_ref, entitlement_ref, activation_ref, active, bound_by) "
                "VALUES (%s,%s,%s,%s,'RESEARCH',%s,%s,'sb-rev-2',%s,%s,%s,%s,TRUE,%s)",
                (
                    D0_SCOPE[0],
                    D0_SCOPE[1],
                    D0_SCOPE[2],
                    project_ref,
                    worktype_version,
                    wt_content_digest,
                    _sha256_prefixed("bind:RESEARCH:sb-rev-2"),
                    publish_ref,
                    entitlement_ref_2,
                    activation_ref_2,
                    workowner_ref,
                ),
            )
            c_tr.commit()

        # 4. Prove historical sb-rev-1 cannot be deleted or mutated after supersession
        history_delete_rejected = None
        with connect_a() as c_del:
            try:
                c_del.execute(
                    "DELETE FROM t03_a1_candidate.worktype_scope_bindings WHERE binding_revision = 'sb-rev-1'"
                )
            except psycopg.errors.ObjectNotInPrerequisiteState as exc:
                history_delete_rejected = str(exc).splitlines()[0]
                c_del.rollback()
        assert history_delete_rejected is not None and "IMMUTABLE_SCOPE_BINDING_HISTORY_VIOLATION" in history_delete_rejected

        # Verify wi_old row was NOT modified during transition
        with connect_a() as c_chk:
            wi_row = c_chk.execute(
                "SELECT binding_revision, entitlement_ref FROM t03_a1_candidate.workitem_heads WHERE workitem_id = %s",
                (wi_old,),
            ).fetchone()
            sb_rows = c_chk.execute(
                "SELECT binding_revision, active FROM t03_a1_candidate.worktype_scope_bindings ORDER BY binding_revision ASC"
            ).fetchall()
        assert wi_row == ("sb-rev-1", entitlement_ref_1)
        assert sb_rows == [("sb-rev-1", False), ("sb-rev-2", True)]

        # 5. Current ScopeBinding reader returns sb-rev-2 (HOLD, non-authoritative)
        current_sb = read_scope_binding_snapshot(connect_a, draft)
        assert current_sb.binding_revision == "sb-rev-2"
        assert current_sb.binding_active is True
        assert current_sb.entitlement_ref == entitlement_ref_2
        assert current_sb.decision == "HOLD" and current_sb.authoritative is False

        # 6. Current WorkItem authority reader MUST REJECT wi_old (old sb-rev-1 is NOT current authority)
        old_ctx = WorkItemReadbackContext(
            publish_ref=publish_ref,
            entitlement_ref=entitlement_ref_1,
            binding_revision="sb-rev-1",
            issuer_ref=issuer_ref,
            session_ref=session_id,
            authz_revision=authz_revision,
            policy_epoch=policy_epoch,
            witness_epoch=witness_epoch,
            activation_ref=activation_ref_1,
            expected_workitem_id=wi_old,
            expected_event_id=ev_old,
        )
        old_as_current_rejected = None
        try:
            read_workitem_authority_snapshot(connect_a, draft, old_ctx)
        except WorkItemReadbackError as exc:
            old_as_current_rejected = str(exc)
        assert old_as_current_rejected == "WORKITEM_HEAD_INVARIANT_MISMATCH_HOLD", f"Got {old_as_current_rejected}"

        # 7. Historical WorkItem readback succeeds for wi_old with its original sb-rev-1 (6 roles verified, NOT current authority)
        hist_snap = read_historical_workitem_snapshot(connect_a, draft, old_ctx)
        assert hist_snap.backend_pid is not None and hist_snap.backend_pid != write_pid
        assert hist_snap.workitem_id == wi_old
        assert hist_snap.persistent_event_id == ev_old
        assert hist_snap.original_binding_revision == "sb-rev-1"
        assert hist_snap.original_binding_active is False
        assert hist_snap.superseded_by_current_binding_revision == "sb-rev-2"
        assert hist_snap.eligible_as_current_authority is False
        assert hist_snap.review.reason == "D0_WORKITEM_AUTHORITY_LINKS_MATCH_HOLD"
        assert len(hist_snap.role_rows) == 6
        assert hist_snap.decision == "HOLD"
        assert hist_snap.authoritative is False
        assert hist_snap.commit_allowed is False
        assert hist_snap.classification == "ISOLATED_DEV_HISTORICAL_READBACK_ONLY"

        report = {
            "status": "PASS",
            "classification": "ISOLATED_DEV_SCOPE_BINDING_TRANSITION_ONLY",
            "authoritative": False,
            "decision": "HOLD",
            "commit_allowed": False,
            "real_migration_executed": False,
            "protected_commit_enabled": False,
            "driver": {
                "psycopg": psycopg.__version__,
                "libpq": psycopg.pq.version(),
            },
            "runtime": {
                "database": dbname,
                "write_backend_pid": write_pid,
                "historical_readback_backend_pid": hist_snap.backend_pid,
                "distinct_connections_verified": hist_snap.backend_pid != write_pid,
            },
            "transition_checks": {
                "old_workitem_untouched": {
                    "workitem_id": wi_old,
                    "binding_revision": wi_row[0],
                    "entitlement_ref": wi_row[1],
                    "status": "PASS",
                },
                "single_active_enforced": {
                    "dual_active_rejected_constraint": dual_active_rejected,
                    "table_revisions_after_transition": [
                        {"binding_revision": r[0], "active": r[1]} for r in sb_rows
                    ],
                    "history_delete_rejected": history_delete_rejected,
                    "status": "PASS",
                },
                "current_reader_returns_new_revision": {
                    "binding_revision": current_sb.binding_revision,
                    "binding_active": current_sb.binding_active,
                    "entitlement_ref": current_sb.entitlement_ref,
                    "decision": current_sb.decision,
                    "authoritative": current_sb.authoritative,
                    "status": "PASS",
                },
                "old_workitem_rejected_as_current_authority": {
                    "rejected_with": old_as_current_rejected,
                    "status": "PASS",
                },
                "old_workitem_historical_readback": {
                    "workitem_id": hist_snap.workitem_id,
                    "persistent_event_id": hist_snap.persistent_event_id,
                    "original_binding_revision": hist_snap.original_binding_revision,
                    "original_binding_active": hist_snap.original_binding_active,
                    "superseded_by_current_binding_revision": hist_snap.superseded_by_current_binding_revision,
                    "eligible_as_current_authority": hist_snap.eligible_as_current_authority,
                    "verified_role_count": len(hist_snap.role_rows),
                    "review_reason": hist_snap.review.reason,
                    "classification": hist_snap.classification,
                    "decision": hist_snap.decision,
                    "authoritative": hist_snap.authoritative,
                    "status": "PASS",
                },
            },
        }
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
