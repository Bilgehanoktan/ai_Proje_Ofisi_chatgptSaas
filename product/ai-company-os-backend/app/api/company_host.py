"""Bind a server-owned project plan to the T02/T03 command boundary."""
from dataclasses import dataclass
import hashlib
import json

from fastapi import FastAPI
from app.api.company_session import CompanyPolicy
from app.core.transaction.postgres_t03_workitem_store import T03WorkItemPersistCommand


def digest(*values):
    return "sha256:" + hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class PublishedPlan:
    project_revision_no: int
    project_revision_ref: str
    worktype_id: str
    worktype_version: str
    binding_revision: str
    publish_ref: str
    entitlement_ref: str
    plan_ref: str
    plan_revision: str
    workowner_ref: str
    policy_epoch: int
    witness_epoch: int

    def __call__(self, ctx, request_digest, _payload):
        # Client fields cannot set identity, plan, fence or entitlement.
        anchor = digest(ctx.scope.tenant_id, ctx.scope.company_id, ctx.scope.environment_id,
                        ctx.project_id, ctx.principal_id, self.plan_revision, request_digest)
        suffix = anchor[7:39]
        return T03WorkItemPersistCommand(
            **vars(self), scope=ctx.scope, project_id=ctx.project_id, workitem_id="wi-" + suffix,
            issuer_ref=ctx.issuer_ref, authz_revision=ctx.authz_revision,
            creation_anchor=anchor, request_digest=request_digest, idempotency_key="idem-" + suffix,
            requester_principal_id=ctx.principal_id, iam_session_id=ctx.session_id,
            org_membership_digest=ctx.org_membership_digest, event_id="event-" + suffix,
            event_type="WORKITEM_CREATED_HOLD", payload_digest=request_digest,
            fence_digest=digest(ctx.session_id, ctx.authz_revision, ctx.org_membership_digest,
                                self.binding_revision, self.policy_epoch, self.witness_epoch),
            tx_id="tx-" + suffix, audit_digest=digest(anchor, ctx.principal_id, ctx.authz_revision))


def create_company_app(policy: CompanyPolicy):
    from app.api.ceo_command_router import router as ceo
    from app.api.multi_floor_office_router import router as office

    if not isinstance(policy, CompanyPolicy) or not isinstance(policy.bind_workitem, PublishedPlan):
        raise ValueError("SERVER_PLAN_REQUIRED")
    app = FastAPI()
    app.state.company_policy = policy
    app.include_router(ceo)
    app.include_router(office)
    return app
