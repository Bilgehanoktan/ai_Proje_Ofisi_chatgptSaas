"""Alan 16: SaaS Self-Serve Lifecycle Router (Signup, Login, Invitations, Tenant Export & Account Closure).

Security invariants:
  - Passwords hashed with PBKDF2-HMAC-SHA256 + per-user random salt (never stored or returned in plaintext).
  - Constant-time hash verification (`hmac.compare_digest`).
  - Strict tenant isolation: invitations, data export, and account closure are bound to authenticated session's tenant.
  - Closing an account immediately revokes all active sessions for that tenant/account.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from typing import Any

from fastapi import APIRouter, Header
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/api/v1/saas", tags=["saas-self-serve"])
_NO_STORE = {"Cache-Control": "no-store"}

_LOCK = threading.Lock()
_USERS_BY_EMAIL: dict[str, dict[str, Any]] = {}
_SESSIONS: dict[str, dict[str, Any]] = {}
_INVITATIONS: dict[str, dict[str, Any]] = {}


def _hash_password(password: str, salt_hex: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 100_000)
    return dk.hex()


def _require_session(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    with _LOCK:
        sess = _SESSIONS.get(token)
        if not sess or not sess.get("active"):
            return None
        user = _USERS_BY_EMAIL.get(sess["email"])
        if not user or user.get("status") != "ACTIVE":
            return None
        return dict(sess)


@router.post("/signup")
def saas_signup(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    company_name = str(body.get("company_name", "")).strip()
    if "@" not in email or len(password) < 8 or not company_name:
        return JSONResponse({"outcome": "REJECTED", "reason": "SIGNUP_FIELDS_INVALID"}, status_code=422, headers=_NO_STORE)

    with _LOCK:
        if email in _USERS_BY_EMAIL:
            return JSONResponse({"outcome": "CONFLICT", "reason": "EMAIL_ALREADY_REGISTERED"}, status_code=409, headers=_NO_STORE)
        salt = secrets.token_hex(16)
        pw_hash = _hash_password(password, salt)
        tenant_id = f"ten-{secrets.token_hex(6)}"
        user_id = f"usr-{secrets.token_hex(6)}"
        session_token = secrets.token_urlsafe(32)
        _USERS_BY_EMAIL[email] = {
            "user_id": user_id,
            "email": email,
            "company_name": company_name,
            "tenant_id": tenant_id,
            "role": "OWNER",
            "status": "ACTIVE",
            "salt": salt,
            "pw_hash": pw_hash,
            "created_at": int(time.time()),
        }
        _SESSIONS[session_token] = {
            "user_id": user_id,
            "email": email,
            "tenant_id": tenant_id,
            "role": "OWNER",
            "active": True,
        }

    return JSONResponse(
        {
            "outcome": "SIGNED_UP",
            "user_id": user_id,
            "tenant_id": tenant_id,
            "company_name": company_name,
            "role": "OWNER",
            "session_token": session_token,
            "plan_id": "FREE_LOCAL",
        },
        status_code=201,
        headers=_NO_STORE,
    )


@router.post("/login")
def saas_login(body: dict[str, Any]) -> JSONResponse:
    if not isinstance(body, dict):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVALID_BODY"}, status_code=422, headers=_NO_STORE)
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    with _LOCK:
        user = _USERS_BY_EMAIL.get(email)
        if not user or user.get("status") != "ACTIVE":
            return JSONResponse({"outcome": "DENIED", "reason": "INVALID_CREDENTIALS"}, status_code=401, headers=_NO_STORE)
        calc = _hash_password(password, user["salt"])
        if not hmac.compare_digest(calc, user["pw_hash"]):
            return JSONResponse({"outcome": "DENIED", "reason": "INVALID_CREDENTIALS"}, status_code=401, headers=_NO_STORE)
        token = secrets.token_urlsafe(32)
        _SESSIONS[token] = {
            "user_id": user["user_id"],
            "email": email,
            "tenant_id": user["tenant_id"],
            "role": user["role"],
            "active": True,
        }
    return JSONResponse(
        {"outcome": "LOGGED_IN", "tenant_id": user["tenant_id"], "role": user["role"], "session_token": token},
        status_code=200,
        headers=_NO_STORE,
    )


@router.post("/invitations")
def create_invitation(
    body: dict[str, Any],
    x_saas_session: str | None = Header(default=None, alias="X-SaaS-Session"),
) -> JSONResponse:
    sess = _require_session(x_saas_session)
    if not sess or sess["role"] not in ("OWNER", "ADMIN"):
        return JSONResponse({"outcome": "DENIED", "reason": "SAAS_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
    invitee = str(body.get("email", "")).strip().lower()
    role = str(body.get("role", "MEMBER")).upper().strip()
    if "@" not in invitee or role not in ("ADMIN", "MEMBER", "VIEWER"):
        return JSONResponse({"outcome": "REJECTED", "reason": "INVITATION_INVALID"}, status_code=422, headers=_NO_STORE)
    invite_id = f"inv-{secrets.token_hex(6)}"
    with _LOCK:
        _INVITATIONS[invite_id] = {
            "invite_id": invite_id,
            "tenant_id": sess["tenant_id"],
            "invited_by": sess["email"],
            "email": invitee,
            "role": role,
            "status": "PENDING",
        }
    return JSONResponse({"outcome": "INVITED", **_INVITATIONS[invite_id]}, status_code=201, headers=_NO_STORE)


@router.post("/invitations/{invite_id}/accept")
def accept_invitation(invite_id: str, body: dict[str, Any]) -> JSONResponse:
    password = str(body.get("password", ""))
    if len(password) < 8:
        return JSONResponse({"outcome": "REJECTED", "reason": "PASSWORD_TOO_SHORT"}, status_code=422, headers=_NO_STORE)
    with _LOCK:
        inv = _INVITATIONS.get(invite_id)
        if not inv or inv["status"] != "PENDING":
            return JSONResponse({"outcome": "DENIED", "reason": "INVITATION_NOT_ACTIVE"}, status_code=404, headers=_NO_STORE)
        email = inv["email"]
        if email in _USERS_BY_EMAIL:
            return JSONResponse({"outcome": "CONFLICT", "reason": "EMAIL_ALREADY_REGISTERED"}, status_code=409, headers=_NO_STORE)
        salt = secrets.token_hex(16)
        user_id = f"usr-{secrets.token_hex(6)}"
        token = secrets.token_urlsafe(32)
        _USERS_BY_EMAIL[email] = {
            "user_id": user_id,
            "email": email,
            "company_name": inv["tenant_id"],
            "tenant_id": inv["tenant_id"],
            "role": inv["role"],
            "status": "ACTIVE",
            "salt": salt,
            "pw_hash": _hash_password(password, salt),
            "created_at": int(time.time()),
        }
        _SESSIONS[token] = {
            "user_id": user_id,
            "email": email,
            "tenant_id": inv["tenant_id"],
            "role": inv["role"],
            "active": True,
        }
        inv["status"] = "ACCEPTED"
    return JSONResponse(
        {"outcome": "INVITATION_ACCEPTED", "tenant_id": inv["tenant_id"], "role": inv["role"], "session_token": token},
        status_code=200,
        headers=_NO_STORE,
    )


@router.get("/export")
def export_tenant_data(x_saas_session: str | None = Header(default=None, alias="X-SaaS-Session")) -> JSONResponse:
    sess = _require_session(x_saas_session)
    if not sess:
        return JSONResponse({"outcome": "DENIED", "reason": "SAAS_AUTHZ_DENIED"}, status_code=403, headers=_NO_STORE)
    tid = sess["tenant_id"]
    with _LOCK:
        members = [
            {"user_id": u["user_id"], "email": u["email"], "role": u["role"], "status": u["status"]}
            for u in _USERS_BY_EMAIL.values()
            if u["tenant_id"] == tid
        ]
        invs = [dict(i) for i in _INVITATIONS.values() if i["tenant_id"] == tid]
    bundle = {"tenant_id": tid, "members": members, "invitations": invs}
    digest = "sha256:" + hashlib.sha256(
        json.dumps(bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    ).hexdigest()
    return JSONResponse({"outcome": "EXPORTED", "export_digest": digest, "bundle": bundle}, status_code=200, headers=_NO_STORE)


@router.post("/account/close")
def close_account(x_saas_session: str | None = Header(default=None, alias="X-SaaS-Session")) -> JSONResponse:
    sess = _require_session(x_saas_session)
    if not sess or sess["role"] != "OWNER":
        return JSONResponse({"outcome": "DENIED", "reason": "OWNER_REQUIRED_FOR_CLOSE"}, status_code=403, headers=_NO_STORE)
    tid = sess["tenant_id"]
    revoked_sessions = 0
    with _LOCK:
        for u in _USERS_BY_EMAIL.values():
            if u["tenant_id"] == tid:
                u["status"] = "CLOSED"
        for s in _SESSIONS.values():
            if s["tenant_id"] == tid and s["active"]:
                s["active"] = False
                revoked_sessions += 1
        for i in _INVITATIONS.values():
            if i["tenant_id"] == tid and i["status"] == "PENDING":
                i["status"] = "REVOKED"
    return JSONResponse(
        {"outcome": "ACCOUNT_CLOSED", "tenant_id": tid, "revoked_sessions": revoked_sessions},
        status_code=200,
        headers=_NO_STORE,
    )
