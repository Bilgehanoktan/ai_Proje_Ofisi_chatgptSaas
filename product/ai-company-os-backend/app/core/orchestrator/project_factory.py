"""AI CEO Software & Project Factory (Faz 5-7): isolated generation, test/security gates, apply & rollback."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError
from app.engines.skill_engine.scoped_workspace_gateway import (
    ScopedWorkspaceToolGateway,
    WorkspaceSandboxError,
)


FACTORY_ALLOWED_ACTIONS = frozenset({"list_files", "read_file", "write_file", "apply_patch", "archive_file"})
_FILE_BLOCK_RE = re.compile(r"```(?:[a-zA-Z0-9_+-]+:|\s*file:)([^\r\n`]+)\r?\n(.*?)```", re.DOTALL)

_SECURITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("SHELL_EXECUTION_FORBIDDEN", re.compile(r"\b(os\.system|subprocess\.(Popen|run|call)|child_process)\s*\(")),
    ("DYNAMIC_EVAL_FORBIDDEN", re.compile(r"\b(eval|exec)\s*\(|\bnew\s+Function\s*\(")),
    ("PRIVATE_KEY_LEAK", re.compile(r"BEGIN\s+(RSA|EC|OPENSSH|PRIVATE)\s+KEY")),
    ("CLOUD_KEY_LEAK", re.compile(r"\b(AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,})\b")),
    ("ENV_ACCESS_FORBIDDEN", re.compile(r"""(['"])\.env(?:\.[a-z0-9_]+)?\1""", re.I)),
    (
        "EXTERNAL_EGRESS_FORBIDDEN",
        re.compile(r"""\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(\s*['"](?:https?|wss?)://(?!(?:127\.0\.0\.1|localhost)\b)""", re.I),
    ),
)


def _default_runtime_root() -> Path:
    return Path(__file__).resolve().parents[5] / ".local-runtime" / "factory"


def _default_apply_root() -> Path:
    return Path(__file__).resolve().parents[5] / "generated_projects"


def _sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _safe_slug(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower().replace("i\u0307", "i")).strip("-")
    return (cleaned[:40] or "project").strip("-")


def extract_file_artifacts(stage_outputs: list[dict[str, Any]]) -> tuple[dict[str, str], list[str]]:
    """Extract `file:<path>` fenced blocks from model stage outputs; never trust raw paths."""
    artifacts: dict[str, str] = {}
    rejected: list[str] = []
    for stage in stage_outputs:
        text = str(stage.get("output_text") or "")
        for match in _FILE_BLOCK_RE.finditer(text):
            rel = match.group(1).strip()
            body = match.group(2)
            if not rel or len(rel) > 120 or ".." in rel or rel.startswith(("/", "\\")) or ":" in rel:
                rejected.append(rel)
                continue
            artifacts[rel.replace("\\", "/")] = body
    return artifacts, rejected


def run_independent_security_scan(sandbox_root: Path, *, rejected_paths: list[str] | None = None) -> dict[str, Any]:
    """Independent static security gate (never reports to AI CEO)."""
    findings: list[dict[str, str]] = []
    for bad in rejected_paths or []:
        findings.append({"code": "REJECTED_ARTIFACT_PATH", "path": str(bad), "detail": "Geçersiz dosya yolu reddedildi."})
    for p in sorted(sandbox_root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(sandbox_root).as_posix()
        if rel.startswith(".trash/"):
            continue
        text = p.read_text("utf-8", errors="replace")
        for code, pattern in _SECURITY_PATTERNS:
            if pattern.search(text):
                findings.append({"code": code, "path": rel, "detail": f"Güvenlik kuralı ihlali: {code}"})
    verdict = "HOLD" if findings else "PASS"
    return {
        "reviewer_id": "security-independent-scanner",
        "reports_to_ai_ceo": False,
        "verdict": verdict,
        "findings": findings,
        "scanned_at_epoch": time.time_ns() // 1_000_000_000,
    }


def _run_subprocess(cmd: list[str], cwd: Path) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=20,
            env={
                k: v
                for k, v in os.environ.items()
                if not any(s in k.upper() for s in ("AICOS_", "SECRET", "TOKEN", "PASSWORD", "KEY", "DSN", "AUTH"))
            },
        )
        output = (proc.stdout or "").strip()[:400]
        return proc.returncode == 0, output
    except Exception as exc:
        return False, type(exc).__name__


def run_factory_verification(sandbox_root: Path) -> dict[str, Any]:
    """Run local syntax, JSON, HTML, Python unittest, and Node test verification inside sandbox."""
    checks: list[dict[str, Any]] = []
    files = [
        p for p in sorted(sandbox_root.rglob("*"))
        if p.is_file() and not p.relative_to(sandbox_root).as_posix().startswith(".trash/")
    ]
    for p in files:
        rel = p.relative_to(sandbox_root).as_posix()
        ext = p.suffix.lower()
        if ext == ".json":
            try:
                json.loads(p.read_text("utf-8"))
                checks.append({"name": f"json:{rel}", "passed": True, "detail": "Geçerli JSON"})
            except Exception as exc:
                checks.append({"name": f"json:{rel}", "passed": False, "detail": str(exc)[:120]})
        elif ext == ".html":
            html = p.read_text("utf-8", errors="replace").lower()
            ok = "<title>" in html and "<body" in html
            checks.append({"name": f"html:{rel}", "passed": ok, "detail": "HTML temel iskelet" if ok else "Eksik title/body"})
        elif ext in (".js", ".cjs"):
            ok, out = _run_subprocess(["node", "--check", rel], sandbox_root)
            checks.append({"name": f"node-check:{rel}", "passed": ok, "detail": out or "Sözdizimi geçerli"})
        elif ext == ".py":
            ok, out = _run_subprocess([sys.executable, "-B", "-m", "py_compile", rel], sandbox_root)
            checks.append({"name": f"py-compile:{rel}", "passed": ok, "detail": out or "Python derlendi"})

    js_tests = [p.relative_to(sandbox_root).as_posix() for p in files if p.name.endswith(".test.cjs")]
    if js_tests:
        ok, out = _run_subprocess(["node", "--test", *js_tests], sandbox_root)
        checks.append({"name": "node-tests", "passed": ok, "detail": out or "Node testleri geçti"})

    py_tests_dir = sandbox_root / "tests"
    if any(p.name.startswith("test_") and p.suffix == ".py" for p in files):
        ok, out = _run_subprocess([sys.executable, "-B", "-m", "unittest", "discover", "-s", str(py_tests_dir)], sandbox_root)
        checks.append({"name": "python-tests", "passed": ok, "detail": out or "Python testleri geçti"})

    passed_count = sum(1 for c in checks if c["passed"])
    return {
        "passed": len(checks) > 0 and passed_count == len(checks),
        "total_checks": len(checks),
        "passed_checks": passed_count,
        "failed_checks": len(checks) - passed_count,
        "checks": checks,
    }


def _game_template(goal: str, spec_md: str) -> dict[str, str]:
    title = goal.strip()[:80]
    index_html = f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AI Company OS — Strateji Arena Prototipi</title>
  <link rel="stylesheet" href="styles.css" />
</head>
<body>
  <main class="shell">
    <header>
      <h1>Strateji Arena Prototipi</h1>
      <p>{title}</p>
    </header>
    <section class="hud">
      <span>Tur: <strong id="turn">1</strong></span>
      <span>Kaynak: <strong id="gold">120</strong></span>
      <span>Üs Canı: <strong id="hp">100</strong></span>
      <button id="build-btn" type="button">Kule Kur (40)</button>
      <button id="next-btn" type="button">Sonraki Tur</button>
    </section>
    <canvas id="arena" width="640" height="360"></canvas>
    <p id="status" role="status">İzole yerel prototip hazır. Dış ağ bağlantısı kapalı.</p>
  </main>
  <script src="game.js"></script>
</body>
</html>
"""
    styles_css = """body { font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 20px; }
.shell { max-width: 720px; margin: 0 auto; display: grid; gap: 12px; }
.hud { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; background: #1e293b; padding: 10px 14px; border-radius: 8px; }
button { background: #38bdf8; color: #0f172a; border: 0; padding: 8px 12px; border-radius: 6px; font-weight: 600; cursor: pointer; }
canvas { background: #020617; border: 1px solid #334155; border-radius: 8px; width: 100%; height: auto; }
"""
    game_js = """(function (root) {
  function createGameState() {
    return { turn: 1, gold: 120, hp: 100, towers: 1, enemyPower: 15 };
  }
  function buildTower(state) {
    if (state.gold < 40) return { ...state, status: 'Yetersiz kaynak' };
    return { ...state, gold: state.gold - 40, towers: state.towers + 1, status: 'Yeni savunma kulesi kuruldu' };
  }
  function advanceTurn(state) {
    const damage = Math.max(0, state.enemyPower - state.towers * 6);
    const hp = Math.max(0, state.hp - damage);
    const gold = state.gold + 25 + state.towers * 5;
    return {
      ...state,
      turn: state.turn + 1,
      hp,
      gold,
      enemyPower: state.enemyPower + 4,
      status: hp === 0 ? 'Savunma düştü' : `Tur ${state.turn + 1}: ${state.towers} kule aktif`,
    };
  }
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { createGameState, buildTower, advanceTurn };
  }
  if (typeof document !== 'undefined') {
    let state = createGameState();
    const render = () => {
      const turnEl = document.getElementById('turn');
      const goldEl = document.getElementById('gold');
      const hpEl = document.getElementById('hp');
      const statusEl = document.getElementById('status');
      if (turnEl) turnEl.textContent = String(state.turn);
      if (goldEl) goldEl.textContent = String(state.gold);
      if (hpEl) hpEl.textContent = String(state.hp);
      if (statusEl && state.status) statusEl.textContent = state.status;
      const canvas = document.getElementById('arena');
      const ctx = canvas && canvas.getContext ? canvas.getContext('2d') : null;
      if (ctx) {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = '#38bdf8';
        for (let i = 0; i < state.towers; i++) {
          ctx.fillRect(40 + (i % 8) * 72, 60 + Math.floor(i / 8) * 70, 36, 36);
        }
      }
    };
    const bBtn = document.getElementById('build-btn');
    const nBtn = document.getElementById('next-btn');
    if (bBtn) bBtn.addEventListener('click', () => { state = buildTower(state); render(); });
    if (nBtn) nBtn.addEventListener('click', () => { state = advanceTurn(state); render(); });
    render();
  }
})(typeof window !== 'undefined' ? window : globalThis);
"""
    game_test = """const test = require('node:test');
const assert = require('node:assert/strict');
const { createGameState, buildTower, advanceTurn } = require('../game.js');

test('game economy, tower build, and turn progression work', () => {
  let s = createGameState();
  assert.equal(s.gold, 120);
  s = buildTower(s);
  assert.equal(s.towers, 2);
  assert.equal(s.gold, 80);
  s = advanceTurn(s);
  assert.equal(s.turn, 2);
  assert.ok(s.hp <= 100 && s.gold > 80);
});
"""
    return {
        "index.html": index_html,
        "styles.css": styles_css,
        "game.js": game_js,
        "tests/game.test.cjs": game_test,
        "DESIGN_SPEC.md": spec_md,
        "README.md": f"# {title}\n\nAI Company OS Proje Fabrikası tarafından izole sandbox içinde üretildi.\n",
    }


def _web_app_template(goal: str, spec_md: str) -> dict[str, str]:
    title = goal.strip()[:80]
    index_html = f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AI Company OS — Uygulama Prototipi</title>
  <link rel="stylesheet" href="styles.css" />
</head>
<body>
  <main class="container">
    <h1>{title}</h1>
    <p id="summary">İzole uygulama prototipi çalışıyor.</p>
    <button id="action-btn" type="button">İşlem Çalıştır</button>
    <ul id="log"></ul>
  </main>
  <script src="app.js"></script>
</body>
</html>
"""
    styles_css = """body { font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 24px; }
.container { max-width: 680px; margin: 0 auto; background: #1e293b; padding: 20px; border-radius: 10px; }
button { background: #22c55e; color: #052e16; border: 0; padding: 8px 14px; border-radius: 6px; font-weight: 600; cursor: pointer; }
"""
    app_js = """function nextItem(count) {
  return `Doğrulanmış işlem #${count + 1}`;
}
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { nextItem };
}
if (typeof document !== 'undefined') {
  let count = 0;
  const btn = document.getElementById('action-btn');
  const log = document.getElementById('log');
  if (btn && log) {
    btn.addEventListener('click', () => {
      const li = document.createElement('li');
      li.textContent = nextItem(count++);
      log.appendChild(li);
    });
  }
}
"""
    app_test = """const test = require('node:test');
const assert = require('node:assert/strict');
const { nextItem } = require('../app.js');

test('app action helper formats incremental output', () => {
  assert.equal(nextItem(0), 'Doğrulanmış işlem #1');
});
"""
    return {
        "index.html": index_html,
        "styles.css": styles_css,
        "app.js": app_js,
        "tests/app.test.cjs": app_test,
        "DESIGN_SPEC.md": spec_md,
        "README.md": f"# {title}\n\nAI Company OS Proje Fabrikası çıktısı.\n",
    }


def _self_evolution_template(goal: str, spec_md: str, ops: list[str]) -> tuple[dict[str, str], dict[str, str]]:
    baseline = {
        "patch_manifest.json": json.dumps({"status": "baseline", "operations": []}, indent=2) + "\n",
    }
    files = {
        "patch_manifest.json": json.dumps({"status": "candidate_patch", "goal": goal[:120], "operations": ops}, indent=2) + "\n",
        "module_patch.js": f"function applyFeaturePatch(state) {{ return {{ ...state, patched: true, ops: {json.dumps(ops)} }}; }}\nmodule.exports = {{ applyFeaturePatch }};\n",
        "tests/patch.test.cjs": "const test = require('node:test');\nconst assert = require('node:assert/strict');\nconst { applyFeaturePatch } = require('../module_patch.js');\ntest('patch updates state', () => { assert.equal(applyFeaturePatch({}).patched, true); });\n",
        "PATCH_NOTES.md": spec_md,
    }
    return baseline, files


def run_project_factory(
    *,
    ceo: Any,
    goal: str,
    routing: dict[str, Any] | None = None,
    mode: str = "auto",
    model_name: str | None = None,
    sandbox_base_dir: Path | None = None,
    apply_root_dir: Path | None = None,
    principal: str = "human-ceo-h01",
) -> dict[str, Any]:
    """Execute AI CEO hierarchy inside an isolated sandbox, verify tests & security, and queue H01 decision."""
    if not isinstance(goal, str) or len(goal.strip()) < 3 or len(goal.strip()) > 2000:
        raise MultiFloorEngineError("AI_CEO_GOAL_REQUIRED", status_code=422)
    if ceo.operations_halted:
        raise MultiFloorEngineError("OPERATIONS_HALTED", status_code=423)

    run_id = f"fac-{time.time_ns() // 1_000_000}-{secrets.token_hex(4)}"
    plan = ceo.plan_goal_as_ai_ceo(goal=goal.strip(), routing=routing)
    if plan.get("execution_holds"):
        raise MultiFloorEngineError(plan["execution_holds"][0], status_code=409)

    from app.engines.model_gateway.local_adapters import LocalModelGatewayRouter, MockModelAdapter, OllamaLocalAdapter

    resolved_mode = mode if mode in ("mock", "ollama", "auto") else "auto"
    if resolved_mode == "mock":
        router = LocalModelGatewayRouter(primary=MockModelAdapter())
        chosen_model = model_name or "mock-v1"
    else:
        chosen_model = model_name or "qwen2.5-coder:3b"
        primary = OllamaLocalAdapter(compact_context=True, release_after_call=True)
        router = LocalModelGatewayRouter(primary=primary)

    execution = ceo.execute_goal_as_ai_ceo(
        goal=goal.strip(),
        routing=routing,
        router=router,
        model_name=chosen_model,
        max_parallel=1,
    )
    stages = execution.get("workflow_run", {}).get("stages", [])
    cls = plan["classification"]
    project_mode = cls.get("project_mode", "ADVISORY")
    worktype_id = cls.get("worktype_id", "research_analysis")

    spec_lines = [f"# {goal.strip()}", "", f"- Mod: `{project_mode}`", f"- İş Tipi: `{worktype_id}`", ""]
    for st in stages:
        spec_lines.append(f"## {st.get('display_name', st.get('agent_instance_id'))} ({st.get('stage_kind')})")
        spec_lines.append(str(st.get("output_text", "")).strip())
        spec_lines.append("")
    spec_md = "\n".join(spec_lines)

    base_dir = (sandbox_base_dir or _default_runtime_root()).resolve()
    sandbox_root = base_dir / run_id
    gateway = ScopedWorkspaceToolGateway(sandbox_root)

    baseline: dict[str, str] = {}
    if project_mode == "NEW_PROJECT_FACTORY" and worktype_id == "GAME_DEV":
        initial_files = _game_template(goal, spec_md)
    elif project_mode == "SELF_EVOLUTION":
        baseline, initial_files = _self_evolution_template(goal, spec_md, cls.get("operations", []))
    elif project_mode == "ARCHITECT_ONLY" or "ARCHITECT_ONLY" in cls.get("operations", []):
        initial_files = {
            "ARCHITECTURE.md": spec_md,
            "ROADMAP.md": "# Uygulama Yol Haritası\n\n1. İzole çekirdek\n2. Test ve doğrulama\n3. H01 onayı\n",
        }
    else:
        initial_files = _web_app_template(goal, spec_md)

    extracted, rejected_paths = extract_file_artifacts(stages)
    merged = {**initial_files, **extracted}

    writer_id = "agent-orchestrator-0"
    for rel_path, content in merged.items():
        try:
            gateway.write_file(
                agent_id=writer_id,
                grant_active=True,
                dec22a_admitted=True,
                allowed_actions=FACTORY_ALLOWED_ACTIONS,
                rel_path=rel_path,
                content=content,
            )
        except WorkspaceSandboxError:
            rejected_paths.append(rel_path)

    manifest = gateway.compute_manifest()
    unified_diff = gateway.compute_unified_diff(baseline)
    verification = run_factory_verification(sandbox_root)
    security = run_independent_security_scan(sandbox_root, rejected_paths=rejected_paths)

    apply_base = (apply_root_dir or _default_apply_root()).resolve()
    slug = f"{_safe_slug(goal)}-{run_id[-6:]}"
    target_subdir = apply_base / ("patches" if project_mode == "SELF_EVOLUTION" else "") / slug
    rollback_plan = {
        "strategy": "ATOMIC_FILE_BACKUP_AND_RESTORE",
        "apply_target_dir": str(target_subdir),
        "schema_impact": "NONE",
        "manifest_digest": manifest["digest"],
        "created_files": [],
        "backed_up_files": [],
        "backup_dir": str(base_dir / "backups" / run_id),
    }

    decision_id = f"dec-a3-factory-{run_id}"
    has_preview = (sandbox_root / "index.html").is_file()
    preview_url = f"/api/ceo/factory/preview/{run_id}/index.html" if has_preview else None
    gate_ok = security["verdict"] == "PASS" and verification["passed"]
    run_record = {
        "run_id": run_id,
        "owner": principal,
        "goal": goal.strip(),
        "project_mode": project_mode,
        "worktype_id": worktype_id,
        "status": "PENDING_H01" if gate_ok else "HOLD_SECURITY_OR_TEST",
        "sandbox_root": str(sandbox_root),
        "preview_url": preview_url,
        "departments_count": len(plan.get("department_delegations", [])),
        "agents_count": len({s.get("agent_instance_id") for s in stages}),
        "files": sorted(manifest["files"].keys()),
        "manifest": manifest,
        "unified_diff": unified_diff,
        "verification_report": verification,
        "security_report": security,
        "rollback_plan": rollback_plan,
        "decision_id": decision_id,
        "directive_id": execution.get("directive_record", {}).get("directive_id"),
        "external_publish_requested": bool(cls.get("external_publish_requested")),
        "created_at_epoch": time.time_ns() // 1_000_000_000,
        "audit_count": len(gateway.audit_log),
    }

    now_ep = run_record["created_at_epoch"]
    ceo.decisions[decision_id] = {
        "decision_id": decision_id,
        "title": f"[Fabrika Teslimi] {goal.strip()[:60]}",
        "category": "A3_FACTORY_DELIVERABLE",
        "autonomy_level": "A3",
        "risk_level": "HIGH" if not gate_ok else "MEDIUM",
        "status": "PENDING_H01",
        "revision": 1,
        "source_ref": run_id,
        "directive_id": run_record["directive_id"],
        "summary": (
            f"{run_record['departments_count']} departman, {run_record['agents_count']} ajan, "
            f"{manifest['file_count']} dosya · Test: {verification['passed_checks']}/{verification['total_checks']} · "
            f"Security: {security['verdict']}"
        ),
        "options": (
            [{"id": "APPROVE_AND_APPLY", "label": "Onayla ve Güvenli Dizine Uygula"}] if gate_ok else []
        ) + [
            {"id": "REQUEST_REVISION", "label": "Revizyon İste"},
            {"id": "REJECT_FACTORY_RUN", "label": "Reddet"},
        ],
        "evidence_digest": manifest["digest"],
        "created_at_epoch": now_ep,
        "resolved_at_epoch": None,
        "resolved_by": None,
        "chosen_option": None,
        "rationale": None,
        "auto_signed": False,
        "spend_impact_usd": 0,
    }

    runs = ceo.operations_state.setdefault("factory_runs", [])
    runs.append(run_record)
    if len(runs) > 30:
        del runs[:-30]

    return {"run": run_record, "decision_box_item": ceo.decisions[decision_id]}


def _locate_run(ceo: Any, run_id: str) -> dict[str, Any]:
    runs = ceo.operations_state.get("factory_runs") or []
    for r in runs:
        if r.get("run_id") == run_id:
            return r
    raise MultiFloorEngineError("FACTORY_RUN_NOT_FOUND", status_code=404)


def apply_factory_run(ceo: Any, run_id: str, *, principal: str, rationale: str) -> dict[str, Any]:
    """Atomically apply verified sandbox artifacts to target directory with backup for rollback."""
    if not isinstance(rationale, str) or len(rationale.strip()) < 3:
        raise MultiFloorEngineError("RATIONALE_REQUIRED", status_code=422)
    run = _locate_run(ceo, run_id)
    if run["status"] != "PENDING_H01":
        raise MultiFloorEngineError("FACTORY_RUN_NOT_PENDING", status_code=409)
    if run["security_report"]["verdict"] != "PASS" or not run["verification_report"]["passed"]:
        raise MultiFloorEngineError("FACTORY_GATE_BLOCKED", status_code=409)

    sandbox_root = Path(run["sandbox_root"]).resolve()
    target_dir = Path(run["rollback_plan"]["apply_target_dir"]).resolve()
    backup_dir = Path(run["rollback_plan"]["backup_dir"]).resolve()

    created_files: list[str] = []
    backed_up_files: list[dict[str, str]] = []
    target_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)

    for rel_path, expected_sha in run["manifest"]["files"].items():
        src = sandbox_root / rel_path
        dst = target_dir / rel_path
        if _sha256_file(src) != expected_sha:
            raise MultiFloorEngineError("FACTORY_MANIFEST_TAMPERED", status_code=409)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            bak = backup_dir / rel_path
            bak.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst, bak)
            backed_up_files.append({"rel_path": rel_path, "sha256": _sha256_file(bak)})
        else:
            created_files.append(rel_path)
        shutil.copy2(src, dst)
        if _sha256_file(dst) != expected_sha:
            raise MultiFloorEngineError("FACTORY_APPLY_VERIFY_FAILED", status_code=500)

    run["rollback_plan"]["created_files"] = created_files
    run["rollback_plan"]["backed_up_files"] = backed_up_files
    run["status"] = "APPLIED"
    run["applied_by"] = principal
    run["apply_rationale"] = rationale.strip()
    run["applied_at_epoch"] = time.time_ns() // 1_000_000_000

    dec = ceo.decisions.get(run["decision_id"])
    if dec and dec.get("status") == "PENDING_H01":
        dec["status"] = "RESOLVED"
        dec["chosen_option"] = "APPROVE_AND_APPLY"
        dec["resolved_by"] = principal
        dec["rationale"] = rationale.strip()
        dec["resolved_at_epoch"] = run["applied_at_epoch"]
        dec["revision"] = int(dec.get("revision", 1)) + 1
    return run


def rollback_factory_run(ceo: Any, run_id: str, *, principal: str, rationale: str) -> dict[str, Any]:
    """Atomically revert an applied factory run using recorded backups and created-file list."""
    if not isinstance(rationale, str) or len(rationale.strip()) < 3:
        raise MultiFloorEngineError("RATIONALE_REQUIRED", status_code=422)
    run = _locate_run(ceo, run_id)
    if run["status"] != "APPLIED":
        raise MultiFloorEngineError("FACTORY_RUN_NOT_APPLIED", status_code=409)

    rb = run["rollback_plan"]
    target_dir = Path(rb["apply_target_dir"]).resolve()
    backup_dir = Path(rb["backup_dir"]).resolve()

    for rel_path in rb.get("created_files", []):
        p = target_dir / rel_path
        if p.is_file():
            p.unlink()
    for entry in rb.get("backed_up_files", []):
        rel_path = entry["rel_path"]
        bak = backup_dir / rel_path
        dst = target_dir / rel_path
        if bak.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(bak, dst)
            if _sha256_file(dst) != entry["sha256"]:
                raise MultiFloorEngineError("FACTORY_ROLLBACK_VERIFY_FAILED", status_code=500)

    if target_dir.exists() and not any(target_dir.rglob("*")):
        shutil.rmtree(target_dir, ignore_errors=True)

    run["status"] = "ROLLED_BACK"
    run["rolled_back_by"] = principal
    run["rollback_rationale"] = rationale.strip()
    run["rolled_back_at_epoch"] = time.time_ns() // 1_000_000_000
    return run


def reject_factory_run(
    ceo: Any,
    run_id: str,
    *,
    principal: str,
    rationale: str,
    request_revision: bool = False,
) -> dict[str, Any]:
    if not isinstance(rationale, str) or len(rationale.strip()) < 3:
        raise MultiFloorEngineError("RATIONALE_REQUIRED", status_code=422)
    run = _locate_run(ceo, run_id)
    if run["status"] in ("APPLIED", "ROLLED_BACK", "REJECTED"):
        raise MultiFloorEngineError("FACTORY_RUN_TERMINAL", status_code=409)
    run["status"] = "REVISION_REQUIRED" if request_revision else "REJECTED"
    run["rejected_by"] = principal
    run["reject_rationale"] = rationale.strip()
    dec = ceo.decisions.get(run["decision_id"])
    if dec and dec.get("status") == "PENDING_H01":
        dec["status"] = "RESOLVED"
        dec["chosen_option"] = "REQUEST_REVISION" if request_revision else "REJECT_FACTORY_RUN"
        dec["resolved_by"] = principal
        dec["rationale"] = rationale.strip()
        dec["resolved_at_epoch"] = time.time_ns() // 1_000_000_000
        dec["revision"] = int(dec.get("revision", 1)) + 1
    return run
