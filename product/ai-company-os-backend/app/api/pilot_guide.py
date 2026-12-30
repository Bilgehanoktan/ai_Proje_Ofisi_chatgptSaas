"""Short-lived local pilot proposals with intent-aware team matching, system context, and follow-up suggestions.

No company identity or task authority is granted by this pilot helper.
"""
from __future__ import annotations

import json
import re
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from fastapi import HTTPException
from fastapi.responses import JSONResponse

from app.core.orchestrator.agent_catalog_267 import (
    MASTER_AGENT_CATALOG_267,
    recommend_specialists_for_directive,
)
from app.engines.model_gateway.cmux_adapter import (
    REAL_EXECUTION_MODES,
    default_model_for_mode,
    normalize_execution_mode,
)

_lock = Lock()
_proposals: dict[str, dict] = {}

_SYSTEM_CONTEXT = (
    "Sistem özeti (AI Company OS): 4 katlı 3D/2D Sanal Ofis, 18 departman / 267 uzman ajan kataloğu, "
    "yerel Ollama (qwen2.5-coder:7b ve 3b) + CMUX Hibrit (Codex / Antigravity) + PostgreSQL destekli Komuta Merkezi ve 4 adımlı Pilot Rehberi. "
    "Açık geliştirme alanları: akıllı niyet tabanlı ekip seçimi, çok turlu kurumsal hafıza, "
    "otomatik test/onay iş akışları, performans ve kullanıcı deneyimi sadeleştirmesi."
)

_INTENT_RULES: list[tuple[re.Pattern[str], list[str]]] = [
    (
        re.compile(r"kendini|gelistir|geliştir|iyilestir|iyileştir|mimari|sistem|ai\s*company|ajan|otomasyon|akillan|akıllan", re.I),
        ["Baş Orkestratör", "Çekirdek Sistem Mühendisi", "Kalite & Kanıt Denetçisi"],
    ),
    (
        re.compile(r"ofis|arayuz|arayüz|\bui\b|\bux\b|tasarim|tasarım|ekran|menu|menü", re.I),
        ["Tasarım Direktörü", "Sanal Ofis Deneyimi Ürün Yöneticisi", "Frontend Mimarı"],
    ),
    (
        re.compile(r"guvenlik|güvenlik|yetki|kvkk|uyum|denetim|risk|audit", re.I),
        ["Bilgi Güvenliği Mimarı (CISO Danışmanı)", "Kalite & Kanıt Denetçisi", "Çekirdek Sistem Mühendisi"],
    ),
    (
        re.compile(r"pazarlama|lansman|satis|satış|musteri|müşteri|kampanya|seo|kahve|dukkan|dükkân", re.I),
        ["Pazarlama Strateji Lideri", "Veri & Pazar Analisti", "Marka Kimliği & Konumlandırma Uzmanı"],
    ),
    (
        re.compile(r"finans|butce|bütçe|maliyet|gelir|fiyat|saas|abonelik", re.I),
        ["Finansal Planlama & Analiz (FP&A) Lideri", "SaaS Birim Ekonomisi (LTV/CAC) Analisti", "Ürün Stratejisi Lideri"],
    ),
]


def _is_self_improvement_query(goal: str) -> bool:
    return bool(
        re.search(
            r"kendini|gelistir|geliştir|iyilestir|iyileştir|ofis|sistem|arayuz|arayüz|akillan|akıllan|ai\s*company",
            goal,
            re.I,
        )
    )


def _select_team(goal: str) -> list[str]:
    catalog_names = {item["display_name"] for item in MASTER_AGENT_CATALOG_267}
    team: list[str] = []

    for pattern, preferred in _INTENT_RULES:
        if pattern.search(goal):
            for name in preferred:
                if name in catalog_names and name not in team:
                    team.append(name)
                if len(team) == 3:
                    return team
            break

    for item in recommend_specialists_for_directive(goal, limit=3):
        if item["display_name"] not in team:
            team.append(item["display_name"])
        if len(team) == 3:
            return team

    for item in recommend_specialists_for_directive("analiz rapor plan kalite", limit=8):
        if item["display_name"] not in team:
            team.append(item["display_name"])
        if len(team) == 3:
            return team

    return team[:3]


def _build_next_suggestions(goal: str) -> list[str]:
    if _is_self_improvement_query(goal):
        return [
            "En kritik 3 sistem iyileştirmesi için adım adım uygulama planı çıkar.",
            "Sanal ofis ve Komuta Merkezi deneyimini hızlandıracak 3 somut arayüz önerisi hazırla.",
            "Güvenlik, test otomasyonu ve yerel model kalitesi için öncelikli risk listesi oluştur.",
        ]
    short_topic = goal.strip().rstrip(".!?")
    if len(short_topic) > 60:
        short_topic = short_topic[:57].rstrip() + "..."
    return [
        f"'{short_topic}' planındaki 1. adımı somut görev listesine ve sorumlulara böl.",
        f"'{short_topic}' için olası riskleri, bütçe etkisini ve ölçüm metriklerini çıkar.",
        f"'{short_topic}' çıktısını üst yönetime sunulacak 5 maddelik özet brifinge dönüştür.",
    ]


def _attach_suggestions(response, suggestions: list[str]):
    if isinstance(response, JSONResponse):
        try:
            payload = json.loads(response.body.decode("utf-8"))
            if isinstance(payload, dict) and response.status_code == 200:
                payload["next_suggestions"] = suggestions
                return JSONResponse(payload, status_code=response.status_code, headers={"Cache-Control": "no-store"})
        except Exception:
            return response
    if isinstance(response, dict):
        return {**response, "next_suggestions": suggestions}
    return response


def guide(body, execute):
    action = body.get("action")
    goal = body.get("goal")
    if action == "plan":
        if not isinstance(goal, str) or not 1 <= len(goal.strip()) <= 1500:
            raise HTTPException(422, "INVALID_GOAL")
        goal = goal.strip()
        depth = str(body.get("depth", "fast")).strip().lower()
        if depth not in ("fast", "smart"):
            depth = "fast"
        raw_mode = body.get("mode", "ollama")
        mode = normalize_execution_mode(raw_mode)
        if mode is None or mode not in REAL_EXECUTION_MODES:
            mode = "ollama"
        follow_up_context = body.get("follow_up_context")
        if not isinstance(follow_up_context, str):
            follow_up_context = ""
        follow_up_context = follow_up_context.strip()[:800]

        team = _select_team(goal)
        if len(team) != 3:
            raise HTTPException(503, "TEAM_UNAVAILABLE")

        key = token_urlsafe(32)
        with _lock:
            for old, job in list(_proposals.items()):
                if job["expires"] <= monotonic() and job["state"] != "running":
                    del _proposals[old]
            if len(_proposals) >= 256:
                raise HTTPException(429, "PILOT_CAPACITY")
            _proposals[key] = dict(
                goal=goal,
                team=team,
                depth=depth,
                mode=mode,
                follow_up_context=follow_up_context,
                state="ready",
                stage=0,
                expires=monotonic() + 600,
            )
        return dict(
            key=key,
            team=team,
            goal=goal,
            depth=depth,
            mode=mode,
            suggestions=_build_next_suggestions(goal),
        )

    key = body.get("key")
    if not isinstance(key, str):
        raise HTTPException(422, "PROPOSAL_REQUIRED")
    with _lock:
        job = _proposals.get(key)
        if not job or job["expires"] <= monotonic():
            raise HTTPException(410, "EXPIRED")
        if action == "status":
            return dict(stage=job["stage"], state=job["state"])
        if action == "cancel" and job["state"] == "ready":
            del _proposals[key]
            return dict(state="cancelled")
        if (
            action != "approve"
            or job["state"] != "ready"
            or body.get("approved") is not True
            or goal != job["goal"]
            or body.get("team") != job["team"]
        ):
            raise HTTPException(409, "REVIEW_REQUIRED")
        job["state"] = "running"

    def update(stage):
        with _lock:
            job["stage"] = stage

    depth = job.get("depth", "fast")
    mode = job.get("mode", "ollama")
    ollama_hint = "qwen2.5-coder:7b" if depth == "smart" else "qwen2.5-coder:3b"
    model_name = default_model_for_mode(mode, ollama_hint)
    max_tokens = 384 if depth == "smart" else 256

    context_parts: list[str] = []
    if _is_self_improvement_query(goal):
        context_parts.append(_SYSTEM_CONTEXT)
    if job.get("follow_up_context"):
        context_parts.append(f"Önceki görev özeti: {job['follow_up_context']}")
    context_hint = " ".join(context_parts) if context_parts else None

    exec_body = dict(
        user_request=goal,
        mode=mode,
        model_name=model_name,
        max_output_tokens_per_stage=max_tokens,
    )
    if context_hint:
        exec_body["context_hint"] = context_hint

    try:
        response = execute(exec_body, tuple(job["team"]), update)
        return _attach_suggestions(response, _build_next_suggestions(goal))
    finally:
        with _lock:
            _proposals.pop(key, None)
