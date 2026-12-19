"""Canonical PostgreSQL product-level ENABLE+FORCE RLS policy builder and verifier (E10-06).

Every product schema DDL embeds its own idempotent ENABLE + FORCE ROW LEVEL SECURITY
and fail-closed NULLIF(current_setting(...), '') policies directly inside product source
so tenant isolation never depends on test-only fixture SQL.
"""
from __future__ import annotations

import re
from typing import Any

_IDENT_RE = re.compile(r"^[a-z][a-z0-9_]{0,62}$")

PRODUCT_RLS_CATALOG: dict[str, tuple[str, ...]] = {
    "t02_iam_org_candidate": (
        "issuer_roots",
        "iam_sessions",
        "iam_revocations",
        "org_units",
        "issuer_custody_keys",
        "org_memberships",
    ),
    "domain_core_candidate": (
        "companies",
        "tenant_entitlements",
        "agent_definitions",
        "agent_instances",
        "approved_plans",
        "worktype_release_records",
        "scope_binding_revocations",
        "outbox_consumptions",
        "workitem_results",
    ),
    "execution_candidate": (
        "budget_ledgers",
        "dag_tasks",
        "agent_runs",
    ),
    "qa_skill_candidate": (
        "skill_memory_bindings",
        "review_verdicts",
    ),
    "platform_ops_candidate": (
        "subscriptions",
        "subscription_lifecycle_events",
        "quota_period_history",
        "quota_consumption_receipts",
        "company_templates",
        "billing_ledger",
        "worktype_catalog",
        "worktype_entitlements",
        "external_connectors",
        "observability_events",
        "backup_manifests",
        "readiness_probes",
        "governed_provisions",
        "learning_feedback",
        "learning_policy_proposals",
    ),
    "worktype_xw1_candidate": (
        "workbooks",
        "formula_graph",
        "staged_rows",
    ),
    "worktype_obl_candidate": (
        "obligations",
    ),
    "office_engine_candidate": (
        "office_worlds",
        "office_buildings",
        "office_floors",
        "office_departments",
        "office_teams",
        "office_rooms",
        "office_room_department_bindings",
        "office_stations",
        "office_agent_registry",
        "office_agent_placements",
        "office_floor_portals",
        "office_layout_revisions",
        "office_outbox_events",
        "office_audit_log",
    ),
}


def build_product_rls_ddl(schema: str, tables: tuple[str, ...]) -> str:
    """Return idempotent product DDL enforcing ENABLE+FORCE RLS and fail-closed tenant policies."""
    if not _IDENT_RE.fullmatch(schema):
        raise ValueError(f"INVALID_RLS_SCHEMA:{schema}")
    stmts: list[str] = []
    for tbl in tables:
        if not _IDENT_RE.fullmatch(tbl):
            raise ValueError(f"INVALID_RLS_TABLE:{tbl}")
        fq = f"{schema}.{tbl}"
        pol = f"product_rls_{tbl}"
        stmts.append(
            f"ALTER TABLE {fq} ENABLE ROW LEVEL SECURITY;\n"
            f"ALTER TABLE {fq} FORCE ROW LEVEL SECURITY;\n"
            f"DROP POLICY IF EXISTS {pol} ON {fq};\n"
            f"CREATE POLICY {pol} ON {fq}\n"
            f"    USING (\n"
            f"        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')\n"
            f"        AND company_id = NULLIF(current_setting('app.company_id', true), '')\n"
            f"        AND environment_id = NULLIF(current_setting('app.environment_id', true), '')\n"
            f"    )\n"
            f"    WITH CHECK (\n"
            f"        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')\n"
            f"        AND company_id = NULLIF(current_setting('app.company_id', true), '')\n"
            f"        AND environment_id = NULLIF(current_setting('app.environment_id', true), '')\n"
            f"    );"
        )
    return "\n\n".join(stmts) + "\n"


def verify_product_rls_catalog(
    cursor: Any,
    *,
    schemas: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Audit live PostgreSQL system catalogs to verify every product table has ENABLE+FORCE RLS and product_rls_* policy."""
    target_schemas = schemas or tuple(PRODUCT_RLS_CATALOG.keys())
    verified: list[dict[str, Any]] = []
    failures: list[str] = []

    for schema in target_schemas:
        if schema not in PRODUCT_RLS_CATALOG:
            raise ValueError(f"UNKNOWN_RLS_SCHEMA:{schema}")
        for tbl in PRODUCT_RLS_CATALOG[schema]:
            cursor.execute(
                """
                SELECT c.relrowsecurity, c.relforcerowsecurity
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = %s AND c.relname = %s AND c.relkind = 'r'
                """,
                (schema, tbl),
            )
            row = cursor.fetchone()
            if row is None:
                failures.append(f"{schema}.{tbl}:TABLE_MISSING")
                continue
            rls_enabled, rls_forced = bool(row[0]), bool(row[1])
            expected_pol = f"product_rls_{tbl}"
            cursor.execute(
                """
                SELECT policyname, cmd, qual, with_check
                FROM pg_policies
                WHERE schemaname = %s AND tablename = %s AND policyname = %s
                """,
                (schema, tbl, expected_pol),
            )
            pol_row = cursor.fetchone()
            pol_ok = pol_row is not None and str(pol_row[1]).upper() == "ALL"
            if not rls_enabled:
                failures.append(f"{schema}.{tbl}:RLS_NOT_ENABLED")
            if not rls_forced:
                failures.append(f"{schema}.{tbl}:RLS_NOT_FORCED")
            if not pol_ok:
                failures.append(f"{schema}.{tbl}:PRODUCT_POLICY_MISSING")
            verified.append(
                {
                    "schema": schema,
                    "table": tbl,
                    "rls_enabled": rls_enabled,
                    "rls_forced": rls_forced,
                    "product_policy": expected_pol if pol_ok else None,
                }
            )

    cursor.execute(
        """
        SELECT current_user, session_user, rolsuper, rolbypassrls
        FROM pg_roles
        WHERE rolname = current_user
        """
    )
    role_row = cursor.fetchone()
    role_info = {
        "current_user": str(role_row[0]) if role_row else None,
        "session_user": str(role_row[1]) if role_row else None,
        "rolsuper": bool(role_row[2]) if role_row else None,
        "rolbypassrls": bool(role_row[3]) if role_row else None,
    }
    return {
        "ok": len(failures) == 0,
        "table_count": len(verified),
        "failures": failures,
        "role": role_info,
        "tables": verified,
    }
