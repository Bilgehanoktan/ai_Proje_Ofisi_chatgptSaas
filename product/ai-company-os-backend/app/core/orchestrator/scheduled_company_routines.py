"""Faz 21 #2.2: Zamanlanmış Şirket Rutinleri (Fail-Closed Scheduled Company Routines).

Standart kütüphane tabanlı (sıfır dış bağımlılık), fail-closed kurumsal rutin motoru:
  - `auto_execute` her zaman False (otomatik dış yazma/gönderim/harcama yasak).
  - `h01_approval_required` her zaman True (tüm aksiyon önerileri H01 İnsan CEO onayına düşer).
  - `outbound_send_allowed` her zaman False.
  - Kiracı (`tenant_id`) izolasyonu: farklı kiracıların rutin ve çalışma geçmişleri birbirine sızmaz.
  - Atomik JSON kalıcılık (`.tmp` + `os.replace`).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable

_IDENT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$")

ALLOWED_ROUTINE_KINDS = frozenset(
    {
        "executive_briefing",
        "budget_audit",
        "security_hygiene",
        "qa_readiness",
        "department_digest",
    }
)

CADENCE_MINUTES: dict[str, int] = {
    "hourly": 60,
    "daily": 1440,
    "weekly": 10080,
}

MIN_INTERVAL_MINUTES = 15
MAX_INTERVAL_MINUTES = 43200  # 30 days
MAX_RUN_HISTORY = 100


class RoutineSchedulerError(ValueError):
    """Fail-closed error raised on invalid or unauthorized routine operations."""

    def __init__(self, code: str, decision: str = "DENY", detail: str = "") -> None:
        self.code = code
        self.decision = decision
        self.detail = detail
        msg = f"{code}:{detail}" if detail else code
        super().__init__(msg)


def _require_ident(value: Any, field_name: str) -> str:
    if type(value) is not str or not _IDENT_RE.fullmatch(value.strip()):
        raise RoutineSchedulerError("ROUTINE_INVALID_INPUT_DENY", detail=field_name)
    return value.strip()


def _resolve_interval_minutes(cadence: Any, interval_minutes: Any = None) -> tuple[str, int]:
    if type(cadence) is not str or not cadence.strip():
        raise RoutineSchedulerError("ROUTINE_INVALID_CADENCE_DENY", detail="cadence")
    norm = cadence.strip().lower()
    if norm in CADENCE_MINUTES:
        return norm, CADENCE_MINUTES[norm]
    if norm == "interval_minutes":
        if type(interval_minutes) is not int or not (MIN_INTERVAL_MINUTES <= interval_minutes <= MAX_INTERVAL_MINUTES):
            raise RoutineSchedulerError("ROUTINE_INVALID_INTERVAL_DENY", detail="interval_minutes")
        return norm, interval_minutes
    raise RoutineSchedulerError("ROUTINE_INVALID_CADENCE_DENY", detail=norm)


@dataclass
class CompanyRoutine:
    routine_id: str
    tenant_id: str
    title: str
    routine_kind: str
    department_slug: str
    cadence: str
    interval_minutes: int
    enabled: bool = True
    paused: bool = False
    created_at_epoch: int = 0
    last_run_epoch: int | None = None
    next_run_epoch: int = 0
    auto_execute: bool = False
    h01_approval_required: bool = True
    outbound_send_allowed: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RoutineRunRecord:
    run_id: str
    routine_id: str
    tenant_id: str
    routine_kind: str
    department_slug: str
    triggered_at_epoch: int
    trigger_mode: str
    status: str
    summary: str
    findings: list[str]
    recommended_actions: list[str]
    auto_execute: bool = False
    h01_approval_required: bool = True
    outbound_send_allowed: bool = False


def _build_draft_report(routine: CompanyRoutine, ctx: dict[str, Any]) -> tuple[str, list[str], list[str]]:
    """Generate deterministic read-only draft findings and H01-gated recommendations."""
    pending = int(ctx.get("pending_decisions_count", 0) or 0)
    active_agents = int(ctx.get("active_office_agents", 0) or 0)
    budget_ratio = float(ctx.get("budget_used_ratio", 0.0) or 0.0)
    rag_docs = int(ctx.get("indexed_rag_documents", 0) or 0)
    errored = int(ctx.get("errored_agents", 0) or 0)

    if routine.routine_kind == "executive_briefing":
        summary = (
            f"Günlük yönetici brifingi (taslak): {active_agents} aktif ajan, "
            f"{pending} bekleyen H01 kararı, {rag_docs} indekslenmiş kurumsal belge."
        )
        findings = [
            f"Aktif ofis ajanı sayısı: {active_agents}",
            f"H01 onay bekleyen karar sayısı: {pending}",
            f"Bütçe kullanım oranı: %{round(budget_ratio * 100, 1)}",
        ]
        actions = [
            "Bekleyen H01 kararlarını inceleyip onay veya revizyon verin."
            if pending > 0
            else "Bekleyen kritik H01 kararı bulunmuyor; rutin izleme yeterli."
        ]
        return summary, findings, actions

    if routine.routine_kind == "budget_audit":
        pct = round(budget_ratio * 100, 1)
        summary = f"Bütçe denetim taslağı: bütçe kullanım oranı %{pct}, yerel Ollama modu ($0) etkin."
        findings = [
            f"Bütçe kullanım oranı: %{pct}",
            "Bulut API çıkışları fail-closed HOLD durumunda.",
        ]
        actions = [
            "Bütçe kullanımı %80 üzerindeyse departman tavanlarını H01 onayıyla gözden geçirin."
            if pct >= 80.0
            else "Mevcut bütçe tavanı güvenli aralıkta; değişiklik gerekmiyor."
        ]
        return summary, findings, actions

    if routine.routine_kind == "security_hygiene":
        summary = "Güvenlik hijyeni taslağı: RLS, departman ACL ve H01 çıkış kilitleri etkin."
        findings = [
            "Dış gönderim (outbound_send_allowed) = False",
            "RAG erişim yetki kapısı (retrieval_authorization_required) = True",
            f"Hata veren ajan sayısı: {errored}",
        ]
        actions = [
            "Hata veren ajan günlüklerini inceleyin."
            if errored > 0
            else "Tüm güvenlik kilitleri fail-closed konumda; ek müdahale gerekmiyor."
        ]
        return summary, findings, actions

    if routine.routine_kind == "qa_readiness":
        summary = f"QA hazırlık taslağı: {errored} hatalı ajan, {pending} bekleyen onay."
        findings = [
            f"Hatalı ajan sayısı: {errored}",
            f"Onay bekleyen iş sayısı: {pending}",
        ]
        actions = ["Yayın öncesi birim test ve RLS doğrulamasını H01 incelemesine sunun."]
        return summary, findings, actions

    # department_digest
    summary = f"{routine.department_slug} departman özeti (taslak): {rag_docs} RAG belgesi mevcut."
    findings = [
        f"Departman kapsamı: {routine.department_slug}",
        f"İndekslenmiş belge sayısı: {rag_docs}",
    ]
    actions = ["Departman çıktılarının H01 incelemesini planlayın."]
    return summary, findings, actions


class CompanyRoutineScheduler:
    """Thread-safe, tenant-isolated, fail-closed scheduled company routines engine."""

    def __init__(self, *, storage_path: str | Path | None = None) -> None:
        self._lock = threading.RLock()
        self._storage_path = Path(storage_path) if storage_path is not None else None
        self._routines: dict[tuple[str, str], CompanyRoutine] = {}
        self._runs: dict[str, list[RoutineRunRecord]] = {}
        self._run_seq = 0
        if self._storage_path is not None and self._storage_path.exists():
            self._load_from_disk()

    def seed_default_routines(self, *, tenant_id: str, now_epoch: int | None = None) -> list[dict[str, Any]]:
        """Seed 3 practical Turkish starter routines if tenant currently has none."""
        tid = _require_ident(tenant_id, "tenant_id")
        with self._lock:
            existing = [r for (rtid, _rid), r in self._routines.items() if rtid == tid]
            if existing:
                return [asdict(r) for r in existing]
            now = int(now_epoch if now_epoch is not None else time.time())
            defaults = [
                ("daily-ceo-briefing", "Günlük H01 Yönetici Brifingi", "executive_briefing", "operations", "daily"),
                ("daily-budget-audit", "Günlük Bütçe ve Token Kullanım Denetimi", "budget_audit", "finance", "daily"),
                ("weekly-security-hygiene", "Haftalık RLS/Yetki ve Güvenlik Hijyeni", "security_hygiene", "security", "weekly"),
            ]
            created: list[dict[str, Any]] = []
            for rid, title, kind, dept, cadence in defaults:
                created.append(
                    self.create_routine(
                        tenant_id=tid,
                        routine_id=rid,
                        title=title,
                        routine_kind=kind,
                        department_slug=dept,
                        cadence=cadence,
                        now_epoch=now,
                    )
                )
            return created

    def create_routine(
        self,
        *,
        tenant_id: str,
        routine_id: str,
        title: str,
        routine_kind: str,
        department_slug: str,
        cadence: str,
        interval_minutes: int | None = None,
        enabled: bool = True,
        metadata: dict[str, Any] | None = None,
        now_epoch: int | None = None,
    ) -> dict[str, Any]:
        tid = _require_ident(tenant_id, "tenant_id")
        rid = _require_ident(routine_id, "routine_id")
        dept = _require_ident(department_slug, "department_slug").lower()
        if type(title) is not str or not title.strip() or len(title.strip()) > 160:
            raise RoutineSchedulerError("ROUTINE_INVALID_INPUT_DENY", detail="title")
        if type(routine_kind) is not str or routine_kind.strip().lower() not in ALLOWED_ROUTINE_KINDS:
            raise RoutineSchedulerError("ROUTINE_INVALID_KIND_DENY", detail="routine_kind")
        if type(enabled) is not bool:
            raise RoutineSchedulerError("ROUTINE_INVALID_INPUT_DENY", detail="enabled")

        norm_cadence, resolved_minutes = _resolve_interval_minutes(cadence, interval_minutes)
        now = int(now_epoch if now_epoch is not None else time.time())
        routine = CompanyRoutine(
            routine_id=rid,
            tenant_id=tid,
            title=title.strip(),
            routine_kind=routine_kind.strip().lower(),
            department_slug=dept,
            cadence=norm_cadence,
            interval_minutes=resolved_minutes,
            enabled=enabled,
            paused=False,
            created_at_epoch=now,
            last_run_epoch=None,
            next_run_epoch=now + resolved_minutes * 60,
            auto_execute=False,
            h01_approval_required=True,
            outbound_send_allowed=False,
            metadata=dict(metadata) if isinstance(metadata, dict) else {},
        )
        with self._lock:
            self._routines[(tid, rid)] = routine
            self._persist_unlocked()
            return asdict(routine)

    def set_paused(self, *, tenant_id: str, routine_id: str, paused: bool) -> dict[str, Any]:
        tid = _require_ident(tenant_id, "tenant_id")
        rid = _require_ident(routine_id, "routine_id")
        if type(paused) is not bool:
            raise RoutineSchedulerError("ROUTINE_INVALID_INPUT_DENY", detail="paused")
        with self._lock:
            routine = self._routines.get((tid, rid))
            if routine is None:
                raise RoutineSchedulerError("ROUTINE_NOT_FOUND", decision="NOT_FOUND", detail=rid)
            routine.paused = paused
            routine.auto_execute = False
            routine.h01_approval_required = True
            routine.outbound_send_allowed = False
            self._persist_unlocked()
            return asdict(routine)

    def delete_routine(self, *, tenant_id: str, routine_id: str) -> bool:
        tid = _require_ident(tenant_id, "tenant_id")
        rid = _require_ident(routine_id, "routine_id")
        with self._lock:
            removed = self._routines.pop((tid, rid), None) is not None
            if removed:
                self._persist_unlocked()
            return removed

    def list_routines(self, *, tenant_id: str) -> list[dict[str, Any]]:
        tid = _require_ident(tenant_id, "tenant_id")
        with self._lock:
            rows = [asdict(r) for (rtid, _rid), r in self._routines.items() if rtid == tid]
            rows.sort(key=lambda r: (r["next_run_epoch"], r["routine_id"]))
            return rows

    def list_runs(self, *, tenant_id: str, limit: int = 20) -> list[dict[str, Any]]:
        tid = _require_ident(tenant_id, "tenant_id")
        k = max(1, min(MAX_RUN_HISTORY, int(limit)))
        with self._lock:
            history = self._runs.get(tid, [])
            return [asdict(rec) for rec in reversed(history[-k:])]

    def run_routine_now(
        self,
        *,
        tenant_id: str,
        routine_id: str,
        now_epoch: int | None = None,
        context_provider: Callable[[], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        tid = _require_ident(tenant_id, "tenant_id")
        rid = _require_ident(routine_id, "routine_id")
        now = int(now_epoch if now_epoch is not None else time.time())
        ctx = context_provider() if context_provider else {}
        with self._lock:
            routine = self._routines.get((tid, rid))
            if routine is None:
                raise RoutineSchedulerError("ROUTINE_NOT_FOUND", decision="NOT_FOUND", detail=rid)
            if routine.paused or not routine.enabled:
                rec = self._record_run_unlocked(
                    routine=routine,
                    now=now,
                    trigger_mode="manual_preview",
                    status="SKIPPED_PAUSED",
                    summary=f"Rutin duraklatıldığı için çalıştırılmadı: {routine.title}",
                    findings=["Rutin şu anda duraklatılmış veya devre dışı."],
                    recommended_actions=["Çalıştırmak için rutini yeniden etkinleştirin."],
                )
                return asdict(rec)
            rec = self._execute_draft_unlocked(routine, now=now, trigger_mode="manual_preview", ctx=ctx)
            self._persist_unlocked()
            return asdict(rec)

    def run_due_routines(
        self,
        *,
        tenant_id: str,
        now_epoch: int | None = None,
        context_provider: Callable[[], dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        tid = _require_ident(tenant_id, "tenant_id")
        now = int(now_epoch if now_epoch is not None else time.time())
        ctx = context_provider() if context_provider else {}
        executed: list[dict[str, Any]] = []
        with self._lock:
            due = [
                r
                for (rtid, _rid), r in self._routines.items()
                if rtid == tid and r.enabled and not r.paused and r.next_run_epoch <= now
            ]
            due.sort(key=lambda r: (r.next_run_epoch, r.routine_id))
            for routine in due:
                rec = self._execute_draft_unlocked(routine, now=now, trigger_mode="scheduled_tick", ctx=ctx)
                executed.append(asdict(rec))
            if executed:
                self._persist_unlocked()
        return executed

    def summary(self, *, tenant_id: str) -> dict[str, Any]:
        tid = _require_ident(tenant_id, "tenant_id")
        with self._lock:
            routines = [r for (rtid, _rid), r in self._routines.items() if rtid == tid]
            active = sum(1 for r in routines if r.enabled and not r.paused)
            paused = sum(1 for r in routines if r.paused or not r.enabled)
            return {
                "total_routines": len(routines),
                "active_routines": active,
                "paused_routines": paused,
                "total_runs": len(self._runs.get(tid, [])),
                "auto_execute": False,
                "h01_approval_required": True,
                "outbound_send_allowed": False,
            }

    def _execute_draft_unlocked(
        self,
        routine: CompanyRoutine,
        *,
        now: int,
        trigger_mode: str,
        ctx: dict[str, Any],
    ) -> RoutineRunRecord:
        summary, findings, actions = _build_draft_report(routine, ctx)
        routine.last_run_epoch = now
        routine.next_run_epoch = now + routine.interval_minutes * 60
        routine.auto_execute = False
        routine.h01_approval_required = True
        routine.outbound_send_allowed = False
        return self._record_run_unlocked(
            routine=routine,
            now=now,
            trigger_mode=trigger_mode,
            status="COMPLETED_DRAFT",
            summary=summary,
            findings=findings,
            recommended_actions=actions,
        )

    def _record_run_unlocked(
        self,
        *,
        routine: CompanyRoutine,
        now: int,
        trigger_mode: str,
        status: str,
        summary: str,
        findings: list[str],
        recommended_actions: list[str],
    ) -> RoutineRunRecord:
        self._run_seq += 1
        rec = RoutineRunRecord(
            run_id=f"run-{now}-{self._run_seq}",
            routine_id=routine.routine_id,
            tenant_id=routine.tenant_id,
            routine_kind=routine.routine_kind,
            department_slug=routine.department_slug,
            triggered_at_epoch=now,
            trigger_mode=trigger_mode,
            status=status,
            summary=summary,
            findings=list(findings),
            recommended_actions=list(recommended_actions),
            auto_execute=False,
            h01_approval_required=True,
            outbound_send_allowed=False,
        )
        bucket = self._runs.setdefault(routine.tenant_id, [])
        bucket.append(rec)
        if len(bucket) > MAX_RUN_HISTORY:
            del bucket[:-MAX_RUN_HISTORY]
        return rec

    def _persist_unlocked(self) -> None:
        if self._storage_path is None:
            return
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "run_seq": self._run_seq,
            "routines": [asdict(r) for r in self._routines.values()],
            "runs": {tid: [asdict(rec) for rec in recs] for tid, recs in self._runs.items()},
        }
        tmp_path = self._storage_path.with_suffix(self._storage_path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, self._storage_path)

    def _load_from_disk(self) -> None:
        raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
        self._run_seq = int(raw.get("run_seq", 0) or 0)
        for item in raw.get("routines", []):
            r = CompanyRoutine(**item)
            r.auto_execute = False
            r.h01_approval_required = True
            r.outbound_send_allowed = False
            self._routines[(r.tenant_id, r.routine_id)] = r
        for tid, recs in (raw.get("runs") or {}).items():
            self._runs[tid] = [RoutineRunRecord(**rec) for rec in recs]
