"""Run only in a disposable local PG16 cluster. Never reuse an existing app database."""
import multiprocessing
import os
from pathlib import Path
import secrets
import sys
import time

import psycopg
from psycopg import sql
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BACK = ROOT / "product/ai-company-os-backend"
sys.path.insert(0, str(BACK))
from app.api.company_host import PublishedPlan, create_company_app, digest
from app.api.company_session import CompanyPolicy
from app.core.transaction import postgres_t02_iam_org_store as iam
from app.core.transaction import postgres_t03_workitem_store as work
from app.engines.office_engine.postgres_multi_floor_store import OFFICE_ENGINE_MULTI_FLOOR_DDL

SCOPE = work.T03Scope("ten_a", "cmp_a", "DEV")
PROJECT = "demo-project"
OWNER = "human-ceo-h01"
PLAN = PublishedPlan(1, "project-v1", "RESEARCH", "v1", "binding-v1", "pub", "ent",
                     "plan", digest("plan"), "owner", 1, 1)


def prepare(admin, password, credential):
    with admin.cursor() as c:
        c.execute("SELECT current_database(),current_setting('server_version_num')::int")
        db, version = c.fetchone()
        if db != "r29_physical" or not 160000 <= version < 170000:
            raise RuntimeError("ISOLATED_PG16_REQUIRED")
        c.execute("CREATE ROLE t03_run_b NOLOGIN")
        c.execute(sql.SQL("CREATE ROLE t03_run_a LOGIN PASSWORD {}").format(sql.Literal(password)))
        c.execute(iam.T02_IAM_ORG_CANDIDATE_DDL)
        c.execute(OFFICE_ENGINE_MULTI_FLOOR_DDL)
        for path in sorted((ROOT / "candidates/T03-A1").glob("0*.sql")):
            c.execute(path.read_text("utf8"))
        c.execute((BACK / "app/api/company_session.sql").read_text("utf8"))
        for schema in ("t02_iam_org_candidate", "office_engine_candidate", "t03_a1_candidate"):
            c.execute(f"GRANT USAGE ON SCHEMA {schema} TO t03_run_a")
            c.execute(f"GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA {schema} TO t03_run_a")
            c.execute(f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA {schema} TO t03_run_a")
        c.execute("GRANT SELECT,INSERT,UPDATE ON company_world,company_spend TO t03_run_a")
        c.execute("GRANT INSERT ON company_journal TO t03_run_a")
        for name in ("issuer_roots","iam_sessions","iam_revocations","org_units",
                     "issuer_custody_keys","org_memberships"):
            table = "t02_iam_org_candidate." + name
            c.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            c.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            c.execute(f"""CREATE POLICY local_scope ON {table} TO t03_run_a USING
                         ((tenant_id,company_id,environment_id)=('ten_a','cmp_a','DEV'))""")


def seed(connect, credential):
    with connect() as db, db.cursor() as c:
        now = int(time.time())
        iam.register_issuer_root(c, scope=SCOPE, issuer_ref="issuer", root_digest=digest("root"),
                                 custody_ref="synthetic")
        iam.issue_server_session(c, scope=SCOPE, session_id="session", credential=credential,
            principal_id=OWNER, principal_kind="HUMAN", agent_instance_id=None, issuer_ref="issuer",
            issued_at_epoch=now-1, expires_at_epoch=now+600)
        iam.upsert_org_unit(c, scope=SCOPE, unit_id="exec", department_name="Executive", team_name="Core")
        iam.grant_project_membership(c, scope=SCOPE, project_id=PROJECT, principal_id=OWNER,
            unit_id="exec", role_name="CEO", can_create_workitem=True, can_read_workitem=True)
        work.create_project_head_and_revision(c, scope=SCOPE, project_id=PROJECT,
            revision_ref="project-v1", content_digest=digest("content"), owner_principal_id=OWNER,
            workowner_ref="owner")
        work.publish_worktype_version(c, worktype_id="RESEARCH", worktype_version="v1",
            plan_digest=PLAN.plan_revision, content_digest=digest("content"),
            provenance_digest=digest("source"), publish_ref="pub", publication_owner_id=OWNER)
        work.activate_worktype_scope_binding(c, scope=SCOPE, project_id=PROJECT,
            worktype_id="RESEARCH", worktype_version="v1", content_digest=digest("content"),
            binding_revision="binding-v1", binding_digest=digest("binding"), publish_ref="pub",
            entitlement_ref="ent", bound_by=OWNER)


def vote_worker(conn_args, credential, barrier, queue):
    def connect():
        return psycopg.connect(**conn_args)
    policy = CompanyPolicy(connect, SCOPE, PROJECT, "issuer", OWNER, 3, 96, 40000, PLAN)
    with TestClient(create_company_app(policy), headers={"Authorization":"Bearer "+credential}) as api:
        barrier.wait(60)
        res = api.post("/api/v1/ceo/decisions/dec-h01-floor3-expansion/resolve",
                       json={"expected_revision":1, "chosen_option":"DEFER_HOLD",
                             "rationale":"synthetic review"})
        queue.put((os.getpid(), res.status_code))


def exercise(connect, credential, admin, conn_args):
    def client(project=PROJECT):
        policy = CompanyPolicy(connect, SCOPE, project, "issuer", OWNER, 3, 96, 40000, PLAN)
        return TestClient(create_company_app(policy), headers={"Authorization":"Bearer "+credential})

    api = client()
    base = "/api/v1/ceo"
    assert api.get(base+"/summary").status_code == 200
    assert client("other").get(base+"/summary").status_code == 403
    print("IAM_SCOPE_OK")
    agent = api.get(base+"/catalog/agents?q=KVKK").json()["items"][0]["catalog_id"]
    hire = base+"/catalog/agents/"+agent+"/hire"
    assert api.post(hire,json={"approver_principal_id":"spoof"}).status_code == 403
    assert api.post(hire,json={"target_floor_id":"floor-2"}).status_code == 201
    assert client().post(hire,json={"target_floor_id":"floor-2"}).status_code == 200
    print("HIRE_REOPEN_OK")
    ctx = multiprocessing.get_context("spawn")
    barrier, queue = ctx.Barrier(2), ctx.Queue()
    workers = [ctx.Process(target=vote_worker, args=(conn_args, credential, barrier, queue))
               for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(90)
        if worker.exitcode != 0:
            raise RuntimeError("WORKER_FAILED")
    results = [queue.get(timeout=5) for _ in workers]
    assert len({pid for pid, _ in results}) == 2
    codes = sorted(status for _, status in results)
    print("CONCURRENT", codes)
    assert codes == [200,409]
    dispatch = base+"/directives/dispatch"
    body = {"directive":"synthetic research", "mode":"mock"}
    assert api.post(dispatch,json=dict(body,total_budget_micro_usd=40001)).status_code == 403
    for _ in range(2):
        res = client().post(dispatch,json=body)
        assert res.status_code == 202 and res.json()["spend_allowed"] is False
    with admin.cursor() as c:
        for table in ("t03_a1_candidate.workitem_heads","t03_a1_candidate.workitem_events",
                      "t03_a1_candidate.workitem_outbox","office_engine_candidate.office_outbox_events",
                      "office_engine_candidate.office_audit_log","company_journal"):
            c.execute("SELECT count(*) FROM "+table)
            count = c.fetchone()[0]
            print(table,count)
            assert count == 1 if table.startswith("t03") else count > 0
    with connect() as db, db.cursor() as c:
        iam.revoke_session_atomic(c,scope=SCOPE,session_id="session",expected_authz_revision=1,
                                  reason="test",revoked_at_epoch=int(time.time()))
    assert client().get(base+"/summary").status_code == 403
    print("REVOKE_OK")


def main():
    password = secrets.token_urlsafe(32)
    credential = secrets.token_urlsafe(32)
    args = dict(host="127.0.0.1",port=55439,user="aios",password="aios_test_pw",connect_timeout=4)
    with psycopg.connect(**args,dbname="aios_test",autocommit=True) as db:
        db.execute("CREATE DATABASE r29_physical")
    with psycopg.connect(**args,dbname="r29_physical",autocommit=True) as admin:
        prepare(admin,password,credential)
        def connect():
            return psycopg.connect(**dict(args,dbname="r29_physical",user="t03_run_a",password=password))
        seed(connect,credential)
        exercise(connect,credential,admin,dict(args,dbname="r29_physical",user="t03_run_a",password=password))


if __name__ == "__main__":
    main()
