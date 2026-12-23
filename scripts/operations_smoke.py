from dataclasses import replace
from browser_r29 import worker


def check(policy, client, run):
    with worker(policy):
        history = client.get("ceo/history")
        assert history.status_code == 200
        data = history.json()
        assert data["dags"][0]["workitem_id"] == run["workitem_id"]
        assert data["dags"][0]["task_count"] == len(run["stages"])
        assert data["workers"][0]["active_tasks"] == 0
        assert data["consumed_seq"] > 0 and data["usage"]["tokens"] > 0
        print("CHECK history, DAG, local worker, cursor, usage")
        services=client.get("ceo/services").json()
        assert services["usage"]["tokens"]==run["total_tokens"]
        assert not services["charging_allowed"] and not services["providers"]
        assert services["event_count"]>0
        print("CHECK project usage, billing HOLD, providers off, telemetry")
        search = client.get("ceo/knowledge?q=fictional")
        assert search.status_code == 200 and search.json()["items"]
        assert search.json()["items"][0]["source_workitem_id"] == run["workitem_id"]
        print("CHECK knowledge and source")
        projection = client.get("office/projection").json()
        assert projection["resynced"] and projection["last_seq"] > 0
        assert projection["agents"] and projection["floors"]
        assert client.get("office/projection?since="+str(projection["last_seq"])).json()["event_count"]==0
        print("CHECK office resync and incremental read")
        assert client.post("ceo/operations/plan",json={"reason":"Review a clock"}).status_code==200
        assert client.post("ceo/operations/halt",json={"reason":"Maintenance"}).status_code==200
    with worker(replace(policy,memory_departments=frozenset())):
        assert client.get("ceo/knowledge?q=clock").status_code==403
        status = client.get("ceo/history").json()
        assert status["operations_halted"] and len(status["plans"])==1
        assert client.post("ceo/directives/dispatch",json={"directive":"Blocked"}).status_code==423
        assert client.post("ceo/operations/resume",json={"reason":"Continue"}).status_code==200
        print("CHECK memory deny, durable halt, resume, plan")
