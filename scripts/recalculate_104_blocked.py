"""Re-evaluate all 104 BLOCKED tasks from planning/master-integration-governance (625abab6)
against Antigravity's verified isolated-DEV physical evidence (CL-06, CL-02, T02, T03-A1, T04).

Never modifies central governance counts directly; produces an auditable dependency
recalculation package for central ChatGPT integration.
"""
import csv
import io
import json
import subprocess
from collections import Counter
from pathlib import Path

UNIFIED_GIT = r"C:\AIOS\unified-source"
GOV_SHA = "625abab644fb8113ed5dacfe2de3435ef80186b4"
OUT_DIR = Path(r"C:\AIOS\ag-work-20261209\evidence\antigravity-20261209")

# Prerequisites now physically verified in isolated DEV (central acceptance/PROD gates remain HOLD)
ISOLATED_DEV_VERIFIED = {
    "CL06": "Patched PG 16.16 OCI (14/14 layers+diff_ids), uid=999/gid=999, socket-only, gosu chmod 0000, B 13/13 + C 10/10 + D 3/3 = 26/26 PASS",
    "CL02": "CPython 3.13.17 + Cryptography 50.0.2 + CFFI 2.1.0 + OpenSSL 4.0.4 + FastAPI 0.163.2 (23/23 + 88/88 A10+B2 + 1339/1339 backend PASS)",
    "T03": "A1 5-table physical DDL + immutability triggers + ENABLE+FORCE RLS + 92/92 D0/readback tests PASS on PG 16.16",
    "T02": "Isolated DEV Ed25519 HUMAN IAM + ORG membership chain (5/5 negative security tests denied with 0 DB writes)",
    "T04": "Isolated DEV atomic 6-role persistent TX (commit, rollback, idempotency replay, concurrent race, Tenant B RLS isolation PASS)",
}

# Hard external blockers that remain OPEN/HOLD (never bypassed)
HARD_OPEN_BLOCKERS = {
    "CL05": "Sharp 0.35.6 / libvips 8.18.8 native MXE build & C1 lock",
    "CL03": "71 missing original CL-03/04 method names + owner/signed A10 promotion",
    "CL04": "71 missing original CL-03/04 method names + owner/signed B2 promotion",
    "CL07": "Full C07 build + real Chromium C08 + independent C05",
    "T10": "Independent IV / H01 acceptance (0/7)",
    "T12": "Integrated acceptance (MVP 0/11, IV 0/7)",
}


def classify_task(tid: str, prereq: str, blocker: str, remaining: str) -> dict:
    combined = f"{prereq} {blocker} {remaining}".upper()
    cleared = [k for k in ISOLATED_DEV_VERIFIED if k in combined]
    still_hard = [k for k in HARD_OPEN_BLOCKERS if k in combined]

    # Check if real PROD/IAM/H01/IV/owner gate is explicitly required
    needs_governance_gate = any(
        w in combined for w in ("H01", "IV", "GERÇEK", "ISSUER", "OWNER", "ONAY", "COMMIT", "CHROMIUM", "C08", "C05", "SHARP", "LIBVIPS")
    )

    if cleared and not still_hard and not needs_governance_gate:
        new_class = "UNBLOCKED_IN_ISOLATED_DEV"
        reason = f"All technical prerequisites verified in isolated DEV ({', '.join(cleared)})."
    elif cleared:
        new_class = "PARTIALLY_UNBLOCKED_DEV_READY_PENDING_GATE"
        open_parts = still_hard + (["GOVERNANCE_OR_REAL_AUTH_GATE"] if needs_governance_gate else [])
        reason = f"Isolated DEV prereqs cleared ({', '.join(cleared)}); remaining gate(s): {', '.join(open_parts)}."
    else:
        new_class = "STILL_BLOCKED"
        open_parts = still_hard + (["UPSTREAM_CHAIN_OR_GOVERNANCE_GATE"] if not still_hard else [])
        reason = f"Remaining blocker(s): {', '.join(open_parts)}."

    return {
        "id": tid,
        "original_status": "BLOCKED",
        "prerequisites_raw": prereq,
        "blocker_raw": blocker,
        "cleared_in_isolated_dev": cleared,
        "hard_open_blockers": still_hard,
        "reevaluated_status": new_class,
        "reason": reason,
    }


def main():
    raw_json = subprocess.check_output(
        ["git", "-C", UNIFIED_GIT, "show", f"{GOV_SHA}:progress/GOAL_INTEGRATION.json"],
        text=True, encoding="utf-8",
    )
    data = json.loads(raw_json)
    tasks = data["next_tasks"]["tasks"]
    raw_csv = subprocess.check_output(
        ["git", "-C", UNIFIED_GIT, "show", f"{GOV_SHA}:progress/GOAL_INTEGRATION.csv"],
        text=True, encoding="utf-8-sig",
    )
    csv_by_id = {r["Takip ID"]: r for r in csv.DictReader(io.StringIO(raw_csv))}

    # Exact 104 BLOCKED tasks: 100 FUNCTION rows with Yürütülebilirlik == 'BLOCKED' in CSV
    # + 4 non-FUNCTION GATED_PRODUCT_WORK tasks with open prerequisites (excluding pure HOLD-only gates).
    blocked_tasks = []
    for t in tasks:
        tid = t.get("id", "")
        csv_row = csv_by_id.get(tid)
        if csv_row is not None:
            if csv_row.get("Yürütülebilirlik") == "BLOCKED":
                blocked_tasks.append(t)
        elif t.get("mode") == "GATED_PRODUCT_WORK" and t.get("prerequisites"):
            blocked_tasks.append(t)

    evaluated = []
    for t in blocked_tasks:
        tid = t.get("id") or ""
        csv_row = csv_by_id.get(tid, {})
        prereq = str(csv_row.get("Ön koşul ID", "; ".join(t.get("prerequisites", []))))
        blocker = str(csv_row.get("Bağımlılık / engel", t.get("dependency_note", "")))
        remaining = str(csv_row.get("Sadece kalan iş", t.get("action", "")))
        evaluated.append(classify_task(tid, prereq, blocker, remaining))

    counts = Counter(e["reevaluated_status"] for e in evaluated)
    report = {
        "date": "2026-12-09",
        "governance_sha": GOV_SHA,
        "total_blocked_evaluated": len(evaluated),
        "summary_counts": dict(counts),
        "isolated_dev_verified_prereqs": ISOLATED_DEV_VERIFIED,
        "hard_open_blockers": HARD_OPEN_BLOCKERS,
        "note": "Central governance counts remain unchanged (104 BLOCKED, 0 READY) until ChatGPT/H01 central integration reviews and ratifies isolated-DEV evidence.",
        "tasks": evaluated,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / "BLOCKED_104_REEVALUATION_20261209.json"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        "# 104 Engelli (BLOCKED) Görevin Tek Tek Yeniden Değerlendirmesi (2026-12-09)",
        "",
        f"- **Kaynak Yönetişim SHA:** `{GOV_SHA}`",
        f"- **Değerlendirilen Toplam BLOCKED Kayıt:** `{len(evaluated)}`",
        f"- **UNBLOCKED_IN_ISOLATED_DEV:** `{counts.get('UNBLOCKED_IN_ISOLATED_DEV', 0)}`",
        f"- **PARTIALLY_UNBLOCKED_DEV_READY_PENDING_GATE:** `{counts.get('PARTIALLY_UNBLOCKED_DEV_READY_PENDING_GATE', 0)}`",
        f"- **STILL_BLOCKED:** `{counts.get('STILL_BLOCKED', 0)}`",
        "",
        "| Takip ID | Önceki | Yeni Değerlendirme | İzole DEV'de Kapanan | Kalan Engel / Gerekçe |",
        "|---|---|---|---|---|",
    ]
    for e in evaluated:
        cleared_str = ", ".join(e["cleared_in_isolated_dev"]) or "—"
        md_lines.append(f"| `{e['id']}` | BLOCKED | `{e['reevaluated_status']}` | {cleared_str} | {e['reason']} |")

    md_path = OUT_DIR / "BLOCKED_104_REEVALUATION_20261209.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"EVALUATED={len(evaluated)} COUNTS={dict(counts)}")
    print("WROTE:", json_path, md_path)


if __name__ == "__main__":
    main()
