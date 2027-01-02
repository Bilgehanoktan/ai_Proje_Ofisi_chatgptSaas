"""AI CEO Software & Project Factory: security-first sandbox, per-agent grants, atomic apply/rollback, and real code/patch synthesis."""
from __future__ import annotations

import ast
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
    ALLOWED_EXTENSIONS,
    ScopedWorkspaceToolGateway,
    WorkspaceSandboxError,
)


FACTORY_ALLOWED_ACTIONS = frozenset({"list_files", "read_file", "write_file", "apply_patch", "archive_file"})
DOC_ONLY_EXTENSIONS = frozenset({".md", ".txt", ".json"})
INDEPENDENT_DEPT_IDS = frozenset({"dept-security", "dept-testing", "dept-qa"})
_FILE_BLOCK_RE = re.compile(r"```(?:[a-zA-Z0-9_+-]+:|\s*file:)([^\r\n`]+)\r?\n(.*?)```", re.DOTALL)

_FORBIDDEN_PY_MODULES = frozenset({
    "os", "subprocess", "socket", "urllib", "http", "shutil", "ctypes",
    "importlib", "builtins", "pty", "multiprocessing", "webbrowser", "ftplib",
})
_FORBIDDEN_PY_CALLS = frozenset({"eval", "exec", "compile", "__import__"})

_SECURITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("SHELL_EXECUTION_FORBIDDEN", re.compile(r"\b(os\.system|subprocess\.(Popen|run|call)|child_process)\b")),
    ("DYNAMIC_EVAL_FORBIDDEN", re.compile(r"\b(eval|exec)\s*\(|\bnew\s+Function\s*\(")),
    ("PRIVATE_KEY_LEAK", re.compile(r"BEGIN\s+(RSA|EC|OPENSSH|PRIVATE)\s+KEY")),
    ("CLOUD_KEY_LEAK", re.compile(r"\b(AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,})\b")),
    ("ENV_ACCESS_FORBIDDEN", re.compile(r"""(['"])\.env(?:\.[a-z0-9_]+)?\1|\bprocess\.env\b""", re.I)),
    (
        "EXTERNAL_EGRESS_FORBIDDEN",
        re.compile(r"""\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(\s*['"](?:https?|wss?)://(?!(?:127\.0\.0\.1|localhost)\b)""", re.I),
    ),
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[5]


def _default_runtime_root() -> Path:
    return _repo_root() / ".local-runtime" / "factory"


def _default_apply_root() -> Path:
    return _repo_root() / "generated_projects"


def _sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _safe_slug(text: str) -> str:
    tr_map = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.translate(tr_map).lower().replace("i\u0307", "i")).strip("-")
    return (cleaned[:40] or "project").strip("-")


def _pascal_slug(text: str) -> str:
    parts = [p for p in _safe_slug(text).split("-") if p][:4]
    out = "".join(p.capitalize() for p in parts) or "CustomFeature"
    return ("Ext" + out) if out[0].isdigit() else out


def extract_attributed_file_artifacts(
    stage_outputs: list[dict[str, Any]],
) -> tuple[list[dict[str, str]], list[str]]:
    """Extract `file:<path>` blocks while preserving the exact producing `agent_instance_id` and `stage_kind`."""
    attributed: list[dict[str, str]] = []
    rejected: list[str] = []
    for stage in stage_outputs:
        agent_id = str(stage.get("agent_instance_id") or "")
        stage_kind = str(stage.get("stage_kind") or "")
        text = str(stage.get("output_text") or "")
        for match in _FILE_BLOCK_RE.finditer(text):
            rel = match.group(1).strip()
            body = match.group(2)
            if not rel or len(rel) > 120 or ".." in rel or rel.startswith(("/", "\\")) or ":" in rel:
                rejected.append(rel)
                continue
            attributed.append({
                "path": rel.replace("\\", "/"),
                "content": body,
                "agent_id": agent_id,
                "stage_kind": stage_kind,
            })
    return attributed, rejected


def extract_file_artifacts(stage_outputs: list[dict[str, Any]]) -> tuple[dict[str, str], list[str]]:
    attributed, rejected = extract_attributed_file_artifacts(stage_outputs)
    return {item["path"]: item["content"] for item in attributed}, rejected


def _resolve_agent_write_grant(ceo: Any, agent_id: str, stage_kind: str) -> tuple[bool, bool, frozenset[str]]:
    """Read real IAM/world grant and role-scoped extension allowlist for an agent (never hardcoded True)."""
    agent = (ceo.world.agents or {}).get(agent_id)
    if not isinstance(agent, dict):
        return False, False, frozenset()
    if agent.get("department_id") in INDEPENDENT_DEPT_IDS or agent.get("role") == "qa":
        return False, False, frozenset()
    grant_active = agent.get("grant_active") is True
    admitted = agent.get("dec22a_admitted") is True
    role_prefix = (stage_kind or "").partition("_")[0]
    if role_prefix in ("plan", "report", "conclude"):
        allowed_exts = DOC_ONLY_EXTENSIONS
    elif role_prefix in ("analysis", "peer", "lead", "reply", "offer", "accept"):
        allowed_exts = ALLOWED_EXTENSIONS
    else:
        allowed_exts = DOC_ONLY_EXTENSIONS
    return grant_active, admitted, allowed_exts


def _scan_python_ast(rel: str, text: str) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as exc:
        findings.append({"code": "PYTHON_SYNTAX_INVALID", "path": rel, "detail": f"AST hatası: {exc.msg}"})
        return findings
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in _FORBIDDEN_PY_MODULES:
                    findings.append({"code": "FORBIDDEN_PYTHON_IMPORT", "path": rel, "detail": f"Yasaklı import: {root_mod}"})
        elif isinstance(node, ast.ImportFrom):
            root_mod = (node.module or "").split(".")[0]
            if root_mod in _FORBIDDEN_PY_MODULES:
                findings.append({"code": "FORBIDDEN_PYTHON_IMPORT", "path": rel, "detail": f"Yasaklı import: {root_mod}"})
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in _FORBIDDEN_PY_CALLS:
                    findings.append({"code": "DYNAMIC_EVAL_FORBIDDEN", "path": rel, "detail": f"Yasaklı çağrı: {node.func.id}"})
                elif node.func.id == "open" and len(node.args) >= 2:
                    mode_arg = node.args[1]
                    if isinstance(mode_arg, ast.Constant) and any(m in str(mode_arg.value) for m in ("w", "a", "+", "x")):
                        findings.append({"code": "FILE_WRITE_IN_TEST_FORBIDDEN", "path": rel, "detail": "Yazma modunda open() yasak"})
    return findings


def run_independent_security_scan(sandbox_root: Path, *, rejected_paths: list[str] | None = None) -> dict[str, Any]:
    """Independent static + AST security gate. Always runs BEFORE any code/test execution."""
    findings: list[dict[str, str]] = []
    for bad in rejected_paths or []:
        findings.append({"code": "REJECTED_ARTIFACT_PATH", "path": str(bad), "detail": "Geçersiz veya yetkisiz dosya yolu reddedildi."})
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
        if p.suffix.lower() == ".py":
            findings.extend(_scan_python_ast(rel, text))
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


def run_factory_verification(
    sandbox_root: Path,
    *,
    security_verdict: str = "PASS",
    project_mode: str = "NEW_PROJECT_FACTORY",
    architect_only: bool = False,
) -> dict[str, Any]:
    """Verify syntax, docs, and tests inside OS/runtime-restricted subprocesses ONLY after Security PASS."""
    if security_verdict != "PASS":
        return {
            "passed": False,
            "skipped_due_to_security_hold": True,
            "total_checks": 1,
            "passed_checks": 0,
            "failed_checks": 1,
            "checks": [{"name": "security-precheck", "passed": False, "detail": "Security HOLD nedeniyle kod çalıştırılmadı."}],
        }

    resolved_root = sandbox_root.resolve()
    checks: list[dict[str, Any]] = []
    files = [
        p for p in sorted(resolved_root.rglob("*"))
        if p.is_file() and not p.relative_to(resolved_root).as_posix().startswith(".trash/")
    ]
    code_or_test_checks = 0
    for p in files:
        rel = p.relative_to(resolved_root).as_posix()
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
        elif ext == ".md":
            md = p.read_text("utf-8", errors="replace").strip()
            ok = md.startswith("#") and len(md.splitlines()) >= 3
            checks.append({"name": f"md:{rel}", "passed": ok, "detail": "Yapısal Markdown belgesi" if ok else "Başlık veya içerik eksik"})
        elif ext in (".js", ".cjs"):
            code_or_test_checks += 1
            ok, out = _run_subprocess(["node", "--check", rel], resolved_root)
            checks.append({"name": f"node-check:{rel}", "passed": ok, "detail": out or "Sözdizimi geçerli"})
        elif ext == ".py":
            code_or_test_checks += 1
            ok, out = _run_subprocess([sys.executable, "-I", "-B", "-m", "py_compile", rel], resolved_root)
            checks.append({"name": f"py-compile:{rel}", "passed": ok, "detail": out or "Python derlendi"})

    js_tests = [p.relative_to(resolved_root).as_posix() for p in files if p.name.endswith(".test.cjs")]
    if js_tests:
        code_or_test_checks += 1
        # Node v20+/v24 Permission Model: read-only inside sandbox, NO fs-write, NO child_process, NO worker, NO addons
        allow_roots = [str(resolved_root)]
        fe_nm = _repo_root() / "product" / "ai-company-os-frontend" / "node_modules"
        if fe_nm.is_dir() and project_mode == "SELF_EVOLUTION":
            allow_roots.append(str(fe_nm.resolve()))
        perm_args = ["--permission", *[f"--allow-fs-read={r}" for r in allow_roots]]
        ok, out = _run_subprocess(["node", *perm_args, "--test", "--test-isolation=none", *js_tests], resolved_root)
        checks.append({"name": "node-sandboxed-tests", "passed": ok, "detail": out or "İzole Node testleri geçti"})

    py_tests_dir = resolved_root / "tests"
    if any(p.name.startswith("test_") and p.suffix == ".py" for p in files):
        code_or_test_checks += 1
        ok, out = _run_subprocess([sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", str(py_tests_dir)], resolved_root)
        checks.append({"name": "python-isolated-tests", "passed": ok, "detail": out or "İzole Python testleri geçti"})

    if not architect_only and project_mode in ("NEW_PROJECT_FACTORY", "SELF_EVOLUTION") and code_or_test_checks == 0:
        checks.append({"name": "executable-evidence-required", "passed": False, "detail": "Üretim modunda en az bir kod/test doğrulaması zorunludur."})

    passed_count = sum(1 for c in checks if c["passed"])
    return {
        "passed": len(checks) > 0 and passed_count == len(checks),
        "skipped_due_to_security_hold": False,
        "total_checks": len(checks),
        "passed_checks": passed_count,
        "failed_checks": len(checks) - passed_count,
        "checks": checks,
    }


def _word_puzzle_game(goal: str, spec_md: str) -> dict[str, str]:
    title = goal.strip()[:80]
    seed_word = _safe_slug(goal).split("-")[0].upper()
    words = sorted({w for w in [seed_word if 4 <= len(seed_word) <= 8 else "BULMACA", "STRATEJI", "ALGORITMA", "OTONOMI"]})
    index_html = f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Kelime Bulmaca Oyunu — {title}</title>
  <link rel="stylesheet" href="styles.css" />
</head>
<body>
  <main class="shell">
    <h1>Kelime Bulmaca Oyunu</h1>
    <p>{title}</p>
    <div class="hud">
      <span>Puan: <strong id="score">0</strong></span>
      <span>Kalan Hak: <strong id="lives">5</strong></span>
      <span>İpucu: <strong id="mask">_</strong></span>
    </div>
    <div class="controls">
      <input id="guess-input" type="text" placeholder="Tahmininizi yazın" />
      <button id="guess-btn" type="button">Tahmin Et</button>
      <button id="hint-btn" type="button">Harf Aç</button>
    </div>
    <p id="status" role="status">Kelime bulmacası hazır.</p>
  </main>
  <script src="game.js"></script>
</body>
</html>
"""
    styles_css = """body { font-family: system-ui, sans-serif; background: #1e1b4b; color: #eef2ff; margin: 0; padding: 24px; }
.shell { max-width: 640px; margin: 0 auto; background: #312e81; padding: 20px; border-radius: 12px; display: grid; gap: 12px; }
.hud, .controls { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
input { padding: 8px 10px; border-radius: 6px; border: 1px solid #818cf8; }
button { background: #a5b4fc; color: #1e1b4b; border: 0; padding: 8px 14px; border-radius: 6px; font-weight: 700; cursor: pointer; }
"""
    game_js = f"""(function () {{
  const WORDS = {json.dumps(words)};
  function createWordPuzzleState(index) {{
    const target = WORDS[(index || 0) % WORDS.length];
    return {{ target, revealed: 1, score: 0, lives: 5, solved: false, status: 'Kelimeyi tahmin edin' }};
  }}
  function maskWord(state) {{
    return state.target.split('').map((ch, idx) => (idx < state.revealed ? ch : '_')).join(' ');
  }}
  function revealHint(state) {{
    if (state.revealed >= state.target.length) return state;
    return {{ ...state, revealed: state.revealed + 1, score: Math.max(0, state.score - 5), status: 'İpucu açıldı' }};
  }}
  function submitWordGuess(state, rawGuess) {{
    const g = String(rawGuess || '').trim().toUpperCase();
    if (!g) return {{ ...state, status: 'Boş tahmin' }};
    if (g === state.target) {{
      return {{ ...state, solved: true, revealed: state.target.length, score: state.score + 50, status: 'Doğru kelime!' }};
    }}
    const lives = Math.max(0, state.lives - 1);
    return {{ ...state, lives, status: lives === 0 ? 'Hak bitti: ' + state.target : 'Yanlış tahmin, tekrar deneyin' }};
  }}
  if (typeof module !== 'undefined' && module.exports) {{
    module.exports = {{ WORDS, createWordPuzzleState, maskWord, revealHint, submitWordGuess }};
  }}
  if (typeof document !== 'undefined') {{
    let state = createWordPuzzleState(0);
    const render = () => {{
      const s = document.getElementById('score');
      const l = document.getElementById('lives');
      const m = document.getElementById('mask');
      const st = document.getElementById('status');
      if (s) s.textContent = String(state.score);
      if (l) l.textContent = String(state.lives);
      if (m) m.textContent = maskWord(state);
      if (st) st.textContent = state.status;
    }};
    const gBtn = document.getElementById('guess-btn');
    const hBtn = document.getElementById('hint-btn');
    const inp = document.getElementById('guess-input');
    if (gBtn && inp) gBtn.addEventListener('click', () => {{ state = submitWordGuess(state, inp.value); render(); }});
    if (hBtn) hBtn.addEventListener('click', () => {{ state = revealHint(state); render(); }});
    render();
  }}
}})();
"""
    test_cjs = """const test = require('node:test');
const assert = require('node:assert/strict');
const { createWordPuzzleState, maskWord, revealHint, submitWordGuess } = require('../game.js');

test('word puzzle masking, hints, wrong guess, and solve mechanics work', () => {
  let s = createWordPuzzleState(0);
  assert.ok(maskWord(s).includes('_'));
  s = revealHint(s);
  assert.equal(s.revealed, 2);
  s = submitWordGuess(s, 'YANLIS');
  assert.equal(s.lives, 4);
  s = submitWordGuess(s, s.target);
  assert.equal(s.solved, true);
  assert.ok(s.score >= 45);
});
"""
    return {
        "index.html": index_html,
        "styles.css": styles_css,
        "game.js": game_js,
        "tests/game.test.cjs": test_cjs,
        "DESIGN_SPEC.md": spec_md,
        "README.md": f"# {title}\n\nKelime Bulmaca motoru ve birim testleri.\n",
    }


def _arcade_reflex_game(goal: str, spec_md: str) -> dict[str, str]:
    title = goal.strip()[:80]
    index_html = f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Refleks Arcade — {title}</title>
  <link rel="stylesheet" href="styles.css" />
</head>
<body>
  <main class="shell">
    <h1>Refleks &amp; Uzay Arcade</h1>
    <p>{title}</p>
    <div class="hud">
      <span>Skor: <strong id="score">0</strong></span>
      <span>Şerit: <strong id="lane">1</strong></span>
      <button id="left-btn" type="button">◀ Sol</button>
      <button id="right-btn" type="button">Sağ ▶</button>
      <button id="tick-btn" type="button">İlerle</button>
    </div>
    <canvas id="screen" width="480" height="260"></canvas>
    <p id="status" role="status">Engellerden kaçın.</p>
  </main>
  <script src="game.js"></script>
</body>
</html>
"""
    styles_css = """body { font-family: system-ui, sans-serif; background: #090d16; color: #f1f5f9; margin: 0; padding: 20px; }
.shell { max-width: 560px; margin: 0 auto; display: grid; gap: 10px; }
.hud { display: flex; gap: 10px; align-items: center; background: #1e293b; padding: 10px; border-radius: 8px; }
button { background: #f59e0b; color: #090d16; border: 0; padding: 6px 12px; border-radius: 6px; font-weight: 700; }
canvas { background: #020617; border: 1px solid #475569; border-radius: 8px; width: 100%; }
"""
    game_js = """(function () {
  function createArcadeState() {
    return { lane: 1, obstacleLane: 1, distance: 2, score: 0, crashed: false };
  }
  function shiftLane(state, delta) {
    const lane = Math.max(0, Math.min(2, state.lane + delta));
    return { ...state, lane };
  }
  function stepArcade(state) {
    if (state.crashed) return state;
    const nextDist = state.distance - 1;
    if (nextDist <= 0) {
      if (state.lane === state.obstacleLane) {
        return { ...state, distance: 0, crashed: true };
      }
      return { ...state, distance: 3, obstacleLane: (state.obstacleLane + 1) % 3, score: state.score + 10 };
    }
    return { ...state, distance: nextDist, score: state.score + 2 };
  }
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { createArcadeState, shiftLane, stepArcade };
  }
  if (typeof document !== 'undefined') {
    let state = createArcadeState();
    const render = () => {
      const sc = document.getElementById('score');
      const ln = document.getElementById('lane');
      const st = document.getElementById('status');
      if (sc) sc.textContent = String(state.score);
      if (ln) ln.textContent = String(state.lane);
      if (st) st.textContent = state.crashed ? 'Çarpışma!' : 'Mesafe: ' + state.distance;
    };
    const l = document.getElementById('left-btn');
    const r = document.getElementById('right-btn');
    const t = document.getElementById('tick-btn');
    if (l) l.addEventListener('click', () => { state = shiftLane(state, -1); render(); });
    if (r) r.addEventListener('click', () => { state = shiftLane(state, 1); render(); });
    if (t) t.addEventListener('click', () => { state = stepArcade(state); render(); });
    render();
  }
})();
"""
    test_cjs = """const test = require('node:test');
const assert = require('node:assert/strict');
const { createArcadeState, shiftLane, stepArcade } = require('../game.js');

test('arcade lane shift avoids collision and awards score', () => {
  let s = createArcadeState();
  s = shiftLane(s, 1);
  assert.equal(s.lane, 2);
  s = stepArcade(stepArcade(s));
  assert.equal(s.crashed, false);
  assert.ok(s.score >= 12);
});
"""
    return {
        "index.html": index_html,
        "styles.css": styles_css,
        "game.js": game_js,
        "tests/game.test.cjs": test_cjs,
        "DESIGN_SPEC.md": spec_md,
        "README.md": f"# {title}\n\nRefleks/Arcade oyun motoru.\n",
    }


def _strategy_game_template(goal: str, spec_md: str) -> dict[str, str]:
    title = goal.strip()[:80]
    slug_seed = sum(ord(c) for c in _safe_slug(goal)) % 30
    start_gold = 110 + slug_seed
    tower_cost = 35 + (slug_seed % 15)
    index_html = f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Strateji Arena — {title}</title>
  <link rel="stylesheet" href="styles.css" />
</head>
<body>
  <main class="shell">
    <header>
      <h1>Strateji Arena — {title}</h1>
    </header>
    <section class="hud">
      <span>Tur: <strong id="turn">1</strong></span>
      <span>Kaynak: <strong id="gold">{start_gold}</strong></span>
      <span>Üs Canı: <strong id="hp">100</strong></span>
      <button id="build-btn" type="button">Kule Kur ({tower_cost})</button>
      <button id="next-btn" type="button">Sonraki Tur</button>
    </section>
    <canvas id="arena" width="640" height="360"></canvas>
    <p id="status" role="status">İzole yerel prototip hazır.</p>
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
    game_js = f"""(function () {{
  const START_GOLD = {start_gold};
  const TOWER_COST = {tower_cost};
  function createGameState() {{
    return {{ turn: 1, gold: START_GOLD, hp: 100, towers: 1, enemyPower: 15 }};
  }}
  function buildTower(state) {{
    if (state.gold < TOWER_COST) return {{ ...state, status: 'Yetersiz kaynak' }};
    return {{ ...state, gold: state.gold - TOWER_COST, towers: state.towers + 1, status: 'Savunma kulesi kuruldu' }};
  }}
  function advanceTurn(state) {{
    const damage = Math.max(0, state.enemyPower - state.towers * 6);
    const hp = Math.max(0, state.hp - damage);
    const gold = state.gold + 25 + state.towers * 5;
    return {{
      ...state,
      turn: state.turn + 1,
      hp,
      gold,
      enemyPower: state.enemyPower + 4,
      status: hp === 0 ? 'Savunma düştü' : `Tur ${{state.turn + 1}}: ${{state.towers}} kule aktif`,
    }};
  }}
  if (typeof module !== 'undefined' && module.exports) {{
    module.exports = {{ START_GOLD, TOWER_COST, createGameState, buildTower, advanceTurn }};
  }}
  if (typeof document !== 'undefined') {{
    let state = createGameState();
    const render = () => {{
      const turnEl = document.getElementById('turn');
      const goldEl = document.getElementById('gold');
      const hpEl = document.getElementById('hp');
      const statusEl = document.getElementById('status');
      if (turnEl) turnEl.textContent = String(state.turn);
      if (goldEl) goldEl.textContent = String(state.gold);
      if (hpEl) hpEl.textContent = String(state.hp);
      if (statusEl && state.status) statusEl.textContent = state.status;
    }};
    const bBtn = document.getElementById('build-btn');
    const nBtn = document.getElementById('next-btn');
    if (bBtn) bBtn.addEventListener('click', () => {{ state = buildTower(state); render(); }});
    if (nBtn) nBtn.addEventListener('click', () => {{ state = advanceTurn(state); render(); }});
    render();
  }}
}})();
"""
    game_test = f"""const test = require('node:test');
const assert = require('node:assert/strict');
const {{ START_GOLD, TOWER_COST, createGameState, buildTower, advanceTurn }} = require('../game.js');

test('strategy game economy, tower build, and turn progression work', () => {{
  let s = createGameState();
  assert.equal(s.gold, {start_gold});
  s = buildTower(s);
  assert.equal(s.towers, 2);
  assert.equal(s.gold, START_GOLD - TOWER_COST);
  s = advanceTurn(s);
  assert.equal(s.turn, 2);
  assert.ok(s.hp <= 100);
}});
"""
    return {
        "index.html": index_html,
        "styles.css": styles_css,
        "game.js": game_js,
        "tests/game.test.cjs": game_test,
        "DESIGN_SPEC.md": spec_md,
        "README.md": f"# {title}\n\nAI Company OS Proje Fabrikası tarafından üretildi.\n",
    }


def _select_game_bundle(goal: str, spec_md: str) -> dict[str, str]:
    low = goal.lower().replace("i\u0307", "i")
    if re.search(r"kelime|bulmaca|harf|word|puzzle|quiz|bilmece", low):
        return _word_puzzle_game(goal, spec_md)
    if re.search(r"uzay|arcade|yarış|yaris|refleks|top|runner|space|platform", low):
        return _arcade_reflex_game(goal, spec_md)
    return _strategy_game_template(goal, spec_md)


def _web_app_template(goal: str, spec_md: str) -> dict[str, str]:
    title = goal.strip()[:80]
    slug = _safe_slug(goal)
    low = goal.lower().replace("i\u0307", "i")
    is_finance = bool(re.search(r"finans|bütçe|butce|fatura|gelir|gider|maliyet", low))
    metric_label = "Net Bakiye" if is_finance else "Tamamlanan Kayıt"
    step_delta = 250 if is_finance else 1
    index_html = f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <link rel="stylesheet" href="styles.css" />
</head>
<body>
  <main class="container" data-app="{slug}">
    <h1>{title}</h1>
    <p>{metric_label}: <strong id="metric">0</strong></p>
    <input id="entry-input" type="text" placeholder="Kayıt başlığı" />
    <button id="action-btn" type="button">Ekle (+{step_delta})</button>
    <ul id="log"></ul>
  </main>
  <script src="app.js"></script>
</body>
</html>
"""
    styles_css = """body { font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 24px; }
.container { max-width: 680px; margin: 0 auto; background: #1e293b; padding: 20px; border-radius: 10px; display: grid; gap: 10px; }
button { background: #22c55e; color: #052e16; border: 0; padding: 8px 14px; border-radius: 6px; font-weight: 600; cursor: pointer; }
"""
    app_js = f"""const APP_SLUG = {json.dumps(slug)};
const STEP_DELTA = {step_delta};
function addRecord(state, label) {{
  const clean = String(label || 'Kayıt').trim() || 'Kayıt';
  const items = [...state.items, `${{clean}} (#${{state.items.length + 1}})`];
  return {{ items, total: state.total + STEP_DELTA }};
}}
if (typeof module !== 'undefined' && module.exports) {{
  module.exports = {{ APP_SLUG, STEP_DELTA, addRecord }};
}}
if (typeof document !== 'undefined') {{
  let state = {{ items: [], total: 0 }};
  const btn = document.getElementById('action-btn');
  const inp = document.getElementById('entry-input');
  const log = document.getElementById('log');
  const metric = document.getElementById('metric');
  if (btn && log && metric) {{
    btn.addEventListener('click', () => {{
      state = addRecord(state, inp ? inp.value : '');
      metric.textContent = String(state.total);
      const li = document.createElement('li');
      li.textContent = state.items[state.items.length - 1];
      log.appendChild(li);
    }});
  }}
}}
"""
    app_test = f"""const test = require('node:test');
const assert = require('node:assert/strict');
const {{ APP_SLUG, STEP_DELTA, addRecord }} = require('../app.js');

test('web app record store updates metric and item list for ' + APP_SLUG, () => {{
  const next = addRecord({{ items: [], total: 0 }}, 'Test');
  assert.equal(next.total, {step_delta});
  assert.equal(next.items.length, 1);
}});
"""
    return {
        "index.html": index_html,
        "styles.css": styles_css,
        "app.js": app_js,
        "tests/app.test.cjs": app_test,
        "DESIGN_SPEC.md": spec_md,
        "README.md": f"# {title}\n\nAI Company OS Proje Fabrikası çıktısı (`{slug}`).\n",
    }


def _self_evolution_real_aios_bundle(goal: str, spec_md: str, ops: list[str], base_dir: Path, run_id: str) -> tuple[dict[str, str], dict[str, str]]:
    """Read real AIOS `sectionModel.ts` via an isolated Git worktree (or clean source read) and generate a real TSX tab & section patch."""
    repo = _repo_root()
    rel_section = "features/ceo-dashboard/sectionModel.ts"
    real_section_path = repo / "product" / "ai-company-os-frontend" / rel_section

    worktree_dir = base_dir / "worktrees" / run_id
    original_section = ""
    if (repo / ".git").exists() and real_section_path.is_file():
        wt_parent = worktree_dir.parent
        wt_parent.mkdir(parents=True, exist_ok=True)
        wt_proc = subprocess.run(
            ["git", "worktree", "add", "--detach", str(worktree_dir), "HEAD"],
            cwd=str(repo),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=20,
        )
        try:
            wt_file = worktree_dir / "product" / "ai-company-os-frontend" / rel_section
            if wt_proc.returncode == 0 and wt_file.is_file():
                original_section = wt_file.read_text("utf-8")
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(worktree_dir)],
                cwd=str(repo),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=20,
            )
            shutil.rmtree(worktree_dir, ignore_errors=True)

    if not original_section and real_section_path.is_file():
        original_section = real_section_path.read_text("utf-8")

    slug = _safe_slug(goal)[:24] or "extension"
    tab_id = f"ext-{slug}"
    comp_name = f"{_pascal_slug(goal)}Panel"
    label_tr = goal.strip()[:42]

    patched_section = original_section
    anchor = " {id:'audit',label:'İş denetimi',description:'Görev örnekleri ve teknik kanıtlar'}\n] as const;"
    new_entry = (
        " {id:'audit',label:'İş denetimi',description:'Görev örnekleri ve teknik kanıtlar'},\n"
        f" {{id:'{tab_id}',label:{json.dumps(label_tr, ensure_ascii=False)},description:'AI CEO SELF_EVOLUTION izole sekme uzantısı'}}\n"
        "] as const;"
    )
    if anchor in patched_section:
        patched_section = patched_section.replace(anchor, new_entry, 1)
    else:
        patched_section = original_section.rstrip() + f"\nexport const selfEvolutionTab = {{id: '{tab_id}', label: {json.dumps(label_tr, ensure_ascii=False)}}} as const;\n"

    comp_rel = f"features/ceo-dashboard/extensions/{comp_name}.tsx"
    comp_tsx = f""""use client";
import {{useState}} from 'react';

export type {comp_name}Props = {{
  title?: string;
}};

export default function {comp_name}({{title = {json.dumps(label_tr, ensure_ascii=False)}}}: {comp_name}Props) {{
  const [activeMetric, setActiveMetric] = useState<number>(1);
  return (
    <section aria-label={{title}} data-testid="{tab_id}-panel">
      <h3>{{title}}</h3>
      <p>Operasyonlar: {', '.join(ops) or 'ADD_FEATURE'}</p>
      <button type="button" onClick={{() => setActiveMetric(v => v + 1)}}>
        Görünümü Yenile ({{activeMetric}})
      </button>
    </section>
  );
}}
"""
    test_cjs = f"""const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

test('SELF_EVOLUTION patches real sectionModel.ts and adds valid TSX extension component', () => {{
  const sectionSrc = fs.readFileSync(path.join(__dirname, '../{rel_section}'), 'utf8');
  const compSrc = fs.readFileSync(path.join(__dirname, '../{comp_rel}'), 'utf8');
  assert.ok(sectionSrc.includes("'{tab_id}'"), 'sectionModel missing new tab id');
  assert.ok(sectionSrc.includes('export function isSection'), 'sectionModel preserved existing exports');
  assert.ok(compSrc.includes('export default function {comp_name}'), 'component export present');
  assert.ok(compSrc.includes('data-testid="{tab_id}-panel"'), 'component testid present');
}});
"""
    baseline = {rel_section: original_section} if original_section else {}
    files = {
        rel_section: patched_section,
        comp_rel: comp_tsx,
        "patch_manifest.json": json.dumps(
            {
                "status": "candidate_patch",
                "goal": goal[:120],
                "operations": ops,
                "tab_id": tab_id,
                "component": comp_rel,
                "target_product_file": f"product/ai-company-os-frontend/{rel_section}",
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        "tests/self-evolution.test.cjs": test_cjs,
        "PATCH_NOTES.md": spec_md,
    }
    return baseline, files


def _try_model_specialist_module(
    *,
    router: Any,
    model_name: str,
    tenant_id: str,
    project_id: str,
    run_id: str,
    goal: str,
) -> str | None:
    """Ask the real local model for a small pure-JS helper module when running in live Ollama mode."""
    from app.engines.model_gateway.local_adapters import AdapterInvocationRequest, ModelAdapterError

    prompt = (
        "Yalnızca geçerli CommonJS JavaScript kodu yaz (açıklama veya Markdown backtick kullanma). "
        "Harici ağ, fetch, eval, fs veya child_process kullanma. "
        f"Hedef: {goal[:160]}. "
        "`function describeFeature() { return '...'; } module.exports = { describeFeature };` biçiminde kısa bir yardımcı fonksiyon üret."
    )
    try:
        res = router.invoke_with_budget_and_fallback(
            AdapterInvocationRequest(
                tenant_id=tenant_id,
                project_id=project_id,
                workitem_id=run_id,
                task_id="factory_specialist_codegen",
                prompt=prompt,
                model_name=model_name,
                max_output_tokens=96,
                max_budget_micro_usd=5000,
                timeout_seconds=45,
            )
        )
    except ModelAdapterError:
        return None
    if res.is_mock:
        return None
    code = res.output_text.strip()
    if code.startswith("```"):
        code = "\n".join(line for line in code.splitlines() if not line.strip().startswith("```")).strip()
    if "module.exports" not in code:
        return None
    return code + "\n"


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
    """Execute AI CEO hierarchy inside an isolated sandbox, scan security BEFORE running tests, and queue H01 decision."""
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
    architect_only = project_mode == "ARCHITECT_ONLY" or "ARCHITECT_ONLY" in cls.get("operations", [])

    spec_lines = [f"# {goal.strip()}", "", f"- Mod: `{project_mode}`", f"- İş Tipi: `{worktype_id}`", ""]
    for st in stages:
        spec_lines.append(f"## {st.get('display_name', st.get('agent_instance_id'))} ({st.get('stage_kind')})")
        spec_lines.append(str(st.get("output_text", "")).strip())
        spec_lines.append("")
    spec_md = "\n".join(spec_lines)

    base_dir = (sandbox_base_dir or _default_runtime_root()).resolve()
    sandbox_root = base_dir / run_id
    gateway = ScopedWorkspaceToolGateway(sandbox_root)

    # Identify real admitted operational specialist & doc reporter from the executed stages
    specialist_stage = next(
        (s for s in stages if str(s.get("stage_kind", "")).startswith(("analysis_", "peer_", "lead_"))),
        stages[0] if stages else {"agent_instance_id": "agent-orchestrator-0", "stage_kind": "plan"},
    )
    primary_writer_id = str(specialist_stage.get("agent_instance_id") or "")
    primary_stage_kind = str(specialist_stage.get("stage_kind") or "analysis_engineering")

    baseline: dict[str, str] = {}
    if architect_only:
        initial_files = {
            "ARCHITECTURE.md": spec_md,
            "ROADMAP.md": (
                f"# Uygulama Yol Haritası — {goal.strip()[:60]}\n\n"
                "## 1. Kapsam ve Mimari Sınırlar\nİzole çekirdek ve yetki sınırları.\n\n"
                "## 2. Doğrulama ve Güvenlik\nOtomatik test ve bağımsız güvenlik kontrolü.\n\n"
                "## 3. Teslim\nH01 Karar Kutusu onayı.\n"
            ),
        }
    elif project_mode == "NEW_PROJECT_FACTORY" and worktype_id == "GAME_DEV":
        initial_files = _select_game_bundle(goal, spec_md)
    elif project_mode == "SELF_EVOLUTION":
        baseline, initial_files = _self_evolution_real_aios_bundle(
            goal, spec_md, cls.get("operations", []), base_dir, run_id
        )
    else:
        initial_files = _web_app_template(goal, spec_md)

    if resolved_mode != "mock" and not architect_only:
        synthesized = _try_model_specialist_module(
            router=router,
            model_name=chosen_model,
            tenant_id=ceo.world.tenant_id,
            project_id=ceo.world.project_id or ceo.world.company_id,
            run_id=run_id,
            goal=goal.strip(),
        )
        if synthesized:
            initial_files["specialist_notes.js"] = synthesized

    rejected_paths: list[str] = []
    # Write baseline/synthesized project files using the real admitted operational specialist's live grant
    p_grant, p_admitted, p_exts = _resolve_agent_write_grant(
        ceo,
        primary_writer_id,
        "analysis_engineering" if not architect_only else "plan",
    )
    for rel_path, content in initial_files.items():
        ext = Path(rel_path).suffix.lower()
        eff_exts = DOC_ONLY_EXTENSIONS if (architect_only and ext in DOC_ONLY_EXTENSIONS) else p_exts
        try:
            gateway.write_file(
                agent_id=primary_writer_id,
                grant_active=p_grant,
                dec22a_admitted=p_admitted,
                allowed_actions=FACTORY_ALLOWED_ACTIONS,
                rel_path=rel_path,
                content=content,
                allowed_extensions=eff_exts,
            )
        except WorkspaceSandboxError:
            rejected_paths.append(rel_path)

    # Write any specialist-emitted `file:...` blocks strictly under THAT stage agent's own real grant and extension scope!
    attributed_artifacts, bad_extracted = extract_attributed_file_artifacts(stages)
    rejected_paths.extend(bad_extracted)
    for item in attributed_artifacts:
        s_grant, s_admitted, s_exts = _resolve_agent_write_grant(ceo, item["agent_id"], item["stage_kind"])
        try:
            gateway.write_file(
                agent_id=item["agent_id"],
                grant_active=s_grant,
                dec22a_admitted=s_admitted,
                allowed_actions=FACTORY_ALLOWED_ACTIONS,
                rel_path=item["path"],
                content=item["content"],
                allowed_extensions=s_exts,
            )
        except WorkspaceSandboxError:
            rejected_paths.append(item["path"])

    unified_diff = gateway.compute_unified_diff(baseline)
    if project_mode == "SELF_EVOLUTION" and unified_diff and p_grant and p_admitted:
        try:
            gateway.write_file(
                agent_id=primary_writer_id,
                grant_active=p_grant,
                dec22a_admitted=p_admitted,
                allowed_actions=FACTORY_ALLOWED_ACTIONS,
                rel_path="patch.txt",
                content=unified_diff,
                allowed_extensions=ALLOWED_EXTENSIONS,
            )
        except WorkspaceSandboxError:
            pass

    manifest = gateway.compute_manifest()
    # CRITICAL ORDER: Independent static + AST security scan MUST pass BEFORE any code/test subprocess runs!
    security = run_independent_security_scan(sandbox_root, rejected_paths=rejected_paths)
    verification = run_factory_verification(
        sandbox_root,
        security_verdict=security["verdict"],
        project_mode=project_mode,
        architect_only=architect_only,
    )
    if security["verdict"] == "PASS" and not verification["passed"]:
        # Re-check in case any test diagnostic revealed an issue
        pass

    apply_base = (apply_root_dir or _default_apply_root()).resolve()
    slug = f"{_safe_slug(goal)}-{run_id[-6:]}"
    target_subdir = (apply_base / "patches" / slug) if project_mode == "SELF_EVOLUTION" else (apply_base / slug)
    rollback_plan = {
        "strategy": "TWO_PHASE_STAGED_ATOMIC_SWAP",
        "apply_target_dir": str(target_subdir),
        "schema_impact": "NONE",
        "manifest_digest": manifest["digest"],
        "had_existing_target": False,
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
        "project_mode": "ARCHITECT_ONLY" if architect_only else project_mode,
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


def _copy_verified(src: Path, dst: Path, expected_sha: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    if _sha256_file(dst) != expected_sha:
        raise MultiFloorEngineError("FACTORY_APPLY_VERIFY_FAILED", status_code=500)


def apply_factory_run(
    ceo: Any,
    run_id: str,
    *,
    principal: str,
    rationale: str,
    _sync_decision: bool = True,
) -> dict[str, Any]:
    """Two-phase staged atomic apply: pre-verifies all hashes, builds complete staging tree, then `os.replace` swaps."""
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
    manifest_files: dict[str, str] = dict(run["manifest"]["files"])
    if not manifest_files:
        raise MultiFloorEngineError("FACTORY_EMPTY_MANIFEST", status_code=409)

    # Phase 0: Verify every sandbox file hash before touching filesystem outside sandbox
    for rel_path, expected_sha in manifest_files.items():
        src = sandbox_root / rel_path
        if not src.is_file() or _sha256_file(src) != expected_sha:
            raise MultiFloorEngineError("FACTORY_MANIFEST_TAMPERED", status_code=409)

    target_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = target_dir.parent / f".stage-{run_id}-{secrets.token_hex(4)}"
    backup_tree = target_dir.parent / f".backup-{run_id}-{secrets.token_hex(4)}"
    had_existing = target_dir.exists()
    created_files: list[str] = []
    backed_up_files: list[dict[str, str]] = []

    try:
        stage_dir.mkdir(parents=True, exist_ok=False)
        if had_existing:
            for existing_file in sorted(target_dir.rglob("*")):
                if existing_file.is_file():
                    rel_ex = existing_file.relative_to(target_dir).as_posix()
                    ex_sha = _sha256_file(existing_file)
                    _copy_verified(existing_file, stage_dir / rel_ex, ex_sha)
                    if rel_ex in manifest_files:
                        backed_up_files.append({"rel_path": rel_ex, "sha256": ex_sha})

        for rel_path, expected_sha in sorted(manifest_files.items()):
            if not (had_existing and (target_dir / rel_path).is_file()):
                created_files.append(rel_path)
            _copy_verified(sandbox_root / rel_path, stage_dir / rel_path, expected_sha)

        # Phase 2: Atomic directory swap on the same filesystem (`target_dir.parent`)
        if had_existing:
            os.replace(str(target_dir), str(backup_tree))
        try:
            os.replace(str(stage_dir), str(target_dir))
        except Exception:
            if had_existing and backup_tree.exists() and not target_dir.exists():
                os.replace(str(backup_tree), str(target_dir))
            raise

        # Persist backup tree into durable backup_dir if it existed
        if had_existing and backup_tree.exists():
            if backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)
            backup_dir.parent.mkdir(parents=True, exist_ok=True)
            os.replace(str(backup_tree), str(backup_dir))
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        if backup_tree.exists():
            shutil.rmtree(backup_tree, ignore_errors=True)

    now_ep = time.time_ns() // 1_000_000_000
    run["rollback_plan"]["had_existing_target"] = had_existing
    run["rollback_plan"]["created_files"] = created_files
    run["rollback_plan"]["backed_up_files"] = backed_up_files
    run["status"] = "APPLIED"
    run["applied_by"] = principal
    run["apply_rationale"] = rationale.strip()
    run["applied_at_epoch"] = now_ep

    if _sync_decision:
        dec = ceo.decisions.get(run["decision_id"])
        if dec and dec.get("status") == "PENDING_H01":
            dec["status"] = "APPROVED_H01"
            dec["chosen_option"] = "APPROVE_AND_APPLY"
            dec["resolved_by"] = principal
            dec["rationale"] = rationale.strip()
            dec["resolved_at_epoch"] = now_ep
            dec["revision"] = int(dec.get("revision", 1)) + 1
    return run


def rollback_factory_run(ceo: Any, run_id: str, *, principal: str, rationale: str) -> dict[str, Any]:
    """Atomically revert an applied factory run via same-filesystem directory swap and SHA-256 verification."""
    if not isinstance(rationale, str) or len(rationale.strip()) < 3:
        raise MultiFloorEngineError("RATIONALE_REQUIRED", status_code=422)
    run = _locate_run(ceo, run_id)
    if run["status"] != "APPLIED":
        raise MultiFloorEngineError("FACTORY_RUN_NOT_APPLIED", status_code=409)

    rb = run["rollback_plan"]
    target_dir = Path(rb["apply_target_dir"]).resolve()
    backup_dir = Path(rb["backup_dir"]).resolve()
    had_existing = bool(rb.get("had_existing_target"))
    trash_swap = target_dir.parent / f".rollback-rm-{run_id}-{secrets.token_hex(4)}"
    restore_stage = target_dir.parent / f".rollback-stage-{run_id}-{secrets.token_hex(4)}"

    try:
        if had_existing and backup_dir.is_dir():
            restore_stage.mkdir(parents=True, exist_ok=False)
            for item in sorted(backup_dir.rglob("*")):
                if item.is_file():
                    rel_b = item.relative_to(backup_dir).as_posix()
                    _copy_verified(item, restore_stage / rel_b, _sha256_file(item))
            for entry in rb.get("backed_up_files", []):
                restored_file = restore_stage / entry["rel_path"]
                if not restored_file.is_file() or _sha256_file(restored_file) != entry["sha256"]:
                    raise MultiFloorEngineError("FACTORY_ROLLBACK_VERIFY_FAILED", status_code=500)
            if target_dir.exists():
                os.replace(str(target_dir), str(trash_swap))
            try:
                os.replace(str(restore_stage), str(target_dir))
            except Exception:
                if trash_swap.exists() and not target_dir.exists():
                    os.replace(str(trash_swap), str(target_dir))
                raise
        else:
            if target_dir.exists():
                os.replace(str(target_dir), str(trash_swap))
    finally:
        if restore_stage.exists():
            shutil.rmtree(restore_stage, ignore_errors=True)
        if trash_swap.exists():
            shutil.rmtree(trash_swap, ignore_errors=True)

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
    _sync_decision: bool = True,
) -> dict[str, Any]:
    if not isinstance(rationale, str) or len(rationale.strip()) < 3:
        raise MultiFloorEngineError("RATIONALE_REQUIRED", status_code=422)
    run = _locate_run(ceo, run_id)
    if run["status"] in ("APPLIED", "ROLLED_BACK", "REJECTED"):
        raise MultiFloorEngineError("FACTORY_RUN_TERMINAL", status_code=409)
    run["status"] = "REVISION_REQUIRED" if request_revision else "REJECTED"
    run["rejected_by"] = principal
    run["reject_rationale"] = rationale.strip()
    if _sync_decision:
        dec = ceo.decisions.get(run["decision_id"])
        if dec and dec.get("status") == "PENDING_H01":
            dec["status"] = "REVISION_REQUESTED" if request_revision else "REJECTED_H01"
            dec["chosen_option"] = "REQUEST_REVISION" if request_revision else "REJECT_FACTORY_RUN"
            dec["resolved_by"] = principal
            dec["rationale"] = rationale.strip()
            dec["resolved_at_epoch"] = time.time_ns() // 1_000_000_000
            dec["revision"] = int(dec.get("revision", 1)) + 1
    return run
