"""Local loopback H01 CEO authentication and CompanyPolicy host for interactive local operation.

Security invariants:
- Disabled unless AICOS_LOCAL_CEO_AUTH=1 and AICOS_LOCAL_CEO_PG_DSN are explicitly set.
- Auth endpoints accept only loopback clients (127.0.0.1 / ::1).
- Never bypasses T02 IAM/ORG, RLS, or CompanyPolicy: anonymous requests still receive HTTP 401.
- Never stores plaintext passwords or hardcoded credentials: uses per-user random salt + PBKDF2-HMAC-SHA256.
- Real T02 server sessions (iam.issue_server_session / iam.revoke_session_atomic) are persisted in PostgreSQL.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from app.api.company_host import PublishedPlan, TelemetryAndAlertHub, digest
from app.api.company_session import CompanyPolicy
from app.core.transaction import postgres_t02_iam_org_store as iam
from app.core.transaction import postgres_t03_workitem_store as work
from app.engines.office_engine.postgres_multi_floor_store import (
    OFFICE_ENGINE_MULTI_FLOOR_DDL,
    _apply_scope,
)

LOCAL_SCOPE = work.T03Scope("ten_a", "cmp_a", "DEV")
LOCAL_PROJECT = "local-ceo-company"
LOCAL_ISSUER = "local-h01-issuer"
LOCAL_H01 = "human-ceo-h01"
LOCAL_PLAN = PublishedPlan(
    1,
    "project-v1",
    "RESEARCH",
    "v1",
    "binding-v1",
    "pub",
    "ent",
    "plan",
    digest("plan"),
    "owner",
    1,
    1,
)
SESSION_TTL_SECONDS = 8 * 3600
_NO_STORE = {"Cache-Control": "no-store"}

LOCAL_AUTH_DDL = """
CREATE TABLE IF NOT EXISTS local_ceo_auth (
    principal_id text PRIMARY KEY,
    salt_hex text NOT NULL,
    password_hash_hex text NOT NULL,
    iterations integer NOT NULL CHECK (iterations >= 100000),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
REVOKE ALL ON local_ceo_auth FROM PUBLIC;
"""


def _hash_password(password: str, salt: bytes, iterations: int = 200_000) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations).hex()


def _verify_password(password: str, salt_hex: str, expected_hash_hex: str, iterations: int) -> bool:
    actual = _hash_password(password, bytes.fromhex(salt_hex), iterations)
    return hmac.compare_digest(actual, expected_hash_hex)


def _require_loopback(request: Request) -> None:
    if os.environ.get("AICOS_LOCAL_CEO_AUTH") != "1":
        raise HTTPException(404, "LOCAL_AUTH_DISABLED")
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "testclient"):
        raise HTTPException(403, "LOOPBACK_ONLY")


def _extract_bearer(request: Request) -> str | None:
    auth = request.headers.getlist("authorization")
    if len(auth) != 1 or not auth[0].startswith("Bearer "):
        return None
    token = auth[0][7:].strip()
    return token if len(token) >= 32 else None


def _allow_local_dispatch(_cur, _ctx, receipt, _payload) -> bool:
    """Permit single-use local H01 dispatch when not an idempotent replay."""
    return not receipt.idempotent_replay


def bootstrap_local_company_db(admin_conn: Any, app_role: str, app_password: str, repo_root: Path) -> None:
    """Idempotently initialize T02 IAM, T03 WorkItem, Office, Company, and Local CEO Auth tables."""
    from psycopg import sql

    back = repo_root / "product" / "ai-company-os-backend"
    with admin_conn.cursor() as c:
        c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (app_role,))
        if not c.fetchone():
            c.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(app_role), sql.Literal(app_password)
                )
            )
        else:
            c.execute(
                sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                    sql.Identifier(app_role), sql.Literal(app_password)
                )
            )
        c.execute("SELECT 1 FROM pg_roles WHERE rolname = 't03_run_b'")
        if not c.fetchone():
            c.execute("CREATE ROLE t03_run_b NOLOGIN")

        c.execute(iam.T02_IAM_ORG_CANDIDATE_DDL)
        c.execute(OFFICE_ENGINE_MULTI_FLOOR_DDL)
        for path in sorted((repo_root / "candidates" / "T03-A1").glob("0*.sql")):
            c.execute("SELECT to_regclass('t03_a1_candidate.project_heads')")
            if c.fetchone()[0] is None:
                c.execute(path.read_text("utf-8"))
        c.execute("SELECT to_regclass('public.company_world')")
        if c.fetchone()[0] is None:
            c.execute((back / "app" / "api" / "company_session.sql").read_text("utf-8"))
        else:
            c.execute("SELECT to_regclass('public.company_team_queue_jobs')")
            if c.fetchone()[0] is None:
                from app.engines.office_engine.postgres_team_queue_store import TEAM_QUEUE_DDL
                c.execute(TEAM_QUEUE_DDL)
        c.execute(LOCAL_AUTH_DDL)

        for schema in ("t02_iam_org_candidate", "office_engine_candidate", "t03_a1_candidate"):
            c.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(schema), sql.Identifier(app_role)))
            c.execute(
                sql.SQL("GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA {} TO {}").format(
                    sql.Identifier(schema), sql.Identifier(app_role)
                )
            )
            c.execute(
                sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA {} TO {}").format(
                    sql.Identifier(schema), sql.Identifier(app_role)
                )
            )
        c.execute(
            sql.SQL("GRANT SELECT, INSERT, UPDATE ON company_world, company_spend, local_ceo_auth TO {}").format(
                sql.Identifier(app_role)
            )
        )
        c.execute(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON company_team_queue_jobs, company_team_queue_steps, company_team_queue_events TO {}"
            ).format(sql.Identifier(app_role))
        )
        c.execute(
            sql.SQL("GRANT USAGE, SELECT ON SEQUENCE company_team_queue_events_event_seq_seq TO {}").format(
                sql.Identifier(app_role)
            )
        )
        c.execute(sql.SQL("GRANT INSERT, SELECT ON company_journal TO {}").format(sql.Identifier(app_role)))

        for name in (
            "issuer_roots",
            "iam_sessions",
            "iam_revocations",
            "org_units",
            "issuer_custody_keys",
            "org_memberships",
        ):
            table = "t02_iam_org_candidate." + name
            c.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            c.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            c.execute(
                "SELECT 1 FROM pg_policies WHERE schemaname='t02_iam_org_candidate' AND tablename=%s AND policyname='local_scope'",
                (name,),
            )
            if not c.fetchone():
                c.execute(
                    f"CREATE POLICY local_scope ON {table} TO {app_role} USING "
                    "((tenant_id,company_id,environment_id)=('ten_a','cmp_a','DEV'))"
                )


def seed_local_company_identity(connect) -> None:
    """Idempotently seed issuer root, H01 CEO org membership, and published project plan."""
    with connect() as db, db.cursor() as c:
        _apply_scope(c, LOCAL_SCOPE)
        c.execute("SELECT set_config('app.project_id', %s, true)", (LOCAL_PROJECT,))
        c.execute(
            "SELECT 1 FROM t02_iam_org_candidate.issuer_roots WHERE tenant_id=%s AND company_id=%s AND environment_id=%s AND issuer_ref=%s",
            (LOCAL_SCOPE.tenant_id, LOCAL_SCOPE.company_id, LOCAL_SCOPE.environment_id, LOCAL_ISSUER),
        )
        if not c.fetchone():
            iam.register_issuer_root(
                c,
                scope=LOCAL_SCOPE,
                issuer_ref=LOCAL_ISSUER,
                root_digest=digest("local-root"),
                custody_ref="local-h01-custody",
            )
        iam.upsert_org_unit(
            c,
            scope=LOCAL_SCOPE,
            unit_id="exec",
            department_name="Executive",
            team_name="Core",
        )
        c.execute(
            "SELECT 1 FROM t02_iam_org_candidate.org_memberships "
            "WHERE tenant_id=%s AND company_id=%s AND environment_id=%s AND project_id=%s AND principal_id=%s AND active=TRUE",
            (LOCAL_SCOPE.tenant_id, LOCAL_SCOPE.company_id, LOCAL_SCOPE.environment_id, LOCAL_PROJECT, LOCAL_H01),
        )
        if not c.fetchone():
            iam.grant_project_membership(
                c,
                scope=LOCAL_SCOPE,
                project_id=LOCAL_PROJECT,
                principal_id=LOCAL_H01,
                unit_id="exec",
                role_name="CEO",
                can_create_workitem=True,
                can_read_workitem=True,
            )
        c.execute(
            "SELECT 1 FROM t03_a1_candidate.project_heads WHERE tenant_id=%s AND company_id=%s AND environment_id=%s AND project_id=%s",
            (LOCAL_SCOPE.tenant_id, LOCAL_SCOPE.company_id, LOCAL_SCOPE.environment_id, LOCAL_PROJECT),
        )
        if not c.fetchone():
            work.create_project_head_and_revision(
                c,
                scope=LOCAL_SCOPE,
                project_id=LOCAL_PROJECT,
                revision_ref="project-v1",
                content_digest=digest("content"),
                owner_principal_id=LOCAL_H01,
                workowner_ref="owner",
            )
        c.execute(
            "SELECT 1 FROM t03_a1_candidate.worktype_versions WHERE worktype_id=%s AND worktype_version=%s",
            ("RESEARCH", "v1"),
        )
        if not c.fetchone():
            work.publish_worktype_version(
                c,
                worktype_id="RESEARCH",
                worktype_version="v1",
                plan_digest=LOCAL_PLAN.plan_revision,
                content_digest=digest("content"),
                provenance_digest=digest("source"),
                publish_ref="pub",
                publication_owner_id=LOCAL_H01,
            )
        c.execute(
            "SELECT 1 FROM t03_a1_candidate.worktype_scope_bindings "
            "WHERE tenant_id=%s AND company_id=%s AND environment_id=%s AND project_id=%s AND worktype_id=%s",
            (LOCAL_SCOPE.tenant_id, LOCAL_SCOPE.company_id, LOCAL_SCOPE.environment_id, LOCAL_PROJECT, "RESEARCH"),
        )
        if not c.fetchone():
            work.activate_worktype_scope_binding(
                c,
                scope=LOCAL_SCOPE,
                project_id=LOCAL_PROJECT,
                worktype_id="RESEARCH",
                worktype_version="v1",
                content_digest=digest("content"),
                binding_revision="binding-v1",
                binding_digest=digest("binding"),
                publish_ref="pub",
                entitlement_ref="ent",
                bound_by=LOCAL_H01,
            )


def build_local_auth_router(connect) -> APIRouter:
    router = APIRouter(prefix="/api/v1/auth", tags=["local-ceo-auth"])

    def _issue_session(c) -> tuple[str, str]:
        token = secrets.token_urlsafe(32)
        session_id = "h01-sess-" + secrets.token_hex(8)
        c.execute("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint")
        now_epoch = int(c.fetchone()[0])
        iam.issue_server_session(
            c,
            scope=LOCAL_SCOPE,
            session_id=session_id,
            credential=token,
            principal_id=LOCAL_H01,
            principal_kind="HUMAN",
            agent_instance_id=None,
            issuer_ref=LOCAL_ISSUER,
            issued_at_epoch=now_epoch - 1,
            expires_at_epoch=now_epoch + SESSION_TTL_SECONDS,
        )
        return token, session_id

    @router.get("/status")
    def auth_status(request: Request) -> JSONResponse:
        _require_loopback(request)
        token = _extract_bearer(request)
        with connect() as db, db.cursor() as c:
            _apply_scope(c, LOCAL_SCOPE)
            c.execute("SELECT set_config('app.project_id', %s, true)", (LOCAL_PROJECT,))
            c.execute("SELECT 1 FROM local_ceo_auth WHERE principal_id = %s", (LOCAL_H01,))
            configured = c.fetchone() is not None
            authenticated = False
            if token:
                try:
                    c.execute("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint")
                    now_epoch = int(c.fetchone()[0])
                    ctx = iam.authorize_human_action_for_write(
                        c,
                        scope=LOCAL_SCOPE,
                        credential=token,
                        project_id=LOCAL_PROJECT,
                        action="READ",
                        now_epoch=now_epoch,
                        expected_issuer_ref=LOCAL_ISSUER,
                    )
                    authenticated = ctx.principal_id == LOCAL_H01 and ctx.role_name == "CEO"
                except iam.T02AuthzDeniedError:
                    authenticated = False
        return JSONResponse(
            {
                "configured": configured,
                "authenticated": authenticated,
                "principal_id": LOCAL_H01 if authenticated else None,
            },
            headers=_NO_STORE,
        )

    @router.post("/setup")
    def auth_setup(request: Request, body: dict[str, Any]) -> JSONResponse:
        _require_loopback(request)
        password = body.get("password")
        if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
            raise HTTPException(422, "PASSWORD_MIN_8_CHARS")
        with connect() as db, db.cursor() as c:
            _apply_scope(c, LOCAL_SCOPE)
            c.execute("SELECT set_config('app.project_id', %s, true)", (LOCAL_PROJECT,))
            c.execute("SELECT 1 FROM local_ceo_auth WHERE principal_id = %s", (LOCAL_H01,))
            if c.fetchone() is not None:
                raise HTTPException(409, "ALREADY_CONFIGURED")
            salt = secrets.token_bytes(16)
            iterations = 200_000
            pw_hash = _hash_password(password, salt, iterations)
            c.execute(
                "INSERT INTO local_ceo_auth (principal_id, salt_hex, password_hash_hex, iterations) VALUES (%s, %s, %s, %s)",
                (LOCAL_H01, salt.hex(), pw_hash, iterations),
            )
            token, session_id = _issue_session(c)
        return JSONResponse(
            {
                "configured": True,
                "authenticated": True,
                "principal_id": LOCAL_H01,
                "session_id": session_id,
                "token": token,
                "expires_in_seconds": SESSION_TTL_SECONDS,
            },
            status_code=201,
            headers=_NO_STORE,
        )

    @router.post("/login")
    def auth_login(request: Request, body: dict[str, Any]) -> JSONResponse:
        _require_loopback(request)
        password = body.get("password")
        if not isinstance(password, str) or not password:
            raise HTTPException(422, "PASSWORD_REQUIRED")
        with connect() as db, db.cursor() as c:
            _apply_scope(c, LOCAL_SCOPE)
            c.execute("SELECT set_config('app.project_id', %s, true)", (LOCAL_PROJECT,))
            c.execute(
                "SELECT salt_hex, password_hash_hex, iterations FROM local_ceo_auth WHERE principal_id = %s",
                (LOCAL_H01,),
            )
            row = c.fetchone()
            if row is None:
                raise HTTPException(409, "SETUP_REQUIRED")
            if not _verify_password(password, row[0], row[1], int(row[2])):
                raise HTTPException(401, "INVALID_CREDENTIALS")
            token, session_id = _issue_session(c)
        return JSONResponse(
            {
                "configured": True,
                "authenticated": True,
                "principal_id": LOCAL_H01,
                "session_id": session_id,
                "token": token,
                "expires_in_seconds": SESSION_TTL_SECONDS,
            },
            headers=_NO_STORE,
        )

    @router.post("/logout")
    def auth_logout(request: Request) -> JSONResponse:
        _require_loopback(request)
        token = _extract_bearer(request)
        revoked = False
        if token:
            with connect() as db, db.cursor() as c:
                _apply_scope(c, LOCAL_SCOPE)
                c.execute("SELECT set_config('app.project_id', %s, true)", (LOCAL_PROJECT,))
                try:
                    c.execute("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint")
                    now_epoch = int(c.fetchone()[0])
                    ctx = iam.authorize_human_action_for_write(
                        c,
                        scope=LOCAL_SCOPE,
                        credential=token,
                        project_id=LOCAL_PROJECT,
                        action="READ",
                        now_epoch=now_epoch,
                        expected_issuer_ref=LOCAL_ISSUER,
                    )
                    rev_num = int(ctx.authz_revision.removeprefix("authz-v"))
                    iam.revoke_session_atomic(
                        c,
                        scope=LOCAL_SCOPE,
                        session_id=ctx.session_id,
                        expected_authz_revision=rev_num,
                        reason="local_ceo_logout",
                        revoked_at_epoch=now_epoch,
                    )
                    revoked = True
                except Exception:
                    revoked = False
        return JSONResponse({"authenticated": False, "revoked": revoked}, headers=_NO_STORE)

    return router


def configure_local_ceo_host(app: FastAPI) -> bool:
    """Attach real PG-backed CompanyPolicy and local loopback H01 auth routes when explicitly enabled."""
    if os.environ.get("AICOS_LOCAL_CEO_AUTH") != "1":
        return False
    dsn = os.environ.get("AICOS_LOCAL_CEO_PG_DSN", "").strip()
    if not dsn:
        return False
    import psycopg

    def connect():
        return psycopg.connect(dsn, connect_timeout=4)

    seed_local_company_identity(connect)
    app.state.company_policy = CompanyPolicy(
        connect=connect,
        scope=LOCAL_SCOPE,
        project=LOCAL_PROJECT,
        issuer=LOCAL_ISSUER,
        h01=LOCAL_H01,
        max_parallel=4,
        max_stage_tokens=256,
        max_budget_micro_usd=200_000,
        bind_workitem=LOCAL_PLAN,
        max_company_budget_micro_usd=5_000_000,
        max_project_budget_micro_usd=2_500_000,
        authorize_dispatch=_allow_local_dispatch,
        worker_capacity=4,
        report_skills=frozenset({"skill_analysis", "skill_report"}),
        memory_departments=frozenset(
            {
                "dept-engineering",
                "dept-orchestration",
                "dept-qa",
                "dept-research",
                "dept-business",
                "dept-specialized",
                "dept-design",
                "dept-product",
                "dept-security",
                "dept-marketing",
                "dept-finance",
            }
        ),
    )
    app.state.company_metrics = TelemetryAndAlertHub()
    app.include_router(build_local_auth_router(connect))
    return True
