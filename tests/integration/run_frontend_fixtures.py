"""Compile and run the 70 checked-in UI suites with their D0 inputs. No production services."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
FRONT = ROOT / "product/ai-company-os-frontend"
BACK = ROOT / "product/ai-company-os-backend"
NODE = "node"
sys.path[:0] = [str(BACK),str(BACK/"tests")]


@contextmanager
def local_demo():
    import uvicorn
    from app.api.demo import app
    with socket.socket() as sock:
        for port in range(18355,18385):
            try:
                sock.bind(("127.0.0.1", port))
                break
            except OSError:
                continue
        else:
            raise RuntimeError("no available local D0 port")
        sock.listen(128)
        server = uvicorn.Server(uvicorn.Config(app,log_level="error",lifespan="off",access_log=False))
        thread = threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            if not server.started:
                raise RuntimeError("D0 server unavailable")
            yield str(port)
        finally:
            server.should_exit=True
            thread.join(5)


def fixtures(folder):
    from test_lifecycle_db_http_0225 import write_fixture
    from app.core.development_review.lifecycle_projection import read_lifecycle_projection
    from app.core.development_review.lifecycle_prefix_wire import prefix_wire
    from app.core.development_review.shared_snapshot import build_shared_replay
    data=read_lifecycle_projection(write_fixture(folder/"lifecycle.d0.sqlite",5))
    (folder/"terminal.json").write_text(json.dumps(data),encoding="utf-8")
    for i in range(1,5):
        wire=prefix_wire(i)
        (folder/f"prefix-{i}.json").write_text(json.dumps(wire),encoding="utf-8")
        (folder/f"replay-{i}.sse").write_bytes(build_shared_replay(wire).encode("ascii"))


def parameters(out):
    eng=out/"office/engine"
    f=out/"features"
    mvp=f/"mvp"
    data=f/"data"
    evidence=f/"evidence"
    demo=out/"app/api/demo"
    fixture=FRONT/"fixtures"
    plan=fixture/"core.plan.projection.json"
    snapshot=fixture/"office.snapshot.json"
    preview=fixture/"core.preview.json"
    geometry=eng/"geometry.js"
    model=eng/"premiumModel.js"
    lifecycle=BACK/"tests/lifecycle_prefix_cases.json"
    prefix=out/"replay-4.sse"
    args={
        "admission-projection":[mvp/"admissionProjection.js",demo/"admission/route.js"],
        "d0-proxy-deadline":[out],
        "d0-proxy-wallclock":[out],
        "finance-model":[f/"finance/financeModel.js",fixture/"company.catalog.json",snapshot],
        "gallery-camera":[eng/"galleryCamera.js"],
        "lifecycle-prefix":[mvp/"lifecyclePrefix.js",lifecycle],
        "lifecycle-projection":[mvp/"lifecycleProjection.js"],
        "navigation-model":[out/"design-system/navigationModel.js"],
        "office-artwork":[eng/"officeArtwork.js",geometry,preview],
        "office-workbench-deadline":[demo/"office-workbench/route.js"],
        "office-workbench":[mvp/"officeWorkbenchProjection.js",demo/"office-workbench/route.js",BACK/"tests/office_workbench_cases.json"],
        "organization-proxy-deadline":[f],
        "outbox-contract":[mvp/"outboxProjection.js",BACK/"tests/outbox_projection_cases.json"],
        "outbox-projection":[mvp/"outboxProjection.js",demo/"outbox/route.js"],
        "premium-actor-identity":[eng/"premiumActorIdentity.js"],
        "premium-camera":[eng/"cameraInput.js"],
        "premium-floor-traffic":[eng/"premiumFloorTraffic.js",eng/"premiumHybridLayout.js",eng/"premiumActorIdentity.js"],
        "premium-geometry":[eng/"premiumOfficeV0.js",model,snapshot],
        "premium-hybrid-layout":[eng/"premiumHybridLayout.js"],
        "premium-hybrid-render":[eng/"premiumHybridRender.js",eng/"premiumActorIdentity.js"],
        "premium-identity-traffic":[eng/"premiumIdentityTraffic.js",eng/"premiumActorIdentity.js",eng/"premiumHybridLayout.js"],
        "premium-model":[model],
        "premium-office-v0":[eng/"premiumOfficeV0.js",snapshot],
        "premium-presentation":[eng/"premiumPresentation.js",model,eng/"premiumLift.js"],
        "premium-routing":[eng/"premiumRouting.js"],
        "premium-traffic-boundary":[eng/"premiumTraffic.js"],
        "premium-traffic":[eng/"premiumTraffic.js"],
        "progress-model":[f/"progress/progressModel.js",FRONT/"features/progress/w1PlanProgress.json"],
        "project-model":[f/"project-management/projectModel.js",plan],
        "projection-read":[data/"projectionRead.js"],
        "projection-registry":[data/"projectionRegistry.js",mvp/"lifecycleProjection.js"],
        "projection-scope":[data/"projectionScope.js",lifecycle],
        "projection-session-join":[data/"projectionSession.js",mvp/"historicalJoin.js"],
        "research-request-draft":[f/"ceo-dashboard/researchRequestDraft.js"],
        "role-visuals":[out/"design-system/roleVisuals.js",eng/"officeArtwork.js",geometry,preview],
        "security-model":[f/"security/securityModel.js",fixture/"company.catalog.json",snapshot,preview],
        "task-budget":[mvp/"taskBudgetProjection.js",demo/"task-budget/route.js"],
        "ui03-projection-freshness":[data/"projectionRead.js",FRONT/"features/data/useProjectionRead.ts"],
        "ui03-visibility-r4":[data/"projectionRead.js"],
        "workbench-snapshot":[mvp/"workbenchSnapshot.js"],
        "workflow-layout":[out/"design-system/workflowLayout.js"],
    }
    def model_root(path=out):
        return dict(P10D_MODEL=path,P10D_FIXTURE=BACK/"fixtures/core.preview.json")
    env={
        "historical-evidence-0214":dict(AICOS_UI_BUILD=mvp,AICOS_UI_EVIDENCE=out),
        "historical-presentation-0215":dict(AICOS_UI_BUILD=mvp),
        "mvpDiagnostics":dict(MVP_HELPER_JS=mvp/"mvpDiagnostics.js"),
        "mvpProxy":dict(MVP_PROXY_JS=demo/"mvp/route.js",MVP_LOOPBACK_TEST="1"),
        "plan-proxy-0223":dict(AICOS_COMPILED_PLAN=plan,AICOS_STUDIO_OUT=out),
        "premium-dynamic-floors":dict(A5_MODEL=eng/"premiumDynamicFloors.js"),
        "premium-floor-render":dict(A5R3_BUILD=eng),
        "shared-snapshot-0222":dict(SHARED_HELPER_JS=data/"sharedSnapshot.js",SHARED_REPLAY_DIR=out),
        "studio-context-0217":dict(AICOS_STUDIO_COMPILED=mvp/"studioContext.js"),
        "studio-context-0223":dict(AICOS_STUDIO_OUT=out,AICOS_REPLAY=prefix,AICOS_PLAN_JSON=plan),
        "ui-p10b-model":dict(DECOR_JS=eng/"decorCatalog.js",FACT_JS=f/"workflow/readbackPresentation.js"),
        "ui-p10c-model":dict(EVIDENCE_JS=evidence/"evidenceModel.js"),
        **{f"ui-p10{x}-model":model_root() for x in ("d","e","f","g","h","i","j","j05")},
        "ui-p10j11-sections":model_root(f/"ceo-dashboard"),
        "ui-p10j12-studio":model_root(evidence),
        "ui-p10j14-governance":dict(P10J14_MODEL=evidence/"studioGovernance.js"),
        "ui-p10j21-capabilities":dict(P10J21_MODEL=f/"capabilities/studioCatalog.js"),
        "ui-p10j22-control-sources":dict(P10J22_MODEL=evidence/"controlSourceCatalog.js"),
        "ui03-readstatus-presentation-r3":{},
        "unified-office-preview":dict(U1_BUILD=eng),
        "workflow-draft":dict(DRAFT_JS=f/"workflow/draftGraph.js"),
    }
    return args,env


def main():
    failed=[]
    skipped=0
    with tempfile.TemporaryDirectory(prefix="ui-fixtures-",dir=FRONT/"node_modules") as work:
        out=Path(work)
        fixtures(out)
        subprocess.run([NODE,"node_modules/typescript/bin/tsc","--module","commonjs","--moduleResolution","node",
                        "--jsx","react-jsx","--noEmit","false","--incremental","false","--rootDir",".",
                        "--outDir",str(out),"--pretty","false"],cwd=FRONT,check=True)
        args,envs=parameters(out)
        cases=sorted(set(args)|set(envs)|{"unified-shared-session"})
        if len(cases)!=70:
            raise RuntimeError(f"fixture suite inventory changed ({len(cases)})")
        base=os.environ.copy()
        for key in ("AICOS_D0_BACKEND_HOST","AICOS_D0_BACKEND_PORT","AICOS_D0_LIFECYCLE_PREFIX_DB","AICOS_D0_LIFECYCLE_DB"):
            base.pop(key,None)

        def run(name,port=None):
            nonlocal skipped
            env={**base,**{k:str(v) for k,v in envs.get(name,{}).items()}}
            cmd=[NODE,"tests/"+name+".test.cjs",*args.get(name,[])]
            if port:
                env["AICOS_D0_BACKEND_PORT"]=port
            if name=="unified-shared-session":
                cmd=[sys.executable,"-B",Path(__file__).with_name("run_unified_u2_session.py"),"--build",out]
            res=subprocess.run(cmd,cwd=FRONT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                               timeout=100,encoding="utf-8",errors="replace")
            skips=sum(int(s) for s in re.findall(r"(?m)^(?:#|ℹ) skipped (\d+)",res.stdout))
            skipped+=skips
            if res.returncode or skips:
                failed.append(name)
                print("FAIL",name,"skips",skips,flush=True)
                for line in res.stdout.splitlines():
                    if re.search(r"Error:|^not ok |^✖ |^  (?:error|expected|actual):|^  +[+-] ",line):
                        print(line[:140])
            else:
                print("OK",name,flush=True)

        for name in cases:
            if name=="mvpProxy":
                with local_demo() as port:
                    run(name,port)
            else:
                run(name)
        print("fixtures",len(cases),"passed",len(cases)-len(failed),"failed",len(failed),"skips",skipped,flush=True)
        if failed:
            raise SystemExit(1)


if __name__=="__main__":
    main()
