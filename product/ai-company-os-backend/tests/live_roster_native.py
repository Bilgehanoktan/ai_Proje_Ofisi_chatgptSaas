"""Opt-in 267-role integration test using the installed llama.cpp executable.

Synthetic CompanySession with real planner, coordinator, snapshot serialization and local
inference. SQLite here is a private restart log for the test, not the production data store.
Use live_roster_267.py for actual T03, HTTP and PostgreSQL coverage.
"""
import argparse
from contextlib import contextmanager
from enum import Enum
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import time

import httpx
import live_roster_267 as exercise
from live_team_queue import LOCAL_H01, LOCAL_PROJECT, LOCAL_SCOPE, check_result
from app.api.company_session import CompanySession, restore, snapshot
from app.core.orchestrator.persistent_team_queue import create_job, advance, job_view
from app.engines.model_gateway.local_adapters import AdapterInvocationResult, ModelAdapterError
from app.engines.model_gateway.queue_models import LocalProfile, LocalProfiles


class NativeProvider(str, Enum):
    LLAMA_CPP = "LLAMA_CPP"


@contextmanager
def local_model(server, name):
    # Resolve only already-installed Qwen blobs. Source paths never enter the checkpoint.
    with httpx.Client(base_url="http://127.0.0.1:11434",trust_env=False) as local:
        info=local.post("/api/show",json={"model":name}).raise_for_status().json()
    model=Path(re.search(r'(?m)^FROM (.+)$',info["modelfile"])[1].strip().strip('"'))
    if (not model.is_file() or model.is_symlink()
            or not re.fullmatch("sha256-[0-9a-f]{64}",model.name)):
        raise ValueError("local GGUF model required")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    args=[str(server),"-m",str(model),"--alias",name,"--port",str(port),"--host","127.0.0.1",
          "-ngl","0","--no-repack","--no-warmup","--no-ui","-b","64","-ub","64",
          "-c","2048","-np","1","-t","6"]
    proc=subprocess.Popen(args,env={**os.environ,"CUDA_VISIBLE_DEVICES":"-1","GGML_VK_VISIBLE_DEVICES":"-1"},
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}",timeout=120,trust_env=False) as client:
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError("local model process exited")
                try:
                    if client.get("/health",timeout=2).status_code==200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.25)
            else:
                raise RuntimeError("local model unavailable")
            yield client
    finally:
        proc.terminate()
        proc.wait(timeout=20)


class LocalNative:
    provider=NativeProvider.LLAMA_CPP
    micro_usd_per_token=1

    def __init__(self,server):
        self.server=server
        self.context=None
        self.model=None

    def close(self):
        if self.context is not None:
            self.context.__exit__(None,None,None)
            self.context=None
            self.model=None

    def invoke(self,request):
        request.validate()
        if self.model!=request.model_name:
            self.close()
            self.context=local_model(self.server,request.model_name)
            self.client=self.context.__enter__()
            self.model=request.model_name
        start=time.monotonic()
        response=self.client.post("/v1/chat/completions",json={
            "model":self.model,"messages":[{"role":"user","content":request.prompt}],
            "max_tokens":request.max_output_tokens,"temperature":0,"stream":False,
        }).raise_for_status().json()
        output=response["choices"][0]["message"]["content"].strip()
        before=response["usage"]["prompt_tokens"]
        after=response["usage"]["completion_tokens"]
        if response["model"]!=self.model or not output or min(before,after)<=0:
            raise ModelAdapterError("NATIVE_RESPONSE_INVALID")
        digest=sha256(json.dumps([self.model,request.task_id,request.workitem_id,
                                  request.prompt,output,before,after]).encode()).hexdigest()
        return AdapterInvocationResult(provider=self.provider,model_name=self.model,output_text=output,
            input_tokens=before,output_tokens=after,estimated_cost_micro_usd=before+after,
            latency_ms=int((time.monotonic()-start)*1000),is_mock=False,is_real_local_model=True,
            provenance_digest="sha256:"+digest,reason="LOCAL_LLAMA_CPP_TEST")


def run(db,adapter,resume):
    small,big="qwen2.5-coder:3b","qwen2.5-coder:7b"
    registry=LocalProfiles({"auto":exercise.CpuRosterProfile("Native local",small,big,lambda:adapter),
                            "coder-3b":LocalProfile("Local 3B",small,small,lambda:adapter)})
    if not resume:
        company=restore(None,LOCAL_SCOPE)
        company.world.project_id=LOCAL_PROJECT
        company.hire_all_catalog_agents()
        s=CompanySession(company,LOCAL_H01,1,24,exercise.BUDGET,workitem_id="roster-native",
                         t1_dispatch_authorized=True)
        j=create_job(s,registry,exercise.GOAL,None,"auto",exercise.BUDGET)
        with db:
            db.execute("CREATE TABLE progress(version INTEGER PRIMARY KEY, state TEXT NOT NULL, first_digest TEXT)")
            db.execute("INSERT INTO progress VALUES(?,?,NULL)",(j["version"],snapshot(company)))
        print("admitted",len(company.hired_catalog_map),"stages",j["total"],flush=True)
        del company,s
    start=time.monotonic()
    while True:
        version,data,first=db.execute("SELECT version,state,first_digest FROM progress").fetchone()
        company=restore(json.loads(data),LOCAL_SCOPE)
        j=job_view(company.world.team_queue[0])
        assert j["version"]==version and j["goal"]==exercise.GOAL and company.world.project_id==LOCAL_PROJECT
        if j["state"]!="READY":
            break
        s=CompanySession(company,LOCAL_H01,1,24,exercise.BUDGET,workitem_id=f"test-step-{version}",
                         t1_dispatch_authorized=True)
        out=advance(s,registry,j["id"],version,exercise.BUDGET)
        j=out["job"]
        first=first or out["stage"]["result_digest"]
        with db:
            updated=db.execute("UPDATE progress SET version=?,state=?,first_digest=? WHERE version=?",
                               (j["version"],snapshot(company),first,version))
            assert updated.rowcount==1
        if j["done"]%15==0 or j["done"]<4:
            print("checkpoint",j["done"],j["total"],"spent",j["spent"],"seconds",int(time.monotonic()-start),flush=True)
        del s,out,company,data
    roster={e["live_agent_instance_id"]:e for page in range(1,4)
            for e in company.query_catalog(page=page,page_size=100)["items"]}
    assert len(roster)==267 and None not in roster
    saved=next(d for d in company.directives if d["workitem_id"]==j["id"])
    check_result({"directive_record":saved,"job":j},{small,big})
    actors=exercise.verify_chain(saved,roster,first)
    reviews=exercise.independent_checks(company,roster,actors,saved["stages"][-1]["output_text"],registry)
    assert len(reviews)==27
    print("PASS unique roles",len(actors|set(reviews)),"review steps",len(reviews),
          "elapsed",int(time.monotonic()-start),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--server",required=True,type=Path)
    parser.add_argument("--checkpoint",required=True,type=Path)
    parser.add_argument("--resume",action="store_true")
    args=parser.parse_args()
    if not args.server.is_file() or args.server.stem!="llama-server":
        parser.error("use the installed llama-server binary")
    if not args.resume:
        args.checkpoint.touch(exist_ok=False)
    if not args.checkpoint.is_file() or args.checkpoint.is_symlink():
        parser.error("invalid test checkpoint")
    connection=sqlite3.connect(args.checkpoint)
    engine=LocalNative(args.server)
    try:
        run(connection,engine,args.resume)
    finally:
        engine.close()
        connection.close()
