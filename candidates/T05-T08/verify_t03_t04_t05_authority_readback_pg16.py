"""Isolated DEV PostgreSQL 16.16 physical verification for T03/T04-T05 server-side readers:
  - app.core.orchestrator.postgres_scope_binding_reader (current Project revision + PUBLISHED WorkTypeVersion + active ScopeBinding)
  - app.core.transaction.postgres_workitem_readback (WorkItem HEAD/EVENT/OUTBOX/FENCE/AUDIT + authority_readback_provider)
  - app.core.orchestrator.workitem_pipeline.run_connected_workitem_pipeline(authority_readback_provider=...)

Verifies on patched non-root socket-only SCRAM-SHA-256 PG 16.16 + psycopg 3.3.2 / libpq 180007:
  1. Current revision enforcement (project-v2 passes to HOLD; stale project-v1 fails closed)
  2. Active ScopeBinding enforcement (active=TRUE passes to HOLD; active=FALSE fails closed)
  3. Persistent WorkItem ID & persistent event ID readback across separate write/readback connections (distinct PIDs)
  4. Cross-tenant ENABLE+FORCE RLS 0-row isolation (t03_run_b fails closed)
  5. Exact root AgentRun match (Scheduler root task observation == AgentRun Scope run_id; mismatch rejected)
  6. Unapproved HOLD invariant preserved everywhere; test data is NEVER presented as real authority.

Classification: ISOLATED_DEV_CANDIDATE_READBACK_ONLY (NOT PROD, NOT REAL MIGRATION, NOT PROTECTED COMMIT).
"""
from __future__ import annotations

from dataclasses import replace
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
OUT_JSON = REPO / "evidence/antigravity-20261209/T03_T04_T05_AUTHORITY_READBACK_PG16_PROOF_20261210.json"

sys.path.insert(0, str(REPO / "candidates/CL06-PG16"))
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))

import psycopg  # type: ignore[import-not-found]
from app.core.agent_runtime.lifecycle import ClockSample, LeaseObservation, RunObservation, RunState, Scope
from app.core.iam_session import D0_SCOPE, D0SessionResolver, SessionRecord, credential_digest
from app.core.orchestrator.engine import canonical_plan
from app.core.orchestrator.postgres_scope_binding_reader import ScopeBindingReadbackError
from app.core.orchestrator.workitem_pipeline import (
    run_connected_workitem_pipeline,
    verify_scheduler_agent_root_run,
)
from app.core.transaction.postgres_workitem_readback import (
    WorkItemAuthorityReadbackSnapshot,
    WorkItemReadbackContext,
    WorkItemReadbackError,
    build_postgres_authority_readback_provider,
)
from app.engines.knowledge_engine.provenance import ClaimSpan, SourceVersion
from app.engines.memory_engine.retrieval import Node, TombstoneView
from app.engines.memory_engine.runtime_binding import MemoryAclEntry, MemoryAclView
from app.engines.memory_engine.snapshot_store import Snapshot
from canonical_pg16_runtime_connector import open_canonical_pg16
from psycopg_connection_factory import (
    CL06SocketConnectionSpec,
    PINNED_LIBPQ_VERSION,
    PINNED_PSYCOPG_VERSION,
    build_cl06_psycopg_connect_factory,
)


def _sha256_prefixed(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _mem_builder(agent_scope: Scope):
    run = RunObservation(agent_scope, RunState.RUNNING, 3, 1)
    lease = LeaseObservation(agent_scope, "lease", "grant", 1, 1, 1, 2, 4, 100, 80)
    clock = ClockSample(85, 2, 4, 10)
    raw = "açık kaynak".encode("utf-8")
    source = SourceVersion(agent_scope, "source", "v1", hashlib.sha256(raw).hexdigest())
    span = ClaimSpan(source, 1, 3, hashlib.sha256(raw[1:3]).hexdigest())
    nodes = (
        Node(agent_scope, "source", "v1", source.raw_digest, ()),
        Node(agent_scope, "cache", "v2", "b" * 64, ("source",)),
        Node(agent_scope, "other", "v1", "c" * 64, ()),
    )
    view = TombstoneView(agent_scope, 5, 9, (), True)
    entries = tuple(MemoryAclEntry(n.node_id, n.revision, n.digest, "ALLOW_READ") for n in nodes[:2])
    acl = MemoryAclView(agent_scope, 3, 1, 2, 4, 5, 9, 7, True, entries)
    snap = Snapshot(run, nodes, "cache", view, acl, source, span, raw)
    return snap, run, lease, clock


def main() -> int:
    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    assert psycopg.__version__ == PINNED_PSYCOPG_VERSION
    assert psycopg.pq.version() == PINNED_LIBPQ_VERSION

    dbname = "aicos_d0_t03_t04_t05"
    pw_a = secrets.token_hex(24)
    pw_b = secrets.token_hex(24)

    plan = json.loads((FIXTURES / "core.preview.json").read_text(encoding="utf-8"))["plan"]
    plan_rev = canonical_plan(plan)["revision"]
    pub_pkg = (FIXTURES / "research.worktype.publication_candidate.json").read_bytes()
    pub_doc = json.loads(pub_pkg.decode("utf-8"))
    worktype_version = pub_doc["content"]["version"]
    wt_content_digest = "sha256:" + pub_doc["content_digest"]
    wt_provenance_digest = "sha256:" + pub_doc["provenance_digest"]
    assert worktype_version == "mvp03-request-1-rc1"

    publish_ref = "pub-h01-dev-1"
    entitlement_ref = "ent-d0-dev-1"
    binding_revision = "sb-rev-2"
    activation_ref = "act-d0-dev-1"
    issuer_ref = "issuer-d0-dev-1"
    authz_revision = "authz-d0-dev-1"
    policy_epoch = 2
    witness_epoch = 3

    idem_key = "req-t03-t04-t05-dev-001"
    project_ref = "demo-research-project"
    principal_id = "demo-person"
    session_id = "demo-session"
    workowner_ref = "demo-owner"
    creation_anchor = _sha256_prefixed(
        f"{D0_SCOPE[0]}:{D0_SCOPE[1]}:{D0_SCOPE[2]}:{project_ref}:{plan_rev}:{idem_key}:{principal_id}"
    )
    workitem_id = f"wi-{creation_anchor[7:19]}"
    persistent_event_id = f"ev-{workitem_id}-1"
    tx_id = f"tx-{workitem_id}-1"
    req_digest = _sha256_prefixed(f"req:{workitem_id}:{idem_key}")
    event_digest = _sha256_prefixed(f"ev:{persistent_event_id}")

    with open_canonical_pg16(port=55442) as rt:
        assert rt._base_abs is not None
        sock_dir = rt._base_abs / "sock"

        # Provision isolated DEV DB and non-superuser NOBYPASSRLS SCRAM roles
        rt.psql(
            f"CREATE ROLE t03_run_a LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD '{pw_a}';"
        )
        rt.psql(
            f"CREATE ROLE t03_run_b LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD '{pw_b}';"
        )
        rt.psql(f"CREATE DATABASE {dbname} OWNER t03_run_a;")
        rt.psql(f"GRANT CONNECT ON DATABASE {dbname} TO t03_run_a, t03_run_b;")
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
        rt.psql("GRANT USAGE ON SCHEMA t03_a1_candidate TO t03_run_a, t03_run_b;", dbname=dbname)
        rt.psql(
            "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA t03_a1_candidate TO t03_run_a, t03_run_b;",
            dbname=dbname,
        )
        rt.psql(
            "GRANT SELECT ON t03_a1_candidate.worktype_versions TO t03_run_a, t03_run_b;",
            dbname=dbname,
        )
        # Publish immutable RESEARCH WorkTypeVersion (isolated DEV test data, NOT ratified H01)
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
        connect_b = build_cl06_psycopg_connect_factory(
            CL06SocketConnectionSpec(
                socket_dir=sock_dir,
                port=rt.port,
                dbname=dbname,
                user="t03_run_b",
            ),
            password_provider=lambda: pw_b,
        )

        # Write isolated DEV test seed on dedicated write connection (rev 1 -> rev 2 current)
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
            # Advance to current revision 2 (project-v2) so stale project-v1 can be physically tested
            cw.execute(
                "INSERT INTO t03_a1_candidate.project_revisions "
                "(tenant_id, company_id, environment_id, project_id, revision_no, revision_ref, parent_revision_no, content_digest, author_principal_id) "
                "VALUES (%s, %s, %s, %s, 2, 'project-v2', 1, %s, %s)",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, _sha256_prefixed("proj:v2"), principal_id),
            )
            cw.execute(
                "UPDATE t03_a1_candidate.project_heads "
                "SET current_revision = 2, version = version + 1 "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.worktype_scope_bindings "
                "(tenant_id, company_id, environment_id, project_id, worktype_id, worktype_version, "
                " content_digest, binding_revision, binding_digest, publish_ref, entitlement_ref, activation_ref, active, bound_by) "
                "VALUES (%s, %s, %s, %s, 'RESEARCH', %s, %s, %s, %s, %s, %s, %s, TRUE, %s)",
                (
                    D0_SCOPE[0],
                    D0_SCOPE[1],
                    D0_SCOPE[2],
                    project_ref,
                    worktype_version,
                    wt_content_digest,
                    binding_revision,
                    _sha256_prefixed(f"bind:RESEARCH:{worktype_version}"),
                    publish_ref,
                    entitlement_ref,
                    activation_ref,
                    workowner_ref,
                ),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.workitem_heads "
                "(tenant_id, company_id, environment_id, project_id, workitem_id, project_revision_no, project_revision_ref, "
                " worktype_id, worktype_version, binding_revision, publish_ref, entitlement_ref, issuer_ref, authz_revision, "
                " policy_epoch, witness_epoch, plan_ref, plan_revision, workowner_ref, request_kind, mutation_kind, "
                " creation_anchor, request_digest, idempotency_key, requester_principal_id, iam_session_id, org_membership_digest, state, version) "
                "VALUES (%s,%s,%s,%s,%s,2,'project-v2','RESEARCH',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'HUMAN_WORKITEM_REQUEST','T1_PROTECTED_MUTATION',%s,%s,%s,%s,%s,%s,'HOLD',1)",
                (
                    D0_SCOPE[0],
                    D0_SCOPE[1],
                    D0_SCOPE[2],
                    project_ref,
                    workitem_id,
                    worktype_version,
                    binding_revision,
                    publish_ref,
                    entitlement_ref,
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
                "INSERT INTO t03_a1_candidate.workitem_events "
                "(tenant_id, company_id, environment_id, project_id, workitem_id, seq_no, event_id, event_type, payload_digest) "
                "VALUES (%s,%s,%s,%s,%s,1,%s,'HUMAN_WORKITEM_CREATED',%s)",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, workitem_id, persistent_event_id, event_digest),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.workitem_outbox "
                "(tenant_id, company_id, environment_id, project_id, workitem_id, event_id, payload_digest, dispatched) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,FALSE)",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, workitem_id, persistent_event_id, event_digest),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.workitem_fences "
                "(tenant_id, company_id, environment_id, project_id, idempotency_key, mutation_kind, request_digest, fence_digest, workitem_id) "
                "VALUES (%s,%s,%s,%s,%s,'T1_PROTECTED_MUTATION',%s,%s,%s)",
                (
                    D0_SCOPE[0],
                    D0_SCOPE[1],
                    D0_SCOPE[2],
                    project_ref,
                    idem_key,
                    req_digest,
                    _sha256_prefixed(f"fence:{workitem_id}"),
                    workitem_id,
                ),
            )
            cw.execute(
                "INSERT INTO t03_a1_candidate.workitem_audit "
                "(tenant_id, company_id, environment_id, project_id, workitem_id, tx_id, principal_id, iam_session_id, action, audit_digest) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'HUMAN_WORKITEM_CREATE',%s)",
                (
                    D0_SCOPE[0],
                    D0_SCOPE[1],
                    D0_SCOPE[2],
                    project_ref,
                    workitem_id,
                    tx_id,
                    principal_id,
                    session_id,
                    _sha256_prefixed(f"audit:{tx_id}"),
                ),
            )
            cw.commit()

        # Prepare real IAM session & command body
        human_secret = secrets.token_urlsafe(32)
        rec = SessionRecord(
            session_id, credential_digest(human_secret), principal_id, "HUMAN", D0_SCOPE, None, 100, 200
        )
        resolver = D0SessionResolver((rec,), clock=lambda: 150)
        cmd_body = json.dumps(
            {
                "worktype": "RESEARCH",
                "project_ref": project_ref,
                "plan_ref": plan["id"],
                "expected_plan_revision": plan_rev,
            }
        ).encode("utf-8")

        rb_ctx = WorkItemReadbackContext(
            publish_ref="pub-h01-dev-1",
            entitlement_ref="ent-d0-dev-1",
            binding_revision="sb-rev-2",
            issuer_ref="issuer-d0-dev-1",
            session_ref=session_id,
            authz_revision="authz-d0-dev-1",
            policy_epoch=2,
            witness_epoch=3,
            activation_ref="act-d0-dev-1",
            expected_workitem_id=workitem_id,
            expected_event_id=persistent_event_id,
        )

        captured_snapshots: list[WorkItemAuthorityReadbackSnapshot] = []
        provider_a = build_postgres_authority_readback_provider(
            connect_a, rb_ctx, on_snapshot=captured_snapshots.append
        )

        # 1. Positive isolated DEV run: current revision project-v2 + active ScopeBinding + persistent event + root AgentRun match -> HOLD
        with tempfile.TemporaryDirectory(prefix="aios_t03_t05_") as td:
            pipe_res = run_connected_workitem_pipeline(
                session_resolver=resolver,
                human_secret=human_secret,
                raw_command_body=cmd_body,
                idempotency_key=idem_key,
                project_ref=project_ref,
                retained_plan=plan,
                publication_package_bytes=pub_pkg,
                memory_db_path=Path(td) / "memory.d0.sqlite",
                memory_snapshot_builder=_mem_builder,
                authority_readback_provider=provider_a,
                project_revision="project-v2",
            )

        assert len(captured_snapshots) == 1
        snap = captured_snapshots[0]
        assert snap.backend_pid is not None and snap.backend_pid != write_pid
        assert snap.decision == "HOLD" and snap.authoritative is False and snap.commit_allowed is False
        assert snap.classification == "ISOLATED_DEV_CANDIDATE_READBACK_ONLY"
        assert snap.current_project_revision_no == 2 and snap.current_project_revision_ref == "project-v2"
        assert snap.workitem_id == pipe_res.workitem_id == workitem_id
        assert snap.persistent_event_id == persistent_event_id
        assert pipe_res.decision == "HOLD"
        assert not (
            pipe_res.dispatch_allowed
            or pipe_res.grant_allowed
            or pipe_res.spend_allowed
            or pipe_res.retrieval_allowed
        )
        e06 = pipe_res.stages["E06_iam_ceo_command"]
        assert e06["authority_readback_reason"] == "D0_WORKITEM_AUTHORITY_LINKS_MATCH_HOLD"
        assert e06["authority_readback_workitem_id"] == workitem_id
        assert e06["authority_readback_event_id"] == persistent_event_id
        assert e06["authority_readback_project_revision"] == "project-v2"
        assert e06["authority_readback_scope_binding_revision"] == "sb-rev-2"
        assert e06["commit_allowed"] is False and e06["dispatch_allowed"] is False

        # Verify root AgentRun match across Scheduler & AgentRun
        e04 = pipe_res.stages["E04_agentrun_model_gateway"]
        root_chain = [c for c in e04["task_run_chain"] if c["task_id"] == pipe_res.root_task_id]
        child_chain = [c for c in e04["task_run_chain"] if c["task_id"] != pipe_res.root_task_id]
        assert len(root_chain) == 1
        assert root_chain[0]["run_id"] == pipe_res.run_id == e04["run_id"] == f"demo-{workitem_id}"
        assert all(c["run_id"] != pipe_res.run_id for c in child_chain)

        # 2. Negative check: stale project revision (project-v1 when current_revision=2) must FAIL CLOSED
        stale_error = None
        try:
            with tempfile.TemporaryDirectory(prefix="aios_t03_stale_") as td:
                run_connected_workitem_pipeline(
                    session_resolver=resolver,
                    human_secret=human_secret,
                    raw_command_body=cmd_body,
                    idempotency_key=idem_key,
                    project_ref=project_ref,
                    retained_plan=plan,
                    publication_package_bytes=pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=_mem_builder,
                    authority_readback_provider=build_postgres_authority_readback_provider(connect_a, rb_ctx),
                    project_revision="project-v1",
                )
        except ScopeBindingReadbackError as exc:
            stale_error = str(exc)
        assert stale_error == "PROJECT_REVISION_NOT_CURRENT_HOLD", f"Unexpected stale_error={stale_error}"

        # 2b. Negative check: DB binding_revision (sb-rev-2) vs stale expected binding_revision (sb-rev-1) must FAIL CLOSED
        binding_rev_error = None
        try:
            with tempfile.TemporaryDirectory(prefix="aios_t03_sbrev_") as td:
                run_connected_workitem_pipeline(
                    session_resolver=resolver,
                    human_secret=human_secret,
                    raw_command_body=cmd_body,
                    idempotency_key=idem_key,
                    project_ref=project_ref,
                    retained_plan=plan,
                    publication_package_bytes=pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=_mem_builder,
                    authority_readback_provider=build_postgres_authority_readback_provider(
                        connect_a, replace(rb_ctx, binding_revision="sb-rev-1")
                    ),
                    project_revision="project-v2",
                )
        except WorkItemReadbackError as exc:
            binding_rev_error = str(exc)
        assert (
            binding_rev_error == "WORKITEM_AUTHORITY_READBACK_HOLD:WORKITEM_READBACK_PIN_MISMATCH_HOLD"
        ), f"Unexpected binding_rev_error={binding_rev_error}"

        # 3. Negative check: cross-tenant RLS isolation (t03_run_b sees 0 rows -> FAIL CLOSED)
        rls_error = None
        try:
            with tempfile.TemporaryDirectory(prefix="aios_t03_rls_") as td:
                run_connected_workitem_pipeline(
                    session_resolver=resolver,
                    human_secret=human_secret,
                    raw_command_body=cmd_body,
                    idempotency_key=idem_key,
                    project_ref=project_ref,
                    retained_plan=plan,
                    publication_package_bytes=pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=_mem_builder,
                    authority_readback_provider=build_postgres_authority_readback_provider(connect_b, rb_ctx),
                    project_revision="project-v2",
                )
        except ScopeBindingReadbackError as exc:
            rls_error = str(exc)
        assert rls_error == "PROJECT_CURRENT_REVISION_MISSING_HOLD", f"Unexpected rls_error={rls_error}"

        # 4. Negative check: inactive ScopeBinding (active=FALSE -> FAIL CLOSED)
        with connect_a() as cw2:
            cw2.execute(
                "UPDATE t03_a1_candidate.worktype_scope_bindings SET active = FALSE "
                "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
                "  AND project_id = %s AND worktype_id = 'RESEARCH' AND worktype_version = %s",
                (D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], project_ref, worktype_version),
            )
            cw2.commit()
        inactive_error = None
        try:
            with tempfile.TemporaryDirectory(prefix="aios_t03_inact_") as td:
                run_connected_workitem_pipeline(
                    session_resolver=resolver,
                    human_secret=human_secret,
                    raw_command_body=cmd_body,
                    idempotency_key=idem_key,
                    project_ref=project_ref,
                    retained_plan=plan,
                    publication_package_bytes=pub_pkg,
                    memory_db_path=Path(td) / "memory.d0.sqlite",
                    memory_snapshot_builder=_mem_builder,
                    authority_readback_provider=build_postgres_authority_readback_provider(connect_a, rb_ctx),
                    project_revision="project-v2",
                )
        except ScopeBindingReadbackError as exc:
            inactive_error = str(exc)
        assert inactive_error == "SCOPE_BINDING_INACTIVE_HOLD", f"Unexpected inactive_error={inactive_error}"

        # 5. Negative check: tampered root AgentRun mismatch rejected by verify_scheduler_agent_root_run
        tampered_root_error = None
        sched_obs = (
            RunObservation(
                Scope(D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], plan_rev, pipe_res.root_task_id, "demo-forged-run", "demo-agent", principal_id),
                RunState.QUEUED,
                0,
                0,
            ),
        )
        agent_scope = Scope(D0_SCOPE[0], D0_SCOPE[1], D0_SCOPE[2], plan_rev, pipe_res.root_task_id, pipe_res.run_id, "demo-agent", principal_id)
        try:
            verify_scheduler_agent_root_run(sched_obs, agent_scope)
        except ValueError as exc:
            tampered_root_error = str(exc)
        assert tampered_root_error is not None and tampered_root_error.startswith("WORKITEM_SCHEDULER_AGENT_RUN_ID_MISMATCH:")

        report = {
            "status": "PASS",
            "classification": "ISOLATED_DEV_CANDIDATE_READBACK_ONLY",
            "authoritative": False,
            "decision": pipe_res.decision,
            "commit_allowed": False,
            "dispatch_allowed": pipe_res.dispatch_allowed,
            "real_migration_executed": False,
            "protected_commit_enabled": False,
            "test_data_presented_as_real_authority": False,
            "driver": {
                "psycopg": psycopg.__version__,
                "libpq": psycopg.pq.version(),
            },
            "runtime": {
                "database": dbname,
                "role_a": "t03_run_a",
                "role_b": "t03_run_b",
                "write_backend_pid": write_pid,
                "readback_backend_pid": snap.backend_pid,
                "distinct_connections_verified": snap.backend_pid != write_pid,
            },
            "verified_checks": {
                "current_revision_enforced": {
                    "current_revision_no": snap.current_project_revision_no,
                    "current_revision_ref": snap.current_project_revision_ref,
                    "stale_project_v1_rejected_with": stale_error,
                    "status": "PASS",
                },
                "scope_binding_enforced": {
                    "worktype_id": "RESEARCH",
                    "worktype_version": worktype_version,
                    "binding_revision_source": "t03_a1_candidate.worktype_scope_bindings.binding_revision",
                    "binding_revision": snap.scope_binding.binding_revision,
                    "publish_ref": snap.scope_binding.publish_ref,
                    "entitlement_ref": snap.scope_binding.entitlement_ref,
                    "activation_ref": snap.scope_binding.activation_ref,
                    "stale_binding_revision_rejected_with": binding_rev_error,
                    "inactive_binding_rejected_with": inactive_error,
                    "status": "PASS",
                },
                "persistent_workitem_and_event_readback": {
                    "workitem_id": snap.workitem_id,
                    "persistent_event_id": snap.persistent_event_id,
                    "tx_id": snap.tx_id,
                    "authority_readback_reason": e06["authority_readback_reason"],
                    "cross_tenant_rls_rejected_with": rls_error,
                    "status": "PASS",
                },
                "root_agentrun_match": {
                    "root_task_id": pipe_res.root_task_id,
                    "root_run_id": pipe_res.run_id,
                    "e04_run_id": e04["run_id"],
                    "root_chain_entries": len(root_chain),
                    "child_chain_entries": len(child_chain),
                    "tampered_root_rejected_with": tampered_root_error,
                    "status": "PASS",
                },
            },
            "evidence_digest": pipe_res.evidence_digest,
        }
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
