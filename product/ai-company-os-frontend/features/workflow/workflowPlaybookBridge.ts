export type DraftTaskLike = {
  id: string;
  label: string;
  role?: string;
};

export type DraftEdgeLike = {
  from: string;
  to: string;
};

export type PlaybookStepPayload = {
  step_id: string;
  title: string;
  kind: 'rag_lookup' | 'python_calc' | 'draft_memo' | 'h01_approval_gate';
  department_slug: string;
  config: Record<string, unknown>;
};

export type WorkflowPlaybookPayload = {
  playbook_id: string;
  title: string;
  department_slug: string;
  description: string;
  steps: PlaybookStepPayload[];
};

const MAX_STEPS = 20;

function sanitizeIdent(raw: string, fallback: string): string {
  const cleaned = raw
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replaceAll('ı', 'i')
    .replaceAll('İ', 'i')
    .toLowerCase()
    .replace(/[^a-z0-9_.:-]+/g, '-')
    .replace(/^[^a-z0-9]+|[-]+$/g, '')
    .slice(0, 96);
  return cleaned || fallback;
}

function stepKindForRole(role: string | undefined): PlaybookStepPayload['kind'] {
  const r = (role ?? '').trim().toLowerCase();
  if (r === 'human-authority' || r === 'human_authority' || r === 'ceo' || r === 'h01') {
    return 'h01_approval_gate';
  }
  if (r === 'research' || r === 'researcher') {
    return 'rag_lookup';
  }
  return 'draft_memo';
}

/**
 * Converts a validated Workflow Studio DAG draft into a PlaybookRegistry-compatible
 * payload for `POST /api/ceo/operations/playbooks` (`auto_execute=False`, H01 gate preserved).
 */
export function buildPlaybookPayloadFromDraft(input: {
  title: string;
  departmentSlug: string;
  tasks: readonly DraftTaskLike[];
  waves: readonly (readonly string[])[];
  baseEdges: readonly DraftEdgeLike[];
  draftEdges: readonly DraftEdgeLike[];
}): WorkflowPlaybookPayload {
  const title = input.title.trim().slice(0, 160) || 'Workflow Studio DAG Akışı';
  const department_slug = sanitizeIdent(input.departmentSlug, 'operations');
  const taskById = new Map(input.tasks.map(t => [t.id, t]));
  const allEdges = [...input.baseEdges, ...input.draftEdges];
  const depsByTask = new Map<string, string[]>();
  for (const edge of allEdges) {
    const list = depsByTask.get(edge.to) ?? [];
    if (!list.includes(edge.from)) list.push(edge.from);
    depsByTask.set(edge.to, list);
  }

  const steps: PlaybookStepPayload[] = [];
  const seenIds = new Set<string>();
  let order = 0;

  for (let wIdx = 0; wIdx < input.waves.length; wIdx += 1) {
    for (const taskId of input.waves[wIdx]) {
      if (steps.length >= MAX_STEPS) break;
      const task = taskById.get(taskId);
      order += 1;
      let sid = sanitizeIdent(`w${wIdx + 1}-${taskId}`, `step-${order}`);
      while (seenIds.has(sid)) {
        sid = `${sid.slice(0, 118)}-${order}`;
      }
      seenIds.add(sid);
      const kind = stepKindForRole(task?.role);
      const deps = depsByTask.get(taskId) ?? [];
      const label = (task?.label ?? taskId).trim() || taskId;
      const config: Record<string, unknown> =
        kind === 'h01_approval_gate'
          ? {required_role: 'human-ceo-h01', wave: wIdx + 1, depends_on: deps}
          : kind === 'rag_lookup'
            ? {query: label, wave: wIdx + 1, depends_on: deps}
            : {template: label, role: task?.role ?? 'specialist', wave: wIdx + 1, depends_on: deps};
      steps.push({
        step_id: sid,
        title: `Dalga ${wIdx + 1} · ${label}`,
        kind,
        department_slug,
        config,
      });
    }
    if (steps.length >= MAX_STEPS) break;
  }

  if (!steps.some(s => s.kind === 'h01_approval_gate')) {
    if (steps.length >= MAX_STEPS) steps.pop();
    steps.push({
      step_id: 'h01-release-gate',
      title: 'H01 İnsan CEO Yayın Onayı',
      kind: 'h01_approval_gate',
      department_slug: 'operations',
      config: {required_role: 'human-ceo-h01'},
    });
  }

  const slug = sanitizeIdent(title, 'workflow-dag');
  const playbook_id = sanitizeIdent(
    `wf-${slug}-${input.waves.length}w-${input.draftEdges.length}e`,
    'wf-dag-draft'
  );
  const description =
    `Workflow Studio DAG taslağından üretildi (${steps.length} adım, ${input.waves.length} dalga, +${input.draftEdges.length} ek bağlantı). ` +
    'Otomatik yürütme kapalıdır; H01 onayı gerektirir.';

  return {
    playbook_id,
    title,
    department_slug,
    description: description.slice(0, 600),
    steps,
  };
}
