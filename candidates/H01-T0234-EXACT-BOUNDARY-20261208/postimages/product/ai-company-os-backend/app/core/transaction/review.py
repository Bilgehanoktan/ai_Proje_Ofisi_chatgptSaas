"""R03 D0 logical write-set inspection. No DB, SQL, real commit, or provider call.
Physical four/five/seven mapping remains HOLD. These names are logical roles only.
"""
from dataclasses import dataclass, field
from enum import Enum
import re
from app.core.agent_runtime.lifecycle import Scope, LeaseObservation, ClockSample, valid_scope, token, uint, inspect_lease
from app.core.task_engine.dag import valid_id


class Operation(str, Enum):
    ADMISSION = 'ADMISSION'
    STATE_MUTATION = 'STATE_MUTATION'
    TERMINAL = 'TERMINAL'


BASE_ROLES = frozenset({'HEAD', 'MUTATION', 'FENCE', 'EVENT', 'OUTBOX', 'AUDIT'})
REQUIRED = {
    Operation.ADMISSION: BASE_ROLES | {'ADMISSION', 'LEASE', 'BUDGET'},
    Operation.STATE_MUTATION: BASE_ROLES,
    Operation.TERMINAL: BASE_ROLES | {'LEASE', 'BUDGET'},
}


def digest_ok(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


@dataclass(frozen=True)
class LogicalIntent:
    scope: Scope
    operation: Operation
    expected_version: int
    request_digest: str
    effect_key: str
    idempotency_key: str
    grant_ref: str
    lease_ref: str
    budget_ref: str | None
    policy_epoch: int
    witness_epoch: int
    lease_or_budget_changes: bool = False


@dataclass(frozen=True)
class RoleObservation:
    role: str
    record_id: str
    scope: Scope
    request_digest: str
    transaction_ref: str
    expected_version: int
    policy_epoch: int
    witness_epoch: int


@dataclass(frozen=True)
class T1Review:
    reason: str
    structural_match: bool = False
    missing_roles: tuple[str, ...] = ()
    decision: str = 'HOLD'
    committed: bool = False
    commit_allowed: bool = False
    dispatch_allowed: bool = False
    physical_mapping: str = 'PHYSICAL_MAPPING_HOLD'
    committed_version: int | None = None


@dataclass(frozen=True)
class WorkItemScopeDraft:
    """Synthetic review references only, not authenticated HUMAN scope."""
    tenant_id: str
    company_id: str
    environment_id: str
    project_ref: str
    principal_id: str


@dataclass(frozen=True)
class WorkItemRequestDraft:
    """Direction A review envelope; never a LogicalIntent or durable receipt."""
    scope: WorkItemScopeDraft
    project_revision: str
    worktype_version: str
    workowner_ref: str
    plan_ref: str
    plan_revision: str
    plan_digest: str
    idempotency_key: str = field(repr=False)
    worktype_content_digest: str | None = None
    worktype_provenance_digest: str | None = None
    operation: str = field(default='WORKITEM_REQUEST', init=False)
    worktype: str = field(default='RESEARCH', init=False)
    expected_version: int = field(default=0, init=False)


def valid_d0_research_project_ref(value: object) -> bool:
    """Use the existing RESEARCH roster's synthetic project namespace only."""
    return type(value) is str and valid_id(value) and value.startswith('demo-')


def inspect_workitem_request(draft: object) -> T1Review:
    """Review candidate references and role needs; no authority or transaction."""
    if type(draft) is not WorkItemRequestDraft or type(draft.scope) is not WorkItemScopeDraft:
        return T1Review('WORKITEM_DRAFT_INVALID', decision='DENY')
    s = draft.scope
    if (any(type(v) is not str for v in (s.tenant_id, s.company_id, s.environment_id,
                                         s.project_ref, s.principal_id))
            or s.tenant_id != 'synthetic-tenant' or s.company_id != 'synthetic-company'
            or s.environment_id != 'A0_SAMPLE_ONLY' or not valid_d0_research_project_ref(s.project_ref)
            or not token(s.principal_id) or not s.principal_id.startswith('demo-')):
        return T1Review('WORKITEM_D0_SCOPE_HOLD', decision='DENY')
    if (any(type(v) is not str for v in (draft.operation, draft.worktype, draft.project_revision,
                                         draft.worktype_version, draft.workowner_ref, draft.plan_ref,
                                         draft.plan_revision, draft.plan_digest, draft.idempotency_key))
            or draft.operation != 'WORKITEM_REQUEST' or draft.worktype != 'RESEARCH'
            or type(draft.expected_version) is not int or draft.expected_version != 0
            or not all(token(v) for v in (draft.project_revision, draft.worktype_version,
                                          draft.workowner_ref, draft.idempotency_key))
            or not valid_id(draft.plan_ref)
            or not digest_ok(draft.plan_digest)
            or draft.plan_revision != 'sha256:' + draft.plan_digest):
        return T1Review('WORKITEM_DRAFT_REFERENCES_INVALID', decision='DENY')
    publication_digests = (draft.worktype_content_digest, draft.worktype_provenance_digest)
    if (not all(digest is None for digest in publication_digests)
            and not all(type(digest) is str and digest_ok(digest) for digest in publication_digests)):
        return T1Review('WORKITEM_PUBLICATION_DIGESTS_INVALID', decision='DENY')
    # No physical observations supplied: all candidate base roles remain missing.
    # Do not allocate a request_id, fake a lease, or enter the generic commit path.
    return T1Review('WORKITEM_MAPPING_AUTHORITY_HOLD', structural_match=True,
                    missing_roles=tuple(sorted(BASE_ROLES)))


def valid_intent(i: object) -> bool:
    return (isinstance(i, LogicalIntent) and valid_scope(i.scope) and isinstance(i.operation, Operation)
            and uint(i.expected_version) and i.expected_version < 2**63-1 and digest_ok(i.request_digest)
            and all(token(v) for v in (i.effect_key, i.idempotency_key, i.grant_ref, i.lease_ref))
            and (i.budget_ref is None or token(i.budget_ref)) and uint(i.policy_epoch) and uint(i.witness_epoch)
            and type(i.lease_or_budget_changes) is bool)


def required_roles(i: LogicalIntent) -> frozenset[str]:
    return REQUIRED[i.operation] | ({'LEASE', 'BUDGET'} if i.lease_or_budget_changes else set())


def inspect_write_set(i: LogicalIntent, rows: tuple[RoleObservation, ...], head_version: int,
                      lease: LeaseObservation | None, reference: LeaseObservation | None,
                      clock: ClockSample | None) -> T1Review:
    """Check synthetic proposal completeness, not physical readback or transactional proof."""
    if not valid_intent(i) or not uint(head_version) or not isinstance(rows, tuple) or len(rows) > 9:
        return T1Review('INTENT_OR_ROWS_INVALID', decision='DENY')
    if head_version != i.expected_version:
        return T1Review('CAS_VERSION_MISMATCH')
    needed = required_roles(i)
    if 'BUDGET' in needed and not i.budget_ref:
        return T1Review('BUDGET_REFERENCE_MISSING')
    if not isinstance(lease, LeaseObservation) or lease.scope != i.scope or lease.lease_id != i.lease_ref or lease.grant_id != i.grant_ref or (lease.policy_epoch, lease.witness_epoch) != (i.policy_epoch, i.witness_epoch):
        return T1Review('LEASE_INTENT_BINDING_MISMATCH', decision='DENY')
    freshness = inspect_lease(lease, reference, clock)
    if freshness.freshness != 'FRESH':
        return T1Review(freshness.reason, decision=freshness.decision)
    seen, ids, tx = set(), set(), set()
    for r in rows:
        if not isinstance(r, RoleObservation) or not isinstance(r.role, str) or r.role not in needed or not token(r.record_id) or not token(r.transaction_ref):
            return T1Review('ROLE_ENVELOPE_INVALID', decision='DENY')
        if r.role in seen or r.record_id in ids:
            return T1Review('DUPLICATE_ROLE_OR_RECORD', decision='DENY')
        if (r.scope != i.scope or r.request_digest != i.request_digest or not uint(r.expected_version) or r.expected_version != i.expected_version
                or not uint(r.policy_epoch) or not uint(r.witness_epoch) or (r.policy_epoch, r.witness_epoch) != (i.policy_epoch, i.witness_epoch)):
            return T1Review('ROLE_SCOPE_DIGEST_VERSION_EPOCH_MISMATCH', decision='DENY')
        seen.add(r.role); ids.add(r.record_id); tx.add(r.transaction_ref)
    missing = tuple(sorted(needed - seen))
    if missing:
        return T1Review('WRITE_SET_INCOMPLETE', missing_roles=missing)
    if len(tx) != 1:
        return T1Review('TRANSACTION_REFERENCE_MISMATCH', decision='DENY')
    return T1Review('T1_ATOMICITY_NOT_PROVEN', structural_match=True)


class DisabledT1Coordinator:
    """Never creates a commit receipt, even for complete caller-supplied observations."""
    def commit(self, intent: LogicalIntent) -> T1Review:
        return T1Review('T1_DISABLED_NO_DEV_NO_F3', decision='DENY')
