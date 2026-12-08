"""R03/R01: bind logical write-set to explicit synthetic evidence; no physical mapping."""
from dataclasses import dataclass
from app.core.agent_runtime.lifecycle import Scope, LeaseObservation, ClockSample, valid_scope, token, uint
from app.core.transaction.review import LogicalIntent, Operation, RoleObservation, valid_intent, inspect_write_set, digest_ok
from app.engines.budget_engine.reservation_review import BudgetSnapshot, ReservationRequest, inspect_reservation
from app.core.transaction.review import BASE_ROLES, WorkItemRequestDraft, inspect_workitem_request


@dataclass(frozen=True)
class HeadReadback:
    scope: Scope
    version: int
    transaction_ref: str
    request_digest: str
    policy_epoch: int
    witness_epoch: int


@dataclass(frozen=True)
class AdmissionPin:
    scope: Scope
    admission_id: str
    grant_id: str
    lease_id: str
    budget_id: str | None
    request_digest: str
    fence: int
    policy_epoch: int
    witness_epoch: int


@dataclass(frozen=True)
class ReadbackReview:
    reason: str
    structural_match: bool = False
    atomicity_proven: bool = False
    committed: bool = False
    commit_allowed: bool = False
    physical_mapping: str = 'PHYSICAL_MAPPING_HOLD'


def valid_head(h: object) -> bool:
    return (isinstance(h, HeadReadback) and valid_scope(h.scope) and token(h.transaction_ref)
            and digest_ok(h.request_digest) and all(uint(x) for x in (h.version, h.policy_epoch, h.witness_epoch)))


def valid_admission(a: object) -> bool:
    return (isinstance(a, AdmissionPin) and valid_scope(a.scope)
            and all(token(x) for x in (a.admission_id, a.grant_id, a.lease_id))
            and (a.budget_id is None or token(a.budget_id)) and digest_ok(a.request_digest)
            and all(uint(x) for x in (a.fence, a.policy_epoch, a.witness_epoch)) and a.fence > 0)


def inspect_admission(i: LogicalIntent, rows: tuple[RoleObservation, ...],
                      head: HeadReadback, expected_head: HeadReadback,
                      admission: AdmissionPin, expected_admission: AdmissionPin,
                      lease: LeaseObservation, lease_reference: LeaseObservation, clock: ClockSample,
                      request: ReservationRequest, budget: BudgetSnapshot, budget_reference: BudgetSnapshot) -> ReadbackReview:
    if not valid_intent(i) or i.operation != Operation.ADMISSION:
        return ReadbackReview('ADMISSION_INTENT_HOLD')
    if (not valid_head(head) or not valid_head(expected_head) or head != expected_head
            or (head.scope, head.version, head.request_digest, head.policy_epoch, head.witness_epoch) !=
               (i.scope, i.expected_version, i.request_digest, i.policy_epoch, i.witness_epoch)):
        return ReadbackReview('HEAD_REFERENCE_CAS_HOLD')
    t1 = inspect_write_set(i, rows, head.version, lease, lease_reference, clock)
    if not t1.structural_match:
        return ReadbackReview(t1.reason)
    if any(r.transaction_ref != head.transaction_ref for r in rows):
        return ReadbackReview('READBACK_TRANSACTION_HOLD')
    if (not valid_admission(admission) or not valid_admission(expected_admission) or admission != expected_admission
            or (admission.scope, admission.grant_id, admission.lease_id, admission.budget_id,
                admission.request_digest, admission.fence, admission.policy_epoch, admission.witness_epoch) !=
               (i.scope, i.grant_ref, i.lease_ref, i.budget_ref, i.request_digest, lease.fence,
                i.policy_epoch, i.witness_epoch)):
        return ReadbackReview('ADMISSION_REFERENCE_HOLD')
    b = inspect_reservation(request, budget, budget_reference)
    if not b.structural_match:
        return ReadbackReview(b.reason)
    if (request.scope, request.budget_id, request.idempotency_key, request.policy_epoch, request.witness_epoch) != (
            i.scope, i.budget_ref, i.idempotency_key, i.policy_epoch, i.witness_epoch):
        return ReadbackReview('RESERVATION_INTENT_BINDING_HOLD')
    return ReadbackReview('D0_READBACK_MATCH_ATOMICITY_UNPROVEN', True)


# Direction A: non-executable observation contract. Do not route it into the
# run-scoped writer, install DDL, or derive authority from caller observations.


@dataclass(frozen=True)
class ProjectRevisionPin:
    """Observed candidate P+revision key, not a Project permission."""
    scope: tuple[str, str, str]
    project_ref: str
    revision: str
    revision_digest: str
    workowner_ref: str


@dataclass(frozen=True)
class WorkTypeVersionPin:
    """Candidate immutable platform RESEARCH version and separate publish ref."""
    worktype_id: str
    version: str
    content_digest: str
    provenance_digest: str
    publish_ref: str


@dataclass(frozen=True)
class WorkTypeScopeBindingPin:
    """Observed scoped binding revision; no G8, grant or runtime authority."""
    scope: tuple[str, str, str]
    worktype_id: str
    version: str
    content_digest: str
    revision: str
    binding_digest: str
    publish_ref: str
    entitlement_ref: str
    activation_ref: str | None


@dataclass(frozen=True)
class WorkItemAuthorityPins:
    project: ProjectRevisionPin
    worktype: WorkTypeVersionPin
    binding: WorkTypeScopeBindingPin


@dataclass(frozen=True)
class WorkItemReadbackPin:
    """Synthetic expected/observed creation image, not a receipt or FK proof."""
    draft: WorkItemRequestDraft
    request_id: str
    transaction_ref: str
    version: int
    request_digest: str
    worktype_digest: str
    publish_ref: str
    entitlement_ref: str
    issuer_ref: str
    session_ref: str
    authz_revision: str
    policy_epoch: int
    witness_epoch: int
    authorities: WorkItemAuthorityPins | None = None


@dataclass(frozen=True)
class WorkItemRoleReadback:
    role: str
    record_id: str
    pin: WorkItemReadbackPin
    event_ref: str | None = None
    dispatchable: bool = False


def _valid_workitem_pin(pin: object) -> bool:
    return (type(pin) is WorkItemReadbackPin
            and inspect_workitem_request(pin.draft).structural_match
            and all(type(v) is str and token(v) for v in (pin.request_id, pin.transaction_ref,
                                       pin.publish_ref, pin.entitlement_ref, pin.issuer_ref,
                                       pin.session_ref, pin.authz_revision))
            and uint(pin.version) and pin.version == 1
            and type(pin.request_digest) is str and digest_ok(pin.request_digest)
            and type(pin.worktype_digest) is str and digest_ok(pin.worktype_digest)
            and uint(pin.policy_epoch) and uint(pin.witness_epoch))


def _authority_shape_reason(refs: object) -> str | None:
    """Check every nested observation before dataclass equality or key joins."""
    if refs is None:
        return None
    if (type(refs) is not WorkItemAuthorityPins
            or type(refs.project) is not ProjectRevisionPin
            or type(refs.worktype) is not WorkTypeVersionPin
            or type(refs.binding) is not WorkTypeScopeBindingPin):
        return 'WORKITEM_AUTHORITY_REFERENCE_HOLD'
    p, v, b = refs.project, refs.worktype, refs.binding
    if (type(p.scope) is not tuple or len(p.scope) != 3
            or any(type(x) is not str for x in (*p.scope, p.project_ref, p.revision,
                                                p.revision_digest, p.workowner_ref))):
        return 'WORKITEM_PROJECT_REVISION_LINK_HOLD'
    if any(type(x) is not str for x in (v.worktype_id, v.version, v.content_digest,
                                         v.provenance_digest, v.publish_ref)):
        return 'WORKITEM_CATALOG_VERSION_LINK_HOLD'
    if (type(b.scope) is not tuple or len(b.scope) != 3
            or any(type(x) is not str for x in (*b.scope, b.worktype_id, b.version,
                b.content_digest, b.revision, b.binding_digest, b.publish_ref, b.entitlement_ref))
            or (b.activation_ref is not None and type(b.activation_ref) is not str)):
        return 'WORKITEM_SCOPE_BINDING_LINK_HOLD'
    return None


def inspect_workitem_readback(draft: WorkItemRequestDraft,
                              expected: WorkItemReadbackPin | None,
                              observed: WorkItemReadbackPin | None,
                              rows: tuple[WorkItemRoleReadback, ...], *,
                              outcome_unknown: bool) -> ReadbackReview:
    """Compare a synthetic creation image and six proposed role observations.

    Both pins are review inputs, never authenticated Project, WorkTypeVersion,
    HUMAN permission or independently verified COMMIT evidence. No digest is
    generated, no ID allocated, no retry or read permission granted. An exact
    match is still HOLD and returns no request identity or durable receipt.
    """
    if type(outcome_unknown) is not bool or outcome_unknown:
        return ReadbackReview('WORKITEM_UNKNOWN_RECONCILIATION_HOLD')
    if not inspect_workitem_request(draft).structural_match:
        return ReadbackReview('WORKITEM_DRAFT_HOLD')
    if not _valid_workitem_pin(expected) or not _valid_workitem_pin(observed):
        return ReadbackReview('WORKITEM_READBACK_REFERENCE_HOLD')
    shape = _authority_shape_reason(expected.authorities)
    if shape is not None:
        return ReadbackReview(shape)
    if (_authority_shape_reason(observed.authorities) is not None
            or expected.draft != draft or observed != expected):
        return ReadbackReview('WORKITEM_READBACK_PIN_MISMATCH_HOLD')
    # A publication-bound draft must carry the same content pin through every
    # readback entry point, even when all six caller observations agree.
    if (draft.worktype_content_digest is not None
            and expected.worktype_digest != draft.worktype_content_digest):
        return ReadbackReview('WORKITEM_PUBLICATION_DIGEST_MISMATCH_HOLD')
    if type(rows) is not tuple or len(rows) > len(BASE_ROLES):
        return ReadbackReview('WORKITEM_ROLE_SET_HOLD')
    seen, record_ids, event_refs = set(), set(), {}
    for row in rows:
        if (type(row) is not WorkItemRoleReadback or type(row.role) is not str
                or row.role not in BASE_ROLES or type(row.record_id) is not str or not token(row.record_id)
                or row.dispatchable is not False):
            return ReadbackReview('WORKITEM_ROLE_ENVELOPE_HOLD')
        if row.role in seen or row.record_id in record_ids:
            return ReadbackReview('WORKITEM_DUPLICATE_ROLE_HOLD')
        if (not _valid_workitem_pin(row.pin)
                or _authority_shape_reason(row.pin.authorities) is not None
                or row.pin != expected):
            return ReadbackReview('WORKITEM_ROLE_PIN_MISMATCH_HOLD')
        if row.role == 'HEAD' and row.record_id != expected.request_id:
            return ReadbackReview('WORKITEM_HEAD_REFERENCE_HOLD')
        if row.role in ('EVENT', 'OUTBOX'):
            if type(row.event_ref) is not str or not token(row.event_ref):
                return ReadbackReview('WORKITEM_EVENT_REFERENCE_HOLD')
            event_refs[row.role] = row.event_ref
        elif row.event_ref is not None:
            return ReadbackReview('WORKITEM_EVENT_REFERENCE_HOLD')
        seen.add(row.role)
        record_ids.add(row.record_id)
    if seen != BASE_ROLES:
        return ReadbackReview('WORKITEM_ROLE_SET_HOLD')
    if event_refs['EVENT'] != event_refs['OUTBOX']:
        return ReadbackReview('WORKITEM_EVENT_OUTBOX_LINK_HOLD')
    # Optional authority observations may be absent, but never contradictory.
    if expected.authorities is not None:
        links = _inspect_workitem_authority_links(draft, expected)
        if not links.structural_match:
            return links
    return ReadbackReview('D0_WORKITEM_READBACK_MATCH_AUTHORITY_UNPROVEN', True)


def inspect_workitem_authority_readback(draft: WorkItemRequestDraft,
                                        expected: WorkItemReadbackPin | None,
                                        observed: WorkItemReadbackPin | None,
                                        rows: tuple[WorkItemRoleReadback, ...], *,
                                        outcome_unknown: bool) -> ReadbackReview:
    """Join all six roles to the proposed immutable Project/catalog/binding keys.

    A1 design review only: reference equality is not source authentication,
    current publication/entitlement, G8, read permission, durable dedup or COMMIT.
    Historical pins must never substitute for a fresh server-owned policy check.
    """
    base = inspect_workitem_readback(draft, expected, observed, rows,
                                     outcome_unknown=outcome_unknown)
    if not base.structural_match:
        return base
    if expected.authorities is None:
        return ReadbackReview('WORKITEM_AUTHORITY_REFERENCE_HOLD')
    return ReadbackReview('D0_WORKITEM_AUTHORITY_LINKS_MATCH_HOLD', True)


def _inspect_workitem_authority_links(draft: WorkItemRequestDraft,
                                      expected: WorkItemReadbackPin) -> ReadbackReview:
    """Validate supplied links once; no authentication or physical proof."""
    refs = expected.authorities
    if (type(refs) is not WorkItemAuthorityPins
            or type(refs.project) is not ProjectRevisionPin
            or type(refs.worktype) is not WorkTypeVersionPin
            or type(refs.binding) is not WorkTypeScopeBindingPin):
        return ReadbackReview('WORKITEM_AUTHORITY_REFERENCE_HOLD')
    p, v, b = refs.project, refs.worktype, refs.binding
    s = draft.scope
    scope = (s.tenant_id, s.company_id, s.environment_id)
    if (type(p.scope) is not tuple or p.scope != scope
            or (p.project_ref, p.revision, p.workowner_ref) !=
               (s.project_ref, draft.project_revision, draft.workowner_ref)
            or not digest_ok(p.revision_digest)):
        return ReadbackReview('WORKITEM_PROJECT_REVISION_LINK_HOLD')
    if draft.worktype_content_digest is not None and (
            v.content_digest != draft.worktype_content_digest
            or v.provenance_digest != draft.worktype_provenance_digest):
        return ReadbackReview('WORKITEM_PUBLICATION_DIGEST_MISMATCH_HOLD')
    if ((v.worktype_id, v.version, v.content_digest, v.publish_ref) !=
            (draft.worktype, draft.worktype_version, expected.worktype_digest, expected.publish_ref)
            or not digest_ok(v.provenance_digest)):
        return ReadbackReview('WORKITEM_CATALOG_VERSION_LINK_HOLD')
    if (type(b.scope) is not tuple or b.scope != scope
            or (b.worktype_id, b.version, b.content_digest, b.publish_ref) !=
               (v.worktype_id, v.version, v.content_digest, v.publish_ref)
            or b.entitlement_ref != expected.entitlement_ref
            or not token(b.revision) or not digest_ok(b.binding_digest)
            or (b.activation_ref is not None and not token(b.activation_ref))):
        return ReadbackReview('WORKITEM_SCOPE_BINDING_LINK_HOLD')
    return ReadbackReview('D0_WORKITEM_AUTHORITY_LINKS_MATCH_HOLD', True)
