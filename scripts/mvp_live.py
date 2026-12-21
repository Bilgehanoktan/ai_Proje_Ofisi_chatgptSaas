"""Disposable acceptance fixture. Only synthetic work and loopback Ollama."""
import os
import secrets
import sys
import httpx
import psycopg
from physical_r29 import SCOPE, PROJECT, OWNER, PLAN, CompanyPolicy, prepare, seed
from browser_r29 import worker

BODY = dict(directive="Design a fictional clock application with software testing and security checks.",
            mode="ollama", blueprint="dynamic", model_name="qwen2.5-coder:3b",
            concurrent_run_quota=1, max_output_tokens_per_stage=48)
BASE = "http://127.0.0.1:38429/api/v1"
ADMIN = dict(host="127.0.0.1", port=55450, user="aios", password=os.environ["POSTGRES_PASSWORD"], connect_timeout=4)


def setup():
    os.environ["AICOS_OLLAMA_URL"] = "http://127.0.0.1:11434"
    token, password = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with psycopg.connect(**ADMIN, dbname="aios_test", autocommit=True) as db:
        db.execute("CREATE DATABASE r29_physical")
    with psycopg.connect(**ADMIN, dbname="r29_physical", autocommit=True) as admin:
        prepare(admin, password, token)
        from psycopg import sql
        accounts_password = secrets.token_urlsafe(32)
        admin.execute(sql.SQL("CREATE ROLE mvp_accounts LOGIN PASSWORD {}").format(sql.Literal(accounts_password)))
        admin.execute("GRANT SELECT, INSERT, UPDATE ON pilot_identity TO mvp_accounts")
        admin.execute("GRANT SELECT ON active_company_owner,company_dispatch_admission TO t03_run_a")
        admin.execute("GRANT UPDATE(consumed_by) ON company_dispatch_admission TO t03_run_a")
    def accounts():
        return psycopg.connect(**dict(ADMIN,dbname="r29_physical",user="mvp_accounts",password=accounts_password))
    def connect():
        return psycopg.connect(**dict(ADMIN, dbname="r29_physical", user="t03_run_a", password=password))
    seed(connect, token)
    from app.api.company_session import consume_dispatch_admission
    policy = CompanyPolicy(connect, SCOPE, PROJECT, "issuer", OWNER, 3, 96, 40000, PLAN,
                           max_company_budget_micro_usd=80000, max_project_budget_micro_usd=60000,
                           authorize_dispatch=consume_dispatch_admission, worker_capacity=3, tenant_connect=accounts,
                           report_skills=frozenset({"skill_analysis"}),
                           memory_departments=frozenset({"dept-engineering","dept-orchestration",
                               "dept-qa","dept-research","dept-business","dept-specialized"}))
    return policy, httpx.Client(base_url=BASE, headers={"Authorization":"Bearer "+token},
                                trust_env=False, timeout=420)


def main():
    if not __debug__:
        raise RuntimeError("ASSERTIONS_REQUIRED")
    policy, client = setup()
    with worker(policy):
        assert client.get("office/world/overview").status_code==403
        owner={"email":"owner@example.invalid","password":secrets.token_urlsafe(18),"company_name":"Synthetic Clock"}
        signup=client.post("saas/signup",json=owner)
        assert signup.status_code==201
        account={"X-SaaS-Session":signup.json()["session_token"]}
        invite=client.post("saas/invitations",headers=account,json={"email":"member@example.invalid"})
        assert invite.status_code==201
        import hashlib, json
        assert client.get("office/world/overview").status_code == 403
        with psycopg.connect(**ADMIN,dbname="r29_physical") as issuer:
            scope=(SCOPE.tenant_id,SCOPE.company_id,SCOPE.environment_id,PROJECT,OWNER)
            issuer.execute("INSERT INTO company_owner_link VALUES (%s,%s,%s,%s,%s,%s,%s)",
                           (*scope,signup.json()["tenant_id"],signup.json()["user_id"]))
            digest="sha256:"+hashlib.sha256(json.dumps(["/api/v1/ceo/directives/dispatch",BODY],
                                                        sort_keys=True,allow_nan=False).encode()).hexdigest()
            issuer.execute("""INSERT INTO company_dispatch_admission VALUES (
                %s,%s,%s,%s,%s,'authz-v1','session',%s,clock_timestamp()+interval '5 minutes',NULL)""",(*scope,digest))
        assert client.get("office/world/overview").json()["company_id"] == SCOPE.company_id
        print("01 SaaS owner linked to T02 by isolated test issuer")
        catalog = [entry for page in range(1,4)
                   for entry in client.get("ceo/catalog/agents",params={"page":page,"page_size":100}).json()["items"]]
        print("02 counts",len(catalog),len({a["department_id"] for a in catalog}))
        assert len(catalog)==len({a["catalog_id"] for a in catalog})==267
        assert len({a["department_id"] for a in catalog})==18
        print("02 catalog OK")
        response = client.post("ceo/directives/dispatch",json=BODY)
        print("03 HTTP",response.status_code)
        if response.status_code != 200:
            reason=response.json().get("reason","HOLD")
            print(reason if reason.replace("_","").isalnum() and len(reason)<70 else "REJECTED")
            raise RuntimeError("DISPATCH")
        result = response.json()
        run = result["workflow_run"]
        seen=set()
        for item in run["dag"]:
            assert set(item["depends_on"]) <= seen
            seen.add(item["task_id"])
        assert len(seen) == len(run["stages"]) > 1
        print("04-05 dynamic DAG",len(seen))
        assert result["directive_record"]["all_real_local_model"]
        print("06 real Ollama",run["total_tokens"])
        assert result["report_statistics"]["word_count"] > 0
        print("07 granted text_stats OK")
    with worker(policy):
        with psycopg.connect(**ADMIN,dbname="r29_physical") as db:
            state = db.execute("SELECT state FROM company_world").fetchone()[0]
            assert state["world"]["workflow_runs"][-1]["workitem_id"] == run["workitem_id"]
            assert state["world"]["knowledge_state"]["entries"]
        print("08 restart OK")
        assert client.post("saas/login",json=owner).status_code==200
        accept="saas/invitations/"+invite.json()["invite_id"]+"/accept"
        member=client.post(accept,json={"password":secrets.token_urlsafe(18)})
        assert member.status_code==200
        assert member.json()["tenant_id"]==signup.json()["tenant_id"]
        membership=client.get("saas/membership",headers=account).json()
        assert not membership["h01_granted"] and membership["membership"]["tenant_id"]==signup.json()["tenant_id"]
        second=client.post("saas/signup",json=dict(owner,email="second@example.invalid")).json()
        assert second["tenant_id"] != signup.json()["tenant_id"]
        assert len(client.get("saas/export",headers={"X-SaaS-Session":second["session_token"]}).json()["bundle"]["members"])==1
        export=client.get("saas/export",headers=account)
        assert len(export.json()["bundle"]["members"])==2
        print("CHECK SaaS restart, login, invite, export")
        events=client.get("office/events").json()
        assert client.get("office/world/overview").status_code==200
        assert events.get("events") and run["qa_verdict"]["verdict"]=="PASS"
        print("09 office events",len(events.get("events",[])))
        print("10 QA",run["qa_verdict"]["verdict"])
        decision=result["decision_box_item"]
        path="ceo/decisions/"+decision["decision_id"]+"/resolve"
        vote=dict(chosen_option="REQUEST_REVISION",expected_revision=1,rationale="synthetic review")
        revision=client.post(path,json=vote)
        assert revision.status_code==200 and revision.json()["decision"]["status"]=="REVISION_REQUESTED"
        assert client.post(path,json=vote).status_code==409
        assert client.post("ceo/directives/dispatch",json=dict(BODY,total_budget_micro_usd=40001)).status_code==403
        print("11 decision and budget OK")
    if "--integration" in sys.argv:
        from operations_smoke import check
        check(policy,client,run)
    if "--browser" in sys.argv:
        from company_ui_smoke import check
        check(policy,client,run)
    with worker(policy):
        link=decision["decision_id"]
        revised=dict(BODY,revision_of=link,directive=BODY["directive"]+" [REWORK: synthetic review]")
        assert client.post("ceo/directives/dispatch",json=dict(revised,directive="wrong")).status_code==409
        with psycopg.connect(**ADMIN,dbname="r29_physical") as issuer:
            digest="sha256:"+hashlib.sha256(json.dumps(["/api/v1/ceo/directives/dispatch",revised],
                                                        sort_keys=True,allow_nan=False).encode()).hexdigest()
            issuer.execute("""INSERT INTO company_dispatch_admission VALUES (
                %s,%s,%s,%s,%s,'authz-v1','session',%s,clock_timestamp()+interval '5 minutes',NULL)""",(*scope,digest))
        restored=client.post("ceo/directives/dispatch",json=revised)
        print("CHECK revision",restored.status_code)
        assert restored.status_code==200
        updated=restored.json()
        assert updated["reworked_from_decision_id"]==link
        assert updated["directive_record"]["all_real_local_model"]
        assert updated["workflow_run"]["qa_verdict"]["verdict"]=="PASS"
        assert updated["workflow_run"]["workitem_id"] != run["workitem_id"]
        assert client.post("ceo/directives/dispatch",json=revised).status_code==409
        with psycopg.connect(**ADMIN,dbname="r29_physical") as issuer:
            assert issuer.execute("SELECT count(DISTINCT consumed_by) FROM company_dispatch_admission").fetchone()[0]==2
        print("CHECK real Ollama rework, two grants consumed, duplicate rejected")
        replacement=updated["decision_box_item"]["decision_id"]
        test_vote=dict(chosen_option="APPROVE_DELIVERABLE",expected_revision=1,
                       rationale="Isolated synthetic test only - no human or release authorization")
        resolve="ceo/decisions/"+replacement+"/resolve"
        assert client.post(resolve,json=test_vote,headers={"Authorization":"Bearer invalid"}).status_code==403
        resolved=client.post(resolve,json=test_vote)
        assert resolved.status_code==200 and resolved.json()["decision"]["status"]=="APPROVED_H01"
        assert client.post(resolve,json=test_vote).status_code==409
        print("CHECK synthetic decision transition only, invalid and duplicate denied")
        refused=dict(BODY,directive="Unapproved fictional clock variation")
        held=client.post("ceo/directives/dispatch",json=refused)
        assert held.status_code==202 and held.json()["spend_allowed"] is False
        assert client.get("ceo/history").json()["usage"]["completed"]==2
        print("CHECK missing grant HOLD, no third run")
        assert client.post("saas/account/close",headers=account).status_code==200
        assert client.get("saas/export",headers=account).status_code==403
        assert client.get("office/world/overview").status_code==403
        print("CHECK closure blocks previously valid T02")
    client.close()


if __name__=="__main__":
    main()
