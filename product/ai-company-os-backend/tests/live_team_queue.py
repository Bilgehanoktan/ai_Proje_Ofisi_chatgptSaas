"""Opt-in integration check with an ephemeral PG cluster, real local models and Next.js.
Run from the backend with --pg-bin pointing to an approved PostgreSQL installation.
This script never connects to the pilot DB. No model downloads, external requests or mocks.
"""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
from threading import Thread
import time
import unittest

import httpx
import psycopg
import uvicorn

BACK = Path(__file__).resolve().parents[1]
ROOT = BACK.parents[1]
FRONT = BACK.parent / "ai-company-os-frontend"
sys.path.insert(0, str(BACK))
from app.api.company_host import create_company_app
from app.api.company_session import CompanyPolicy
from app.api.local_ceo_host import (
    LOCAL_SCOPE, LOCAL_H01, LOCAL_PROJECT, LOCAL_ISSUER, LOCAL_PLAN, _allow_local_dispatch,
    bootstrap_local_company_db, seed_local_company_identity, build_local_auth_router,
)

HOST = "127.0.0.1"
ROUTE = "/api/v1/ceo/ai-ceo/queue"


def free_port():
    for _ in range(100):
        with socket.socket() as s:
            try:
                s.bind((HOST, 20000 + secrets.randbelow(24000)))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("test port unavailable")


@contextmanager
def database(bin_dir):
    port = free_port()
    admin, runtime = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    common = dict(host=HOST, port=port, dbname="postgres", connect_timeout=5)
    with tempfile.TemporaryDirectory(prefix="team-queue-",dir=ROOT) as folder:
        data = Path(folder) / "pgdata"

        def pg(binary,*args):
            program=bin_dir/(binary+(".exe" if os.name=="nt" else ""))
            # Background postgres inherits pg_ctl handles on Windows. A PIPE blocks communicate().
            redirect = subprocess.DEVNULL if binary == "pg_ctl" else subprocess.PIPE
            p=subprocess.run([str(program),"-D",str(data),*args],stdin=subprocess.DEVNULL,
                             stdout=redirect,stderr=redirect,timeout=75)
            if p.returncode:
                marker = next((w for w in ("permission denied","not found","could not open","locale","cannot be run","could not create","timed out") if w in (p.stderr or b"").decode(errors="ignore").lower()), "unspecified")
                raise RuntimeError(f"{binary} failed ({p.returncode}, {marker})")

        with tempfile.NamedTemporaryFile(dir=folder, delete_on_close=False) as seed:
            seed.write((admin+"\n").encode())
            seed.close()
            pg("initdb","-A","scram-sha-256","-U","queue_test_admin","--encoding=UTF8","--locale=C",
               "--pwfile="+seed.name)
        # A single synthetic user needs only a small local buffer pool. Do not edit the host cluster.
        pg_options = (f"-p {port} -h {HOST} -c shared_buffers=8MB -c max_connections=12 "
                      "-c work_mem=1MB -c wal_buffers=512kB -c jit=off "
                      "-c max_worker_processes=2 -c max_parallel_workers=1")
        ctl=["-l",str(Path(folder)/"pg.log"),"-o",pg_options,"-w"]
        pg("pg_ctl",*ctl,"start")
        try:
            with psycopg.connect(**common,user="queue_test_admin",password=admin) as db:
                bootstrap_local_company_db(db,"queue_app",runtime,ROOT)

            def connect():
                return psycopg.connect(**common,user="queue_app",password=runtime)
            seed_local_company_identity(connect)
            def restart_db():
                pg("pg_ctl",*ctl,"restart")
            yield connect,restart_db
        finally:
            pg("pg_ctl","-m","fast","-w","stop")


@contextmanager
def api(connect,port,*,tokens=128,budget=40000,profiles=None):
    policy=CompanyPolicy(connect, LOCAL_SCOPE, LOCAL_PROJECT, LOCAL_ISSUER, LOCAL_H01, 2, tokens, budget, LOCAL_PLAN,
                         authorize_dispatch=_allow_local_dispatch,worker_capacity=2,
                         report_skills=frozenset({"skill_analysis","skill_report"}))
    app=create_company_app(policy)
    if profiles is not None:
        app.state.team_models=profiles
    app.include_router(build_local_auth_router(connect))
    async def traced(scope,receive,send):
        try:
            await app(scope,receive,send)
        except Exception as exc:
            # Do not log a URL, SQL, payload or credentials from the failed request.
            import traceback
            frames = traceback.extract_tb(exc.__traceback__)
            print("test exception",type(exc).__name__,
                  [(Path(f.filename).name,f.lineno) for f in frames[-4:]],flush=True)
            raise
    server=uvicorn.Server(uvicorn.Config(traced,host=HOST,port=port,access_log=False,log_level="critical"))
    thread=Thread(target=server.run,daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(.1)
        assert server.started
        yield
    finally:
        server.should_exit=True
        thread.join(timeout=15)
        assert not thread.is_alive()


def post(c,path,body):
    response=c.post(path,json=body)
    if response.status_code not in (200,201):
        code=response.json().get("reason") if response.headers.get("content-type","").startswith("application/json") else None
        raise RuntimeError("HTTP "+str(response.status_code)+" "+str(code)[:60]+" "+path)
    return response.json()


def step_body(job):
    b=dict(action="step",id=job["id"],version=job["version"],directive=f"queue/{job['id']}/{job['version']}",
           total_budget_micro_usd=max(100,job["budget"]-job["spent"]))
    return b


def step(c,job):
    result=post(c,ROUTE+"/dispatch",step_body(job))
    print("step",result["stage"]["model_name"],result["stage"]["task_id"],result["job"]["state"],flush=True)
    return result


def check_result(result, models):
    stages=result["directive_record"]["stages"]
    assert all(s["is_real_local_model"] and not s["is_mock"] and not s["fallback_used"]
               and s["output_text"].strip() and s["output_tokens"]>0 for s in stages)
    assert set(s["model_name"] for s in stages)==models
    assert len(stages)==len({s["task_id"] for s in stages})==len({s["dispatch_receipt"] for s in stages})
    assert result["directive_record"]["qa_verdict"]["verdict"]=="PASS"
    print("verified",result["job"]["profile"],result["job"]["state"],result["job"]["models"],
          "issue",result["job"]["issue"],"tokens",sum(s["output_tokens"] for s in stages),flush=True)
    for event in result["job"]["requests"]:
        print(event["action"],event["source"],event["target"],event["steps"],flush=True)


@contextmanager
def next_site(api_port):
    port=free_port()
    server=subprocess.Popen(["node","node_modules/next/dist/bin/next","start","-H",HOST,"-p",str(port)],
                            cwd=FRONT,env={**os.environ,"NEXT_TELEMETRY_DISABLED":"1","AICOS_D0_BACKEND_PORT":str(api_port),
                                          "AICOS_D0_BACKEND_HOST":HOST},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError("Next build required")
            try:
                with socket.create_connection((HOST,port),timeout=.1):
                    break
            except OSError:
                time.sleep(.1)
        yield f"http://{HOST}:{port}"
    finally:
        server.terminate()
        server.wait(timeout=15)


def browser_test(origin,token):
    from playwright.sync_api import sync_playwright,expect
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,**({"channel":"chrome"} if os.name=="nt" else {}))
        try:
            ctx=browser.new_context(service_workers="block",viewport={"width":1280,"height":850})
            ctx.add_cookies([{"name":"aios-local-session","value":token,"url":origin,"httpOnly":True,"sameSite":"Strict"}])
            page=ctx.new_page()
            page.set_default_timeout(15000)
            errors=[]
            page.on("pageerror",lambda e:errors.append(type(e).__name__))
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
            page.goto(origin,wait_until="domcontentloaded")
            queue=page.get_by_role("region",name="Kalıcı görev kuyruğu")
            expect(queue).to_be_visible(timeout=20000)
            for profile,model in (("coder-3b","qwen2.5-coder:3b"),("coder-7b","qwen2.5-coder:7b")):
                page.get_by_test_id("ai-ceo-goal-input").fill("Bir sayaç API tasarımını iki maddeyle özetle.")
                page.get_by_role("group",name="Görev dağılımı").locator("select").first.select_option("department")
                page.get_by_role("group",name="Görev dağılımı").locator("select").nth(1).select_option("engineering")
                queue.locator("select").select_option(profile)
                with page.expect_response(lambda r:r.url.endswith("/queue/dispatch") and r.request.method=="POST") as created:
                    page.get_by_test_id("queue-add").click()
                assert created.value.status==201, created.value.status
                ident=created.value.json()["job"]["id"]
                with page.expect_response(lambda r:r.url.endswith("/queue/dispatch"),timeout=160000) as first:
                    queue.get_by_role("button",name="Tek adım").click()
                assert first.value.status==200, first.value.status
                assert first.value.json()["stage"]["model_name"]==model
                expect(queue.get_by_text("1 / 4 adım")).to_be_visible()
                queue.get_by_role("button",name="Duraklat",exact=True).click()
                expect(queue.get_by_text("Duraklatıldı",exact=True)).to_be_visible()
                page.reload(wait_until="domcontentloaded")
                expect(queue.get_by_text("Duraklatıldı",exact=True)).to_be_visible()
                queue.get_by_role("button",name="Sıraya geri al").click()
                expect(queue.get_by_text("Sırada",exact=True)).to_be_visible()
                with page.expect_response(lambda r:r.url.endswith("/queue/run")) as started:
                    queue.get_by_role("button",name="Sırayı çalıştır").click()
                assert started.value.status==200
                page.close()
                page=ctx.new_page()
                page.on("pageerror",lambda e:errors.append(type(e).__name__))
                page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                with page.expect_response(lambda r:"/queue?result_id=" in r.url and r.status==200
                                           and ident in r.url,timeout=360000) as finished:
                    page.goto(origin,wait_until="domcontentloaded")
                queue=page.get_by_role("region",name="Kalıcı görev kuyruğu")
                record=finished.value.json()["directive_record"]
                assert record["workitem_id"]==ident
                snapshot=page.evaluate("""async () => {
                    const res = await fetch('/api/ceo/ai-ceo/queue', {cache:'no-store',
                        headers:{Accept:'application/json','Content-Type':'application/json'}});
                    if (!res.ok) throw Error('Queue state HTTP ' + res.status);
                    return await res.json();
                }""")
                result={"directive_record":record,"job":next(j for j in snapshot["jobs"] if j["id"]==ident)}
                check_result(result,{model})
                expect(page.get_by_role("region",name="Ekip görüşmeleri").last).to_be_visible(timeout=15000)
                expect(queue.get_by_role("button",name="Tek adım")).to_be_disabled(timeout=15000)
                expect(queue.get_by_text("Sırada",exact=True)).to_have_count(0)
                print("browser PASS",profile,"pause/reload/resume, close/reopen while running, Next proxy, real generation",flush=True)
            page.set_viewport_size({"width":390,"height":844})
            assert queue.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
            assert not errors,errors
        finally:
            browser.close()


def main(args):
    os.environ["AICOS_LOCAL_CEO_AUTH"]="1"
    port=free_port()
    with database(args.pg_bin) as (connect,restart), httpx.Client(base_url=f"http://{HOST}:{port}",timeout=160,trust_env=False) as c:
        print("PG isolated ready",flush=True)
        with api(connect,port):
            assert c.get(ROUTE).status_code==401
            token=post(c,"/api/v1/auth/setup",{"password":secrets.token_urlsafe(24)})["token"]
            c.headers["Authorization"]="Bearer "+token
            assert c.get(ROUTE).json()["jobs"]==[]
            if not args.browser_only:
                j=post(c,ROUTE+"/dispatch",dict(action="enqueue",directive="API ve pazar araştırması. Teknik lider araştırma ekibinden veri istesin.",
                       profile="auto",request_id=secrets.token_hex(10)))["job"]
                initial=step_body(j)
                first=step(c,j)
                original=first["stage"]["result_digest"]
                j=first["job"]
                assert j["done"]==1
        restart()
        with api(connect,port):
            if not args.browser_only:
                restored=c.get(ROUTE).json()["jobs"][0]
                assert restored==j
                duplicate=c.post(ROUTE+"/dispatch",json=initial)
                assert duplicate.status_code in (202,409),duplicate.status_code
                assert c.get(ROUTE).json()["jobs"][0]==j
                print("replay refused",duplicate.status_code,flush=True)
                while j["state"]=="READY":
                    result=step(c,j)
                    j=result["job"]
                assert result["directive_record"]["stages"][0]["result_digest"]==original
                check_result(result,{"qwen2.5-coder:3b","qwen2.5-coder:7b"})
                print("backend PASS PostgreSQL and API restart",flush=True)
            if args.check_handoff:
                j=post(c,ROUTE+"/dispatch",dict(action="enqueue",profile="coder-7b",
                       directive="Teknik lider, sayaç API testini yazma işini kendi bölümündeki uzmana devret. Devir gerekçeni ve beklediğin teslimatı yaz.",
                       routing={"mode":"department","target":"engineering"},request_id=secrets.token_hex(10)))["job"]
                while j["state"]=="READY":
                    result=step(c,j)
                    j=result["job"]
                check_result(result,{"qwen2.5-coder:7b"})
                assert j["state"]=="COMPLETED" and any(r["action"]=="HANDOFF" and r["sender"]!=r["recipient"] for r in j["requests"])
                print("real HANDOFF verified",flush=True)
            if not args.backend_only:
                with next_site(port) as site:
                    browser_test(site,token)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--pg-bin",required=True,type=Path)
    parser.add_argument("--check-handoff",action="store_true")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--backend-only",action="store_true")
    group.add_argument("--browser-only",action="store_true")
    main(parser.parse_args())
