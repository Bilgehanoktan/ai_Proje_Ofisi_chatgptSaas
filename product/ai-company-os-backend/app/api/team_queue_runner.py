"""A finite, user-started batch. Durable jobs live in company_world, never in this process."""
from __future__ import annotations

import asyncio
from threading import Lock

import httpx


# A second API process may race; T03 replay protection and job versions arbitrate in PostgreSQL.
_active = set()
_lock = Lock()


def scope_key(app, session):
    world = session.ceo.world
    return (app, world.tenant_id, world.company_id, world.environment_id, world.project_id, session.principal)


def running(key):
    with _lock:
        return key in _active


async def drain(app, key, authorization, batch):
    """Re-enter the canonical route, including its auth, T03 and transaction dependencies."""
    with _lock:
        if key in _active:
            return
        _active.add(key)
    try:
        # ASGITransport never opens a socket. Do not persist or log the calling session.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                     base_url="http://127.0.0.1", trust_env=False, follow_redirects=False,
                                     headers={"authorization": authorization}) as client:
            for ident, version, remaining in batch:
                while True:
                    result = await client.post("/api/v1/ceo/ai-ceo/queue/dispatch", json={
                        "action":"step", "id":ident, "version":version,
                        "directive":f"queue/{ident}/{version}", "total_budget_micro_usd":max(100, remaining),
                    })
                    if result.status_code != 200:
                        return
                    current = result.json()["job"]
                    if current["id"] != ident or current["version"] != version+1:
                        return
                    if current["state"] == "COMPLETED":
                        break
                    if current["state"] != "READY":
                        return
                    version = current["version"]
                    remaining = current["budget"] - current["spent"]
                    # Let pause/cancel requests waiting on the row lock run between commits.
                    await asyncio.sleep(.1)
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return
    finally:
        with _lock:
            _active.discard(key)
