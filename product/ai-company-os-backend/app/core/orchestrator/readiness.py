"""Deterministic dependency readiness; no worker dispatch or authority."""
from app.core.orchestrator.engine import parse_plan
from app.core.agent_runtime.lifecycle import RunState

def ready_tasks(plan, states):
    tasks = parse_plan(plan)
    ids = {t.id for t in tasks}
    # The scheduler supplies a plain state map. Reject custom mappings before
    # iteration or lookup; validate and consume one detached observation.
    if type(states) is not dict or len(states) != len(ids):
        raise ValueError("TASK_STATE_SET_MISMATCH")
    snapshot = states.copy()
    if (any(type(k) is not str or type(v) is not RunState for k, v in snapshot.items())
            or set(snapshot) != ids):
        raise ValueError("TASK_STATE_SET_MISMATCH")
    return tuple(sorted(t.id for t in tasks
                        if t.role not in ("human-authority", "independent-verifier")
                        and snapshot[t.id] is RunState.QUEUED
                        and all(snapshot[d] is RunState.SUCCEEDED for d in t.depends_on)))
