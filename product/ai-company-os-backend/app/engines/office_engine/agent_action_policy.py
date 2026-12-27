"""Faz 5 — Policy Engine & Cryptographic Evidence Verification for Authorized Agent Actions.

Fail-closed rules:
  1. Only explicit human principals may execute APPROVE / REJECT / RETRY:
       - APPROVE / REJECT require an H01 or CEO human approver (`human-h01-*` or `human-ceo-*`).
       - RETRY allows `human-h01-*`, `human-ceo-*`, or `human-operator-*`.
       - Autonomous agent principals (`agent-*`, `bot-*`) and empty actors are strictly DENIED (403).
  2. Strict operational state preconditions:
       - APPROVE: current state MUST be `APPROVAL_PENDING` -> transitions to `RUNNING`.
       - REJECT:  current state MUST be `APPROVAL_PENDING` -> transitions to `BLOCKED`.
       - RETRY:   current state MUST be `ERROR` or `BLOCKED` -> transitions to `RUNNING`.
       - Any other state (including `IDLE`) fails closed with 409 Conflict.
  3. Snapshot freshness & revision binding:
       - `expected_layout_revision` MUST match the authoritative `active_revision` (409 on stale revision).
  4. Cryptographic evidence verification:
       - `evidence_digest` MUST match `^sha256:[0-9a-f]{64}$` (422 otherwise).
       - `reason` MUST be at least 6 non-whitespace characters (422 otherwise).
       - Returns a deterministic `decision_evidence_digest` (`sha256:...`) binding actor, action,
         state transition, evidence digest, reason, and authoritative layout revision.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from app.engines.office_engine.multi_floor_graph import MultiFloorEngineError

ALLOWED_AGENT_ACTIONS = frozenset({"APPROVE", "REJECT", "RETRY"})
_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_H01_APPROVER_PREFIXES = ("human-h01-", "human-ceo-")
_RETRY_OPERATOR_PREFIXES = ("human-h01-", "human-ceo-", "human-operator-")


@dataclass(frozen=True)
class AgentActionPolicyVerdict:
    action: str
    prior_state: str
    next_state: str
    actor_principal_id: str
    evidence_digest: str
    decision_evidence_digest: str
    policy_rule_id: str


def is_valid_sha256_digest(value: object) -> bool:
    return isinstance(value, str) and bool(_SHA256_RE.match(value.strip()))


def compute_agent_evidence_digest(
    *,
    agent_instance_id: str,
    operational_state: str,
    layout_revision: str,
    last_workitem_id: str | None = None,
    active_run_id: str | None = None,
    last_decision_evidence_digest: str | None = None,
) -> str:
    canonical = json.dumps(
        {
            "active_run_id": active_run_id or "",
            "agent_instance_id": agent_instance_id,
            "last_decision_evidence_digest": last_decision_evidence_digest or "",
            "last_workitem_id": last_workitem_id or "",
            "layout_revision": layout_revision,
            "operational_state": (operational_state or "IDLE").strip().upper(),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(canonical).hexdigest()}"


def compute_decision_evidence_digest(
    *,
    agent_instance_id: str,
    action: str,
    actor_principal_id: str,
    prior_state: str,
    next_state: str,
    evidence_digest: str,
    reason: str,
    layout_revision: str,
) -> str:
    canonical = json.dumps(
        {
            "action": action,
            "actor_principal_id": actor_principal_id,
            "agent_instance_id": agent_instance_id,
            "evidence_digest": evidence_digest,
            "layout_revision": layout_revision,
            "next_state": next_state,
            "prior_state": prior_state,
            "reason": reason,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(canonical).hexdigest()}"


def evaluate_agent_action_policy(
    *,
    agent_instance_id: str,
    action: str,
    current_state: str,
    actor_principal_id: str,
    evidence_digest: str,
    reason: str,
    expected_layout_revision: str,
    active_layout_revision: str,
    expected_evidence_digest: str | None = None,
) -> AgentActionPolicyVerdict:
    act = (action or "").strip().upper()
    if act not in ALLOWED_AGENT_ACTIONS:
        raise MultiFloorEngineError("UNSUPPORTED_AGENT_ACTION", status_code=422, decision="REJECTED")

    actor = (actor_principal_id or "").strip()
    actor_lower = actor.lower()
    if not actor or actor_lower.startswith(("agent-", "bot-", "system-")):
        raise MultiFloorEngineError("HUMAN_PRINCIPAL_REQUIRED_DENY", status_code=403, decision="DENIED")

    if act in ("APPROVE", "REJECT"):
        if not actor_lower.startswith(_H01_APPROVER_PREFIXES):
            raise MultiFloorEngineError("H01_APPROVER_ROLE_REQUIRED_DENY", status_code=403, decision="DENIED")
    else:
        if not actor_lower.startswith(_RETRY_OPERATOR_PREFIXES):
            raise MultiFloorEngineError("OPERATOR_OR_H01_ROLE_REQUIRED_DENY", status_code=403, decision="DENIED")

    cleaned_reason = (reason or "").strip()
    if len(cleaned_reason) < 6 or len(cleaned_reason) > 500:
        raise MultiFloorEngineError("ACTION_REASON_REQUIRED_MIN_6_CHARS", status_code=422, decision="REJECTED")

    cleaned_digest = (evidence_digest or "").strip()
    if not is_valid_sha256_digest(cleaned_digest):
        raise MultiFloorEngineError("VALID_SHA256_EVIDENCE_DIGEST_REQUIRED", status_code=422, decision="REJECTED")

    if expected_evidence_digest and cleaned_digest != expected_evidence_digest:
        raise MultiFloorEngineError("EVIDENCE_DIGEST_MISMATCH_DENY", status_code=409, decision="DENIED")

    cleaned_rev = (expected_layout_revision or "").strip()
    if not cleaned_rev or cleaned_rev != active_layout_revision:
        raise MultiFloorEngineError("STALE_LAYOUT_REVISION_CONFLICT", status_code=409, decision="CONFLICT")

    prior = (current_state or "IDLE").strip().upper()
    if act == "APPROVE":
        if prior != "APPROVAL_PENDING":
            raise MultiFloorEngineError("AGENT_NOT_IN_APPROVAL_PENDING_STATE", status_code=409, decision="CONFLICT")
        next_state = "RUNNING"
        rule_id = "POLICY-FAZ5-H01-APPROVE"
    elif act == "REJECT":
        if prior != "APPROVAL_PENDING":
            raise MultiFloorEngineError("AGENT_NOT_IN_APPROVAL_PENDING_STATE", status_code=409, decision="CONFLICT")
        next_state = "BLOCKED"
        rule_id = "POLICY-FAZ5-H01-REJECT"
    else:
        if prior not in ("ERROR", "BLOCKED"):
            raise MultiFloorEngineError("AGENT_NOT_IN_RETRYABLE_STATE", status_code=409, decision="CONFLICT")
        next_state = "RUNNING"
        rule_id = "POLICY-FAZ5-OPERATOR-RETRY"

    decision_digest = compute_decision_evidence_digest(
        agent_instance_id=agent_instance_id,
        action=act,
        actor_principal_id=actor,
        prior_state=prior,
        next_state=next_state,
        evidence_digest=cleaned_digest,
        reason=cleaned_reason,
        layout_revision=active_layout_revision,
    )

    return AgentActionPolicyVerdict(
        action=act,
        prior_state=prior,
        next_state=next_state,
        actor_principal_id=actor,
        evidence_digest=cleaned_digest,
        decision_evidence_digest=decision_digest,
        policy_rule_id=rule_id,
    )
