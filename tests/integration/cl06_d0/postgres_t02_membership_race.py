"""Physical PG16 first-membership race; call only in disposable CL06 D0 fixture DB.

The caller must supply the existing verified socket factory and a seeded ACTIVE
ORG unit in the fixture scope. No credentials, network setup, DDL or cleanup here.
Discard the disposable cluster after preserving the receipt.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from app.core.transaction.postgres_t02_iam_org_store import grant_project_membership
from app.core.transaction.postgres_t03_workitem_store import T03StoreConflictError, verify_t03_rls_context


class _FirstReadBarrier:
    def __init__(self, cursor, barrier):
        self.cursor = cursor
        self.barrier = barrier
        self.first_read = False

    def execute(self, sql, params=()):
        self.first_read = "SELECT membership_revision FROM t02_iam_org_candidate.org_memberships" in sql
        return self.cursor.execute(sql, params)

    def fetchone(self):
        row = self.cursor.fetchone()
        if self.first_read:
            self.first_read = False
            if row is not None:
                raise AssertionError("Expected fresh synthetic membership")
            self.barrier.wait(timeout=15)
        return row


def run_first_membership_race(connect, *, scope, unit_id):
    """Two independent READ COMMITTED connections, first insert race, retry/readback.

    connect must be the existing verified CL06 factory for a disposable synthetic
    database, not a production or customer database. The successful writer commits
    only test data. The losing writer rolls back before a fresh transaction retries.
    """
    project_id = "race-" + uuid4().hex
    principal_id = "synthetic-" + uuid4().hex
    barrier = Barrier(2)

    def grant(cursor, role):
        return grant_project_membership(
            cursor, scope=scope, project_id=project_id, principal_id=principal_id,
            unit_id=unit_id, role_name=role, can_create_workitem=True,
            can_read_workitem=True,
        )

    def writer(role):
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                cur.execute("SET LOCAL lock_timeout = '10s'")
                cur.execute("SET LOCAL statement_timeout = '20s'")
                try:
                    result = grant(_FirstReadBarrier(cur, barrier), role)
                except T03StoreConflictError as exc:
                    conn.rollback()
                    if str(exc) != "T02_MEMBERSHIP_REVISION_CAS_CONFLICT":
                        raise
                    return {"outcome": "CONFLICT", "role": role}
                conn.commit()
                return {"outcome": "COMMITTED", "role": role, "receipt": result}
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(writer, "Reviewer")
        b = pool.submit(writer, "Engineer")
        results = [a.result(timeout=40), b.result(timeout=40)]
    winners = [r for r in results if r["outcome"] == "COMMITTED"]
    losers = [r for r in results if r["outcome"] == "CONFLICT"]
    if len(winners) != 1 or len(losers) != 1:
        raise AssertionError("Exactly one first revision must commit")
    winner = winners[0]["receipt"]
    if winner["membership_revision"] != 1:
        raise AssertionError("First successful revision must be 1")
    conn = connect()
    try:
        with conn.cursor() as cur:
            verify_t03_rls_context(cur)
            def readback():
                cur.execute(
                    "SELECT role_name, membership_revision, membership_digest "
                    "FROM t02_iam_org_candidate.org_memberships WHERE tenant_id=%s "
                    "AND company_id=%s AND environment_id=%s AND project_id=%s AND principal_id=%s",
                    (scope.tenant_id, scope.company_id, scope.environment_id, project_id, principal_id),
                )
                return cur.fetchone()
            before = readback()
            if before != (winner["role_name"], 1, winner["org_membership_digest"]):
                raise AssertionError("Winner digest/role overwritten")
            retry = grant(cur, losers[0]["role"])
            after = readback()
            if after != (retry["role_name"], 2, retry["org_membership_digest"]):
                raise AssertionError("Retry must persist revision 2 with matching digest")
            conn.commit()
        return {"classification": "ISOLATED_DEV_PHYSICAL_PG16_MEMBERSHIP_CAS", "results": results,
                "before": before, "after": after, "retry": retry, "status": "PASS"}
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
