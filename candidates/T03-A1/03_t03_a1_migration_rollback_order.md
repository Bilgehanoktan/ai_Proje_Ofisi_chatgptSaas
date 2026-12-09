# T03-A1 Candidate Migration & Rollback Order (Isolated DEV Reference Only)

> **Policy:** No real or canonical database migration is executed by Antigravity. This document records the deterministic forward/rollback order for future central ratification only.

## Forward Order (Isolated DEV / Future Canonical Ratification)
1. Create schema `t03_a1_candidate` (or ratified target schema).
2. Create `project_heads` (including `workowner_ref`).
3. Create `project_revisions` (including `revision_ref`, `UNIQUE(..., revision_no, revision_ref)`, `parent_revision_no` NOT NULL CHECK & self-FK).
4. Add deferred FK `fk_project_heads_current_revision` on `project_heads.current_revision -> project_revisions.revision_no`.
5. Create `worktype_versions` and `worktype_scope_bindings`.
6. Create `workitem_heads` (including `project_revision_ref` composite FK, `plan_ref`, `plan_revision`, `workowner_ref`, `mutation_kind = 'T1_PROTECTED_MUTATION'`, `request_digest`, and `UNIQUE(..., workitem_id, idempotency_key, request_digest)`).
7. Create immutability triggers (`trg_project_revisions_immutable`, `trg_worktype_versions_immutable`).
8. Create `workitem_events` (including `UNIQUE(..., event_id, payload_digest)`), `workitem_outbox` (composite FK to `workitem_events`), `workitem_fences` (composite FK to `workitem_heads` on `workitem_id, idempotency_key, request_digest` + `mutation_kind`), and `workitem_audit`.
9. Apply `02_t03_a1_rls.sql` (`ENABLE + FORCE ROW LEVEL SECURITY` and least-privilege grants).

## Reverse / Rollback Order
1. Drop RLS policies and revoke role grants (`02_t03_a1_rls.sql` inverse).
2. Drop child tables in dependency order: `workitem_audit`, `workitem_fences`, `workitem_outbox`, `workitem_events`.
3. Drop immutability triggers and function `reject_immutable_mutation()`.
4. Drop `workitem_heads`, `worktype_scope_bindings`, `worktype_versions`.
5. Drop deferred FK `fk_project_heads_current_revision` on `project_heads`.
6. Drop `project_revisions`, then `project_heads`.
7. Drop schema `t03_a1_candidate` (if empty).
