"""Local Chromium acceptance against the isolated Compose PG16 service only."""
import os
import subprocess
import threading
from contextlib import contextmanager
import time
import secrets

import psycopg
import uvicorn
from playwright.sync_api import sync_playwright
from physical_r29 import (ROOT, SCOPE, OWNER, PLAN, PROJECT, prepare, seed, iam,
                          CompanyPolicy, create_company_app)


@contextmanager
def worker(policy):
    server = uvicorn.Server(uvicorn.Config(create_company_app(policy), host="127.0.0.1",
                                          port=38429, log_level="critical"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        if not server.started:
            raise RuntimeError("API_START")
        yield
    finally:
        server.should_exit = True
        thread.join(10)


def main():
    password, token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    args = dict(host="127.0.0.1", port=55429, user="aios", password="aios_test_pw", connect_timeout=5)
    with psycopg.connect(**args, dbname="aios_test", autocommit=True) as db:
        db.execute("CREATE DATABASE r29_physical")
    with psycopg.connect(**args, dbname="r29_physical", autocommit=True) as admin:
        prepare(admin, password, token)

    def connect():
        return psycopg.connect(**dict(args, dbname="r29_physical",user="t03_run_a",password=password))

    seed(connect, token)
    policy = CompanyPolicy(connect, SCOPE, PROJECT, "issuer", OWNER, 3, 96, 40000, PLAN)
    origin = "http://127.0.0.1:33429"
    proc = subprocess.Popen(["node","node_modules/next/dist/bin/next","start","-H","127.0.0.1","-p","33429"],
        cwd=ROOT/"product/ai-company-os-frontend", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=dict(os.environ,AICOS_D0_BACKEND_PORT="38429",AICOS_D0_BACKEND_HOST="127.0.0.1",
                 NEXT_TELEMETRY_DISABLED="1"))
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            def guard(route):
                url = route.request.url
                if not url.startswith(origin+"/"):
                    return route.abort()
                if url.startswith((origin+"/api/ceo/", origin+"/api/office/")):
                    return route.continue_(headers={**route.request.headers,"authorization":"Bearer "+token})
                return route.continue_()
            def request(path, body=None):
                return page.evaluate("""async ([path,body]) => {
                  const r=await fetch(path,body?{method:'POST',headers:{'Content-Type':'application/json'},
                  body:JSON.stringify(body)}:{});
                  return r.status;
                }""",[path,body])
            time.sleep(2)
            if proc.poll() is not None:
                raise RuntimeError("FRONTEND_START")
            with worker(policy):
                page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                page.goto(origin+"/office/premium/unified")
                assert request("/api/ceo/summary")==401
                page.route("**/*",guard)
                page.reload()
                assert request("/api/ceo/summary")==200
                assert request("/api/office/world/overview")==200
                route="/api/ceo/decisions/dec-h01-floor3-expansion/resolve"
                vote={"chosen_option":"DEFER_HOLD","expected_revision":1,"rationale":"synthetic"}
                assert request(route,dict(vote,ceo_principal_id="spoof"))==403
                assert request(route,vote)==200
                print("CHROMIUM_AUTH_DECISION_OK")
            with worker(policy):
                assert request(route,vote)==409
                with connect() as db, db.cursor() as cur:
                    iam.revoke_session_atomic(cur,scope=SCOPE,session_id="session",expected_authz_revision=1,
                                              reason="test",revoked_at_epoch=int(time.time()))
                assert request("/api/ceo/summary")==403
                print("CHROMIUM_RESTART_REVOKE_OK")
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
