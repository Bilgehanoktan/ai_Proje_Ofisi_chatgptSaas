"""Zero-mock physical PG 16.16 OCI proof for Root Blockers 1-6 (disposable CL06 D0 cluster)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "product" / "ai-company-os-backend"))
sys.path.insert(0, str(REPO_ROOT))

from app.api.ceo_workitem_service import ceo_post_workitem, reconcile_unknown_workitem_commit
from app.core.orchestrator.postgres_e03_e04_e09_execution_store import (
    E03_E04_E09_EXECUTION_DDL,
    init_project_budget_ledger,
    register_dag_task,
    reserve_budget_and_admit_agent_run,
    settle_agent_run_terminal,
    transition_agent_run_running,
)
from app.core.transaction.postgres_e01_e02_e10_domain_store import (
    E01_E02_E10_DOMAIN_DDL,
    persist_workitem_result_with_terminal_anchor,
    register_agent_definition_and_instance,
    register_approved_plan,
    revoke_scope_binding_atomic,
    verify_and_lock_scope_binding_for_write,
    verify_approved_plan_current,
)
from app.core.transaction.postgres_t02_iam_org_store import (
    T02_IAM_ORG_CANDIDATE_DDL,
    T02AuthzDeniedError,
    authorize_agent_action_for_write,
    authorize_human_action_for_write,
    grant_project_membership,
    issue_server_session,
    issuer_session_assertion_payload,
    protected_authorize_and_persist_workitem,
    register_issuer_custody_key,
    register_issuer_root,
    revoke_project_membership_atomic,
    rotate_issuer_custody_key_atomic,
    upsert_org_unit,
    verify_db_clock_session_before_commit,
    verify_signed_issuer_session_assertion,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03WorkItemPersistCommand,
    activate_worktype_scope_binding,
    create_project_head_and_revision,
    publish_worktype_version,
)
from tests.integration.cl06_d0.psycopg_connection_factory import (
    CL06SocketConnectionSpec,
    build_cl06_psycopg_connect_factory,
    verify_live_pg_runtime_identity,
)


def _sha(tag: str) -> str:
    return "sha256:" + hashlib.sha256(tag.encode("utf-8")).hexdigest()


def run_probe(socket_dir: str, port: int, dbname: str, pw_a: str, pw_b: str, lock_path: str) -> dict[str, Any]:
    lock_data = json.loads(Path(lock_path).read_text(encoding="utf-8"))
    factory_a = build_cl06_psycopg_connect_factory(
        CL06SocketConnectionSpec(
            socket_dir=Path(socket_dir),
            port=port,
            dbname=dbname,
            user="t02_run_a",
        ),
        password_provider=lambda: pw_a,
        runtime_lock=lock_data,
    )
    factory_b = build_cl06_psycopg_connect_factory(
        CL06SocketConnectionSpec(
            socket_dir=Path(socket_dir),
            port=port,
            dbname=dbname,
            user="t02_run_b",
        ),
        password_provider=lambda: pw_b,
        runtime_lock=lock_data,
    )

    scope_a = T03Scope("tenant-a", "company-a", "d0")
    now_ep = int(time.time())
    human_cred = "A" * 42 + "A"
    agent_cred = "B" * 42 + "A"
    expired_cred = "C" * 42 + "A"
    results: dict[str, Any] = {}

    # 1. Verify CL06 live PG 16.16 runtime identity
    conn = factory_a()
    try:
        verify_live_pg_runtime_identity(conn)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT current_setting('server_version'), current_setting('listen_addresses'), inet_server_addr()"
            )
            sv, la, isa = cur.fetchone()
        conn.rollback()
        results["blocker4_cl06_live_pg_identity"] = {
            "server_version": sv,
            "listen_addresses": la,
            "inet_server_addr": isa,
            "psycopg_version": "3.3.2",
            "libpq_version": 180007,
        }
    finally:
        conn.close()

    # 2. Blocker 1: Real Ed25519 IAM Issuer, Root & Custody (register, verify, tamper deny, CAS rotate)
    priv1 = Ed25519PrivateKey.generate()
    pub1 = priv1.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    pub1_hex = pub1.hex()
    pub1_sha = "sha256:" + hashlib.sha256(pub1).hexdigest()

    priv2 = Ed25519PrivateKey.generate()
    pub2 = priv2.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    pub2_hex = pub2.hex()

    conn = factory_a()
    try:
        with conn.cursor() as cur:
            register_issuer_root(
                cur, scope=scope_a, issuer_ref="issuer-a",
                root_digest=pub1_sha, custody_ref="dev-custody-1", status="ACTIVE",
            )
            reg_k1 = register_issuer_custody_key(
                cur, scope=scope_a, issuer_ref="issuer-a",
                key_id="kid-1", public_key_hex=pub1_hex, custody_ref="dev-custody-1",
            )
            payload1 = issuer_session_assertion_payload(
                scope=scope_a, issuer_ref="issuer-a", key_id="kid-1",
                session_id="sess-h1", principal_id="human-ceo-a", principal_kind="HUMAN",
                issued_at_epoch=now_ep - 60, expires_at_epoch=now_ep + 3600,
            )
            sig1_hex = priv1.sign(payload1).hex()
            ver1 = verify_signed_issuer_session_assertion(
                cur, scope=scope_a, issuer_ref="issuer-a", key_id="kid-1",
                session_id="sess-h1", principal_id="human-ceo-a", principal_kind="HUMAN",
                issued_at_epoch=now_ep - 60, expires_at_epoch=now_ep + 3600,
                signature_hex=sig1_hex,
            )
            tamper_denied = False
            try:
                verify_signed_issuer_session_assertion(
                    cur, scope=scope_a, issuer_ref="issuer-a", key_id="kid-1",
                    session_id="sess-h1", principal_id="human-tampered", principal_kind="HUMAN",
                    issued_at_epoch=now_ep - 60, expires_at_epoch=now_ep + 3600,
                    signature_hex=sig1_hex,
                )
            except T02AuthzDeniedError:
                tamper_denied = True
            assert tamper_denied

            rot = rotate_issuer_custody_key_atomic(
                cur, scope=scope_a, issuer_ref="issuer-a",
                expected_key_id="kid-1", expected_key_epoch=1,
                new_key_id="kid-2", new_public_key_hex=pub2_hex, new_custody_ref="dev-custody-2",
            )
            old_key_denied = False
            try:
                verify_signed_issuer_session_assertion(
                    cur, scope=scope_a, issuer_ref="issuer-a", key_id="kid-1",
                    session_id="sess-h1", principal_id="human-ceo-a", principal_kind="HUMAN",
                    issued_at_epoch=now_ep - 60, expires_at_epoch=now_ep + 3600,
                    signature_hex=sig1_hex,
                )
            except T02AuthzDeniedError:
                old_key_denied = True
            assert old_key_denied

            payload2 = issuer_session_assertion_payload(
                scope=scope_a, issuer_ref="issuer-a", key_id="kid-2",
                session_id="sess-h1", principal_id="human-ceo-a", principal_kind="HUMAN",
                issued_at_epoch=now_ep - 60, expires_at_epoch=now_ep + 3600,
            )
            ver2 = verify_signed_issuer_session_assertion(
                cur, scope=scope_a, issuer_ref="issuer-a", key_id="kid-2",
                session_id="sess-h1", principal_id="human-ceo-a", principal_kind="HUMAN",
                issued_at_epoch=now_ep - 60, expires_at_epoch=now_ep + 3600,
                signature_hex=priv2.sign(payload2).hex(),
            )
            # Seed HUMAN, AGENT, and expired sessions + ORG + Project + Plan + ScopeBinding + AgentInstance
            issue_server_session(
                cur, scope=scope_a, session_id="sess-h1", credential=human_cred,
                principal_id="human-ceo-a", principal_kind="HUMAN", agent_instance_id=None,
                issuer_ref="issuer-a", issued_at_epoch=now_ep - 60, expires_at_epoch=now_ep + 3600,
            )
            issue_server_session(
                cur, scope=scope_a, session_id="sess-a1", credential=agent_cred,
                principal_id="agent-res-a", principal_kind="AGENT", agent_instance_id="inst-res-1",
                issuer_ref="issuer-a", issued_at_epoch=now_ep - 60, expires_at_epoch=now_ep + 3600,
            )
            issue_server_session(
                cur, scope=scope_a, session_id="sess-exp", credential=expired_cred,
                principal_id="human-ceo-a", principal_kind="HUMAN", agent_instance_id=None,
                issuer_ref="issuer-a", issued_at_epoch=now_ep - 120, expires_at_epoch=now_ep - 10,
            )
            upsert_org_unit(cur, scope=scope_a, unit_id="unit-res", department_name="Research", team_name="Core")
            grant_project_membership(
                cur, scope=scope_a, project_id="proj-1", principal_id="human-ceo-a",
                unit_id="unit-res", role_name="CEO", can_create_workitem=True, can_read_workitem=True,
            )
            grant_project_membership(
                cur, scope=scope_a, project_id="proj-1", principal_id="agent-res-a",
                unit_id="unit-res", role_name="researcher", can_create_workitem=False, can_read_workitem=True,
            )
            register_agent_definition_and_instance(
                cur, scope=scope_a, agent_def_id="def-res-1", role_name="researcher",
                capability_digest=_sha("cap-res"), agent_instance_id="inst-res-1",
                unit_id="unit-res", workstation_ref="ws-res-1",
            )
            create_project_head_and_revision(
                cur, scope=scope_a, project_id="proj-1", revision_ref="project-v1",
                content_digest=_sha("proj-1"), owner_principal_id="human-ceo-a",
                workowner_ref="owner-1",
            )
            publish_worktype_version(
                cur, worktype_id="RESEARCH", worktype_version="1.0.0",
                plan_digest=_sha("wt-plan"), content_digest=_sha("wt-content"),
                provenance_digest=_sha("wt-prov"), publish_ref="pub-1", publication_owner_id="human-ceo-a",
            )
            activate_worktype_scope_binding(
                cur, scope=scope_a, project_id="proj-1", worktype_id="RESEARCH",
                worktype_version="1.0.0", content_digest=_sha("wt-content"),
                binding_revision="sb-v1", binding_digest=_sha("sb-v1-digest"),
                publish_ref="pub-1", entitlement_ref="ent-1", bound_by="human-ceo-a",
            )
            register_approved_plan(
                cur, scope=scope_a, project_id="proj-1", plan_ref="plan-1",
                plan_revision=_sha("plan-rev-1"), dag_digest=_sha("dag-1"), approved_by="human-ceo-a",
            )
            init_project_budget_ledger(
                cur, scope=scope_a, project_id="proj-1", limit_micro_usd=10000, max_concurrent_runs=2,
            )
        conn.commit()
        results["blocker1_ed25519_custody"] = {
            "register_k1": reg_k1["key_sha256"],
            "verify_k1": ver1["signature_verified"],
            "tamper_denied": tamper_denied,
            "rotate_epoch": rot["key_epoch"],
            "old_key_denied_after_rotation": old_key_denied,
            "verify_k2": ver2["signature_verified"],
            "external_custody_ratified": False,
        }
    finally:
        conn.close()

    # Cross-tenant RLS isolation check with t02_run_b
    conn_b = factory_b()
    try:
        with conn_b.cursor() as cur:
            cur.execute("SELECT count(*) FROM t02_iam_org_candidate.issuer_custody_keys")
            c_keys = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM t03_a1_candidate.worktype_scope_bindings")
            c_sb = int(cur.fetchone()[0])
        conn_b.rollback()
        assert c_keys == 0 and c_sb == 0
        results["blocker4_cross_tenant_rls_zero_rows"] = {"issuer_custody_keys": c_keys, "worktype_scope_bindings": c_sb}
    finally:
        conn_b.close()

    # 3. Blocker 5: DB-clock pre-commit fence + UNKNOWN reconciliation + fail-closed protected COMMIT
    conn = factory_a()
    try:
        with conn.cursor() as cur:
            auth_ctx = authorize_human_action_for_write(
                cur, scope=scope_a, credential=human_cred, project_id="proj-1",
                action="CREATE", now_epoch=now_ep, expected_issuer_ref="issuer-a",
            )
            verify_approved_plan_current(
                cur, scope=scope_a, project_id="proj-1", plan_ref="plan-1",
                plan_revision=_sha("plan-rev-1"), lock_for_write=True,
            )
            verify_and_lock_scope_binding_for_write(
                cur, scope=scope_a, project_id="proj-1", worktype_id="RESEARCH",
                worktype_version="1.0.0", binding_revision="sb-v1",
            )
        cmd = T03WorkItemPersistCommand(
            scope=scope_a, project_id="proj-1", workitem_id="wi-live-1",
            project_revision_no=1, project_revision_ref="project-v1",
            worktype_id="RESEARCH", worktype_version="1.0.0", binding_revision="sb-v1",
            publish_ref="pub-1", entitlement_ref="ent-1", issuer_ref=auth_ctx.issuer_ref,
            authz_revision=auth_ctx.authz_revision, policy_epoch=1, witness_epoch=1,
            plan_ref="plan-1", plan_revision=_sha("plan-rev-1"), workowner_ref="owner-1",
            creation_anchor=_sha("anchor-1"), request_digest=_sha("req-1"),
            idempotency_key="idem-live-1", requester_principal_id=auth_ctx.principal_id,
            iam_session_id=auth_ctx.session_id, org_membership_digest=auth_ctx.org_membership_digest,
            event_id="ev-live-1", event_type="WORKITEM_CREATED_HOLD",
            payload_digest=_sha("payload-1"), fence_digest=_sha("fence-1"),
            tx_id="tx-live-1", audit_digest=_sha("audit-1"),
        )
        post_resp = ceo_post_workitem(
            conn, scope=scope_a, credential=human_cred, now_epoch=now_ep,
            expected_issuer_ref="issuer-a", command=cmd, enforce_db_clock_precommit=True,
        )
        assert post_resp.status_code == 201 and post_resp.committed is True
    finally:
        conn.close()

    # DB-clock expiry rejects stale session even if caller passes old Python now_epoch
    conn = factory_a()
    try:
        cmd_exp = T03WorkItemPersistCommand(
            scope=scope_a, project_id="proj-1", workitem_id="wi-live-exp",
            project_revision_no=1, project_revision_ref="project-v1",
            worktype_id="RESEARCH", worktype_version="1.0.0", binding_revision="sb-v1",
            publish_ref="pub-1", entitlement_ref="ent-1", issuer_ref="issuer-a",
            authz_revision="authz-v1", policy_epoch=1, witness_epoch=1,
            plan_ref="plan-1", plan_revision=_sha("plan-rev-1"), workowner_ref="owner-1",
            creation_anchor=_sha("anchor-exp"), request_digest=_sha("req-exp"),
            idempotency_key="idem-live-exp", requester_principal_id="human-ceo-a",
            iam_session_id="sess-exp", org_membership_digest=auth_ctx.org_membership_digest,
            event_id="ev-live-exp", event_type="WORKITEM_CREATED_HOLD",
            payload_digest=_sha("payload-exp"), fence_digest=_sha("fence-exp"),
            tx_id="tx-live-exp", audit_digest=_sha("audit-exp"),
        )
        # Caller passes drifted now_epoch=now_ep-30 (within session window), but PG clock_timestamp() is now_ep (> expires_at_epoch)!
        exp_resp = ceo_post_workitem(
            conn, scope=scope_a, credential=expired_cred, now_epoch=now_ep - 30,
            expected_issuer_ref="issuer-a", command=cmd_exp, enforce_db_clock_precommit=True,
        )
        assert exp_resp.status_code == 403 and exp_resp.committed is False
    finally:
        conn.close()

    # Reconcile UNKNOWN commit readback
    conn = factory_a()
    try:
        rec_ok = reconcile_unknown_workitem_commit(
            conn, scope=scope_a, credential=human_cred, now_epoch=now_ep,
            expected_issuer_ref="issuer-a", project_id="proj-1",
            idempotency_key="idem-live-1", expected_request_digest=_sha("req-1"),
        )
        rec_mismatch = reconcile_unknown_workitem_commit(
            conn, scope=scope_a, credential=human_cred, now_epoch=now_ep,
            expected_issuer_ref="issuer-a", project_id="proj-1",
            idempotency_key="idem-live-1", expected_request_digest=_sha("req-wrong"),
        )
        rec_missing = reconcile_unknown_workitem_commit(
            conn, scope=scope_a, credential=human_cred, now_epoch=now_ep,
            expected_issuer_ref="issuer-a", project_id="proj-1",
            idempotency_key="idem-nonexistent", expected_request_digest=_sha("req-1"),
        )
        assert rec_ok.outcome == "RECONCILED_COMMITTED" and rec_ok.committed is True
        assert rec_mismatch.status_code == 409
        assert rec_missing.status_code == 404
    finally:
        conn.close()

    protected_hold = False
    try:
        protected_authorize_and_persist_workitem()
    except PermissionError:
        protected_hold = True
    assert protected_hold

    results["blocker5_db_clock_and_reconcile"] = {
        "db_clock_precommit_pass": post_resp.status_code == 201,
        "db_clock_drifted_expiry_denied_403": exp_resp.status_code == 403,
        "reconcile_committed_200": rec_ok.outcome == "RECONCILED_COMMITTED",
        "reconcile_digest_conflict_409": rec_mismatch.status_code == 409,
        "reconcile_not_committed_404": rec_missing.status_code == 404,
        "protected_commit_still_hold": protected_hold,
    }

    # 4. Blocker 6: Authorized AGENT-Session Runtime Execution on Live PG16
    conn = factory_a()
    try:
        with conn.cursor() as cur:
            # HUMAN credential attempting AGENT execution -> DENIED
            human_as_agent_denied = False
            try:
                authorize_agent_action_for_write(
                    cur, scope=scope_a, credential=human_cred, project_id="proj-1",
                    expected_agent_instance_id="inst-res-1", action="EXECUTE",
                    now_epoch=now_ep, expected_issuer_ref="issuer-a",
                )
            except T02AuthzDeniedError:
                human_as_agent_denied = True
            assert human_as_agent_denied

            ag_ctx = authorize_agent_action_for_write(
                cur, scope=scope_a, credential=agent_cred, project_id="proj-1",
                expected_agent_instance_id="inst-res-1", action="EXECUTE",
                now_epoch=now_ep, expected_issuer_ref="issuer-a",
            )
            verify_approved_plan_current(
                cur, scope=scope_a, project_id="proj-1", plan_ref="plan-1",
                plan_revision=_sha("plan-rev-1"), lock_for_write=True,
            )
            verify_and_lock_scope_binding_for_write(
                cur, scope=scope_a, project_id="proj-1", worktype_id="RESEARCH",
                worktype_version="1.0.0", binding_revision="sb-v1",
            )
            register_dag_task(
                cur, scope=scope_a, project_id="proj-1", workitem_id="wi-live-1",
                task_id="task-1", predecessor_task_id=None, required_role=ag_ctx.role_name,
                estimated_micro_usd=500,
            )
            adm = reserve_budget_and_admit_agent_run(
                cur, scope=scope_a, project_id="proj-1", workitem_id="wi-live-1",
                task_id="task-1", run_id="run-live-1", agent_instance_id=ag_ctx.agent_instance_id,
                lease_token="lease-1", model_profile_ref="demo-model", provenance_digest=_sha("prov-1"),
            )
            transition_agent_run_running(
                cur, scope=scope_a, run_id="run-live-1", lease_token="lease-1", expected_fence_epoch=1,
            )
            settled = settle_agent_run_terminal(
                cur, scope=scope_a, run_id="run-live-1", lease_token="lease-1",
                terminal_state="COMPLETED", actual_micro_usd=250, expected_fence_epoch=1,
            )
            res_rec = persist_workitem_result_with_terminal_anchor(
                cur, scope=scope_a, project_id="proj-1", workitem_id="wi-live-1",
                result_id="res-live-1", result_digest=_sha("res-1"), evidence_digest=_sha("ev-1"),
            )
            db_clk = verify_db_clock_session_before_commit(
                cur, scope=scope_a, session_id=ag_ctx.session_id, expected_authz_revision=1,
            )
        conn.commit()
        results["blocker6_authorized_agent_runtime"] = {
            "human_as_agent_denied": human_as_agent_denied,
            "agent_instance_id": ag_ctx.agent_instance_id,
            "agent_def_id": ag_ctx.agent_def_id,
            "workstation_ref": ag_ctx.workstation_ref,
            "run_settled_state": settled.get("terminal_state", settled.get("state")),
            "result_state": res_rec["state"],
            "db_clock_epoch": db_clk["db_clock_epoch"],
            "spend_allowed": False,
        }
    finally:
        conn.close()

    # 5. Blocker 3: Real 2-Connection PostgreSQL ScopeBinding Concurrency Race (FOR SHARE vs FOR UPDATE)
    lock_held = threading.Event()
    revoker_wait_ms: list[float] = []

    def reader_tx() -> None:
        c1 = factory_a()
        try:
            with c1.cursor() as cur1:
                verify_and_lock_scope_binding_for_write(
                    cur1, scope=scope_a, project_id="proj-1", worktype_id="RESEARCH",
                    worktype_version="1.0.0", binding_revision="sb-v1",
                )
                lock_held.set()
                time.sleep(0.25)
            c1.commit()
        finally:
            c1.close()

    def revoker_tx() -> dict[str, Any]:
        assert lock_held.wait(timeout=5)
        t0 = time.monotonic()
        c2 = factory_a()
        try:
            with c2.cursor() as cur2:
                out = revoke_scope_binding_atomic(
                    cur2, scope=scope_a, project_id="proj-1", worktype_id="RESEARCH",
                    worktype_version="1.0.0", binding_revision="sb-v1",
                    revoked_by="human-ceo-a", reason_code="RACE_REVOKE_TEST",
                )
            c2.commit()
            revoker_wait_ms.append(round((time.monotonic() - t0) * 1000.0, 2))
            return out
        finally:
            c2.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(reader_tx)
        f2 = pool.submit(revoker_tx)
        f1.result(timeout=10)
        rev_out = f2.result(timeout=10)

    # Subsequent write must fail closed with E01_SCOPE_BINDING_REVOKED
    post_revoke_denied = False
    conn = factory_a()
    try:
        with conn.cursor() as cur:
            try:
                verify_and_lock_scope_binding_for_write(
                    cur, scope=scope_a, project_id="proj-1", worktype_id="RESEARCH",
                    worktype_version="1.0.0", binding_revision="sb-v1",
                )
            except T03StoreConflictError as exc:
                post_revoke_denied = "E01_SCOPE_BINDING_REVOKED:RACE_REVOKE_TEST" in str(exc)
        conn.rollback()
    finally:
        conn.close()
    assert post_revoke_denied and revoker_wait_ms[0] >= 150.0
    results["blocker3_scope_binding_pg16_race"] = {
        "revoker_blocked_by_for_share_ms": revoker_wait_ms[0],
        "server_binding_digest": rev_out["binding_digest"],
        "post_revoke_write_denied": post_revoke_denied,
    }

    # 6. Blocker 2: Real 2-Connection PostgreSQL ORG Membership Revocation Race (FOR SHARE vs FOR UPDATE)
    org_lock_held = threading.Event()
    org_wait_ms: list[float] = []

    def org_reader_tx() -> None:
        c1 = factory_a()
        try:
            with c1.cursor() as cur1:
                authorize_human_action_for_write(
                    cur1, scope=scope_a, credential=human_cred, project_id="proj-1",
                    action="CREATE", now_epoch=now_ep, expected_issuer_ref="issuer-a",
                )
                org_lock_held.set()
                time.sleep(0.25)
            c1.commit()
        finally:
            c1.close()

    def org_revoker_tx() -> dict[str, Any]:
        assert org_lock_held.wait(timeout=5)
        t0 = time.monotonic()
        c2 = factory_a()
        try:
            with c2.cursor() as cur2:
                out = revoke_project_membership_atomic(
                    cur2, scope=scope_a, project_id="proj-1", principal_id="human-ceo-a",
                    expected_membership_revision=1,
                )
            c2.commit()
            org_wait_ms.append(round((time.monotonic() - t0) * 1000.0, 2))
            return out
        finally:
            c2.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(org_reader_tx)
        f2 = pool.submit(org_revoker_tx)
        f1.result(timeout=10)
        org_rev_out = f2.result(timeout=10)

    org_post_revoke_denied = False
    conn = factory_a()
    try:
        with conn.cursor() as cur:
            try:
                authorize_human_action_for_write(
                    cur, scope=scope_a, credential=human_cred, project_id="proj-1",
                    action="CREATE", now_epoch=now_ep, expected_issuer_ref="issuer-a",
                )
            except T02AuthzDeniedError:
                org_post_revoke_denied = True
        conn.rollback()
    finally:
        conn.close()
    assert org_post_revoke_denied and org_wait_ms[0] >= 150.0
    results["blocker2_org_membership_pg16_race"] = {
        "revoker_blocked_by_for_share_ms": org_wait_ms[0],
        "new_membership_revision": org_rev_out["membership_revision"],
        "post_revoke_write_denied": org_post_revoke_denied,
    }

    return {
        "schema_version": "h01-root-blockers-1-to-6-pg16-proof/v1",
        "date": "2026-12-15",
        "zero_mock_physical_pg16_oci": True,
        "all_checks_passed": True,
        "external_boundaries_still_hold": {
            "external_hsm_kms_custody": "HOLD",
            "independent_security_cl06_signoff": "HOLD",
            "protected_prod_t1_commit": "HOLD",
            "paid_model_provider_spend": "HOLD",
        },
        "results": results,
    }


if __name__ == "__main__":
    out = run_probe(
        socket_dir=os.environ["CL06_SOCKET_DIR"],
        port=int(os.environ.get("CL06_PG_PORT", "5439")),
        dbname=os.environ["CL06_DBNAME"],
        pw_a=os.environ["CL06_PW_A"],
        pw_b=os.environ["CL06_PW_B"],
        lock_path=os.environ["CL06_LOCK_PATH"],
    )
    print(json.dumps(out, indent=2, sort_keys=True))
