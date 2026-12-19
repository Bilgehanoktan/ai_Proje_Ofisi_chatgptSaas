"""E03 (02,03,05,07,09,10), E04 (01..06,08,11..13), and E09 (01..04) PostgreSQL execution store.

Implements isolated DEV server-side persistence under ENABLE+FORCE RLS for:
  - E03: WorkItem-bound DAG tasks, predecessor satisfaction, capacity-aware ready-task selection
  - E09: Company/Project budget ledger, atomic FOR UPDATE reservation, consumption settlement & release
  - E04: Separate AgentRun admission/grant/lease/fence/revoke, progress/terminal/cancel/timeout,
         model provenance (real paid provider dispatch E04-13 remains fail-closed HOLD)
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from app.core.transaction.postgres_product_rls import (
    PRODUCT_RLS_CATALOG,
    build_product_rls_ddl,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    verify_t03_rls_context,
)

_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_SHA256_RE = re.compile(r"^sha256:[a-f0-9]{64}$")


E03_E04_E09_EXECUTION_DDL = """
CREATE SCHEMA IF NOT EXISTS execution_candidate;

CREATE TABLE IF NOT EXISTS execution_candidate.budget_ledgers (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    limit_micro_usd BIGINT NOT NULL CHECK (limit_micro_usd >= 0),
    reserved_micro_usd BIGINT NOT NULL DEFAULT 0 CHECK (reserved_micro_usd >= 0),
    settled_micro_usd BIGINT NOT NULL DEFAULT 0 CHECK (settled_micro_usd >= 0),
    max_concurrent_runs INT NOT NULL CHECK (max_concurrent_runs >= 1),
    active_runs INT NOT NULL DEFAULT 0 CHECK (active_runs >= 0),
    version BIGINT NOT NULL DEFAULT 1,
    PRIMARY KEY (tenant_id, company_id, environment_id, project_id)
);

CREATE TABLE IF NOT EXISTS execution_candidate.dag_tasks (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    workitem_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    predecessor_task_id TEXT NULL,
    required_role TEXT NOT NULL,
    estimated_micro_usd BIGINT NOT NULL CHECK (estimated_micro_usd >= 0),
    state TEXT NOT NULL CHECK (state IN ('PENDING', 'ADMITTED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED', 'HOLD')),
    version BIGINT NOT NULL DEFAULT 1,
    PRIMARY KEY (tenant_id, company_id, environment_id, workitem_id, task_id)
);

CREATE TABLE IF NOT EXISTS execution_candidate.agent_runs (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    workitem_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    agent_instance_id TEXT NOT NULL,
    lease_token TEXT NOT NULL,
    fence_epoch BIGINT NOT NULL DEFAULT 1,
    reserved_micro_usd BIGINT NOT NULL CHECK (reserved_micro_usd >= 0),
    settled_micro_usd BIGINT NOT NULL DEFAULT 0 CHECK (settled_micro_usd >= 0),
    model_profile_ref TEXT NOT NULL,
    provenance_digest TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('ADMITTED_HOLD', 'RUNNING', 'COMPLETED', 'CANCELLED', 'TIMED_OUT', 'REVOKED')),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company_id, environment_id, run_id)
);
""" + "\n" + build_product_rls_ddl(
    "execution_candidate", PRODUCT_RLS_CATALOG["execution_candidate"]
)


def _req_tok(val: Any, code: str) -> str:
    if type(val) is not str or not _TOKEN_RE.fullmatch(val):
        raise T03StoreError(code)
    return val


def _req_sha(val: Any, code: str) -> str:
    if type(val) is not str or not _SHA256_RE.fullmatch(val):
        raise T03StoreError(code)
    return val


def _project_predicate(expected_project_id: str | None, *, alias: str = "") -> tuple[str, tuple[str, ...]]:
    """Additional project binding for the server-owned bridge; not an authority grant."""
    if expected_project_id is None:
        return "", ()
    _req_tok(expected_project_id, "E04_PROJECT_INVALID")
    return f" AND {alias}project_id = %s", (expected_project_id,)


def init_project_budget_ledger(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    limit_micro_usd: int,
    max_concurrent_runs: int,
) -> dict[str, Any]:
    """E09-01/E09-02: Initialize project budget and concurrency capacity ledger."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E09_SCOPE_INVALID")
    _req_tok(project_id, "E09_PROJECT_ID_INVALID")
    if type(limit_micro_usd) is not int or limit_micro_usd < 0:
        raise T03StoreError("E09_LIMIT_INVALID")
    if type(max_concurrent_runs) is not int or max_concurrent_runs < 1:
        raise T03StoreError("E09_CONCURRENCY_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO execution_candidate.budget_ledgers "
        "(tenant_id, company_id, environment_id, project_id, limit_micro_usd, max_concurrent_runs) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, limit_micro_usd, max_concurrent_runs),
    )
    return {"project_id": project_id, "limit_micro_usd": limit_micro_usd, "max_concurrent_runs": max_concurrent_runs}


def register_dag_task(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    workitem_id: str,
    task_id: str,
    predecessor_task_id: str | None,
    required_role: str,
    estimated_micro_usd: int,
) -> dict[str, Any]:
    """E03-02/E03-03/E03-05: Persist WorkItem-bound DAG task with optional predecessor."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E03_SCOPE_INVALID")
    _req_tok(project_id, "E03_PROJECT_ID_INVALID")
    _req_tok(workitem_id, "E03_WORKITEM_ID_INVALID")
    _req_tok(task_id, "E03_TASK_ID_INVALID")
    if predecessor_task_id is not None:
        _req_tok(predecessor_task_id, "E03_PREDECESSOR_INVALID")
        if predecessor_task_id == task_id:
            raise T03StoreError("E03_SELF_PREDECESSOR_FORBIDDEN")
    _req_tok(required_role, "E03_ROLE_INVALID")
    if type(estimated_micro_usd) is not int or estimated_micro_usd < 0:
        raise T03StoreError("E03_ESTIMATE_INVALID")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "INSERT INTO execution_candidate.dag_tasks "
        "(tenant_id, company_id, environment_id, project_id, workitem_id, task_id, "
        "predecessor_task_id, required_role, estimated_micro_usd, state, version) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'PENDING', 1)",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            project_id, workitem_id, task_id, predecessor_task_id, required_role, estimated_micro_usd,
        ),
    )
    return {"workitem_id": workitem_id, "task_id": task_id, "state": "PENDING"}


def list_ready_tasks(
    cursor: Any,
    *,
    scope: T03Scope,
    workitem_id: str,
    expected_project_id: str | None = None,
) -> list[str]:
    """E03-05/E03-07: Return PENDING tasks whose predecessor is NULL or COMPLETED."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E03_SCOPE_INVALID")
    _req_tok(workitem_id, "E03_WORKITEM_ID_INVALID")
    project_sql, project_args = _project_predicate(expected_project_id, alias="t.")
    verify_t03_rls_context(cursor)
    cursor.execute(
        "SELECT t.task_id FROM execution_candidate.dag_tasks t "
        "LEFT JOIN execution_candidate.dag_tasks p "
        "  ON p.tenant_id = t.tenant_id AND p.company_id = t.company_id "
        " AND p.environment_id = t.environment_id AND p.workitem_id = t.workitem_id "
        " AND p.task_id = t.predecessor_task_id AND p.project_id = t.project_id "
        "WHERE t.tenant_id = %s AND t.company_id = %s AND t.environment_id = %s "
        "  AND t.workitem_id = %s AND t.state = 'PENDING' "
        "  AND (t.predecessor_task_id IS NULL OR p.state = 'COMPLETED')"
        + project_sql + " ORDER BY t.task_id",
        (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id) + project_args,
    )
    return [row[0] for row in cursor.fetchall()]


def reserve_budget_and_admit_agent_run(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    workitem_id: str,
    task_id: str,
    run_id: str,
    agent_instance_id: str,
    lease_token: str,
    model_profile_ref: str,
    provenance_digest: str,
) -> dict[str, Any]:
    """E03-07/E03-09 + E04-02/03/04/08 + E09-03: Atomic FOR UPDATE budget reserve + AgentRun admission.

    Enforces predecessor completion, capacity, and budget limit in one transaction.
    Real external provider spend (E04-13) remains fail-closed (spend_allowed=False).
    """
    if type(scope) is not T03Scope:
        raise T03StoreError("E04_SCOPE_INVALID")
    for val, code in (
        (project_id, "E04_PROJECT_INVALID"),
        (workitem_id, "E04_WORKITEM_INVALID"),
        (task_id, "E04_TASK_INVALID"),
        (run_id, "E04_RUN_INVALID"),
        (agent_instance_id, "E04_AGENT_INVALID"),
        (lease_token, "E04_LEASE_INVALID"),
        (model_profile_ref, "E04_MODEL_PROFILE_INVALID"),
    ):
        _req_tok(val, code)
    _req_sha(provenance_digest, "E04_PROVENANCE_INVALID")
    verify_t03_rls_context(cursor)

    # 1. Lock task & verify predecessor
    cursor.execute(
        "SELECT predecessor_task_id, estimated_micro_usd, state "
        "FROM execution_candidate.dag_tasks "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND workitem_id = %s AND task_id = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id, task_id),
    )
    trow = cursor.fetchone()
    if trow is None or trow[2] != "PENDING":
        raise T03StoreConflictError("E03_TASK_NOT_PENDING")
    pred_id, est_cost, _ = trow
    if pred_id is not None:
        cursor.execute(
            "SELECT state FROM execution_candidate.dag_tasks "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
            "  AND project_id = %s AND workitem_id = %s AND task_id = %s FOR SHARE",
            (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id, pred_id),
        )
        prow = cursor.fetchone()
        if prow is None or prow[0] != "COMPLETED":
            raise T03StoreConflictError("E03_PREDECESSOR_NOT_COMPLETED")

    # 2. Lock budget ledger & enforce limit + concurrency capacity
    cursor.execute(
        "SELECT limit_micro_usd, reserved_micro_usd, settled_micro_usd, max_concurrent_runs, active_runs "
        "FROM execution_candidate.budget_ledgers "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
    )
    brow = cursor.fetchone()
    if brow is None:
        raise T03StoreError("E09_BUDGET_LEDGER_MISSING")
    limit_u, res_u, set_u, max_c, act_c = brow
    if act_c + 1 > max_c:
        raise T03StoreConflictError("E09_CAPACITY_EXCEEDED")
    if res_u + set_u + est_cost > limit_u:
        raise T03StoreConflictError("E09_BUDGET_LIMIT_EXCEEDED")

    cursor.execute(
        "UPDATE execution_candidate.budget_ledgers "
        "SET reserved_micro_usd = reserved_micro_usd + %s, active_runs = active_runs + 1, version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s",
        (est_cost, scope.tenant_id, scope.company_id, scope.environment_id, project_id),
    )
    cursor.execute(
        "UPDATE execution_candidate.dag_tasks "
        "SET state = 'ADMITTED', version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s AND task_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id, task_id),
    )
    cursor.execute(
        "INSERT INTO execution_candidate.agent_runs "
        "(tenant_id, company_id, environment_id, project_id, workitem_id, task_id, run_id, "
        "agent_instance_id, lease_token, fence_epoch, reserved_micro_usd, settled_micro_usd, "
        "model_profile_ref, provenance_digest, state) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s,0,%s,%s,'ADMITTED_HOLD')",
        (
            scope.tenant_id, scope.company_id, scope.environment_id,
            project_id, workitem_id, task_id, run_id, agent_instance_id, lease_token,
            est_cost, model_profile_ref, provenance_digest,
        ),
    )
    return {
        "run_id": run_id,
        "task_id": task_id,
        "reserved_micro_usd": int(est_cost),
        "state": "ADMITTED_HOLD",
        "spend_allowed": False,
        "dispatch_allowed": False,
    }


def transition_agent_run_running(
    cursor: Any,
    *,
    scope: T03Scope,
    run_id: str,
    lease_token: str,
    expected_fence_epoch: int,
    expected_project_id: str | None = None,
) -> dict[str, Any]:
    """E04-04/E04-05: Fenced ADMITTED_HOLD -> RUNNING transition in isolated DEV."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E04_SCOPE_INVALID")
    _req_tok(run_id, "E04_RUN_INVALID")
    _req_tok(lease_token, "E04_LEASE_INVALID")
    if type(expected_fence_epoch) is not int or expected_fence_epoch < 1:
        raise T03StoreError("E04_FENCE_EPOCH_INVALID")
    project_sql, project_args = _project_predicate(expected_project_id)
    verify_t03_rls_context(cursor)

    cursor.execute(
        "SELECT workitem_id, task_id, lease_token, fence_epoch, state "
        "FROM execution_candidate.agent_runs "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND run_id = %s"
        + project_sql + " FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, run_id) + project_args,
    )
    row = cursor.fetchone()
    if row is None:
        raise T03StoreError("E04_RUN_NOT_FOUND")
    workitem_id, task_id, stored_lease, stored_epoch, cur_state = row
    if stored_lease != lease_token or int(stored_epoch) != expected_fence_epoch:
        raise T03StoreConflictError("E04_LEASE_FENCE_MISMATCH")
    if cur_state != "ADMITTED_HOLD":
        raise T03StoreConflictError(f"E04_INVALID_STATE_TRANSITION:{cur_state}")

    cursor.execute(
        "UPDATE execution_candidate.agent_runs "
        "SET state = 'RUNNING', updated_at = now() "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND run_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, run_id),
    )
    cursor.execute(
        "UPDATE execution_candidate.dag_tasks "
        "SET state = 'RUNNING', version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s AND task_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id, task_id),
    )
    return {
        "run_id": run_id,
        "task_id": task_id,
        "state": "RUNNING",
        "fence_epoch": int(stored_epoch),
        "spend_allowed": False,
        "dispatch_allowed": False,
    }


def revoke_agent_run_lease(
    cursor: Any,
    *,
    scope: T03Scope,
    run_id: str,
    reason_code: str,
    expected_fence_epoch: int | None = None,
    expected_project_id: str | None = None,
) -> dict[str, Any]:
    """E04-04/E04-06 + E09-04: Revoke active run lease, bump fence_epoch, release reserved budget & capacity."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E04_SCOPE_INVALID")
    _req_tok(run_id, "E04_RUN_INVALID")
    _req_tok(reason_code, "E04_REASON_INVALID")
    if expected_fence_epoch is not None and (type(expected_fence_epoch) is not int or expected_fence_epoch < 1):
        raise T03StoreError("E04_FENCE_EPOCH_INVALID")
    project_sql, project_args = _project_predicate(expected_project_id)
    verify_t03_rls_context(cursor)

    cursor.execute(
        "SELECT project_id, workitem_id, task_id, fence_epoch, reserved_micro_usd, state "
        "FROM execution_candidate.agent_runs "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND run_id = %s"
        + project_sql + " FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, run_id) + project_args,
    )
    row = cursor.fetchone()
    if row is None:
        raise T03StoreError("E04_RUN_NOT_FOUND")
    project_id, workitem_id, task_id, cur_epoch, reserved_u, cur_state = row
    if expected_fence_epoch is not None and int(cur_epoch) != expected_fence_epoch:
        raise T03StoreConflictError("E04_FENCE_EPOCH_MISMATCH")
    if cur_state not in ("ADMITTED_HOLD", "RUNNING"):
        raise T03StoreConflictError("E04_RUN_ALREADY_TERMINAL")

    new_epoch = int(cur_epoch) + 1
    cursor.execute(
        "UPDATE execution_candidate.agent_runs "
        "SET state = 'REVOKED', fence_epoch = %s, updated_at = now() "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND run_id = %s",
        (new_epoch, scope.tenant_id, scope.company_id, scope.environment_id, run_id),
    )
    cursor.execute(
        "UPDATE execution_candidate.dag_tasks "
        "SET state = 'CANCELLED', version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s AND task_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, workitem_id, task_id),
    )
    cursor.execute(
        "UPDATE execution_candidate.budget_ledgers "
        "SET reserved_micro_usd = reserved_micro_usd - %s, active_runs = active_runs - 1, version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s",
        (reserved_u, scope.tenant_id, scope.company_id, scope.environment_id, project_id),
    )
    return {
        "run_id": run_id,
        "state": "REVOKED",
        "fence_epoch": new_epoch,
        "released_micro_usd": int(reserved_u),
        "reason_code": reason_code,
    }


def settle_agent_run_terminal(
    cursor: Any,
    *,
    scope: T03Scope,
    run_id: str,
    lease_token: str,
    terminal_state: str,
    actual_micro_usd: int,
    expected_fence_epoch: int | None = None,
    expected_project_id: str | None = None,
) -> dict[str, Any]:
    """E04-05/06/11/12 + E09-04: Fenced terminal settlement releasing unused budget & capacity."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E04_SCOPE_INVALID")
    _req_tok(run_id, "E04_RUN_INVALID")
    _req_tok(lease_token, "E04_LEASE_INVALID")
    if terminal_state not in ("COMPLETED", "CANCELLED", "TIMED_OUT", "REVOKED"):
        raise T03StoreError("E04_TERMINAL_STATE_INVALID")
    if type(actual_micro_usd) is not int or actual_micro_usd < 0:
        raise T03StoreError("E09_ACTUAL_COST_INVALID")
    if expected_fence_epoch is not None and (type(expected_fence_epoch) is not int or expected_fence_epoch < 1):
        raise T03StoreError("E04_FENCE_EPOCH_INVALID")
    project_sql, project_args = _project_predicate(expected_project_id)
    verify_t03_rls_context(cursor)

    cursor.execute(
        "SELECT project_id, workitem_id, task_id, lease_token, reserved_micro_usd, state, fence_epoch "
        "FROM execution_candidate.agent_runs "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND run_id = %s"
        + project_sql + " FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, run_id) + project_args,
    )
    rrow = cursor.fetchone()
    if rrow is None:
        raise T03StoreError("E04_RUN_NOT_FOUND")
    project_id, workitem_id, task_id, stored_lease, reserved_u, cur_state, stored_epoch = rrow
    if stored_lease != lease_token:
        raise T03StoreConflictError("E04_LEASE_FENCE_MISMATCH")
    if expected_fence_epoch is not None and int(stored_epoch) != expected_fence_epoch:
        raise T03StoreConflictError("E04_FENCE_EPOCH_MISMATCH")
    if cur_state not in ("ADMITTED_HOLD", "RUNNING"):
        # Read-only reconciliation of an identical, explicitly fenced settlement.
        # REVOKED may come from a separate revocation operation; do not infer its receipt.
        if expected_fence_epoch is None or cur_state != terminal_state or cur_state == "REVOKED":
            raise T03StoreConflictError("E04_RUN_ALREADY_TERMINAL")
        cursor.execute(
            "SELECT settled_micro_usd FROM execution_candidate.agent_runs "
            "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND run_id = %s",
            (scope.tenant_id, scope.company_id, scope.environment_id, run_id),
        )
        settled = cursor.fetchone()
        if settled is None or settled[0] != actual_micro_usd or actual_micro_usd > reserved_u:
            raise T03StoreConflictError("E09_SETTLEMENT_REPLAY_CONFLICT")
        return {
            "run_id": run_id, "terminal_state": terminal_state,
            "released_micro_usd": int(reserved_u - actual_micro_usd),
            "settled_micro_usd": int(actual_micro_usd), "idempotent_replay": True,
        }
    if actual_micro_usd > reserved_u:
        raise T03StoreConflictError("E09_SETTLEMENT_EXCEEDS_RESERVATION")

    task_state = "COMPLETED" if terminal_state == "COMPLETED" else "CANCELLED"
    cursor.execute(
        "UPDATE execution_candidate.agent_runs "
        "SET state = %s, settled_micro_usd = %s, updated_at = now() "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND run_id = %s",
        (terminal_state, actual_micro_usd, scope.tenant_id, scope.company_id, scope.environment_id, run_id),
    )
    cursor.execute(
        "UPDATE execution_candidate.dag_tasks "
        "SET state = %s, version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND workitem_id = %s AND task_id = %s",
        (task_state, scope.tenant_id, scope.company_id, scope.environment_id, workitem_id, task_id),
    )
    cursor.execute(
        "UPDATE execution_candidate.budget_ledgers "
        "SET reserved_micro_usd = reserved_micro_usd - %s, "
        "    settled_micro_usd = settled_micro_usd + %s, "
        "    active_runs = active_runs - 1, version = version + 1 "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s",
        (reserved_u, actual_micro_usd, scope.tenant_id, scope.company_id, scope.environment_id, project_id),
    )
    return {
        "run_id": run_id,
        "terminal_state": terminal_state,
        "released_micro_usd": int(reserved_u - actual_micro_usd),
        "settled_micro_usd": int(actual_micro_usd),
    }


def reconcile_budget_ledger_and_runs(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
) -> dict[str, Any]:
    """E09-05/E09-06 (RT-014/015/021/022): Authoritative actual-vs-reserved CEO budget reconciliation."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E09_SCOPE_INVALID")
    _req_tok(project_id, "E09_PROJECT_INVALID")
    verify_t03_rls_context(cursor)

    cursor.execute(
        "SELECT limit_micro_usd, reserved_micro_usd, settled_micro_usd, active_runs, max_concurrent_runs, version "
        "FROM execution_candidate.budget_ledgers "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s "
        "FOR SHARE",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
    )
    lrow = cursor.fetchone()
    if lrow is None:
        raise T03StoreError("E09_LEDGER_NOT_FOUND")
    limit_u, reserved_u, settled_u, active_runs, max_conc, version = (int(x) for x in lrow)

    cursor.execute(
        "SELECT state, reserved_micro_usd, settled_micro_usd "
        "FROM execution_candidate.agent_runs "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND project_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id),
    )
    rows = cursor.fetchall()
    calc_active = 0
    calc_reserved = 0
    calc_settled = 0
    calc_terminal_reserved = 0
    for st, r_res, r_set in rows:
        r_res_i = int(r_res)
        r_set_i = int(r_set)
        if st in ("ADMITTED_HOLD", "RUNNING"):
            calc_active += 1
            calc_reserved += r_res_i
        else:
            calc_terminal_reserved += r_res_i
            calc_settled += r_set_i

    consistent = (
        calc_active == active_runs
        and calc_reserved == reserved_u
        and calc_settled == settled_u
        and (reserved_u + settled_u) <= limit_u
    )
    available_u = limit_u - reserved_u - settled_u
    refunded_u = calc_terminal_reserved - calc_settled
    return {
        "project_id": project_id,
        "limit_micro_usd": limit_u,
        "reserved_micro_usd": reserved_u,
        "settled_micro_usd": settled_u,
        "released_refund_micro_usd": refunded_u,
        "available_micro_usd": available_u,
        "actual_vs_reserved_variance_micro_usd": calc_settled - calc_terminal_reserved,
        "active_runs": active_runs,
        "max_concurrent_runs": max_conc,
        "ledger_version": version,
        "ledger_consistent": consistent,
        "reconciliation_status": "RECONCILED" if consistent else "UNKNOWN_HOLD",
        "spend_allowed": False,
        "cost_provenance": "SAMPLE_ESTIMATOR_D0_NO_PAID_SPEND",
    }


def reopen_dag_task_for_retry(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    workitem_id: str,
    task_id: str,
    reason_code: str,
) -> dict[str, Any]:
    """E03-10/E04-06: Safely reopen a CANCELLED/FAILED DAG task back to PENDING after lease release."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E03_SCOPE_INVALID")
    _req_tok(project_id, "E03_PROJECT_ID_INVALID")
    _req_tok(workitem_id, "E03_WORKITEM_ID_INVALID")
    _req_tok(task_id, "E03_TASK_ID_INVALID")
    _req_tok(reason_code, "E03_REASON_INVALID")
    verify_t03_rls_context(cursor)

    cursor.execute(
        "SELECT state, version FROM execution_candidate.dag_tasks "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND workitem_id = %s AND task_id = %s FOR UPDATE",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id, task_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise T03StoreError("E03_TASK_NOT_FOUND")
    cur_state, cur_version = row[0], int(row[1])
    if cur_state not in ("CANCELLED", "FAILED"):
        raise T03StoreConflictError(f"E03_TASK_NOT_REOPENABLE:{cur_state}")

    cursor.execute(
        "SELECT run_id FROM execution_candidate.agent_runs "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND workitem_id = %s AND task_id = %s "
        "  AND state IN ('ADMITTED_HOLD', 'RUNNING') FOR SHARE",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id, task_id),
    )
    if cursor.fetchone() is not None:
        raise T03StoreConflictError("E04_ACTIVE_RUN_EXISTS")

    new_version = cur_version + 1
    cursor.execute(
        "UPDATE execution_candidate.dag_tasks "
        "SET state = 'PENDING', version = %s "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND workitem_id = %s AND task_id = %s",
        (new_version, scope.tenant_id, scope.company_id, scope.environment_id, project_id, workitem_id, task_id),
    )
    return {
        "project_id": project_id,
        "workitem_id": workitem_id,
        "task_id": task_id,
        "previous_state": cur_state,
        "state": "PENDING",
        "version": new_version,
        "reason_code": reason_code,
    }


def list_in_flight_runs_for_recovery(
    cursor: Any,
    *,
    scope: T03Scope,
    project_id: str,
    workitem_id: str | None = None,
) -> list[dict[str, Any]]:
    """E04-06/E04-12: Return ADMITTED_HOLD/RUNNING runs under RLS for crash recovery reconciliation."""
    if type(scope) is not T03Scope:
        raise T03StoreError("E04_SCOPE_INVALID")
    _req_tok(project_id, "E04_PROJECT_INVALID")
    extra_sql = ""
    extra_args: tuple[str, ...] = ()
    if workitem_id is not None:
        _req_tok(workitem_id, "E04_WORKITEM_INVALID")
        extra_sql = " AND workitem_id = %s"
        extra_args = (workitem_id,)
    verify_t03_rls_context(cursor)

    cursor.execute(
        "SELECT workitem_id, task_id, run_id, agent_instance_id, fence_epoch, reserved_micro_usd, state "
        "FROM execution_candidate.agent_runs "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s "
        "  AND project_id = %s AND state IN ('ADMITTED_HOLD', 'RUNNING')"
        + extra_sql + " ORDER BY workitem_id, task_id, run_id",
        (scope.tenant_id, scope.company_id, scope.environment_id, project_id) + extra_args,
    )
    return [
        {
            "workitem_id": r[0],
            "task_id": r[1],
            "run_id": r[2],
            "agent_instance_id": r[3],
            "fence_epoch": int(r[4]),
            "reserved_micro_usd": int(r[5]),
            "state": r[6],
        }
        for r in cursor.fetchall()
    ]
