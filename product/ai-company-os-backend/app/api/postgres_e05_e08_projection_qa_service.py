"""E05 (Skill/Memory), E06 (read-only), E07 (CEO/Office projection), and E08 (QA/IV/H01) service.

Implements isolated DEV server-side persistence & authorized same-ID readback under ENABLE+FORCE RLS:
  - E05-03..10: WorkType-bound skill policy & same-scope memory binding (retrieval_allowed=False HOLD)
  - E08-01..09: Separate WorkItem-bound QA, IV, and H01 decision records (Fail -> no release; H01 HOLD)
  - E06-09/10/12 + E07-02..17: Authorized same-ID CEO/Office projection joining company, project,
    approved plan, ORG hierarchy, DAG tasks, AgentRuns, budget ledger, and QA/IV/H01 verdicts
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from app.core.transaction.postgres_t02_iam_org_store import (
    T02AuthzDeniedError,
    authorize_human_action_for_write,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    verify_t03_rls_context,
)

_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_SHA256_RE = re.compile(r"^sha256:[a-f0-9]{64}$")


E05_E08_QA_SKILL_DDL = """
CREATE SCHEMA IF NOT EXISTS qa_skill_candidate;

CREATE TABLE IF NOT EXISTS qa_skill_candidate.skill_memory_bindings (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    workitem_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    skill_ref TEXT NOT NULL,
    policy_digest TEXT NOT NULL,
    memory_snapshot_digest TEXT NOT NULL,
    retrieval_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (retrieval_allowed = FALSE),
    decision TEXT NOT NULL DEFAULT 'HOLD' CHECK (decision = 'HOLD'),
    PRIMARY KEY (tenant_id, company_id, environment_id, workitem_id, run_id, skill_ref)
);

CREATE TABLE IF NOT EXISTS qa_skill_candidate.review_verdicts (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    workitem_id TEXT NOT NULL,
    result_id TEXT NOT NULL,
    review_stage TEXT NOT NULL CHECK (review_stage IN ('QA', 'IV', 'H01')),
    reviewer_principal_id TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('PASS', 'FAIL', 'HOLD')),
    provenance_digest TEXT NOT NULL,
    release_allowed BOOLEAN NOT NULL DEFAULT FALSE,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, workitem_id, result_id, review_stage)
);
"""


def _req_tok(val: Any, code: str) -> str:
    if type(val) is not str or not _TOKEN_RE.fullmatch(val):
        raise T03StoreError(code)
    return val


def _req_sha(val: Any, code: str) -> str:
    if type(val) is not str or not _SHA256_RE.fullmatch(val):
        raise T03StoreError(code)
    return val


def record_skill_memory_binding(
    cursor: Any,
    *,
    scope: T03Scope,
    workitem_id: str,
    run_id: str,
    skill_ref: str,
    policy_digest: str,
    memory_snapshot_digest: str,
) -> dict[str, Any]:
    """E05-03..10: Bind skill policy & same-scope memory snapshot (retrieval remains HOLD)."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E05_SCOPE_INVALID")
    _req_tok(workitem_id, "E05_WORKITEM_INVALID")
    _req_tok(run_id, "E05_RUN_INVALID")
    _req_tok(skill_ref, "E05_SKILL_INVALID")
    _req_sha(policy_digest, "E05_POLICY_DIGEST_INVALID")
    _req_sha(memory_snapshot_digest, "E05_MEMORY_DIGEST_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO qa_skill_candidate.skill_memory_bindings "
        "(tenant_id, company_id, environment_id, workitem_id, run_id, skill_ref, "
        "policy_digest, memory_snapshot_digest, retrieval_allowed, decision) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, FALSE, 'HOLD')",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            workitem_id, run_id, skill_ref, policy_digest, memory_snapshot_digest,
        ),
    )
    return {"workitem_id": workitem_id, "run_id": run_id, "skill_ref": skill_ref, "retrieval_allowed": False, "decision": "HOLD"}


def record_review_verdict(
    cursor: Any,
    *,
    scope: T03Scope,
    workitem_id: str,
    result_id: str,
    review_stage: str,
    reviewer_principal_id: str,
    verdict: str,
    provenance_digest: str,
) -> dict[str, Any]:
    """E08-01..09: Record separate QA / IV / H01 verdict; FAIL or unratified H01 never allows release."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E08_SCOPE_INVALID")
    _req_tok(workitem_id, "E08_WORKITEM_INVALID")
    _req_tok(result_id, "E08_RESULT_INVALID")
    if review_stage not in ("QA", "IV", "H01"):
        raise T03StoreError("E08_STAGE_INVALID")
    _req_tok(reviewer_principal_id, "E08_REVIEWER_INVALID")
    if verdict not in ("PASS", "FAIL", "HOLD"):
        raise T03StoreError("E08_VERDICT_INVALID")
    _req_sha(provenance_digest, "E08_PROVENANCE_INVALID")
    verify_t03_rls_context(cursor)

    # Enforce QA -> H01 ordering; legacy IV records are optional.
    cursor.execute(
        "SELECT review_stage, verdict, reviewer_principal_id "
        "FROM qa_skill_candidate.review_verdicts "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND workitem_id = %s AND result_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id, result_id),
    )
    prior_verdicts = {r[0]: (r[1], r[2]) for r in cursor.fetchall()}
    if review_stage == "IV":
        qa = prior_verdicts.get("QA")
        if qa is None or qa[0] != "PASS":
            raise T03StoreConflictError("E08_QA_PASS_REQUIRED_BEFORE_IV")
        if qa[1] == reviewer_principal_id:
            raise T03StoreConflictError("E08_SEPARATION_OF_DUTIES_VIOLATION")
    elif review_stage == "H01":
        qa = prior_verdicts.get("QA")
        iv = prior_verdicts.get("IV")
        # H01 policy 2026-12-14: no separate IV record is required.
        # Preserve QA, legacy negative evidence, and reviewer separation.
        if qa is None or qa[0] != "PASS":
            raise T03StoreConflictError("E08_QA_PASS_REQUIRED_BEFORE_H01")
        if reviewer_principal_id == qa[1] or (iv is not None and reviewer_principal_id == iv[1]):
            raise T03StoreConflictError("E08_SEPARATION_OF_DUTIES_VIOLATION")
        if verdict == "PASS" and iv is not None and iv[0] == "FAIL":
            raise T03StoreConflictError("E08_LEGACY_NEGATIVE_EVIDENCE_HOLD")

    # In isolated DEV, release_allowed is always False (external independent H01 ratification required).
    release_allowed = False
    cursor.execute(
        "INSERT INTO qa_skill_candidate.review_verdicts "
        "(tenant_id, company_id, environment_id, workitem_id, result_id, review_stage, "
        "reviewer_principal_id, verdict, provenance_digest, release_allowed) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            workitem_id, result_id, review_stage, reviewer_principal_id,
            verdict, provenance_digest, release_allowed,
        ),
    )

    next_result_state = None
    if review_stage == "QA":
        next_result_state = "QA_PASS" if verdict == "PASS" else "QA_FAIL"
    elif review_stage == "IV":
        next_result_state = "IV_HOLD"
    elif review_stage == "H01":
        next_result_state = "RELEASE_HOLD"

    if next_result_state is not None:
        cursor.execute(
            "UPDATE domain_core_candidate.workitem_results "
            "SET state = %s "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
            "  AND workitem_id = %s AND result_id = %s",
            (next_result_state, scope.tenant_id, scope.company_id, scope.environment_id, workitem_id, result_id),
        )

    return {
        "workitem_id": workitem_id,
        "result_id": result_id,
        "review_stage": review_stage,
        "verdict": verdict,
        "result_state": next_result_state,
        "release_allowed": release_allowed,
        "remediation_required": verdict == "FAIL",
    }


def read_authorized_ceo_office_projection(
    conn: Any,
    *,
    scope: T03Scope,
    credential: str,
    now_epoch: int,
    expected_issuer_ref: str,
    project_id: str,
    workitem_id: str,
) -> dict[str, Any]:
    """E06-09/10/12 + E07-02..17: Authorized same-ID CEO/Office read-only projection."""
    cur = conn.cursor()
    try:
        auth_ctx = authorize_human_action_for_write(
            cur,
            scope=scope,
            credential=credential,
            project_id=project_id,
            action="READ",
            now_epoch=now_epoch,
            expected_issuer_ref=expected_issuer_ref,
        )
    except T02AuthzDeniedError:
        try:
            conn.rollback()
        except Exception:
            pass
        try:
            cur.close()
        except Exception:
            pass
        return {"status_code": 403, "outcome": "DENIED", "reason": "T02_AUTHZ_DENIED"}

    try:
        cur.execute(
            "SELECT company_name, status, version FROM domain_core_candidate.companies "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s",
            (scope.tenant_id, scope.company_id, scope.environment_id),
        )
        comp = cur.fetchone()

        cur.execute(
            "SELECT workitem_id, project_revision_no, worktype_id, worktype_version, "
            "binding_revision, workowner_ref, state, version "
            "FROM t03_a1_candidate.workitem_heads "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
            "  AND project_id = %s AND workitem_id = %s",
            (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id),
        )
        wi = cur.fetchone()
        if wi is None:
            conn.rollback()
            return {"status_code": 404, "outcome": "NOT_FOUND", "reason": "WORKITEM_NOT_FOUND"}

        cur.execute(
            "SELECT task_id, predecessor_task_id, required_role, state "
            "FROM execution_candidate.dag_tasks "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s "
            "ORDER BY task_id",
            (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id),
        )
        tasks = [
            {"task_id": r[0], "predecessor_task_id": r[1], "required_role": r[2], "state": r[3]}
            for r in cur.fetchall()
        ]

        cur.execute(
            "SELECT run_id, task_id, agent_instance_id, model_profile_ref, reserved_micro_usd, settled_micro_usd, state "
            "FROM execution_candidate.agent_runs "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s "
            "ORDER BY run_id",
            (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id),
        )
        runs = [
            {
                "run_id": r[0], "task_id": r[1], "agent_instance_id": r[2],
                "model_profile_ref": r[3], "reserved_micro_usd": int(r[4]),
                "settled_micro_usd": int(r[5]), "state": r[6],
            }
            for r in cur.fetchall()
        ]

        cur.execute(
            "SELECT limit_micro_usd, reserved_micro_usd, settled_micro_usd, max_concurrent_runs, active_runs "
            "FROM execution_candidate.budget_ledgers "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s",
            (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
        )
        b = cur.fetchone()
        budget = (
            {
                "limit_micro_usd": int(b[0]), "reserved_micro_usd": int(b[1]),
                "settled_micro_usd": int(b[2]), "max_concurrent_runs": int(b[3]), "active_runs": int(b[4]),
            }
            if b else None
        )

        cur.execute(
            "SELECT review_stage, verdict, reviewer_principal_id, release_allowed "
            "FROM qa_skill_candidate.review_verdicts "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s "
            "ORDER BY review_stage",
            (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id),
        )
        verdicts = [
            {"stage": r[0], "verdict": r[1], "reviewer": r[2], "release_allowed": bool(r[3])}
            for r in cur.fetchall()
        ]

        cur.execute(
            "SELECT plan_ref, plan_revision, dag_digest, approved_by, status "
            "FROM domain_core_candidate.approved_plans "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s "
            "ORDER BY plan_ref, plan_revision",
            (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
        )
        approved_plans = [
            {"plan_ref": r[0], "plan_revision": r[1], "dag_digest": r[2], "approved_by": r[3], "status": r[4]}
            for r in cur.fetchall()
        ]

        cur.execute(
            "SELECT result_id, result_digest, evidence_digest, terminal_anchor, state "
            "FROM domain_core_candidate.workitem_results "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s "
            "ORDER BY result_id",
            (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id),
        )
        results = [
            {"result_id": r[0], "result_digest": r[1], "evidence_digest": r[2], "terminal_anchor": r[3], "state": r[4]}
            for r in cur.fetchall()
        ]

        cur.execute(
            "SELECT run_id, skill_ref, policy_digest, memory_snapshot_digest, retrieval_allowed, decision "
            "FROM qa_skill_candidate.skill_memory_bindings "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s "
            "ORDER BY run_id, skill_ref",
            (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id),
        )
        skill_bindings = [
            {
                "run_id": r[0], "skill_ref": r[1], "policy_digest": r[2],
                "memory_snapshot_digest": r[3], "retrieval_allowed": bool(r[4]), "decision": r[5],
            }
            for r in cur.fetchall()
        ]

        cur.execute(
            "SELECT agent_instance_id, agent_def_id, unit_id, workstation_ref, status "
            "FROM domain_core_candidate.agent_instances "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
            "ORDER BY agent_instance_id",
            (scope.tenant_id, scope.company_id, scope.environment_id),
        )
        agent_instances = [
            {
                "agent_instance_id": r[0], "agent_def_id": r[1], "unit_id": r[2],
                "workstation_ref": r[3], "status": r[4],
            }
            for r in cur.fetchall()
        ]

        cur.execute(
            "SELECT consumer_id, event_id, event_seq "
            "FROM domain_core_candidate.outbox_consumptions "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s "
            "ORDER BY consumer_id, event_seq",
            (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id),
        )
        outbox_consumptions = [
            {"consumer_id": r[0], "event_id": r[1], "event_seq": int(r[2])}
            for r in cur.fetchall()
        ]
        conn.rollback()
    finally:
        try:
            cur.close()
        except Exception:
            pass

    return {
        "status_code": 200,
        "outcome": "PROJECTION_HOLD",
        "decision": "HOLD",
        "dispatch_allowed": False,
        "company": {"name": comp[0], "status": comp[1], "version": int(comp[2])} if comp else None,
        "org_context": {
            "principal_id": auth_ctx.principal_id,
            "department": auth_ctx.department_name,
            "team": auth_ctx.team_name,
            "role": auth_ctx.role_name,
        },
        "workitem": {
            "workitem_id": wi[0],
            "project_revision_no": int(wi[1]),
            "worktype_id": wi[2],
            "worktype_version": wi[3],
            "binding_revision": wi[4],
            "workowner_ref": wi[5],
            "state": wi[6],
            "version": int(wi[7]),
        },
        "approved_plans": approved_plans,
        "dag_tasks": tasks,
        "agent_runs": runs,
        "agent_instances": agent_instances,
        "skill_memory_bindings": skill_bindings,
        "outbox_consumptions": outbox_consumptions,
        "workitem_results": results,
        "budget": budget,
        "verdicts": verdicts,
    }
