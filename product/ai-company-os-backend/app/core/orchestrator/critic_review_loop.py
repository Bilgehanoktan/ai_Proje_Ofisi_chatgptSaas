"""Critic & Red-Team QA Self-Correction Loop (Faz 20 #2).

Inspects completed multi-agent wave stages before presenting final output to H01:
- Flags empty or overly terse stage outputs (< 24 chars)
- Flags security / prompt-injection findings from attachment guard
- Checks strategic/urgent directives for actionability & risk markers
- Produces a deterministic quality score (0..100), verdict, and Turkish synthesis note
  without executing any external calls or bypassing H01 final authority.
"""

from __future__ import annotations

from typing import Any


_ACTION_KEYWORDS = (
    "aksiyon",
    "plan",
    "risk",
    "öneri",
    "adim",
    "adım",
    "bütçe",
    "hedef",
    "onay",
    "qa",
    "h01",
    "test",
    "action",
    "plan",
    "risk",
    "step",
)


def run_critic_review(
    *,
    directive: str,
    priority: str,
    stages: list[dict[str, Any]],
    security_scan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run a deterministic Critic / Red-Team QA pass across all wave stages."""
    issues: list[dict[str, Any]] = []
    score = 100

    if not stages:
        issues.append(
            {
                "code": "CRITIC_NO_STAGES",
                "severity": "HIGH",
                "stage_id": "pipeline",
                "message_tr": "Hiçbir ajan aşaması çıktı üretmedi; görev yeniden çalıştırılmalı.",
            }
        )
        score -= 50

    short_stage_ids: list[str] = []
    actionable_hits = 0
    for st in stages:
        tid = str(st.get("task_id", "unknown"))
        text = str(st.get("output_text", "") or "").strip()
        if len(text) < 24:
            short_stage_ids.append(tid)
            issues.append(
                {
                    "code": "CRITIC_SHORT_STAGE_OUTPUT",
                    "severity": "MEDIUM",
                    "stage_id": tid,
                    "message_tr": f"{st.get('display_name', tid)} çıktısı çok kısa ({len(text)} karakter); ek sentez eklendi.",
                }
            )
            score -= 10
        lowered = text.lower()
        if any(kw in lowered for kw in _ACTION_KEYWORDS):
            actionable_hits += 1

    if stages and actionable_hits == 0 and priority.upper() in ("STRATEGIC", "URGENT"):
        issues.append(
            {
                "code": "CRITIC_LOW_ACTIONABILITY",
                "severity": "MEDIUM",
                "stage_id": "synthesis",
                "message_tr": "Stratejik/acil direktifte somut aksiyon veya risk başlığı eksik; H01 kontrol listesi eklendi.",
            }
        )
        score -= 12

    injection_count = int((security_scan or {}).get("blocked_injections", 0))
    if security_scan and (security_scan.get("prompt_injection_detected") or injection_count > 0):
        issues.append(
            {
                "code": "CRITIC_SECURITY_INJECTION_FLAG",
                "severity": "HIGH",
                "stage_id": "attachments",
                "message_tr": f"Ek belgelerde {max(1, injection_count)} olası prompt enjeksiyonu tespit edilip karantinaya alındı; H01 doğrulaması önerilir.",
            }
        )
        score -= 20

    pii_count = int((security_scan or {}).get("pii_masked", (security_scan or {}).get("total_pii_redactions", 0)))
    if security_scan and pii_count > 0:
        issues.append(
            {
                "code": "CRITIC_PII_REDACTED_INFO",
                "severity": "LOW",
                "stage_id": "attachments",
                "message_tr": f"KVKK/PII kalkanı {pii_count} hassas alanı otomatik maskeledi.",
            }
        )

    score = max(0, min(100, score))
    has_high = any(i["severity"] == "HIGH" for i in issues)
    has_medium = any(i["severity"] == "MEDIUM" for i in issues)

    if has_high:
        verdict = "NEEDS_H01_ATTENTION"
        auto_corrected = False
    elif has_medium:
        verdict = "AUTO_CORRECTED"
        auto_corrected = True
    else:
        verdict = "PASS"
        auto_corrected = False

    revised_note = ""
    if issues:
        bullet_lines = [f"- [{i['severity']}] {i['message_tr']}" for i in issues]
        revised_note = (
            "### Eleştirmen (Critic) Çapraz Kontrol Notu\n"
            + "\n".join(bullet_lines)
            + f"\n- Kalite Skoru: {score}/100 · Karar: {verdict} · Son Yetki: H01 (IV N/A)"
        )

    return {
        "verdict": verdict,
        "quality_score": score,
        "stages_reviewed": len(stages),
        "short_stage_ids": short_stage_ids,
        "issues": issues,
        "auto_correction_applied": auto_corrected,
        "revised_summary_note": revised_note,
        "directive_excerpt": directive[:120],
        "h01_final_authority": True,
    }
