"""PostgreSQL storage for self-service pilot accounts. No T02 authority is minted here."""
from contextvars import ContextVar
from functools import wraps
from hashlib import sha256
from typing import Any
import json
from fastapi import Request, HTTPException

_connect = ContextVar("tenant_connect", default=None)
_rows = ContextVar("tenant_rows", default=None)


async def bind_repository(request: Request):
    token = _connect.set(getattr(request.app.state, "tenant_connect", None))
    try:
        yield
    finally:
        _connect.reset(token)


def key(value):
    return sha256(value.encode("utf8")).hexdigest()


def bucket(kind, default):
    current = _rows.get()
    return default if current is None else current[kind]


def persistent(endpoint):
    @wraps(endpoint)
    def call(**kwargs):
        connect = _connect.get()
        if connect is None:
            return endpoint(**kwargs)
        with connect() as db, db.cursor() as cur:
            if db.autocommit:
                raise HTTPException(503,"TRANSACTION_REQUIRED")
            # Serialize invitation redemption, closure and login across pilot processes.
            cur.execute("LOCK TABLE pilot_identity IN SHARE ROW EXCLUSIVE MODE")
            rows: dict[str,dict[str,Any]] = {"account":{}, "session":{}, "invite":{}}
            session = kwargs.get("x_saas_session")
            invite = kwargs.get("invite_id")
            email = str(kwargs.get("body",{}).get("email","")).strip().lower()

            def lookup(kind, raw):
                cur.execute("SELECT payload FROM pilot_identity WHERE kind=%s AND fingerprint=%s",
                            (kind,key(raw)))
                found = cur.fetchone()
                if found:
                    rows[kind][raw] = found[0]
                    return found[0]

            tenant = None
            if session:
                current = lookup("session", session)
                if current and current["active"]:
                    tenant = current["tenant_id"]
            elif invite:
                invitation = lookup("invite",invite)
                if invitation:
                    email = invitation["email"]
            if email and not session:
                lookup("account", email)
            if tenant:
                cur.execute("SELECT kind,fingerprint,payload FROM pilot_identity WHERE tenant_id=%s",
                            (tenant,))
                for kind, fingerprint, payload in cur.fetchall():
                    if kind == "session" and fingerprint == key(session):
                        continue
                    raw = payload["email"] if kind=="account" else "#"+fingerprint
                    rows[kind][raw] = payload
            initial = {(kind,k):json.dumps(v,sort_keys=True) for kind,items in rows.items()
                       for k,v in items.items()}
            handle = _rows.set(rows)
            try:
                response = endpoint(**kwargs)
                if response.status_code >= 400:
                    return response
                for kind, items in rows.items():
                    for raw, record in items.items():
                        data = dict(record)
                        if kind=="invite":
                            data.pop("invite_id",None)
                        if initial.get((kind,raw)) == json.dumps(data,sort_keys=True):
                            continue
                        stored = kind!="account" and raw.startswith("#") and (kind,raw) in initial
                        fingerprint = raw[1:] if stored else key(raw)
                        cur.execute("""INSERT INTO pilot_identity(kind,fingerprint,tenant_id,payload)
                            VALUES (%s,%s,%s,%s::jsonb)
                            ON CONFLICT (kind,fingerprint) DO UPDATE SET payload=excluded.payload
                            WHERE pilot_identity.tenant_id=excluded.tenant_id""",
                            (kind,fingerprint,data["tenant_id"],json.dumps(data)))
                        if cur.rowcount != 1:
                            raise HTTPException(409,"IDENTITY_CONFLICT")
                return response
            finally:
                _rows.reset(handle)
    return call
