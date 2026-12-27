/**
 * AI Company OS — Atrium 3D Activity & Living Pavilions (RES-01 visual-only).
 *
 * Maps idle, completed, approval-waiting, handoff, sandbox, and stalled agents
 * into dedicated 3D living/activity pavilions on the 26x18 HQ plane without
 * modifying canonical `HQ_ZONES_23` or Kernel acceptance states.
 */

export type ActivityZoneId =
  | 'cafe_lounge'
  | 'rag_library'
  | 'standby_pods'
  | 'ceo_approval_gate'
  | 'war_room'
  | 'sandbox_lab'
  | 'diagnostics_bay'
  | 'department_desk';

export type ActivityPavilionId = Exclude<ActivityZoneId, 'department_desk'>;

export type ActivityPavilionDefinition = {
  id: ActivityPavilionId;
  name: string;
  shortLabel: string;
  description: string;
  accentHex: string;
  x: number;
  y: number;
  w: number;
  h: number;
  capacity: number;
};

export type ActivityAgentLike = {
  agent_instance_id?: string;
  agent_id?: string;
  display_name?: string;
  role?: string;
  department_name?: string;
  operational_state?: string;
  status?: string;
  no_progress?: boolean;
  task_summary?: string | null;
};

export type ActivityZoneSummary = Record<ActivityZoneId, number> & {
  total: number;
};

/**
 * 7 additive 3D pavilions placed on the open Atrium promenade and core rooms
 * of the 26x18 HQ plane (`HQ_ZONES_23` stays untouched).
 */
export const HQ_ACTIVITY_PAVILIONS: readonly ActivityPavilionDefinition[] = [
  {
    id: 'cafe_lounge',
    name: 'Atrium Kafe & Lounge',
    shortLabel: 'Kafe',
    description: 'Boştaki (IDLE) ajanların kahve ve sohbet molası alanı',
    accentHex: '#f59e0b',
    x: 10.7,
    y: 10.8,
    w: 4.6,
    h: 2.3,
    capacity: 16,
  },
  {
    id: 'rag_library',
    name: 'RAG Bilgi Kütüphanesi',
    shortLabel: 'Kütüphane',
    description: 'Görevini tamamlayan (COMPLETED) ve bilgi tazeleyen ajanlar',
    accentHex: '#38bdf8',
    x: 10.7,
    y: 4.8,
    w: 4.6,
    h: 2.2,
    capacity: 16,
  },
  {
    id: 'standby_pods',
    name: 'Standby Şarj Podları',
    shortLabel: 'Podlar',
    description: 'Uzun süreli bekleme ve yoğunluk taşması için cam bekleme podları',
    accentHex: '#94a3b8',
    x: 9.85,
    y: 7.5,
    w: 0.65,
    h: 3.0,
    capacity: 24,
  },
  {
    id: 'ceo_approval_gate',
    name: 'H01 CEO Onay Kapısı',
    shortLabel: 'Onay Kapısı',
    description: 'İnsan CEO (H01) onayı bekleyen acil ajanlar',
    accentHex: '#ef4444',
    x: 11.1,
    y: 7.05,
    w: 3.8,
    h: 0.45,
    capacity: 8,
  },
  {
    id: 'war_room',
    name: 'Savaş Odası (Handoff)',
    shortLabel: 'Savaş Odası',
    description: 'Paralel dalga, toplantı ve departmanlar arası devir masası',
    accentHex: '#a855f7',
    x: 6.1,
    y: 4.7,
    w: 3.6,
    h: 2.2,
    capacity: 12,
  },
  {
    id: 'sandbox_lab',
    name: 'Playbook & Sandbox Lab',
    shortLabel: 'Sandbox Lab',
    description: 'AST-izole Python Sandbox ve Playbook test laboratuvarı',
    accentHex: '#10b981',
    x: 6.1,
    y: 11.1,
    w: 3.6,
    h: 2.2,
    capacity: 12,
  },
  {
    id: 'diagnostics_bay',
    name: 'Rutin & Teşhis İstasyonu',
    shortLabel: 'Teşhis',
    description: 'Hata alan, takılan (NO_PROGRESS) veya zamanlanmış rutin kontrolü yapan ajanlar',
    accentHex: '#f97316',
    x: 16.3,
    y: 11.1,
    w: 3.6,
    h: 2.2,
    capacity: 12,
  },
];

export const HQ_ACTIVITY_PAVILION_BY_ID: Readonly<
  Record<ActivityPavilionId, ActivityPavilionDefinition>
> = Object.fromEntries(
  HQ_ACTIVITY_PAVILIONS.map(p => [p.id, p])
) as Record<ActivityPavilionId, ActivityPavilionDefinition>;

function normalizeState(agent: ActivityAgentLike): string {
  return (agent.operational_state || agent.status || 'IDLE').trim().toUpperCase();
}

/**
 * Deterministic RES-01 visual activity zone resolver.
 * Never mutates Kernel acceptance or operational_state.
 */
export function resolveAgentActivityZone(agent: ActivityAgentLike): ActivityZoneId {
  const st = normalizeState(agent);
  if (agent.no_progress || st === 'ERROR' || st === 'BLOCKED' || st === 'HOLD') {
    return 'diagnostics_bay';
  }
  if (
    st === 'APPROVAL_PENDING' ||
    st === 'NEEDS_YOU' ||
    st === 'WAITING_FOR_YOU' ||
    st === 'WAITING_APPROVAL' ||
    st === 'OWNER_PENDING_HOLD'
  ) {
    return 'ceo_approval_gate';
  }
  if (st === 'HANDOFF' || st === 'MEETING') {
    return 'war_room';
  }
  if (
    st === 'RUNNING' ||
    st === 'WORKING' ||
    st === 'EXECUTING' ||
    st === 'THINKING' ||
    st === 'IN_PROGRESS'
  ) {
    const context = `${agent.role ?? ''} ${agent.task_summary ?? ''}`.toLowerCase();
    if (
      context.includes('sandbox') ||
      context.includes('playbook') ||
      context.includes('variance') ||
      context.includes('simulat')
    ) {
      return 'sandbox_lab';
    }
    return 'department_desk';
  }
  if (st === 'COMPLETED' || st === 'DONE' || st === 'ACCEPTED' || st === 'FINISHED') {
    return 'rag_library';
  }
  return 'cafe_lounge';
}

export function getActivityZoneLabel(zoneId: ActivityZoneId): string {
  if (zoneId === 'department_desk') return 'Departman Masası';
  return HQ_ACTIVITY_PAVILION_BY_ID[zoneId].name;
}

export function getActivityZoneShortLabel(zoneId: ActivityZoneId): string {
  if (zoneId === 'department_desk') return 'Masa';
  return HQ_ACTIVITY_PAVILION_BY_ID[zoneId].shortLabel;
}

export function getActivityZoneColor(zoneId: ActivityZoneId): string {
  if (zoneId === 'department_desk') return '#22d3ee';
  return HQ_ACTIVITY_PAVILION_BY_ID[zoneId].accentHex;
}

export function getActivityReasonText(agent: ActivityAgentLike): string {
  const zoneId = resolveAgentActivityZone(agent);
  switch (zoneId) {
    case 'cafe_lounge':
      return 'Boşta — Atrium Kafe & Lounge alanında yeni görev bekliyor';
    case 'rag_library':
      return 'Görev tamamlandı — RAG Bilgi Kütüphanesinde bilgi tazeliyor';
    case 'standby_pods':
      return 'Hazırda bekleme — Standby Şarj Podunda dinleniyor';
    case 'ceo_approval_gate':
      return 'Onay bekliyor — H01 CEO Onay Kapısında sırada';
    case 'war_room':
      return 'Eşgüdüm/Devir — Savaş Odasında çoklu ajan toplantısında';
    case 'sandbox_lab':
      return 'Hesaplama — Playbook & Sandbox Laboratuvarında çalışıyor';
    case 'diagnostics_bay':
      return 'Uyarı/Teşhis — Rutin & Teşhis İstasyonunda inceleme bekliyor';
    case 'department_desk':
    default:
      return 'Aktif görev — Departman masasında çalışıyor';
  }
}

/**
 * Resolves overflow-aware pavilion assignment for a list of agents so
 * high-scale populations (50 / 267) distribute smoothly across Kafe ->
 * Kütüphane -> Standby Podları without stacking.
 */
export function assignAgentsToActivityZones<T extends ActivityAgentLike>(
  agents: readonly T[]
): Map<string, {zoneId: ActivityZoneId; slotIndex: number}> {
  const counts: Record<ActivityZoneId, number> = {
    cafe_lounge: 0,
    rag_library: 0,
    standby_pods: 0,
    ceo_approval_gate: 0,
    war_room: 0,
    sandbox_lab: 0,
    diagnostics_bay: 0,
    department_desk: 0,
  };
  const out = new Map<string, {zoneId: ActivityZoneId; slotIndex: number}>();

  agents.forEach((ag, idx) => {
    const id = ag.agent_instance_id || ag.agent_id || `agent-${idx}`;
    let zoneId = resolveAgentActivityZone(ag);

    if (
      zoneId === 'cafe_lounge' &&
      counts.cafe_lounge >= HQ_ACTIVITY_PAVILION_BY_ID.cafe_lounge.capacity
    ) {
      zoneId =
        counts.rag_library < HQ_ACTIVITY_PAVILION_BY_ID.rag_library.capacity
          ? 'rag_library'
          : 'standby_pods';
    } else if (
      zoneId === 'rag_library' &&
      counts.rag_library >= HQ_ACTIVITY_PAVILION_BY_ID.rag_library.capacity
    ) {
      zoneId = 'standby_pods';
    }

    const slotIndex = counts[zoneId];
    counts[zoneId] += 1;
    out.set(id, {zoneId, slotIndex});
  });

  return out;
}

/**
 * Computes deterministic non-overlapping world (x, y) inside a pavilion on
 * the 26x18 HQ plane (or proportionally scaled for other floor bounds).
 */
export function computeActivityPavilionSlot(
  pavilionId: ActivityPavilionId,
  slotIndex: number,
  boundsW = 26,
  boundsH = 18
): {x: number; y: number} {
  const pav = HQ_ACTIVITY_PAVILION_BY_ID[pavilionId];
  const scaleX = boundsW / 26;
  const scaleY = boundsH / 18;

  const px = pav.x * scaleX;
  const py = pav.y * scaleY;
  const pw = pav.w * scaleX;
  const ph = pav.h * scaleY;

  const cols =
    pavilionId === 'standby_pods'
      ? 2
      : pavilionId === 'ceo_approval_gate'
        ? 8
        : 4;
  const rows = Math.max(1, Math.ceil(pav.capacity / cols));
  const col = slotIndex % cols;
  const row = Math.floor(slotIndex / cols) % rows;

  const marginX = Math.min(0.32 * scaleX, pw * 0.14);
  const marginY = Math.min(0.28 * scaleY, ph * 0.18);
  const usableW = Math.max(0.2, pw - marginX * 2);
  const usableH = Math.max(0.16, ph - marginY * 2);

  const fx = col / Math.max(1, cols - 1);
  const fy = rows === 1 ? 0.5 : row / Math.max(1, rows - 1);

  return {
    x: Number((px + marginX + fx * usableW).toFixed(3)),
    y: Number((py + marginY + fy * usableH).toFixed(3)),
  };
}

export function getActivityPavilionCenter(
  pavilionId: ActivityPavilionId,
  boundsW = 26,
  boundsH = 18
): {x: number; z: number} {
  const pav = HQ_ACTIVITY_PAVILION_BY_ID[pavilionId];
  const scaleX = boundsW / 26;
  const scaleY = boundsH / 18;
  return {
    x: (pav.x + pav.w * 0.5) * scaleX,
    z: (pav.y + pav.h * 0.5) * scaleY,
  };
}

export function summarizeActivityZones(
  agents: readonly ActivityAgentLike[]
): ActivityZoneSummary {
  const assigned = assignAgentsToActivityZones(agents);
  const summary: ActivityZoneSummary = {
    cafe_lounge: 0,
    rag_library: 0,
    standby_pods: 0,
    ceo_approval_gate: 0,
    war_room: 0,
    sandbox_lab: 0,
    diagnostics_bay: 0,
    department_desk: 0,
    total: agents.length,
  };
  for (const entry of assigned.values()) {
    summary[entry.zoneId] += 1;
  }
  return summary;
}
