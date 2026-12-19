"""Comprehensive unit & fail-closed security tests for E01-E10 PostgreSQL stores and projection service."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from app.api.postgres_e05_e08_projection_qa_service import (
    read_authorized_ceo_office_projection,
    record_review_verdict,
    record_skill_memory_binding,
)
from app.core.orchestrator.postgres_e03_e04_e09_execution_store import (
    init_project_budget_ledger,
    list_ready_tasks,
    register_dag_task,
    reserve_budget_and_admit_agent_run,
    revoke_agent_run_lease,
    settle_agent_run_terminal,
    transition_agent_run_running,
)
from app.core.transaction.postgres_e01_e02_e10_domain_store import (
    assert_scope_binding_not_revoked,
    consume_outbox_event_ordered,
    persist_workitem_result_with_terminal_anchor,
    register_agent_definition_and_instance,
    register_approved_plan,
    register_company,
    register_worktype_release_record,
    revoke_scope_binding,
    upsert_tenant_entitlement,
    verify_approved_plan_current,
)
from app.core.transaction.postgres_t02_iam_org_store import (
    T02AuthorizedContext,
    T02AuthzDeniedError,
)
from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
)

SHA_1 = "sha256:" + "1" * 64
SHA_2 = "sha256:" + "2" * 64
SHA_3 = "sha256:" + "3" * 64
SHA_4 = "sha256:" + "4" * 64
SCOPE = T03Scope(tenant_id="tenant-a", company_id="comp-a", environment_id="d0")


class _FakeE01E10Cursor:
    """In-memory cursor modeling RLS context and E01-E10 tables."""

    def __init__(self, *, rls_user: str = "t02_run_a", is_super: bool = False, bypass_rls: bool = False) -> None:
        self.rls_user = rls_user
        self.is_super = is_super
        self.bypass_rls = bypass_rls
        self._one: tuple | None = None
        self._many: list[tuple] = []
        self.closed = False

        self.companies: dict[tuple, dict] = {}
        self.entitlements: dict[tuple, dict] = {}
        self.agent_defs: dict[tuple, dict] = {}
        self.agent_instances: dict[tuple, dict] = {}
        self.approved_plans: dict[tuple, dict] = {}
        self.release_records: dict[tuple, dict] = {}
        self.binding_revocations: dict[tuple, dict] = {}
        self.outbox_consumptions: dict[tuple, dict] = {}
        self.workitem_results: dict[tuple, dict] = {}
        self.budget_ledgers: dict[tuple, dict] = {}
        self.dag_tasks: dict[tuple, dict] = {}
        self.agent_runs: dict[tuple, dict] = {}
        self.skill_bindings: dict[tuple, dict] = {}
        self.review_verdicts: dict[tuple, dict] = {}
        self.workitem_heads: dict[tuple, dict] = {}

    def execute(self, sql: str, params: tuple = ()) -> None:
        self._one = None
        self._many = []

        if "FROM pg_catalog.pg_roles" in sql:
            self._one = (self.rls_user, self.rls_user, self.is_super, self.bypass_rls)
            return

        if "INSERT INTO domain_core_candidate.companies" in sql:
            t, c, e, name, owner, st = params
            self.companies[(t, c, e)] = {"name": name, "owner": owner, "status": st, "version": 1}
            return

        if "INSERT INTO domain_core_candidate.tenant_entitlements" in sql:
            t, c, e, ref, wt, wv, st = params
            key = (t, c, e, ref)
            rev = self.entitlements[key]["revision"] + 1 if key in self.entitlements else 1
            self.entitlements[key] = {"worktype_id": wt, "worktype_version": wv, "status": st, "revision": rev}
            self._one = (rev,)
            return

        if "INSERT INTO domain_core_candidate.agent_definitions" in sql:
            t, c, e, adef, role, cdig = params
            self.agent_defs.setdefault((t, c, e, adef), {"role_name": role, "capability_digest": cdig, "status": "ACTIVE"})
            return

        if "INSERT INTO domain_core_candidate.agent_instances" in sql:
            t, c, e, ainst, adef, uid, ws = params
            self.agent_instances[(t, c, e, ainst)] = {
                "agent_def_id": adef, "unit_id": uid, "workstation_ref": ws, "status": "IDLE",
            }
            return

        if "UPDATE domain_core_candidate.approved_plans SET status = 'SUPERSEDED'" in sql:
            t, c, e, pid, pref, prev = params
            for k, v in self.approved_plans.items():
                if k[:5] == (t, c, e, pid, pref) and k[5] != prev and v["status"] == "APPROVED":
                    v["status"] = "SUPERSEDED"
            return

        if "INSERT INTO domain_core_candidate.approved_plans" in sql:
            t, c, e, pid, pref, prev, dag, by = params
            self.approved_plans[(t, c, e, pid, pref, prev)] = {
                "dag_digest": dag, "approved_by": by, "status": "APPROVED",
            }
            return

        if "SELECT status, dag_digest FROM domain_core_candidate.approved_plans" in sql:
            row = self.approved_plans.get(params)
            self._one = (row["status"], row["dag_digest"]) if row else None
            return

        if "INSERT INTO domain_core_candidate.worktype_release_records" in sql:
            t, c, e, wt, wv, rdig, owner = params
            self.release_records[(t, c, e, wt, wv)] = {
                "release_digest": rdig, "owner_principal_id": owner, "release_allowed": False, "status": "CANDIDATE_HOLD",
            }
            return

        if "INSERT INTO domain_core_candidate.scope_binding_revocations" in sql:
            t, c, e, pid, brev, rby, rcode = params
            self.binding_revocations.setdefault((t, c, e, pid, brev), {"revoked_by": rby, "reason_code": rcode})
            return

        if "SELECT reason_code FROM domain_core_candidate.scope_binding_revocations" in sql:
            row = self.binding_revocations.get(params)
            self._one = (row["reason_code"],) if row else None
            return

        if "SELECT workitem_id, event_seq FROM domain_core_candidate.outbox_consumptions" in sql:
            row = self.outbox_consumptions.get(params)
            self._one = (row["workitem_id"], row["event_seq"]) if row else None
            return

        if "SELECT COALESCE(MAX(event_seq), 0) FROM domain_core_candidate.outbox_consumptions" in sql:
            t, c, e, cid, wid = params
            seqs = [v["event_seq"] for k, v in self.outbox_consumptions.items() if k[:4] == (t, c, e, cid) and v["workitem_id"] == wid]
            self._one = (max(seqs) if seqs else 0,)
            return

        if "INSERT INTO domain_core_candidate.outbox_consumptions" in sql:
            t, c, e, cid, eid, wid, seq = params
            self.outbox_consumptions[(t, c, e, cid, eid)] = {"workitem_id": wid, "event_seq": seq}
            return

        if "SELECT project_id, result_digest, evidence_digest, terminal_anchor, state FROM domain_core_candidate.workitem_results" in sql:
            row = self.workitem_results.get(params)
            self._one = (row["project_id"], row["result_digest"], row["evidence_digest"], row["terminal_anchor"], row["state"]) if row else None
            return

        if "INSERT INTO domain_core_candidate.workitem_results" in sql:
            t, c, e, pid, wid, rid, rdig, edig, anchor = params
            self.workitem_results[(t, c, e, wid, rid)] = {
                "project_id": pid, "result_digest": rdig, "evidence_digest": edig,
                "terminal_anchor": anchor, "state": "PENDING_QA",
            }
            return

        if "UPDATE domain_core_candidate.workitem_results SET state = %s" in sql:
            st, t, c, e, wid, rid = params
            if (t, c, e, wid, rid) in self.workitem_results:
                self.workitem_results[(t, c, e, wid, rid)]["state"] = st
            return

        if "INSERT INTO execution_candidate.budget_ledgers" in sql:
            t, c, e, pid, lim, max_c = params
            self.budget_ledgers[(t, c, e, pid)] = {
                "limit_micro_usd": lim, "reserved_micro_usd": 0, "settled_micro_usd": 0,
                "max_concurrent_runs": max_c, "active_runs": 0, "version": 1,
            }
            return

        if "INSERT INTO execution_candidate.dag_tasks" in sql:
            t, c, e, pid, wid, tid, pred, role, est = params
            self.dag_tasks[(t, c, e, wid, tid)] = {
                "project_id": pid, "predecessor_task_id": pred, "required_role": role,
                "estimated_micro_usd": est, "state": "PENDING", "version": 1,
            }
            return

        if "SELECT t.task_id FROM execution_candidate.dag_tasks t" in sql:
            t, c, e, wid = params
            out = []
            for k, v in sorted(self.dag_tasks.items()):
                if k[:4] == (t, c, e, wid) and v["state"] == "PENDING":
                    pred = v["predecessor_task_id"]
                    if pred is None or self.dag_tasks.get((t, c, e, wid, pred), {}).get("state") == "COMPLETED":
                        out.append((k[4],))
            self._many = out
            return

        if "SELECT predecessor_task_id, estimated_micro_usd, state FROM execution_candidate.dag_tasks" in sql:
            t, c, e, pid, wid, tid = params
            row = self.dag_tasks.get((t, c, e, wid, tid))
            if row and row["project_id"] == pid:
                self._one = (row["predecessor_task_id"], row["estimated_micro_usd"], row["state"])
            return

        if "SELECT state FROM execution_candidate.dag_tasks" in sql:
            if len(params) == 6:
                t, c, e, pid, wid, tid = params
                row = self.dag_tasks.get((t, c, e, wid, tid))
                self._one = (row["state"],) if (row and row["project_id"] == pid) else None
            else:
                row = self.dag_tasks.get(params)
                self._one = (row["state"],) if row else None
            return

        if "SELECT limit_micro_usd, reserved_micro_usd, settled_micro_usd, max_concurrent_runs, active_runs FROM execution_candidate.budget_ledgers" in sql:
            row = self.budget_ledgers.get(params)
            if row:
                self._one = (
                    row["limit_micro_usd"], row["reserved_micro_usd"], row["settled_micro_usd"],
                    row["max_concurrent_runs"], row["active_runs"],
                )
            return

        if "UPDATE execution_candidate.budget_ledgers SET reserved_micro_usd = reserved_micro_usd + %s" in sql:
            est, t, c, e, pid = params
            b = self.budget_ledgers[(t, c, e, pid)]
            b["reserved_micro_usd"] += est
            b["active_runs"] += 1
            b["version"] += 1
            return

        if "UPDATE execution_candidate.budget_ledgers SET reserved_micro_usd = reserved_micro_usd - %s,     settled_micro_usd = settled_micro_usd + %s" in sql:
            res_u, act_u, t, c, e, pid = params
            b = self.budget_ledgers[(t, c, e, pid)]
            b["reserved_micro_usd"] -= res_u
            b["settled_micro_usd"] += act_u
            b["active_runs"] -= 1
            b["version"] += 1
            return

        if "UPDATE execution_candidate.budget_ledgers SET reserved_micro_usd = reserved_micro_usd - %s, active_runs = active_runs - 1" in sql:
            res_u, t, c, e, pid = params
            b = self.budget_ledgers[(t, c, e, pid)]
            b["reserved_micro_usd"] -= res_u
            b["active_runs"] -= 1
            b["version"] += 1
            return

        if "UPDATE execution_candidate.dag_tasks SET state = 'ADMITTED'" in sql:
            self.dag_tasks[params]["state"] = "ADMITTED"
            self.dag_tasks[params]["version"] += 1
            return

        if "UPDATE execution_candidate.dag_tasks SET state = 'RUNNING'" in sql:
            self.dag_tasks[params]["state"] = "RUNNING"
            self.dag_tasks[params]["version"] += 1
            return

        if "UPDATE execution_candidate.dag_tasks SET state = 'CANCELLED'" in sql:
            self.dag_tasks[params]["state"] = "CANCELLED"
            self.dag_tasks[params]["version"] += 1
            return

        if "UPDATE execution_candidate.dag_tasks SET state = %s" in sql:
            st, t, c, e, wid, tid = params
            self.dag_tasks[(t, c, e, wid, tid)]["state"] = st
            self.dag_tasks[(t, c, e, wid, tid)]["version"] += 1
            return

        if "INSERT INTO execution_candidate.agent_runs" in sql:
            t, c, e, pid, wid, tid, rid, ainst, lease, est, mprof, pdig = params
            self.agent_runs[(t, c, e, rid)] = {
                "project_id": pid, "workitem_id": wid, "task_id": tid, "agent_instance_id": ainst,
                "lease_token": lease, "fence_epoch": 1, "reserved_micro_usd": est,
                "settled_micro_usd": 0, "model_profile_ref": mprof, "provenance_digest": pdig,
                "state": "ADMITTED_HOLD",
            }
            return

        if "SELECT workitem_id, task_id, lease_token, fence_epoch, state FROM execution_candidate.agent_runs" in sql:
            row = self.agent_runs.get(params)
            if row:
                self._one = (row["workitem_id"], row["task_id"], row["lease_token"], row["fence_epoch"], row["state"])
            return

        if "SELECT project_id, workitem_id, task_id, fence_epoch, reserved_micro_usd, state FROM execution_candidate.agent_runs" in sql:
            row = self.agent_runs.get(params)
            if row:
                self._one = (row["project_id"], row["workitem_id"], row["task_id"], row["fence_epoch"], row["reserved_micro_usd"], row["state"])
            return

        if "SELECT project_id, workitem_id, task_id, lease_token, reserved_micro_usd, state, fence_epoch FROM execution_candidate.agent_runs" in sql:
            row = self.agent_runs.get(params)
            if row:
                self._one = (
                    row["project_id"], row["workitem_id"], row["task_id"],
                    row["lease_token"], row["reserved_micro_usd"], row["state"], row["fence_epoch"],
                )
            return

        if "UPDATE execution_candidate.agent_runs SET state = 'RUNNING'" in sql:
            self.agent_runs[params]["state"] = "RUNNING"
            return

        if "UPDATE execution_candidate.agent_runs SET state = 'REVOKED', fence_epoch = %s" in sql:
            ep, t, c, e, rid = params
            self.agent_runs[(t, c, e, rid)]["state"] = "REVOKED"
            self.agent_runs[(t, c, e, rid)]["fence_epoch"] = ep
            return

        if "UPDATE execution_candidate.agent_runs SET state = %s, settled_micro_usd = %s" in sql:
            st, settled, t, c, e, rid = params
            self.agent_runs[(t, c, e, rid)]["state"] = st
            self.agent_runs[(t, c, e, rid)]["settled_micro_usd"] = settled
            return

        if "INSERT INTO qa_skill_candidate.skill_memory_bindings" in sql:
            t, c, e, wid, rid, sref, pdig, mdig = params
            self.skill_bindings[(t, c, e, wid, rid, sref)] = {
                "policy_digest": pdig, "memory_snapshot_digest": mdig, "retrieval_allowed": False, "decision": "HOLD",
            }
            return

        if "SELECT review_stage, verdict, reviewer_principal_id FROM qa_skill_candidate.review_verdicts" in sql:
            t, c, e, wid, rid = params
            self._many = [
                (k[5], v["verdict"], v["reviewer_principal_id"])
                for k, v in self.review_verdicts.items()
                if k[:5] == (t, c, e, wid, rid)
            ]
            return

        if "INSERT INTO qa_skill_candidate.review_verdicts" in sql:
            t, c, e, wid, rid, stage, rev, verd, pdig, rel = params
            self.review_verdicts[(t, c, e, wid, rid, stage)] = {
                "reviewer_principal_id": rev, "verdict": verd, "provenance_digest": pdig, "release_allowed": rel,
            }
            return

        # Projection readback queries
        if "SELECT company_name, status, version FROM domain_core_candidate.companies" in sql:
            row = self.companies.get(params)
            self._one = (row["name"], row["status"], row["version"]) if row else None
            return

        if "FROM t03_a1_candidate.workitem_heads" in sql:
            row = self.workitem_heads.get(params)
            if row:
                self._one = (
                    row["workitem_id"], row["project_revision_no"], row["worktype_id"],
                    row["worktype_version"], row["binding_revision"], row["workowner_ref"],
                    row["state"], row["version"],
                )
            return

        if "SELECT task_id, predecessor_task_id, required_role, state FROM execution_candidate.dag_tasks" in sql:
            t, c, e, wid = params
            self._many = [
                (k[4], v["predecessor_task_id"], v["required_role"], v["state"])
                for k, v in sorted(self.dag_tasks.items()) if k[:4] == (t, c, e, wid)
            ]
            return

        if "SELECT run_id, task_id, agent_instance_id, model_profile_ref, reserved_micro_usd, settled_micro_usd, state FROM execution_candidate.agent_runs" in sql:
            t, c, e, wid = params
            self._many = [
                (k[3], v["task_id"], v["agent_instance_id"], v["model_profile_ref"], v["reserved_micro_usd"], v["settled_micro_usd"], v["state"])
                for k, v in sorted(self.agent_runs.items()) if k[:3] == (t, c, e) and v["workitem_id"] == wid
            ]
            return

        if "SELECT review_stage, verdict, reviewer_principal_id, release_allowed FROM qa_skill_candidate.review_verdicts" in sql:
            t, c, e, wid = params
            self._many = [
                (k[5], v["verdict"], v["reviewer_principal_id"], v["release_allowed"])
                for k, v in sorted(self.review_verdicts.items()) if k[:4] == (t, c, e, wid)
            ]
            return

        if "SELECT plan_ref, plan_revision, dag_digest, approved_by, status FROM domain_core_candidate.approved_plans" in sql:
            t, c, e, pid = params
            self._many = [
                (k[4], k[5], v["dag_digest"], v["approved_by"], v["status"])
                for k, v in sorted(self.approved_plans.items()) if k[:4] == (t, c, e, pid)
            ]
            return

        if "SELECT result_id, result_digest, evidence_digest, terminal_anchor, state FROM domain_core_candidate.workitem_results" in sql:
            t, c, e, wid = params
            self._many = [
                (k[4], v["result_digest"], v["evidence_digest"], v["terminal_anchor"], v["state"])
                for k, v in sorted(self.workitem_results.items()) if k[:4] == (t, c, e, wid)
            ]
            return

        if "SELECT run_id, skill_ref, policy_digest, memory_snapshot_digest, retrieval_allowed, decision FROM qa_skill_candidate.skill_memory_bindings" in sql:
            t, c, e, wid = params
            self._many = [
                (k[4], k[5], v["policy_digest"], v["memory_snapshot_digest"], v["retrieval_allowed"], v["decision"])
                for k, v in sorted(self.skill_bindings.items()) if k[:4] == (t, c, e, wid)
            ]
            return

        if "SELECT agent_instance_id, agent_def_id, unit_id, workstation_ref, status FROM domain_core_candidate.agent_instances" in sql:
            t, c, e = params
            self._many = [
                (k[3], v["agent_def_id"], v["unit_id"], v["workstation_ref"], v["status"])
                for k, v in sorted(self.agent_instances.items()) if k[:3] == (t, c, e)
            ]
            return

        if "SELECT consumer_id, event_id, event_seq FROM domain_core_candidate.outbox_consumptions" in sql:
            t, c, e, wid = params
            self._many = sorted(
                [(k[3], k[4], v["event_seq"]) for k, v in self.outbox_consumptions.items() if k[:3] == (t, c, e) and v["workitem_id"] == wid],
                key=lambda x: (x[0], x[2]),
            )
            return

        raise AssertionError(f"Unexpected SQL in test fake cursor: {sql}")

    def fetchone(self) -> tuple | None:
        return self._one

    def fetchall(self) -> list[tuple]:
        return list(self._many)

    def close(self) -> None:
        self.closed = True


class _FakeConn:
    def __init__(self, cur: _FakeE01E10Cursor) -> None:
        self._cur = cur
        self.rollbacks = 0

    def cursor(self) -> _FakeE01E10Cursor:
        return self._cur

    def rollback(self) -> None:
        self.rollbacks += 1


class E01E10FullStackUnitTests(unittest.TestCase):
    def test_rls_superuser_rejected(self) -> None:
        cur = _FakeE01E10Cursor(is_super=True)
        with self.assertRaises(T03StoreError):
            register_company(cur, scope=SCOPE, company_name="Acme", owner_principal_id="human-1")

    def test_e10_company_entitlement_and_agent_instance(self) -> None:
        cur = _FakeE01E10Cursor()
        c = register_company(cur, scope=SCOPE, company_name="Acme Corp", owner_principal_id="human-ceo")
        self.assertEqual(c["version"], 1)
        e1 = upsert_tenant_entitlement(cur, scope=SCOPE, entitlement_ref="ent-1", worktype_id="RESEARCH", worktype_version="1.0.0")
        e2 = upsert_tenant_entitlement(cur, scope=SCOPE, entitlement_ref="ent-1", worktype_id="RESEARCH", worktype_version="1.0.0", status="REVOKED")
        self.assertEqual((e1["revision"], e2["revision"], e2["status"]), (1, 2, "REVOKED"))
        ag = register_agent_definition_and_instance(
            cur, scope=SCOPE, agent_def_id="def-res", role_name="researcher",
            capability_digest=SHA_1, agent_instance_id="inst-1", unit_id="unit-rd", workstation_ref="desk-01",
        )
        self.assertEqual(ag["status"], "IDLE")

    def test_e01_plan_supersede_release_record_and_scope_binding_revocation(self) -> None:
        cur = _FakeE01E10Cursor()
        register_approved_plan(cur, scope=SCOPE, project_id="proj-1", plan_ref="plan-1", plan_revision=SHA_1, dag_digest=SHA_2, approved_by="human-1")
        self.assertEqual(verify_approved_plan_current(cur, scope=SCOPE, project_id="proj-1", plan_ref="plan-1", plan_revision=SHA_1)["status"], "APPROVED")

        # Registering a newer revision supersedes the prior APPROVED revision
        register_approved_plan(cur, scope=SCOPE, project_id="proj-1", plan_ref="plan-1", plan_revision=SHA_3, dag_digest=SHA_4, approved_by="human-1")
        with self.assertRaisesRegex(T03StoreConflictError, "E01_APPROVED_PLAN_STALE:SUPERSEDED"):
            verify_approved_plan_current(cur, scope=SCOPE, project_id="proj-1", plan_ref="plan-1", plan_revision=SHA_1)
        self.assertEqual(verify_approved_plan_current(cur, scope=SCOPE, project_id="proj-1", plan_ref="plan-1", plan_revision=SHA_3)["status"], "APPROVED")

        rel = register_worktype_release_record(
            cur, scope=SCOPE, worktype_id="RESEARCH", worktype_version="1.0.0", release_digest=SHA_2, owner_principal_id="human-owner",
        )
        self.assertFalse(rel["release_allowed"])
        self.assertEqual(rel["status"], "CANDIDATE_HOLD")

        self.assertTrue(assert_scope_binding_not_revoked(cur, scope=SCOPE, project_id="proj-1", binding_revision=SHA_1))
        revoke_scope_binding(cur, scope=SCOPE, project_id="proj-1", binding_revision=SHA_1, revoked_by="human-sec", reason_code="BINDING_ROTATED")
        with self.assertRaisesRegex(T03StoreConflictError, "E01_SCOPE_BINDING_REVOKED:BINDING_ROTATED"):
            assert_scope_binding_not_revoked(cur, scope=SCOPE, project_id="proj-1", binding_revision=SHA_1)

    def test_e02_13_outbox_ordered_dedup_gap_and_idempotency_mismatch(self) -> None:
        cur = _FakeE01E10Cursor()
        r1 = consume_outbox_event_ordered(cur, scope=SCOPE, consumer_id="c1", workitem_id="wi-1", event_id="ev-1", event_seq=1)
        self.assertFalse(r1["deduplicated"])
        r1_dup = consume_outbox_event_ordered(cur, scope=SCOPE, consumer_id="c1", workitem_id="wi-1", event_id="ev-1", event_seq=1)
        self.assertTrue(r1_dup["deduplicated"])
        with self.assertRaisesRegex(T03StoreConflictError, "E02_OUTBOX_IDEMPOTENCY_MISMATCH"):
            consume_outbox_event_ordered(cur, scope=SCOPE, consumer_id="c1", workitem_id="wi-1", event_id="ev-1", event_seq=2)
        with self.assertRaisesRegex(T03StoreConflictError, "E02_OUTBOX_ORDER_GAP"):
            consume_outbox_event_ordered(cur, scope=SCOPE, consumer_id="c1", workitem_id="wi-1", event_id="ev-3", event_seq=3)
        r2 = consume_outbox_event_ordered(cur, scope=SCOPE, consumer_id="c1", workitem_id="wi-1", event_id="ev-2", event_seq=2)
        self.assertEqual(r2["event_seq"], 2)

    def test_e02_14_result_anchor_replay_and_conflict(self) -> None:
        cur = _FakeE01E10Cursor()
        res1 = persist_workitem_result_with_terminal_anchor(
            cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", result_id="res-1",
            result_digest=SHA_1, evidence_digest=SHA_2,
        )
        self.assertFalse(res1["idempotent_replay"])
        self.assertFalse(res1["release_allowed"])
        replay = persist_workitem_result_with_terminal_anchor(
            cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", result_id="res-1",
            result_digest=SHA_1, evidence_digest=SHA_2,
        )
        self.assertTrue(replay["idempotent_replay"])
        self.assertEqual(replay["terminal_anchor"], res1["terminal_anchor"])
        with self.assertRaisesRegex(T03StoreConflictError, "E02_RESULT_ANCHOR_CONFLICT"):
            persist_workitem_result_with_terminal_anchor(
                cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", result_id="res-1",
                result_digest=SHA_3, evidence_digest=SHA_2,
            )

    def test_e03_e04_e09_dag_budget_lease_running_revoke_and_settlement(self) -> None:
        cur = _FakeE01E10Cursor()
        init_project_budget_ledger(cur, scope=SCOPE, project_id="proj-1", limit_micro_usd=1000, max_concurrent_runs=1)
        with self.assertRaisesRegex(T03StoreError, "E03_SELF_PREDECESSOR_FORBIDDEN"):
            register_dag_task(cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", task_id="t1", predecessor_task_id="t1", required_role="researcher", estimated_micro_usd=100)

        register_dag_task(cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", task_id="t1", predecessor_task_id=None, required_role="researcher", estimated_micro_usd=600)
        register_dag_task(cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", task_id="t2", predecessor_task_id="t1", required_role="reviewer", estimated_micro_usd=500)
        register_dag_task(cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", task_id="t3", predecessor_task_id=None, required_role="researcher", estimated_micro_usd=400)
        self.assertEqual(list_ready_tasks(cur, scope=SCOPE, workitem_id="wi-1"), ["t1", "t3"])

        # Predecessor block
        with self.assertRaisesRegex(T03StoreConflictError, "E03_PREDECESSOR_NOT_COMPLETED"):
            reserve_budget_and_admit_agent_run(
                cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", task_id="t2",
                run_id="r-bad", agent_instance_id="inst-1", lease_token="lease-bad", model_profile_ref="m1", provenance_digest=SHA_1,
            )

        # Admit t1
        adm = reserve_budget_and_admit_agent_run(
            cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", task_id="t1",
            run_id="r1", agent_instance_id="inst-1", lease_token="lease-1", model_profile_ref="m1", provenance_digest=SHA_1,
        )
        self.assertEqual(adm["state"], "ADMITTED_HOLD")
        self.assertFalse(adm["spend_allowed"])
        self.assertFalse(adm["dispatch_allowed"])

        # Concurrency limit enforced on t3
        with self.assertRaisesRegex(T03StoreConflictError, "E09_CAPACITY_EXCEEDED"):
            reserve_budget_and_admit_agent_run(
                cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", task_id="t3",
                run_id="r3", agent_instance_id="inst-1", lease_token="lease-3", model_profile_ref="m1", provenance_digest=SHA_1,
            )

        # Fenced RUNNING transition
        with self.assertRaisesRegex(T03StoreConflictError, "E04_LEASE_FENCE_MISMATCH"):
            transition_agent_run_running(cur, scope=SCOPE, run_id="r1", lease_token="wrong", expected_fence_epoch=1)
        run_state = transition_agent_run_running(cur, scope=SCOPE, run_id="r1", lease_token="lease-1", expected_fence_epoch=1)
        self.assertEqual(run_state["state"], "RUNNING")

        # Settlement rejects wrong lease, wrong epoch, and cost > reserved
        with self.assertRaisesRegex(T03StoreConflictError, "E04_LEASE_FENCE_MISMATCH"):
            settle_agent_run_terminal(cur, scope=SCOPE, run_id="r1", lease_token="wrong", terminal_state="COMPLETED", actual_micro_usd=400)
        with self.assertRaisesRegex(T03StoreConflictError, "E04_FENCE_EPOCH_MISMATCH"):
            settle_agent_run_terminal(cur, scope=SCOPE, run_id="r1", lease_token="lease-1", terminal_state="COMPLETED", actual_micro_usd=400, expected_fence_epoch=2)
        with self.assertRaisesRegex(T03StoreConflictError, "E09_SETTLEMENT_EXCEEDS_RESERVATION"):
            settle_agent_run_terminal(cur, scope=SCOPE, run_id="r1", lease_token="lease-1", terminal_state="COMPLETED", actual_micro_usd=700)

        settled = settle_agent_run_terminal(
            cur, scope=SCOPE, run_id="r1", lease_token="lease-1", terminal_state="COMPLETED", actual_micro_usd=450, expected_fence_epoch=1,
        )
        self.assertEqual(settled["released_micro_usd"], 150)
        self.assertEqual(list_ready_tasks(cur, scope=SCOPE, workitem_id="wi-1"), ["t2", "t3"])

        # Admit t3 and revoke its lease; budget/capacity released and old lease rejected
        reserve_budget_and_admit_agent_run(
            cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", task_id="t3",
            run_id="r3", agent_instance_id="inst-1", lease_token="lease-3", model_profile_ref="m1", provenance_digest=SHA_1,
        )
        rev = revoke_agent_run_lease(cur, scope=SCOPE, run_id="r3", reason_code="HUMAN_STOP")
        self.assertEqual((rev["state"], rev["fence_epoch"], rev["released_micro_usd"]), ("REVOKED", 2, 400))
        with self.assertRaisesRegex(T03StoreConflictError, "E04_FENCE_EPOCH_MISMATCH"):
            settle_agent_run_terminal(cur, scope=SCOPE, run_id="r3", lease_token="lease-3", terminal_state="COMPLETED", actual_micro_usd=0, expected_fence_epoch=1)

        # Now t2 (500) fits into remaining budget (1000 - 450 = 550)
        adm2 = reserve_budget_and_admit_agent_run(
            cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", task_id="t2",
            run_id="r2", agent_instance_id="inst-1", lease_token="lease-2", model_profile_ref="m1", provenance_digest=SHA_1,
        )
        self.assertEqual(adm2["reserved_micro_usd"], 500)

    def test_e05_e08_stage_ordering_separation_of_duties_and_projection(self) -> None:
        cur = _FakeE01E10Cursor()
        register_company(cur, scope=SCOPE, company_name="Acme", owner_principal_id="human-ceo")
        register_agent_definition_and_instance(
            cur, scope=SCOPE, agent_def_id="def-1", role_name="researcher",
            capability_digest=SHA_1, agent_instance_id="inst-1", unit_id="unit-1", workstation_ref="desk-1",
        )
        register_approved_plan(cur, scope=SCOPE, project_id="proj-1", plan_ref="plan-1", plan_revision=SHA_1, dag_digest=SHA_2, approved_by="human-ceo")
        consume_outbox_event_ordered(cur, scope=SCOPE, consumer_id="cons-1", workitem_id="wi-1", event_id="ev-1", event_seq=1)
        persist_workitem_result_with_terminal_anchor(
            cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-1", result_id="res-1",
            result_digest=SHA_1, evidence_digest=SHA_2,
        )
        sm = record_skill_memory_binding(
            cur, scope=SCOPE, workitem_id="wi-1", run_id="r1", skill_ref="skill-web",
            policy_digest=SHA_1, memory_snapshot_digest=SHA_2,
        )
        self.assertFalse(sm["retrieval_allowed"])
        self.assertEqual(sm["decision"], "HOLD")

        # IV before QA PASS rejected
        with self.assertRaisesRegex(T03StoreConflictError, "E08_QA_PASS_REQUIRED_BEFORE_IV"):
            record_review_verdict(
                cur, scope=SCOPE, workitem_id="wi-1", result_id="res-1",
                review_stage="IV", reviewer_principal_id="iv-1", verdict="HOLD", provenance_digest=SHA_3,
            )

        qa = record_review_verdict(
            cur, scope=SCOPE, workitem_id="wi-1", result_id="res-1",
            review_stage="QA", reviewer_principal_id="qa-1", verdict="PASS", provenance_digest=SHA_3,
        )
        self.assertEqual(qa["result_state"], "QA_PASS")
        self.assertFalse(qa["remediation_required"])

        # Same reviewer for IV violates separation of duties
        with self.assertRaisesRegex(T03StoreConflictError, "E08_SEPARATION_OF_DUTIES_VIOLATION"):
            record_review_verdict(
                cur, scope=SCOPE, workitem_id="wi-1", result_id="res-1",
                review_stage="IV", reviewer_principal_id="qa-1", verdict="HOLD", provenance_digest=SHA_3,
            )

        # H01 before IV rejected
        with self.assertRaisesRegex(T03StoreConflictError, "E08_IV_RECORD_REQUIRED_BEFORE_H01"):
            record_review_verdict(
                cur, scope=SCOPE, workitem_id="wi-1", result_id="res-1",
                review_stage="H01", reviewer_principal_id="h01-1", verdict="HOLD", provenance_digest=SHA_4,
            )

        iv = record_review_verdict(
            cur, scope=SCOPE, workitem_id="wi-1", result_id="res-1",
            review_stage="IV", reviewer_principal_id="iv-1", verdict="HOLD", provenance_digest=SHA_3,
        )
        self.assertEqual(iv["result_state"], "IV_HOLD")

        # H01 with same reviewer as IV rejected
        with self.assertRaisesRegex(T03StoreConflictError, "E08_SEPARATION_OF_DUTIES_VIOLATION"):
            record_review_verdict(
                cur, scope=SCOPE, workitem_id="wi-1", result_id="res-1",
                review_stage="H01", reviewer_principal_id="iv-1", verdict="HOLD", provenance_digest=SHA_4,
            )

        h01 = record_review_verdict(
            cur, scope=SCOPE, workitem_id="wi-1", result_id="res-1",
            review_stage="H01", reviewer_principal_id="h01-1", verdict="HOLD", provenance_digest=SHA_4,
        )
        self.assertEqual((h01["result_state"], h01["release_allowed"]), ("RELEASE_HOLD", False))

        # Projection unauthorized -> 403 T02_AUTHZ_DENIED
        conn = _FakeConn(cur)
        with patch("app.api.postgres_e05_e08_projection_qa_service.authorize_human_action_for_write", side_effect=T02AuthzDeniedError("denied")):
            resp403 = read_authorized_ceo_office_projection(
                conn, scope=SCOPE, credential="x", now_epoch=100, expected_issuer_ref="iss-1", project_id="proj-1", workitem_id="wi-1",
            )
        self.assertEqual((resp403["status_code"], resp403["reason"]), (403, "T02_AUTHZ_DENIED"))

        # Projection authorized -> 404 when workitem missing, 200 when present
        fake_ctx = T02AuthorizedContext(
            scope=SCOPE, principal_id="human-ceo", principal_kind="HUMAN", session_id="s1",
            issuer_ref="iss-1", root_digest=SHA_1, custody_ref="cust-1", authz_revision="rev-1",
            project_id="proj-1", unit_id="u1", department_name="Exec", team_name="Board",
            role_name="CEO", membership_revision=1, org_membership_digest=SHA_1,
            action="READ", rls_user="t02_run_a",
        )
        with patch("app.api.postgres_e05_e08_projection_qa_service.authorize_human_action_for_write", return_value=fake_ctx):
            resp404 = read_authorized_ceo_office_projection(
                conn, scope=SCOPE, credential="x", now_epoch=100, expected_issuer_ref="iss-1", project_id="proj-1", workitem_id="wi-1",
            )
            self.assertEqual(resp404["status_code"], 404)

            cur.workitem_heads[("tenant-a", "comp-a", "d0", "proj-1", "wi-1")] = {
                "workitem_id": "wi-1", "project_revision_no": 1, "worktype_id": "RESEARCH",
                "worktype_version": "1.0.0", "binding_revision": "sb-1", "workowner_ref": "human-ceo",
                "state": "REQUESTED_HOLD", "version": 1,
            }
            resp200 = read_authorized_ceo_office_projection(
                conn, scope=SCOPE, credential="x", now_epoch=100, expected_issuer_ref="iss-1", project_id="proj-1", workitem_id="wi-1",
            )
        self.assertEqual(resp200["status_code"], 200)
        self.assertEqual(resp200["decision"], "HOLD")
        self.assertFalse(resp200["dispatch_allowed"])
        self.assertEqual(len(resp200["approved_plans"]), 1)
        self.assertEqual(len(resp200["agent_instances"]), 1)
        self.assertEqual(len(resp200["skill_memory_bindings"]), 1)
        self.assertEqual(len(resp200["outbox_consumptions"]), 1)
        self.assertEqual(resp200["workitem_results"][0]["state"], "RELEASE_HOLD")
        self.assertEqual(len(resp200["verdicts"]), 3)

    def test_e08_qa_fail_sets_qa_fail_and_remediation_required(self) -> None:
        cur = _FakeE01E10Cursor()
        persist_workitem_result_with_terminal_anchor(
            cur, scope=SCOPE, project_id="proj-1", workitem_id="wi-2", result_id="res-fail",
            result_digest=SHA_1, evidence_digest=SHA_2,
        )
        qa_fail = record_review_verdict(
            cur, scope=SCOPE, workitem_id="wi-2", result_id="res-fail",
            review_stage="QA", reviewer_principal_id="qa-1", verdict="FAIL", provenance_digest=SHA_3,
        )
        self.assertEqual(qa_fail["result_state"], "QA_FAIL")
        self.assertTrue(qa_fail["remediation_required"])
        self.assertFalse(qa_fail["release_allowed"])
        with self.assertRaisesRegex(T03StoreConflictError, "E08_QA_PASS_REQUIRED_BEFORE_IV"):
            record_review_verdict(
                cur, scope=SCOPE, workitem_id="wi-2", result_id="res-fail",
                review_stage="IV", reviewer_principal_id="iv-1", verdict="HOLD", provenance_digest=SHA_4,
            )


if __name__ == "__main__":
    unittest.main()
