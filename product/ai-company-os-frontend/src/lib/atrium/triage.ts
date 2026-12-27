/**
 * Action-first triage sorting, RES-01 visual status labeling, and tab-title
 * badge formatting for AI Company OS Atrium (PR-3).
 *
 * Governance invariants:
 * - RES-01: Visual "finished" state NEVER implies Kernel ACCEPTED unless
 *   `kernel_accepted === true`.
 */

export type TriageBucket = "needs_you" | "working" | "finished";

export interface AtriumAgentState {
  agent_id: string;
  display_name?: string;
  role?: string;
  status: string;
  triage_bucket?: TriageBucket;
  no_progress?: boolean;
  no_progress_reason?: string | null;
  idle_seconds?: number;
  kernel_accepted?: boolean;
  task_summary?: string | null;
  floor_id?: string;
}

export interface AtriumTriageCounts {
  needsYou: number;
  stalled: number;
  working: number;
  finished: number;
  total: number;
}

const BUCKET_RANK: Record<TriageBucket, number> = {
  needs_you: 0,
  working: 1,
  finished: 2,
};

const NEEDS_YOU_STATUSES = new Set([
  "needs_you",
  "waiting_approval",
  "blocked",
  "approval_required",
  "error",
  "hold",
]);

const FINISHED_STATUSES = new Set([
  "finished",
  "done",
  "completed",
  "accepted",
  "idle",
]);

export function resolveTriageBucket(agent: AtriumAgentState): TriageBucket {
  if (
    agent.triage_bucket === "needs_you" ||
    agent.triage_bucket === "working" ||
    agent.triage_bucket === "finished"
  ) {
    return agent.triage_bucket;
  }

  const normalized = (agent.status || "").trim().toLowerCase();
  if (agent.no_progress || NEEDS_YOU_STATUSES.has(normalized)) {
    return "needs_you";
  }
  if (FINISHED_STATUSES.has(normalized)) {
    return "finished";
  }
  return "working";
}

/**
 * Sort agents strictly in action-first order:
 * 1. Needs you -> Working -> Finished
 * 2. Within same bucket, NO_PROGRESS stalled agents first
 * 3. Higher idle_seconds first
 * 4. Stable agent_id tie-breaker
 */
export function sortAgentsActionFirst<T extends AtriumAgentState>(
  agents: readonly T[]
): T[] {
  return [...agents].sort((a, b) => {
    const rankDiff =
      BUCKET_RANK[resolveTriageBucket(a)] - BUCKET_RANK[resolveTriageBucket(b)];
    if (rankDiff !== 0) return rankDiff;

    const stallDiff = Number(Boolean(b.no_progress)) - Number(Boolean(a.no_progress));
    if (stallDiff !== 0) return stallDiff;

    const idleDiff = (b.idle_seconds ?? 0) - (a.idle_seconds ?? 0);
    if (idleDiff !== 0) return idleDiff;

    return (a.agent_id || "").localeCompare(b.agent_id || "");
  });
}

export function computeTriageCounts(
  agents: readonly AtriumAgentState[]
): AtriumTriageCounts {
  let needsYou = 0;
  let stalled = 0;
  let working = 0;
  let finished = 0;

  for (const agent of agents) {
    const bucket = resolveTriageBucket(agent);
    if (bucket === "needs_you") needsYou += 1;
    else if (bucket === "working") working += 1;
    else finished += 1;

    if (agent.no_progress) stalled += 1;
  }

  return {
    needsYou,
    stalled,
    working,
    finished,
    total: agents.length,
  };
}

/**
 * RES-01 compliant status label: visual completion never masks pending Kernel acceptance.
 */
export function getVisualStatusLabel(agent: AtriumAgentState): string {
  if (agent.no_progress) {
    return "Duraksadı (NO_PROGRESS)";
  }
  const bucket = resolveTriageBucket(agent);
  if (bucket === "needs_you") {
    return "Onay / Müdahale Bekliyor";
  }
  if (bucket === "working") {
    return "Çalışıyor";
  }
  return agent.kernel_accepted
    ? "Onaylandı (ACCEPTED)"
    : "Görsel Tamamlandı (Kernel Onayı Bekliyor)";
}

/**
 * Format browser tab title with compact action-first alert badge.
 */
export function formatAtriumTabTitle(
  baseTitle: string,
  counts: AtriumTriageCounts,
  redacted = false
): string {
  const privacyTag = redacted ? "[GİZLİ] " : "";
  if (counts.needsYou > 0) {
    return `(${counts.needsYou}!) ${privacyTag}${baseTitle}`;
  }
  if (counts.stalled > 0) {
    return `(${counts.stalled}⚠) ${privacyTag}${baseTitle}`;
  }
  return `${privacyTag}${baseTitle}`;
}
