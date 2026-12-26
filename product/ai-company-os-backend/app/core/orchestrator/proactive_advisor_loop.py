"""Proactive CEO Advisor Loop (Proposal-Only, H01 Decision Box Compatible).

Evaluates operational signals (budget utilization, pending approvals, errored agents,
backlog age) and emits structured proposals aligned with `learning_policy_proposals`.
Never auto-executes actions (`auto_execute=False`, `decision_owner='human-ceo-h01'`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import time
from typing import Any


@dataclass(frozen=True)
class AdvisorSignalSnapshot:
    tenant_id: str
    budget_used_ratio: float
    pending_approvals: int
    errored_agents: int
    stale_tasks_over_24h: int
    open_role_gaps: int = 0


@dataclass(frozen=True)
class AdvisorProposal:
    proposal_id: str
    category: str
    priority: str  # "HIGH" | "MEDIUM" | "LOW"
    title: str
    recommendation: str
    suggested_action: str
    created_at_epoch: int
    auto_execute: bool = field(default=False, init=False)
    decision_owner: str = field(default="human-ceo-h01", init=False)
    status: str = field(default="PROPOSED", init=False)


def _make_id(tenant_id: str, category: str, title: str) -> str:
    raw = f"{tenant_id}:{category}:{title}".encode("utf-8")
    return "prop-" + hashlib.sha256(raw).hexdigest()[:12]


class ProactiveAdvisorLoop:
    """Produces deterministic, reviewable executive proposals from live telemetry."""

    def __init__(self, *, budget_warn_ratio: float = 0.80, pending_warn_count: int = 5) -> None:
        self.budget_warn_ratio = budget_warn_ratio
        self.pending_warn_count = pending_warn_count

    def evaluate(self, snapshot: AdvisorSignalSnapshot) -> list[AdvisorProposal]:
        now = int(time.time())
        proposals: list[AdvisorProposal] = []

        if snapshot.budget_used_ratio >= self.budget_warn_ratio:
            pct = int(round(snapshot.budget_used_ratio * 100))
            proposals.append(
                AdvisorProposal(
                    proposal_id=_make_id(snapshot.tenant_id, "budget", f"pct-{pct}"),
                    category="budget",
                    priority="HIGH" if snapshot.budget_used_ratio >= 0.95 else "MEDIUM",
                    title=f"Bütçe kullanımı %{pct} seviyesinde",
                    recommendation="Düşük öncelikli görevleri yavaşlatıp kalan limiti kritik işlere ayırın.",
                    suggested_action="REVIEW_BUDGET_CAP",
                    created_at_epoch=now,
                )
            )

        if snapshot.errored_agents > 0:
            proposals.append(
                AdvisorProposal(
                    proposal_id=_make_id(snapshot.tenant_id, "reliability", f"err-{snapshot.errored_agents}"),
                    category="reliability",
                    priority="HIGH",
                    title=f"{snapshot.errored_agents} ajan hata/HOLD durumunda",
                    recommendation="Hata kayıtlarını inceleyip yeniden atama veya duraklatma kararı verin.",
                    suggested_action="INSPECT_ERRORED_AGENTS",
                    created_at_epoch=now,
                )
            )

        if snapshot.pending_approvals >= self.pending_warn_count:
            proposals.append(
                AdvisorProposal(
                    proposal_id=_make_id(snapshot.tenant_id, "governance", f"pending-{snapshot.pending_approvals}"),
                    category="governance",
                    priority="MEDIUM",
                    title=f"{snapshot.pending_approvals} karar H01 onayı bekliyor",
                    recommendation="Bekleyen işleri hızlandırmak için Karar Kutusu'nu gözden geçirin.",
                    suggested_action="OPEN_DECISION_BOX",
                    created_at_epoch=now,
                )
            )

        if snapshot.stale_tasks_over_24h > 0:
            proposals.append(
                AdvisorProposal(
                    proposal_id=_make_id(snapshot.tenant_id, "delivery", f"stale-{snapshot.stale_tasks_over_24h}"),
                    category="delivery",
                    priority="MEDIUM",
                    title=f"{snapshot.stale_tasks_over_24h} görev 24 saatten uzun süredir bekliyor",
                    recommendation="Darboğaz yaşayan departmana geçici destek veya kapsam sadeleştirme önerilir.",
                    suggested_action="REBALANCE_WORKLOAD",
                    created_at_epoch=now,
                )
            )

        if snapshot.open_role_gaps > 0:
            proposals.append(
                AdvisorProposal(
                    proposal_id=_make_id(snapshot.tenant_id, "staffing", f"gap-{snapshot.open_role_gaps}"),
                    category="staffing",
                    priority="LOW",
                    title=f"{snapshot.open_role_gaps} açık uzman rol ihtiyacı",
                    recommendation="267 kişilik katalogdan uygun rol önerisi oluşturup işe alım değerlendirin.",
                    suggested_action="RECOMMEND_CATALOG_ROLES",
                    created_at_epoch=now,
                )
            )

        return proposals

    def to_learning_policy_records(self, proposals: list[AdvisorProposal]) -> list[dict[str, Any]]:
        return [
            {
                "proposal_id": p.proposal_id,
                "category": p.category,
                "priority": p.priority,
                "title": p.title,
                "recommendation": p.recommendation,
                "suggested_action": p.suggested_action,
                "status": p.status,
                "auto_execute": p.auto_execute,
                "decision_owner": p.decision_owner,
                "created_at_epoch": p.created_at_epoch,
            }
            for p in proposals
        ]
