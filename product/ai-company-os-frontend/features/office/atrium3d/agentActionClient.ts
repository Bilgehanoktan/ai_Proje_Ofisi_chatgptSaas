export type AuthorizedAgentActionType = 'approve' | 'reject' | 'retry';

export type AuthorizedAgentActionInput = {
  agentInstanceId: string;
  action: AuthorizedAgentActionType;
  actorPrincipalId: string;
  evidenceDigest: string;
  reason: string;
  expectedLayoutRevision: string;
  isSyntheticPreview: boolean;
};

export type AuthorizedAgentActionPayload = {
  actor_principal_id: string;
  evidence_digest: string;
  reason: string;
  expected_layout_revision: string;
};

export type AuthorizedAgentActionResult = {
  ok: boolean;
  status: number;
  outcome: string;
  reason?: string;
  priorState?: string;
  nextState?: string;
  policyRuleId?: string;
  decisionEvidenceDigest?: string;
};

const SHA256_RE = /^sha256:[0-9a-f]{64}$/;
const H01_PREFIXES = ['human-h01-', 'human-ceo-'];
const RETRY_PREFIXES = ['human-h01-', 'human-ceo-', 'human-operator-'];

export function isValidSha256EvidenceDigest(value: string | undefined | null): boolean {
  if (typeof value !== 'string') return false;
  return SHA256_RE.test(value.trim());
}

/**
 * Computes a deterministic client-side SHA-256 evidence digest via WebCrypto when available
 * (or fails closed if crypto.subtle is unavailable).
 */
export async function computeSha256EvidenceDigest(rawEvidence: string): Promise<string> {
  if (typeof crypto === 'undefined' || !crypto.subtle) {
    throw new Error('WEBCRYPTO_SUBTLE_UNAVAILABLE');
  }
  const bytes = new TextEncoder().encode(rawEvidence);
  const hashBuf = await crypto.subtle.digest('SHA-256', bytes);
  const hex = Array.from(new Uint8Array(hashBuf))
    .map(b => b.toString(16).padStart(2, '0'))
    .join('');
  return `sha256:${hex}`;
}

export function validateAgentActionInput(
  input: AuthorizedAgentActionInput
): {valid: true; payload: AuthorizedAgentActionPayload} | {valid: false; reason: string} {
  if (input.isSyntheticPreview) {
    return {valid: false, reason: 'SYNTHETIC_PREVIEW_MUTATION_FORBIDDEN'};
  }
  if (!input.agentInstanceId.trim()) {
    return {valid: false, reason: 'AGENT_ID_REQUIRED'};
  }
  const actor = input.actorPrincipalId.trim();
  const actorLower = actor.toLowerCase();
  if (!actor || actorLower.startsWith('agent-') || actorLower.startsWith('bot-')) {
    return {valid: false, reason: 'HUMAN_PRINCIPAL_REQUIRED_DENY'};
  }
  if (input.action === 'approve' || input.action === 'reject') {
    if (!H01_PREFIXES.some(p => actorLower.startsWith(p))) {
      return {valid: false, reason: 'H01_APPROVER_ROLE_REQUIRED_DENY'};
    }
  } else if (!RETRY_PREFIXES.some(p => actorLower.startsWith(p))) {
    return {valid: false, reason: 'OPERATOR_OR_H01_ROLE_REQUIRED_DENY'};
  }
  const reason = input.reason.trim();
  if (reason.length < 6) {
    return {valid: false, reason: 'ACTION_REASON_REQUIRED_MIN_6_CHARS'};
  }
  const digest = input.evidenceDigest.trim();
  if (!isValidSha256EvidenceDigest(digest)) {
    return {valid: false, reason: 'VALID_SHA256_EVIDENCE_DIGEST_REQUIRED'};
  }
  const rev = input.expectedLayoutRevision.trim();
  if (!rev) {
    return {valid: false, reason: 'EXPECTED_LAYOUT_REVISION_REQUIRED'};
  }
  return {
    valid: true,
    payload: {
      actor_principal_id: actor,
      evidence_digest: digest,
      reason,
      expected_layout_revision: rev,
    },
  };
}

/**
 * Faz 5 — Executes an authorized agent action (approve / reject / retry) against
 * `/api/office/agents/{id}/{action}`. Strictly fails closed in synthetic preview mode
 * without ever calling fetch().
 */
export async function executeAuthorizedAgentAction(
  input: AuthorizedAgentActionInput
): Promise<AuthorizedAgentActionResult> {
  const checked = validateAgentActionInput(input);
  if (!checked.valid) {
    return {
      ok: false,
      status: 403,
      outcome: 'DENIED',
      reason: checked.reason,
    };
  }

  const endpoint = `/api/office/agents/${encodeURIComponent(input.agentInstanceId.trim())}/${input.action}`;
  const res = await fetch(endpoint, {
    method: 'POST',
    cache: 'no-store',
    headers: {'Content-Type': 'application/json', Accept: 'application/json'},
    body: JSON.stringify(checked.payload),
  });

  const raw: unknown = await res.json().catch(() => null);
  const data = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>;
  if (res.status === 200) {
    const prior = input.action === 'retry' ? ['BLOCKED','ERROR'] : ['APPROVAL_PENDING'];
    if (data.outcome !== 'ALLOWED' || data.policy_verdict !== 'ALLOW' ||
        data.agent_instance_id !== input.agentInstanceId.trim() || data.action !== input.action.toUpperCase() ||
        data.actor_principal_id !== checked.payload.actor_principal_id ||
        data.evidence_digest !== checked.payload.evidence_digest ||
        data.layout_revision !== checked.payload.expected_layout_revision ||
        !prior.includes(String(data.prior_state)) || data.next_state !== (input.action === 'reject' ? 'BLOCKED' : 'RUNNING') ||
        typeof data.policy_rule_id !== 'string' || !data.policy_rule_id.trim() ||
        typeof data.decision_evidence_digest !== 'string' || !isValidSha256EvidenceDigest(data.decision_evidence_digest)) {
      return {ok:false,status:200,outcome:'UNKNOWN',reason:'ACTION_RESPONSE_UNCONFIRMED'};
    }
    return {
      ok: true,
      status: 200,
      outcome: data.outcome,
      priorState: typeof data.prior_state === 'string' ? data.prior_state : undefined,
      nextState: typeof data.next_state === 'string' ? data.next_state : undefined,
      policyRuleId: typeof data.policy_rule_id === 'string' ? data.policy_rule_id : undefined,
      decisionEvidenceDigest:
        typeof data.decision_evidence_digest === 'string' ? data.decision_evidence_digest : undefined,
    };
  }
  return {
    ok: false,
    status: res.status,
    outcome: String(data.outcome ?? 'DENIED'),
    reason: String(data.reason ?? `HTTP_${res.status}`),
  };
}
