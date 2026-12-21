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
    from time import monotonic
    app.state.company_metrics = TelemetryAndAlertHub()

    @app.middleware("http")
    async def collect(request, call_next):
        start = monotonic()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            # Only category, latency and status. Do not retain bodies or URL parameters.
            hub = app.state.company_metrics
            hub.record(service="company", level="ERROR" if status >= 500 else "INFO",
                       message=str(status), latency_ms=int(1000*(monotonic()-start)))
            del hub.events[:-1000]
            del hub.alerts[:-100]
    app.include_router(ceo)
    app.include_router(office)
    if policy.tenant_connect is not None:
        from app.api.saas_self_serve_router import router as accounts
        app.state.tenant_connect = policy.tenant_connect
        app.include_router(accounts)
    return app


class TelemetryAndAlertHub:
    """Phase 31 centralized structured telemetry, log collector, and threshold alerting."""

    def __init__(self, *, error_rate_threshold: float = 0.05) -> None:
        self.error_rate_threshold = float(error_rate_threshold)
        self.events: list[dict] = []
        self.alerts: list[dict] = []

    def record(self, *, service: str, level: str, message: str, latency_ms: int = 0) -> dict:
        entry = {"service": service, "level": level.upper(), "message": message, "latency_ms": int(latency_ms)}
        self.events.append(entry)
        total = len(self.events)
        errors = sum(1 for e in self.events if e["level"] in ("ERROR", "CRITICAL"))
        if level.upper() in ("ERROR", "CRITICAL") and (errors / max(1, total)) >= self.error_rate_threshold:
            self.alerts.append({"severity": "HIGH", "service": service, "reason": "ERROR_RATE_THRESHOLD_EXCEEDED", "error_ratio": round(errors / total, 4)})
        return entry


class ProductionSecretVault:
    """Phase 31 fail-closed secret storage returning only key references/digests (never plaintext)."""

    def __init__(self) -> None:
        self._secrets: dict[str, str] = {}

    def put_secret(self, *, key_id: str, secret_value: str) -> dict:
        if not key_id or not secret_value or len(secret_value) < 16:
            raise ValueError("SECRET_POLICY_VIOLATION")
        self._secrets[key_id] = "sha256:" + hashlib.sha256(secret_value.encode("utf-8")).hexdigest()
        return {"key_id": key_id, "digest": self._secrets[key_id], "stored": True}

    def verify_secret(self, *, key_id: str, candidate: str) -> bool:
        expected = self._secrets.get(key_id)
        if not expected:
            return False
        return expected == ("sha256:" + hashlib.sha256(candidate.encode("utf-8")).hexdigest())


class BackupAndDRManager:
    """Phase 31 automated backup, independent SHA-256 integrity verification, and DR restore."""

    def create_backup(self, *, backup_id: str, state_json: str) -> dict:
        payload_digest = "sha256:" + hashlib.sha256(state_json.encode("utf-8")).hexdigest()
        return {"backup_id": backup_id, "bytes": len(state_json.encode("utf-8")), "sha256": payload_digest, "payload": state_json}

    def verify_integrity(self, backup: dict) -> bool:
        calc = "sha256:" + hashlib.sha256(backup["payload"].encode("utf-8")).hexdigest()
        return calc == backup["sha256"] and len(backup["payload"].encode("utf-8")) == backup["bytes"]

    def restore_dr(self, backup: dict) -> dict:
        if not self.verify_integrity(backup):
            raise ValueError("DR_BACKUP_INTEGRITY_MISMATCH")
        return {"restored": True, "backup_id": backup["backup_id"], "state": json.loads(backup["payload"])}
