"""E10-08..E10-17: Platform Operations, Subscription/Quota, Billing Ledger, WorkType Registry, Connectors, Observability, DR, Readiness, Governed Team/Project & Learning Store.

All tables live under `platform_ops_candidate` with `tenant_id` for PostgreSQL ENABLE+FORCE RLS.
Fail-closed boundaries preserved: charge_allowed=False, egress_allowed=False, prod_restore_allowed=False,
prod_deploy_allowed=False, auto_mutate_policy=False.
"""
from __future__ import annotations

from datetime import date
import hashlib
import json
import re
from typing import Any

from app.core.transaction.postgres_t03_workitem_store import (
    T03Scope,
    T03StoreConflictError,
    T03StoreError,
    verify_t03_rls_context,
)

E10_PLATFORM_OPS_DDL = """
CREATE SCHEMA IF NOT EXISTS platform_ops_candidate;

CREATE TABLE IF NOT EXISTS platform_ops_candidate.subscriptions (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    subscription_id TEXT NOT NULL,
    tier TEXT NOT NULL CHECK (tier IN ('D0_SANDBOX', 'PILOT', 'ENTERPRISE')),
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'SUSPENDED', 'HOLD')),
    max_projects INTEGER NOT NULL CHECK (max_projects >= 1),
    max_monthly_micro_usd BIGINT NOT NULL CHECK (max_monthly_micro_usd >= 0),
    quota_period_start DATE,
    monthly_consumed_micro_usd BIGINT,
    CHECK ((quota_period_start IS NULL AND monthly_consumed_micro_usd IS NULL)
        OR (quota_period_start IS NOT NULL AND monthly_consumed_micro_usd IS NOT NULL
            AND EXTRACT(DAY FROM quota_period_start) = 1
            AND monthly_consumed_micro_usd BETWEEN 0 AND max_monthly_micro_usd)),
    PRIMARY KEY (tenant_id, company_id, environment_id, subscription_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.quota_period_history (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    subscription_id TEXT NOT NULL,
    quota_period_start DATE NOT NULL CHECK (EXTRACT(DAY FROM quota_period_start) = 1),
    cap_micro_usd BIGINT NOT NULL CHECK (cap_micro_usd >= 0),
    consumed_micro_usd BIGINT NOT NULL CHECK (consumed_micro_usd BETWEEN 0 AND cap_micro_usd),
    PRIMARY KEY (tenant_id, company_id, environment_id, subscription_id, quota_period_start),
    FOREIGN KEY (tenant_id, company_id, environment_id, subscription_id)
        REFERENCES platform_ops_candidate.subscriptions (tenant_id, company_id, environment_id, subscription_id)
);
CREATE TABLE IF NOT EXISTS platform_ops_candidate.quota_consumption_receipts (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL CHECK (length(idempotency_key) BETWEEN 1 AND 256),
    subscription_id TEXT NOT NULL,
    request_digest TEXT NOT NULL CHECK (request_digest ~ '^sha256:[a-f0-9]{64}
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    template_id TEXT NOT NULL,
    template_name TEXT NOT NULL,
    default_worktypes_json TEXT NOT NULL,
    quota_cap_micro_usd BIGINT NOT NULL CHECK (quota_cap_micro_usd >= 0),
    PRIMARY KEY (tenant_id, company_id, environment_id, template_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.billing_ledger (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    entry_id TEXT NOT NULL,
    workitem_id TEXT NOT NULL,
    measured_micro_usd BIGINT NOT NULL CHECK (measured_micro_usd >= 0),
    currency TEXT NOT NULL CHECK (currency = 'USD'),
    provenance_digest TEXT NOT NULL,
    charge_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (charge_allowed = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, entry_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.worktype_catalog (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    worktype_id TEXT NOT NULL,
    version TEXT NOT NULL,
    module_ref TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE_D0', 'QUARANTINED', 'HOLD')),
    PRIMARY KEY (tenant_id, company_id, environment_id, worktype_id, version)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.external_connectors (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    connector_id TEXT NOT NULL,
    connector_kind TEXT NOT NULL,
    endpoint_digest TEXT NOT NULL,
    egress_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (egress_allowed = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, connector_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.observability_events (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    component TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value BIGINT NOT NULL,
    recorded_at_epoch BIGINT NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, event_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.backup_manifests (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    backup_id TEXT NOT NULL,
    snapshot_sha256 TEXT NOT NULL,
    table_count INTEGER NOT NULL CHECK (table_count >= 1),
    verified_at_epoch BIGINT NOT NULL,
    prod_restore_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (prod_restore_allowed = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, backup_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.readiness_probes (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    probe_id TEXT NOT NULL,
    target_rps INTEGER NOT NULL CHECK (target_rps >= 1),
    p95_ms INTEGER NOT NULL CHECK (p95_ms >= 0),
    status TEXT NOT NULL CHECK (status IN ('PASS_D0', 'HOLD')),
    prod_deploy_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (prod_deploy_allowed = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, probe_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.governed_provisions (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    provision_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    unit_id TEXT NOT NULL,
    approved_by_principal_id TEXT NOT NULL,
    created_at_epoch BIGINT NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, provision_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.learning_feedback (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    feedback_id TEXT NOT NULL,
    workitem_id TEXT NOT NULL,
    kpi_name TEXT NOT NULL,
    score_bps INTEGER NOT NULL CHECK (score_bps BETWEEN 0 AND 10000),
    recommendation TEXT NOT NULL,
    auto_mutate_policy BOOLEAN NOT NULL DEFAULT FALSE CHECK (auto_mutate_policy = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, feedback_id)
);
"""


def _sha256_obj(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _require_quota_transaction(cur: Any) -> None:
    if getattr(getattr(cur, "connection", None), "autocommit", None) is not False:
        raise T03StoreError("E10_09_TRANSACTION_REQUIRED")


def _locked_monthly_quota(cur: Any, key: tuple[str, str, str, str]) -> tuple[int, str, date, int, date, int]:
    """Lock the subscription, preserving the old period until a successful write."""
    cur.execute(
        "SELECT max_monthly_micro_usd, status, quota_period_start, monthly_consumed_micro_usd "
        "FROM platform_ops_candidate.subscriptions "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND subscription_id = %s FOR UPDATE",
        key,
    )
    row = cur.fetchone()
    if type(row) is not tuple or len(row) != 4:
        raise T03StoreConflictError("E10_09_ACTIVE_SUBSCRIPTION_REQUIRED")
    cap, status, stored_period, consumed = row
    if stored_period is None or consumed is None:
        raise T03StoreConflictError("E10_09_LEGACY_QUOTA_RECONCILIATION_HOLD")
    if (type(cap) is not int or type(consumed) is not int or not 0 <= consumed <= cap <= 2**63 - 1
            or type(stored_period) is not date or stored_period.day != 1
            or status not in ("ACTIVE", "SUSPENDED", "HOLD")):
        raise T03StoreConflictError("E10_09_STORED_QUOTA_INVALID")
    cur.execute("SELECT date_trunc('month', clock_timestamp() AT TIME ZONE 'UTC')::date")
    clock_row = cur.fetchone()
    if (type(clock_row) is not tuple or len(clock_row) != 1 or type(clock_row[0]) is not date
            or clock_row[0].day != 1):
        raise T03StoreConflictError("E10_09_SERVER_PERIOD_HOLD")
    period = clock_row[0]
    if period < stored_period:
        raise T03StoreConflictError("E10_09_SERVER_PERIOD_REGRESSION_HOLD")
    return cap, status, period, consumed if period == stored_period else 0, stored_period, consumed


def _archive_quota_period(cur: Any, key: tuple[str, str, str, str], cap: int,
                          period: date, stored_period: date, stored_consumed: int) -> None:
    if period == stored_period:
        return
    cur.execute(
        "INSERT INTO platform_ops_candidate.quota_period_history "
        "(tenant_id, company_id, environment_id, subscription_id, quota_period_start, cap_micro_usd, consumed_micro_usd) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING quota_period_start",
        (*key, stored_period, cap, stored_consumed),
    )
    if cur.fetchone() != (stored_period,):
        raise T03StoreConflictError("E10_09_PERIOD_HISTORY_CONFLICT")


def _quota_receipt(cur: Any, key: tuple[str, str, str, str], idempotency_key: str,
                   request_digest: str, delta: int) -> dict[str, Any] | None:
    cur.execute(
        "SELECT subscription_id, request_digest, delta_micro_usd, quota_period_start, cap_micro_usd, consumed_micro_usd "
        "FROM platform_ops_candidate.quota_consumption_receipts "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND idempotency_key = %s",
        (*key[:3], idempotency_key),
    )
    row = cur.fetchone()
    if row is None:
        return None
    if (type(row) is not tuple or len(row) != 6 or row[:3] != (key[3], request_digest, delta)):
        raise T03StoreConflictError("E10_09_IDEMPOTENCY_CONFLICT")
    period, cap, consumed = row[3:]
    if (type(period) is not date or period.day != 1 or type(cap) is not int or type(consumed) is not int
            or not 0 <= delta <= consumed <= cap <= 2**63 - 1):
        raise T03StoreConflictError("E10_09_RECEIPT_INVALID")
    return {"subscription_id": key[3], "consumed_micro_usd": delta, "max_monthly_micro_usd": cap,
            "quota_period_start": period.isoformat(), "monthly_consumed_micro_usd": consumed,
            "remaining_micro_usd": cap - consumed, "idempotency_key": idempotency_key, "replayed": True}


def upsert_subscription(
    cur: Any,
    *,
    scope: T03Scope,
    subscription_id: str,
    tier: str,
    max_projects: int,
    max_monthly_micro_usd: int,
    status: str = "ACTIVE",
) -> dict[str, Any]:
    """E10-08/09: Update cap without resetting active usage; archive closed periods."""
    verify_t03_rls_context(cur)
    _require_quota_transaction(cur)
    if type(subscription_id) is not str or not subscription_id.strip():
        raise T03StoreError("E10_09_SUBSCRIPTION_ID_INVALID")
    if tier not in ("D0_SANDBOX", "PILOT", "ENTERPRISE") or status not in ("ACTIVE", "SUSPENDED", "HOLD"):
        raise T03StoreError("E10_08_SUBSCRIPTION_INVALID")
    if (type(max_projects) is not int or not 1 <= max_projects <= 2**31 - 1
            or type(max_monthly_micro_usd) is not int or not 0 <= max_monthly_micro_usd <= 2**63 - 1):
        raise T03StoreError("E10_08_QUOTA_INVALID")
    key = (scope.tenant_id, scope.company_id, scope.environment_id, subscription_id)
    cur.execute(
        "INSERT INTO platform_ops_candidate.subscriptions "
        "(tenant_id, company_id, environment_id, subscription_id, tier, status, max_projects, max_monthly_micro_usd, "
        "quota_period_start, monthly_consumed_micro_usd) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, date_trunc('month', clock_timestamp() AT TIME ZONE 'UTC')::date, 0) "
        "ON CONFLICT (tenant_id, company_id, environment_id, subscription_id) DO NOTHING",
        (*key, tier, status, max_projects, max_monthly_micro_usd),
    )
    cap, _, period, consumed, old_period, old_consumed = _locked_monthly_quota(cur, key)
    if max_monthly_micro_usd < consumed:
        raise T03StoreConflictError("E10_09_CAP_BELOW_CONSUMED")
    _archive_quota_period(cur, key, cap, period, old_period, old_consumed)
    cur.execute(
        "UPDATE platform_ops_candidate.subscriptions "
        "SET tier = %s, status = %s, max_projects = %s, max_monthly_micro_usd = %s, "
        "quota_period_start = %s, monthly_consumed_micro_usd = %s "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND subscription_id = %s "
        "RETURNING monthly_consumed_micro_usd",
        (tier, status, max_projects, max_monthly_micro_usd, period, consumed, *key),
    )
    if cur.fetchone() != (consumed,):
        raise T03StoreConflictError("E10_09_QUOTA_WRITE_HOLD")
    return {"subscription_id": subscription_id, "tier": tier, "status": status, "max_projects": max_projects,
            "max_monthly_micro_usd": max_monthly_micro_usd, "quota_period_start": period.isoformat(),
            "monthly_consumed_micro_usd": consumed, "remaining_micro_usd": max_monthly_micro_usd - consumed}


def register_company_template(
    cur: Any,
    *,
    scope: T03Scope,
    template_id: str,
    template_name: str,
    default_worktypes: list[str],
    quota_cap_micro_usd: int,
) -> dict[str, Any]:
    """E10-09: Register company template and quota cap."""
    verify_t03_rls_context(cur)
    if (type(default_worktypes) is not list or not default_worktypes
            or any(type(w) is not str or not w.strip() for w in default_worktypes)
            or type(quota_cap_micro_usd) is not int or not 0 <= quota_cap_micro_usd <= 2**63 - 1):
        raise T03StoreError("E10_09_TEMPLATE_INVALID")
    cur.execute(
        "INSERT INTO platform_ops_candidate.company_templates "
        "(tenant_id, company_id, environment_id, template_id, template_name, default_worktypes_json, quota_cap_micro_usd) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, company_id, environment_id, template_id) "
        "DO UPDATE SET template_name = EXCLUDED.template_name, default_worktypes_json = EXCLUDED.default_worktypes_json, quota_cap_micro_usd = EXCLUDED.quota_cap_micro_usd",
        (scope.tenant_id, scope.company_id, scope.environment_id, template_id, template_name, json.dumps(sorted(set(default_worktypes))), quota_cap_micro_usd),
    )
    return {"template_id": template_id, "template_name": template_name, "default_worktypes": sorted(set(default_worktypes)), "quota_cap_micro_usd": quota_cap_micro_usd}


def record_billing_entry_d0(
    cur: Any,
    *,
    scope: T03Scope,
    entry_id: str,
    workitem_id: str,
    measured_micro_usd: int,
    provenance_digest: str,
) -> dict[str, Any]:
    """E10-10: Record server-measured billing entry (charge_allowed=False; external invoicing HOLD)."""
    verify_t03_rls_context(cur)
    if measured_micro_usd < 0 or not provenance_digest.startswith("sha256:"):
        raise T03StoreError("E10_10_BILLING_INVALID")
    cur.execute(
        "INSERT INTO platform_ops_candidate.billing_ledger "
        "(tenant_id, company_id, environment_id, entry_id, workitem_id, measured_micro_usd, currency, provenance_digest, charge_allowed) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'USD', %s, FALSE)",
        (scope.tenant_id, scope.company_id, scope.environment_id, entry_id, workitem_id, measured_micro_usd, provenance_digest),
    )
    return {"entry_id": entry_id, "workitem_id": workitem_id, "measured_micro_usd": measured_micro_usd, "currency": "USD", "charge_allowed": False}


def register_worktype_module(
    cur: Any,
    *,
    scope: T03Scope,
    worktype_id: str,
    version: str,
    module_ref: str,
    status: str = "ACTIVE_D0",
) -> dict[str, Any]:
    """E10-11: Register additional WorkType modules (RESEARCH, EXCEL_XW1, OBLIGATION)."""
    verify_t03_rls_context(cur)
    if status not in ("ACTIVE_D0", "QUARANTINED", "HOLD"):
        raise T03StoreError("E10_11_WORKTYPE_STATUS_INVALID")
    cur.execute(
        "INSERT INTO platform_ops_candidate.worktype_catalog "
        "(tenant_id, company_id, environment_id, worktype_id, version, module_ref, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, company_id, environment_id, worktype_id, version) "
        "DO UPDATE SET module_ref = EXCLUDED.module_ref, status = EXCLUDED.status",
        (scope.tenant_id, scope.company_id, scope.environment_id, worktype_id, version, module_ref, status),
    )
    return {"worktype_id": worktype_id, "version": version, "module_ref": module_ref, "status": status}


def register_external_connector_hold(
    cur: Any,
    *,
    scope: T03Scope,
    connector_id: str,
    connector_kind: str,
    endpoint_ref: str,
) -> dict[str, Any]:
    """E10-12: Register external connector metadata fail-closed (egress_allowed=False)."""
    verify_t03_rls_context(cur)
    digest = _sha256_obj(["connector", connector_id, connector_kind, endpoint_ref])
    cur.execute(
        "INSERT INTO platform_ops_candidate.external_connectors "
        "(tenant_id, company_id, environment_id, connector_id, connector_kind, endpoint_digest, egress_allowed) "
        "VALUES (%s, %s, %s, %s, %s, %s, FALSE) "
        "ON CONFLICT (tenant_id, company_id, environment_id, connector_id) "
        "DO UPDATE SET connector_kind = EXCLUDED.connector_kind, endpoint_digest = EXCLUDED.endpoint_digest",
        (scope.tenant_id, scope.company_id, scope.environment_id, connector_id, connector_kind, digest),
    )
    return {"connector_id": connector_id, "connector_kind": connector_kind, "endpoint_digest": digest, "egress_allowed": False}


def record_observability_metric(
    cur: Any,
    *,
    scope: T03Scope,
    event_id: str,
    component: str,
    metric_name: str,
    metric_value: int,
    recorded_at_epoch: int,
) -> dict[str, Any]:
    """E10-13: Record structured observability metric under RLS."""
    verify_t03_rls_context(cur)
    cur.execute(
        "INSERT INTO platform_ops_candidate.observability_events "
        "(tenant_id, company_id, environment_id, event_id, component, metric_name, metric_value, recorded_at_epoch) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (scope.tenant_id, scope.company_id, scope.environment_id, event_id, component, metric_name, metric_value, recorded_at_epoch),
    )
    return {"event_id": event_id, "component": component, "metric_name": metric_name, "metric_value": metric_value}


def record_backup_dr_manifest(
    cur: Any,
    *,
    scope: T03Scope,
    backup_id: str,
    table_count: int,
    verified_at_epoch: int,
    snapshot_bytes: bytes | None = None,
) -> dict[str, Any]:
    """E10-14: Record metadata or a server-supplied artifact byte digest; not restore proof."""
    verify_t03_rls_context(cur)
    if type(table_count) is not int or not 1 <= table_count <= 2**31 - 1:
        raise T03StoreError("E10_14_TABLE_COUNT_INVALID")
    if type(verified_at_epoch) is not int or not 0 <= verified_at_epoch <= 2**63 - 1:
        raise T03StoreError("E10_14_EPOCH_INVALID")
    metadata_sha = _sha256_obj(["backup", scope.tenant_id, backup_id, table_count, verified_at_epoch])
    snap_sha = metadata_sha
    if snapshot_bytes is not None:
        if type(snapshot_bytes) is not bytes or not snapshot_bytes:
            raise T03StoreError("E10_14_BACKUP_BYTES_INVALID")
        snap_sha = "sha256:" + hashlib.sha256(snapshot_bytes).hexdigest()
        if snap_sha == metadata_sha:
            raise T03StoreConflictError("E10_14_METADATA_NOT_BACKUP_BYTES")
    cur.execute(
        "INSERT INTO platform_ops_candidate.backup_manifests "
        "(tenant_id, company_id, environment_id, backup_id, snapshot_sha256, table_count, verified_at_epoch, prod_restore_allowed) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, FALSE)",
        (scope.tenant_id, scope.company_id, scope.environment_id, backup_id, snap_sha, table_count, verified_at_epoch),
    )
    return {"backup_id": backup_id, "snapshot_sha256": snap_sha, "table_count": table_count,
            "artifact_digest_recorded": snapshot_bytes is not None, "restore_verified": False,
            "prod_restore_allowed": False}


def record_readiness_probe(
    cur: Any,
    *,
    scope: T03Scope,
    probe_id: str,
    target_rps: int,
    p95_ms: int,
) -> dict[str, Any]:
    """E10-15: Record D0 load/readiness probe (prod_deploy_allowed=False)."""
    verify_t03_rls_context(cur)
    status = "PASS_D0" if p95_ms <= 500 else "HOLD"
    cur.execute(
        "INSERT INTO platform_ops_candidate.readiness_probes "
        "(tenant_id, company_id, environment_id, probe_id, target_rps, p95_ms, status, prod_deploy_allowed) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, FALSE)",
        (scope.tenant_id, scope.company_id, scope.environment_id, probe_id, target_rps, p95_ms, status),
    )
    return {"probe_id": probe_id, "target_rps": target_rps, "p95_ms": p95_ms, "status": status, "prod_deploy_allowed": False}


def record_governed_team_project_provision(
    cur: Any,
    *,
    scope: T03Scope,
    provision_id: str,
    project_id: str,
    unit_id: str,
    approved_by_principal_id: str,
    created_at_epoch: int,
) -> dict[str, Any]:
    """E10-16: Record T02-governed team/project provisioning audit record enforcing subscription max_projects."""
    verify_t03_rls_context(cur)
    cur.execute(
        "SELECT max_projects, status FROM platform_ops_candidate.subscriptions "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s ORDER BY subscription_id LIMIT 1",
        (scope.tenant_id, scope.company_id, scope.environment_id),
    )
    sub = cur.fetchone()
    if sub is None or sub[1] != "ACTIVE":
        raise T03StoreConflictError("E10_16_ACTIVE_SUBSCRIPTION_REQUIRED")
    max_projects = int(sub[0])
    cur.execute(
        "SELECT COUNT(DISTINCT project_id) FROM platform_ops_candidate.governed_provisions "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id),
    )
    existing = int(cur.fetchone()[0])
    if existing >= max_projects:
        raise T03StoreConflictError("E10_16_PROJECT_QUOTA_EXCEEDED")
    cur.execute(
        "INSERT INTO platform_ops_candidate.governed_provisions "
        "(tenant_id, company_id, environment_id, provision_id, project_id, unit_id, approved_by_principal_id, created_at_epoch) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (scope.tenant_id, scope.company_id, scope.environment_id, provision_id, project_id, unit_id, approved_by_principal_id, created_at_epoch),
    )
    return {"provision_id": provision_id, "project_id": project_id, "unit_id": unit_id, "approved_by": approved_by_principal_id}


def consume_monthly_quota_atomic(
    cur: Any,
    *,
    scope: T03Scope,
    subscription_id: str,
    delta_micro_usd: int,
    idempotency_key: str | None = None,
    provenance_digest: str | None = None,
) -> dict[str, Any]:
    """E10-09 D0 only: durable replay receipt in the same caller-owned transaction.

    A receipt is historical, not a current balance or a real T1 grant. On ANY
    exception the caller must roll back; unknown COMMIT requires trusted readback.
    """
    verify_t03_rls_context(cur)
    _require_quota_transaction(cur)
    if type(delta_micro_usd) is not int or not 0 <= delta_micro_usd <= 2**63 - 1:
        raise T03StoreError("E10_09_QUOTA_DELTA_INVALID")
    if type(subscription_id) is not str or not subscription_id.strip():
        raise T03StoreError("E10_09_SUBSCRIPTION_ID_INVALID")
    if type(idempotency_key) is not str or not idempotency_key.strip() or len(idempotency_key) > 256:
        raise T03StoreError("E10_09_IDEMPOTENCY_KEY_REQUIRED")
    if type(provenance_digest) is not str or not re.fullmatch(r"sha256:[a-f0-9]{64}", provenance_digest):
        raise T03StoreError("E10_09_PROVENANCE_REQUIRED")
    key = (scope.tenant_id, scope.company_id, scope.environment_id, subscription_id)
    digest = _sha256_obj(["E10_09_D0_V1", *key, idempotency_key, delta_micro_usd, provenance_digest])
    # Same-subscription writers serialize; check the receipt only after acquiring
    # that lock. Across subscriptions the scoped receipt PK is the final fence.
    cap, status, period, consumed, old_period, old_consumed = _locked_monthly_quota(cur, key)
    prior = _quota_receipt(cur, key, idempotency_key, digest, delta_micro_usd)
    if prior is not None:
        return prior
    if status != "ACTIVE":
        raise T03StoreConflictError("E10_09_ACTIVE_SUBSCRIPTION_REQUIRED")
    if delta_micro_usd > cap - consumed:
        raise T03StoreConflictError("E10_09_MONTHLY_QUOTA_EXCEEDED")
    new_consumed = consumed + delta_micro_usd
    cur.execute(
        "INSERT INTO platform_ops_candidate.quota_consumption_receipts "
        "(tenant_id, company_id, environment_id, idempotency_key, subscription_id, request_digest, delta_micro_usd, "
        "quota_period_start, cap_micro_usd, consumed_micro_usd) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING idempotency_key",
        (*key[:3], idempotency_key, subscription_id, digest, delta_micro_usd, period, cap, new_consumed),
    )
    if cur.fetchone() != (idempotency_key,):
        raise T03StoreConflictError("E10_09_IDEMPOTENCY_CONFLICT")
    _archive_quota_period(cur, key, cap, period, old_period, old_consumed)
    cur.execute(
        "UPDATE platform_ops_candidate.subscriptions SET quota_period_start = %s, monthly_consumed_micro_usd = %s "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND subscription_id = %s "
        "RETURNING monthly_consumed_micro_usd",
        (period, new_consumed, *key),
    )
    if cur.fetchone() != (new_consumed,):
        raise T03StoreConflictError("E10_09_QUOTA_WRITE_HOLD")
    return {"subscription_id": subscription_id, "consumed_micro_usd": delta_micro_usd,
            "max_monthly_micro_usd": cap, "quota_period_start": period.isoformat(),
            "monthly_consumed_micro_usd": new_consumed, "remaining_micro_usd": cap - new_consumed,
            "idempotency_key": idempotency_key, "replayed": False}


def verify_backup_restore_precheck(
    cur: Any,
    *,
    scope: T03Scope,
    backup_id: str,
    expected_snapshot_sha256: str,
    snapshot_bytes: bytes | None = None,
) -> dict[str, Any]:
    """E10-14: Compare metadata or exact artifact bytes; physical restore remains HOLD."""
    verify_t03_rls_context(cur)
    if type(expected_snapshot_sha256) is not str or not re.fullmatch(r"sha256:[a-f0-9]{64}", expected_snapshot_sha256):
        raise T03StoreError("E10_14_BACKUP_SHA256_INVALID")
    cur.execute(
        "SELECT snapshot_sha256, table_count, verified_at_epoch FROM platform_ops_candidate.backup_manifests "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND backup_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, backup_id),
    )
    row = cur.fetchone()
    if row is None:
        raise T03StoreError("E10_14_BACKUP_NOT_FOUND")
    if row[0] != expected_snapshot_sha256:
        raise T03StoreConflictError("E10_14_BACKUP_SHA256_MISMATCH")
    metadata_sha = _sha256_obj(["backup", scope.tenant_id, backup_id, int(row[1]), int(row[2])])
    metadata_only = row[0] == metadata_sha
    if metadata_only:
        if snapshot_bytes is not None:
            raise T03StoreConflictError("E10_14_METADATA_NOT_BACKUP_BYTES")
    else:
        if type(snapshot_bytes) is not bytes or not snapshot_bytes:
            raise T03StoreError("E10_14_BACKUP_BYTES_REQUIRED")
        if "sha256:" + hashlib.sha256(snapshot_bytes).hexdigest() != row[0]:
            raise T03StoreConflictError("E10_14_BACKUP_SHA256_MISMATCH")
    return {"backup_id": backup_id, "verified": True, "table_count": int(row[1]),
            "metadata_only": metadata_only, "backup_bytes_verified": not metadata_only,
            "restore_verified": False, "prod_restore_allowed": False}


def record_learning_feedback(
    cur: Any,
    *,
    scope: T03Scope,
    feedback_id: str,
    workitem_id: str,
    kpi_name: str,
    score_bps: int,
    recommendation: str,
) -> dict[str, Any]:
    """E10-17: Record post-run learning/performance feedback (auto_mutate_policy=False)."""
    verify_t03_rls_context(cur)
    if not (0 <= score_bps <= 10000):
        raise T03StoreError("E10_17_SCORE_BPS_INVALID")
    cur.execute(
        "INSERT INTO platform_ops_candidate.learning_feedback "
        "(tenant_id, company_id, environment_id, feedback_id, workitem_id, kpi_name, score_bps, recommendation, auto_mutate_policy) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, FALSE)",
        (scope.tenant_id, scope.company_id, scope.environment_id, feedback_id, workitem_id, kpi_name, score_bps, recommendation),
    )
    return {"feedback_id": feedback_id, "kpi_name": kpi_name, "score_bps": score_bps, "auto_mutate_policy": False}
),
    delta_micro_usd BIGINT NOT NULL CHECK (delta_micro_usd >= 0),
    quota_period_start DATE NOT NULL CHECK (EXTRACT(DAY FROM quota_period_start) = 1),
    cap_micro_usd BIGINT NOT NULL CHECK (cap_micro_usd >= 0),
    consumed_micro_usd BIGINT NOT NULL CHECK (consumed_micro_usd BETWEEN delta_micro_usd AND cap_micro_usd),
    PRIMARY KEY (tenant_id, company_id, environment_id, idempotency_key),
    FOREIGN KEY (tenant_id, company_id, environment_id, subscription_id)
        REFERENCES platform_ops_candidate.subscriptions (tenant_id, company_id, environment_id, subscription_id)
);
-- Default deny until existing approved direct-login RLS policy/grants are bound.
ALTER TABLE platform_ops_candidate.quota_period_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE platform_ops_candidate.quota_period_history FORCE ROW LEVEL SECURITY;
ALTER TABLE platform_ops_candidate.quota_consumption_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE platform_ops_candidate.quota_consumption_receipts FORCE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS platform_ops_candidate.company_templates (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    template_id TEXT NOT NULL,
    template_name TEXT NOT NULL,
    default_worktypes_json TEXT NOT NULL,
    quota_cap_micro_usd BIGINT NOT NULL CHECK (quota_cap_micro_usd >= 0),
    PRIMARY KEY (tenant_id, company_id, environment_id, template_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.billing_ledger (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    entry_id TEXT NOT NULL,
    workitem_id TEXT NOT NULL,
    measured_micro_usd BIGINT NOT NULL CHECK (measured_micro_usd >= 0),
    currency TEXT NOT NULL CHECK (currency = 'USD'),
    provenance_digest TEXT NOT NULL,
    charge_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (charge_allowed = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, entry_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.worktype_catalog (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    worktype_id TEXT NOT NULL,
    version TEXT NOT NULL,
    module_ref TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE_D0', 'QUARANTINED', 'HOLD')),
    PRIMARY KEY (tenant_id, company_id, environment_id, worktype_id, version)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.external_connectors (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    connector_id TEXT NOT NULL,
    connector_kind TEXT NOT NULL,
    endpoint_digest TEXT NOT NULL,
    egress_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (egress_allowed = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, connector_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.observability_events (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    component TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value BIGINT NOT NULL,
    recorded_at_epoch BIGINT NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, event_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.backup_manifests (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    backup_id TEXT NOT NULL,
    snapshot_sha256 TEXT NOT NULL,
    table_count INTEGER NOT NULL CHECK (table_count >= 1),
    verified_at_epoch BIGINT NOT NULL,
    prod_restore_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (prod_restore_allowed = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, backup_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.readiness_probes (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    probe_id TEXT NOT NULL,
    target_rps INTEGER NOT NULL CHECK (target_rps >= 1),
    p95_ms INTEGER NOT NULL CHECK (p95_ms >= 0),
    status TEXT NOT NULL CHECK (status IN ('PASS_D0', 'HOLD')),
    prod_deploy_allowed BOOLEAN NOT NULL DEFAULT FALSE CHECK (prod_deploy_allowed = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, probe_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.governed_provisions (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    provision_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    unit_id TEXT NOT NULL,
    approved_by_principal_id TEXT NOT NULL,
    created_at_epoch BIGINT NOT NULL,
    PRIMARY KEY (tenant_id, company_id, environment_id, provision_id)
);

CREATE TABLE IF NOT EXISTS platform_ops_candidate.learning_feedback (
    tenant_id TEXT NOT NULL,
    company_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    feedback_id TEXT NOT NULL,
    workitem_id TEXT NOT NULL,
    kpi_name TEXT NOT NULL,
    score_bps INTEGER NOT NULL CHECK (score_bps BETWEEN 0 AND 10000),
    recommendation TEXT NOT NULL,
    auto_mutate_policy BOOLEAN NOT NULL DEFAULT FALSE CHECK (auto_mutate_policy = FALSE),
    PRIMARY KEY (tenant_id, company_id, environment_id, feedback_id)
);
"""


def _sha256_obj(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _require_quota_transaction(cur: Any) -> None:
    if getattr(getattr(cur, "connection", None), "autocommit", None) is not False:
        raise T03StoreError("E10_09_TRANSACTION_REQUIRED")


def _locked_monthly_quota(cur: Any, key: tuple[str, str, str, str]) -> tuple[int, str, date, int, date, int]:
    """Lock the subscription, preserving the old period until a successful write."""
    cur.execute(
        "SELECT max_monthly_micro_usd, status, quota_period_start, monthly_consumed_micro_usd "
        "FROM platform_ops_candidate.subscriptions "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND subscription_id = %s FOR UPDATE",
        key,
    )
    row = cur.fetchone()
    if type(row) is not tuple or len(row) != 4:
        raise T03StoreConflictError("E10_09_ACTIVE_SUBSCRIPTION_REQUIRED")
    cap, status, stored_period, consumed = row
    if stored_period is None or consumed is None:
        raise T03StoreConflictError("E10_09_LEGACY_QUOTA_RECONCILIATION_HOLD")
    if (type(cap) is not int or type(consumed) is not int or not 0 <= consumed <= cap <= 2**63 - 1
            or type(stored_period) is not date or stored_period.day != 1
            or status not in ("ACTIVE", "SUSPENDED", "HOLD")):
        raise T03StoreConflictError("E10_09_STORED_QUOTA_INVALID")
    cur.execute("SELECT date_trunc('month', clock_timestamp() AT TIME ZONE 'UTC')::date")
    clock_row = cur.fetchone()
    if (type(clock_row) is not tuple or len(clock_row) != 1 or type(clock_row[0]) is not date
            or clock_row[0].day != 1):
        raise T03StoreConflictError("E10_09_SERVER_PERIOD_HOLD")
    period = clock_row[0]
    if period < stored_period:
        raise T03StoreConflictError("E10_09_SERVER_PERIOD_REGRESSION_HOLD")
    return cap, status, period, consumed if period == stored_period else 0, stored_period, consumed


def _archive_quota_period(cur: Any, key: tuple[str, str, str, str], cap: int,
                          period: date, stored_period: date, stored_consumed: int) -> None:
    if period == stored_period:
        return
    cur.execute(
        "INSERT INTO platform_ops_candidate.quota_period_history "
        "(tenant_id, company_id, environment_id, subscription_id, quota_period_start, cap_micro_usd, consumed_micro_usd) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING quota_period_start",
        (*key, stored_period, cap, stored_consumed),
    )
    if cur.fetchone() != (stored_period,):
        raise T03StoreConflictError("E10_09_PERIOD_HISTORY_CONFLICT")


def _quota_receipt(cur: Any, key: tuple[str, str, str, str], idempotency_key: str,
                   request_digest: str, delta: int) -> dict[str, Any] | None:
    cur.execute(
        "SELECT subscription_id, request_digest, delta_micro_usd, quota_period_start, cap_micro_usd, consumed_micro_usd "
        "FROM platform_ops_candidate.quota_consumption_receipts "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND idempotency_key = %s",
        (*key[:3], idempotency_key),
    )
    row = cur.fetchone()
    if row is None:
        return None
    if (type(row) is not tuple or len(row) != 6 or row[:3] != (key[3], request_digest, delta)):
        raise T03StoreConflictError("E10_09_IDEMPOTENCY_CONFLICT")
    period, cap, consumed = row[3:]
    if (type(period) is not date or period.day != 1 or type(cap) is not int or type(consumed) is not int
            or not 0 <= delta <= consumed <= cap <= 2**63 - 1):
        raise T03StoreConflictError("E10_09_RECEIPT_INVALID")
    return {"subscription_id": key[3], "consumed_micro_usd": delta, "max_monthly_micro_usd": cap,
            "quota_period_start": period.isoformat(), "monthly_consumed_micro_usd": consumed,
            "remaining_micro_usd": cap - consumed, "idempotency_key": idempotency_key, "replayed": True}


def upsert_subscription(
    cur: Any,
    *,
    scope: T03Scope,
    subscription_id: str,
    tier: str,
    max_projects: int,
    max_monthly_micro_usd: int,
    status: str = "ACTIVE",
) -> dict[str, Any]:
    """E10-08/09: Update cap without resetting active usage; archive closed periods."""
    verify_t03_rls_context(cur)
    _require_quota_transaction(cur)
    if type(subscription_id) is not str or not subscription_id.strip():
        raise T03StoreError("E10_09_SUBSCRIPTION_ID_INVALID")
    if tier not in ("D0_SANDBOX", "PILOT", "ENTERPRISE") or status not in ("ACTIVE", "SUSPENDED", "HOLD"):
        raise T03StoreError("E10_08_SUBSCRIPTION_INVALID")
    if (type(max_projects) is not int or not 1 <= max_projects <= 2**31 - 1
            or type(max_monthly_micro_usd) is not int or not 0 <= max_monthly_micro_usd <= 2**63 - 1):
        raise T03StoreError("E10_08_QUOTA_INVALID")
    key = (scope.tenant_id, scope.company_id, scope.environment_id, subscription_id)
    cur.execute(
        "INSERT INTO platform_ops_candidate.subscriptions "
        "(tenant_id, company_id, environment_id, subscription_id, tier, status, max_projects, max_monthly_micro_usd, "
        "quota_period_start, monthly_consumed_micro_usd) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, date_trunc('month', clock_timestamp() AT TIME ZONE 'UTC')::date, 0) "
        "ON CONFLICT (tenant_id, company_id, environment_id, subscription_id) DO NOTHING",
        (*key, tier, status, max_projects, max_monthly_micro_usd),
    )
    cap, _, period, consumed, old_period, old_consumed = _locked_monthly_quota(cur, key)
    if max_monthly_micro_usd < consumed:
        raise T03StoreConflictError("E10_09_CAP_BELOW_CONSUMED")
    _archive_quota_period(cur, key, cap, period, old_period, old_consumed)
    cur.execute(
        "UPDATE platform_ops_candidate.subscriptions "
        "SET tier = %s, status = %s, max_projects = %s, max_monthly_micro_usd = %s, "
        "quota_period_start = %s, monthly_consumed_micro_usd = %s "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND subscription_id = %s "
        "RETURNING monthly_consumed_micro_usd",
        (tier, status, max_projects, max_monthly_micro_usd, period, consumed, *key),
    )
    if cur.fetchone() != (consumed,):
        raise T03StoreConflictError("E10_09_QUOTA_WRITE_HOLD")
    return {"subscription_id": subscription_id, "tier": tier, "status": status, "max_projects": max_projects,
            "max_monthly_micro_usd": max_monthly_micro_usd, "quota_period_start": period.isoformat(),
            "monthly_consumed_micro_usd": consumed, "remaining_micro_usd": max_monthly_micro_usd - consumed}


def register_company_template(
    cur: Any,
    *,
    scope: T03Scope,
    template_id: str,
    template_name: str,
    default_worktypes: list[str],
    quota_cap_micro_usd: int,
) -> dict[str, Any]:
    """E10-09: Register company template and quota cap."""
    verify_t03_rls_context(cur)
    if (type(default_worktypes) is not list or not default_worktypes
            or any(type(w) is not str or not w.strip() for w in default_worktypes)
            or type(quota_cap_micro_usd) is not int or not 0 <= quota_cap_micro_usd <= 2**63 - 1):
        raise T03StoreError("E10_09_TEMPLATE_INVALID")
    cur.execute(
        "INSERT INTO platform_ops_candidate.company_templates "
        "(tenant_id, company_id, environment_id, template_id, template_name, default_worktypes_json, quota_cap_micro_usd) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, company_id, environment_id, template_id) "
        "DO UPDATE SET template_name = EXCLUDED.template_name, default_worktypes_json = EXCLUDED.default_worktypes_json, quota_cap_micro_usd = EXCLUDED.quota_cap_micro_usd",
        (scope.tenant_id, scope.company_id, scope.environment_id, template_id, template_name, json.dumps(sorted(set(default_worktypes))), quota_cap_micro_usd),
    )
    return {"template_id": template_id, "template_name": template_name, "default_worktypes": sorted(set(default_worktypes)), "quota_cap_micro_usd": quota_cap_micro_usd}


def record_billing_entry_d0(
    cur: Any,
    *,
    scope: T03Scope,
    entry_id: str,
    workitem_id: str,
    measured_micro_usd: int,
    provenance_digest: str,
) -> dict[str, Any]:
    """E10-10: Record server-measured billing entry (charge_allowed=False; external invoicing HOLD)."""
    verify_t03_rls_context(cur)
    if measured_micro_usd < 0 or not provenance_digest.startswith("sha256:"):
        raise T03StoreError("E10_10_BILLING_INVALID")
    cur.execute(
        "INSERT INTO platform_ops_candidate.billing_ledger "
        "(tenant_id, company_id, environment_id, entry_id, workitem_id, measured_micro_usd, currency, provenance_digest, charge_allowed) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'USD', %s, FALSE)",
        (scope.tenant_id, scope.company_id, scope.environment_id, entry_id, workitem_id, measured_micro_usd, provenance_digest),
    )
    return {"entry_id": entry_id, "workitem_id": workitem_id, "measured_micro_usd": measured_micro_usd, "currency": "USD", "charge_allowed": False}


def register_worktype_module(
    cur: Any,
    *,
    scope: T03Scope,
    worktype_id: str,
    version: str,
    module_ref: str,
    status: str = "ACTIVE_D0",
) -> dict[str, Any]:
    """E10-11: Register additional WorkType modules (RESEARCH, EXCEL_XW1, OBLIGATION)."""
    verify_t03_rls_context(cur)
    if status not in ("ACTIVE_D0", "QUARANTINED", "HOLD"):
        raise T03StoreError("E10_11_WORKTYPE_STATUS_INVALID")
    cur.execute(
        "INSERT INTO platform_ops_candidate.worktype_catalog "
        "(tenant_id, company_id, environment_id, worktype_id, version, module_ref, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, company_id, environment_id, worktype_id, version) "
        "DO UPDATE SET module_ref = EXCLUDED.module_ref, status = EXCLUDED.status",
        (scope.tenant_id, scope.company_id, scope.environment_id, worktype_id, version, module_ref, status),
    )
    return {"worktype_id": worktype_id, "version": version, "module_ref": module_ref, "status": status}


def register_external_connector_hold(
    cur: Any,
    *,
    scope: T03Scope,
    connector_id: str,
    connector_kind: str,
    endpoint_ref: str,
) -> dict[str, Any]:
    """E10-12: Register external connector metadata fail-closed (egress_allowed=False)."""
    verify_t03_rls_context(cur)
    digest = _sha256_obj(["connector", connector_id, connector_kind, endpoint_ref])
    cur.execute(
        "INSERT INTO platform_ops_candidate.external_connectors "
        "(tenant_id, company_id, environment_id, connector_id, connector_kind, endpoint_digest, egress_allowed) "
        "VALUES (%s, %s, %s, %s, %s, %s, FALSE) "
        "ON CONFLICT (tenant_id, company_id, environment_id, connector_id) "
        "DO UPDATE SET connector_kind = EXCLUDED.connector_kind, endpoint_digest = EXCLUDED.endpoint_digest",
        (scope.tenant_id, scope.company_id, scope.environment_id, connector_id, connector_kind, digest),
    )
    return {"connector_id": connector_id, "connector_kind": connector_kind, "endpoint_digest": digest, "egress_allowed": False}


def record_observability_metric(
    cur: Any,
    *,
    scope: T03Scope,
    event_id: str,
    component: str,
    metric_name: str,
    metric_value: int,
    recorded_at_epoch: int,
) -> dict[str, Any]:
    """E10-13: Record structured observability metric under RLS."""
    verify_t03_rls_context(cur)
    cur.execute(
        "INSERT INTO platform_ops_candidate.observability_events "
        "(tenant_id, company_id, environment_id, event_id, component, metric_name, metric_value, recorded_at_epoch) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (scope.tenant_id, scope.company_id, scope.environment_id, event_id, component, metric_name, metric_value, recorded_at_epoch),
    )
    return {"event_id": event_id, "component": component, "metric_name": metric_name, "metric_value": metric_value}


def record_backup_dr_manifest(
    cur: Any,
    *,
    scope: T03Scope,
    backup_id: str,
    table_count: int,
    verified_at_epoch: int,
    snapshot_bytes: bytes | None = None,
) -> dict[str, Any]:
    """E10-14: Record metadata or a server-supplied artifact byte digest; not restore proof."""
    verify_t03_rls_context(cur)
    if type(table_count) is not int or not 1 <= table_count <= 2**31 - 1:
        raise T03StoreError("E10_14_TABLE_COUNT_INVALID")
    if type(verified_at_epoch) is not int or not 0 <= verified_at_epoch <= 2**63 - 1:
        raise T03StoreError("E10_14_EPOCH_INVALID")
    metadata_sha = _sha256_obj(["backup", scope.tenant_id, backup_id, table_count, verified_at_epoch])
    snap_sha = metadata_sha
    if snapshot_bytes is not None:
        if type(snapshot_bytes) is not bytes or not snapshot_bytes:
            raise T03StoreError("E10_14_BACKUP_BYTES_INVALID")
        snap_sha = "sha256:" + hashlib.sha256(snapshot_bytes).hexdigest()
        if snap_sha == metadata_sha:
            raise T03StoreConflictError("E10_14_METADATA_NOT_BACKUP_BYTES")
    cur.execute(
        "INSERT INTO platform_ops_candidate.backup_manifests "
        "(tenant_id, company_id, environment_id, backup_id, snapshot_sha256, table_count, verified_at_epoch, prod_restore_allowed) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, FALSE)",
        (scope.tenant_id, scope.company_id, scope.environment_id, backup_id, snap_sha, table_count, verified_at_epoch),
    )
    return {"backup_id": backup_id, "snapshot_sha256": snap_sha, "table_count": table_count,
            "artifact_digest_recorded": snapshot_bytes is not None, "restore_verified": False,
            "prod_restore_allowed": False}


def record_readiness_probe(
    cur: Any,
    *,
    scope: T03Scope,
    probe_id: str,
    target_rps: int,
    p95_ms: int,
) -> dict[str, Any]:
    """E10-15: Record D0 load/readiness probe (prod_deploy_allowed=False)."""
    verify_t03_rls_context(cur)
    status = "PASS_D0" if p95_ms <= 500 else "HOLD"
    cur.execute(
        "INSERT INTO platform_ops_candidate.readiness_probes "
        "(tenant_id, company_id, environment_id, probe_id, target_rps, p95_ms, status, prod_deploy_allowed) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, FALSE)",
        (scope.tenant_id, scope.company_id, scope.environment_id, probe_id, target_rps, p95_ms, status),
    )
    return {"probe_id": probe_id, "target_rps": target_rps, "p95_ms": p95_ms, "status": status, "prod_deploy_allowed": False}


def record_governed_team_project_provision(
    cur: Any,
    *,
    scope: T03Scope,
    provision_id: str,
    project_id: str,
    unit_id: str,
    approved_by_principal_id: str,
    created_at_epoch: int,
) -> dict[str, Any]:
    """E10-16: Record T02-governed team/project provisioning audit record enforcing subscription max_projects."""
    verify_t03_rls_context(cur)
    cur.execute(
        "SELECT max_projects, status FROM platform_ops_candidate.subscriptions "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s ORDER BY subscription_id LIMIT 1",
        (scope.tenant_id, scope.company_id, scope.environment_id),
    )
    sub = cur.fetchone()
    if sub is None or sub[1] != "ACTIVE":
        raise T03StoreConflictError("E10_16_ACTIVE_SUBSCRIPTION_REQUIRED")
    max_projects = int(sub[0])
    cur.execute(
        "SELECT COUNT(DISTINCT project_id) FROM platform_ops_candidate.governed_provisions "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id),
    )
    existing = int(cur.fetchone()[0])
    if existing >= max_projects:
        raise T03StoreConflictError("E10_16_PROJECT_QUOTA_EXCEEDED")
    cur.execute(
        "INSERT INTO platform_ops_candidate.governed_provisions "
        "(tenant_id, company_id, environment_id, provision_id, project_id, unit_id, approved_by_principal_id, created_at_epoch) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (scope.tenant_id, scope.company_id, scope.environment_id, provision_id, project_id, unit_id, approved_by_principal_id, created_at_epoch),
    )
    return {"provision_id": provision_id, "project_id": project_id, "unit_id": unit_id, "approved_by": approved_by_principal_id}


def consume_monthly_quota_atomic(
    cur: Any,
    *,
    scope: T03Scope,
    subscription_id: str,
    delta_micro_usd: int,
    idempotency_key: str | None = None,
    provenance_digest: str | None = None,
) -> dict[str, Any]:
    """E10-09 D0 only: durable replay receipt in the same caller-owned transaction.

    A receipt is historical, not a current balance or a real T1 grant. On ANY
    exception the caller must roll back; unknown COMMIT requires trusted readback.
    """
    verify_t03_rls_context(cur)
    _require_quota_transaction(cur)
    if type(delta_micro_usd) is not int or not 0 <= delta_micro_usd <= 2**63 - 1:
        raise T03StoreError("E10_09_QUOTA_DELTA_INVALID")
    if type(subscription_id) is not str or not subscription_id.strip():
        raise T03StoreError("E10_09_SUBSCRIPTION_ID_INVALID")
    if type(idempotency_key) is not str or not idempotency_key.strip() or len(idempotency_key) > 256:
        raise T03StoreError("E10_09_IDEMPOTENCY_KEY_REQUIRED")
    if type(provenance_digest) is not str or not re.fullmatch(r"sha256:[a-f0-9]{64}", provenance_digest):
        raise T03StoreError("E10_09_PROVENANCE_REQUIRED")
    key = (scope.tenant_id, scope.company_id, scope.environment_id, subscription_id)
    digest = _sha256_obj(["E10_09_D0_V1", *key, idempotency_key, delta_micro_usd, provenance_digest])
    # Same-subscription writers serialize; check the receipt only after acquiring
    # that lock. Across subscriptions the scoped receipt PK is the final fence.
    cap, status, period, consumed, old_period, old_consumed = _locked_monthly_quota(cur, key)
    prior = _quota_receipt(cur, key, idempotency_key, digest, delta_micro_usd)
    if prior is not None:
        return prior
    if status != "ACTIVE":
        raise T03StoreConflictError("E10_09_ACTIVE_SUBSCRIPTION_REQUIRED")
    if delta_micro_usd > cap - consumed:
        raise T03StoreConflictError("E10_09_MONTHLY_QUOTA_EXCEEDED")
    new_consumed = consumed + delta_micro_usd
    cur.execute(
        "INSERT INTO platform_ops_candidate.quota_consumption_receipts "
        "(tenant_id, company_id, environment_id, idempotency_key, subscription_id, request_digest, delta_micro_usd, "
        "quota_period_start, cap_micro_usd, consumed_micro_usd) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING idempotency_key",
        (*key[:3], idempotency_key, subscription_id, digest, delta_micro_usd, period, cap, new_consumed),
    )
    if cur.fetchone() != (idempotency_key,):
        raise T03StoreConflictError("E10_09_IDEMPOTENCY_CONFLICT")
    _archive_quota_period(cur, key, cap, period, old_period, old_consumed)
    cur.execute(
        "UPDATE platform_ops_candidate.subscriptions SET quota_period_start = %s, monthly_consumed_micro_usd = %s "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND subscription_id = %s "
        "RETURNING monthly_consumed_micro_usd",
        (period, new_consumed, *key),
    )
    if cur.fetchone() != (new_consumed,):
        raise T03StoreConflictError("E10_09_QUOTA_WRITE_HOLD")
    return {"subscription_id": subscription_id, "consumed_micro_usd": delta_micro_usd,
            "max_monthly_micro_usd": cap, "quota_period_start": period.isoformat(),
            "monthly_consumed_micro_usd": new_consumed, "remaining_micro_usd": cap - new_consumed,
            "idempotency_key": idempotency_key, "replayed": False}


def verify_backup_restore_precheck(
    cur: Any,
    *,
    scope: T03Scope,
    backup_id: str,
    expected_snapshot_sha256: str,
    snapshot_bytes: bytes | None = None,
) -> dict[str, Any]:
    """E10-14: Compare metadata or exact artifact bytes; physical restore remains HOLD."""
    verify_t03_rls_context(cur)
    if type(expected_snapshot_sha256) is not str or not re.fullmatch(r"sha256:[a-f0-9]{64}", expected_snapshot_sha256):
        raise T03StoreError("E10_14_BACKUP_SHA256_INVALID")
    cur.execute(
        "SELECT snapshot_sha256, table_count, verified_at_epoch FROM platform_ops_candidate.backup_manifests "
        "WHERE tenant_id = %s AND company_id = %s AND environment_id = %s AND backup_id = %s",
        (scope.tenant_id, scope.company_id, scope.environment_id, backup_id),
    )
    row = cur.fetchone()
    if row is None:
        raise T03StoreError("E10_14_BACKUP_NOT_FOUND")
    if row[0] != expected_snapshot_sha256:
        raise T03StoreConflictError("E10_14_BACKUP_SHA256_MISMATCH")
    metadata_sha = _sha256_obj(["backup", scope.tenant_id, backup_id, int(row[1]), int(row[2])])
    metadata_only = row[0] == metadata_sha
    if metadata_only:
        if snapshot_bytes is not None:
            raise T03StoreConflictError("E10_14_METADATA_NOT_BACKUP_BYTES")
    else:
        if type(snapshot_bytes) is not bytes or not snapshot_bytes:
            raise T03StoreError("E10_14_BACKUP_BYTES_REQUIRED")
        if "sha256:" + hashlib.sha256(snapshot_bytes).hexdigest() != row[0]:
            raise T03StoreConflictError("E10_14_BACKUP_SHA256_MISMATCH")
    return {"backup_id": backup_id, "verified": True, "table_count": int(row[1]),
            "metadata_only": metadata_only, "backup_bytes_verified": not metadata_only,
            "restore_verified": False, "prod_restore_allowed": False}


def record_learning_feedback(
    cur: Any,
    *,
    scope: T03Scope,
    feedback_id: str,
    workitem_id: str,
    kpi_name: str,
    score_bps: int,
    recommendation: str,
) -> dict[str, Any]:
    """E10-17: Record post-run learning/performance feedback (auto_mutate_policy=False)."""
    verify_t03_rls_context(cur)
    if not (0 <= score_bps <= 10000):
        raise T03StoreError("E10_17_SCORE_BPS_INVALID")
    cur.execute(
        "INSERT INTO platform_ops_candidate.learning_feedback "
        "(tenant_id, company_id, environment_id, feedback_id, workitem_id, kpi_name, score_bps, recommendation, auto_mutate_policy) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, FALSE)",
        (scope.tenant_id, scope.company_id, scope.environment_id, feedback_id, workitem_id, kpi_name, score_bps, recommendation),
    )
    return {"feedback_id": feedback_id, "kpi_name": kpi_name, "score_bps": score_bps, "auto_mutate_policy": False}
