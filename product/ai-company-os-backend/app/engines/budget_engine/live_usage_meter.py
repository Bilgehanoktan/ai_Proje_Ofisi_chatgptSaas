"""Live Token & Micro-USD Usage Meter with Fail-Closed Hard Cap.

Tracks real LLM/tool consumption per tenant and department so FinanceStudio can
display verified usage alongside hard-stop budget enforcement.
"""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any


class BudgetLimitError(ValueError):
    def __init__(self, code: str, decision: str = "DENY") -> None:
        super().__init__(code)
        self.code = code
        self.decision = decision


@dataclass(frozen=True)
class UsageEvent:
    tenant_id: str
    department: str
    agent_id: str
    model_name: str
    input_tokens: int
    output_tokens: int
    micro_usd: int
    recorded_at_epoch: int


class LiveUsageMeter:
    """In-memory deterministic budget meter with hard cap and FinanceStudio snapshot."""

    def __init__(self, *, tenant_id: str, hard_cap_micro_usd: int) -> None:
        if not tenant_id:
            raise BudgetLimitError("BUDGET_TENANT_INVALID")
        if type(hard_cap_micro_usd) is not int or hard_cap_micro_usd < 0:
            raise BudgetLimitError("BUDGET_CAP_INVALID")
        self.tenant_id = tenant_id
        self.hard_cap_micro_usd = hard_cap_micro_usd
        self._events: list[UsageEvent] = []
        self._spent_micro_usd = 0
        self._by_department: dict[str, int] = {}

    @property
    def spent_micro_usd(self) -> int:
        return self._spent_micro_usd

    @property
    def remaining_micro_usd(self) -> int:
        return max(0, self.hard_cap_micro_usd - self._spent_micro_usd)

    @property
    def used_ratio(self) -> float:
        if self.hard_cap_micro_usd == 0:
            return 1.0 if self._spent_micro_usd > 0 else 0.0
        return min(1.0, self._spent_micro_usd / self.hard_cap_micro_usd)

    def record_usage(
        self,
        *,
        department: str,
        agent_id: str,
        model_name: str,
        input_tokens: int,
        output_tokens: int,
        micro_usd: int,
    ) -> UsageEvent:
        if any(type(v) is not int or v < 0 for v in (input_tokens, output_tokens, micro_usd)):
            raise BudgetLimitError("BUDGET_USAGE_VALUE_INVALID")
        if self._spent_micro_usd + micro_usd > self.hard_cap_micro_usd:
            raise BudgetLimitError("BUDGET_LIMIT_REACHED", decision="HOLD")
        dept = department.strip().lower() or "unknown"
        ev = UsageEvent(
            tenant_id=self.tenant_id,
            department=dept,
            agent_id=agent_id,
            model_name=model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            micro_usd=micro_usd,
            recorded_at_epoch=int(time.time()),
        )
        self._events.append(ev)
        self._spent_micro_usd += micro_usd
        self._by_department[dept] = self._by_department.get(dept, 0) + micro_usd
        return ev

    def finance_snapshot(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "hard_cap_micro_usd": self.hard_cap_micro_usd,
            "spent_micro_usd": self._spent_micro_usd,
            "remaining_micro_usd": self.remaining_micro_usd,
            "used_ratio": round(self.used_ratio, 4),
            "event_count": len(self._events),
            "by_department_micro_usd": dict(self._by_department),
        }
