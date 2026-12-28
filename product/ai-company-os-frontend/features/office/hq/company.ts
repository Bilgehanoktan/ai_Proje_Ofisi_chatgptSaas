import {HQ_ZONE_BY_ID, resolveHqZoneId} from '../atrium3d/hqMasterPlan';

type Metric = {runs: number | null; pending: number | null; backlog: number | null; slo: string | null};
type Occupant = {
  id: string; zoneId: string; roleLabel: string; state: string; name: string;
  workId: string | null; task: string;
};
export type Reading = {label: string; agents: Occupant[]; metrics: Record<string, Metric>};
type RecordValue = Record<string, unknown>;
function rows(value: unknown): RecordValue[] {
  if (!Array.isArray(value) || !value.every(row => row && typeof row === 'object')) throw Error('INVALID_LIST');
  return value;
}
const text = (v: unknown) => typeof v === 'string' ? v.trim() : '';
const count = (v: unknown) => Number.isSafeInteger(v) && Number(v) >= 0 ? Number(v) : null;

async function read(path: string, signal: AbortSignal): Promise<RecordValue> {
  const response = await fetch(path, {signal, cache: 'no-store', credentials: 'same-origin'});
  if (!response.ok) throw Error('SNAPSHOT_UNAVAILABLE');
  return response.json();
}

// Only the visible physical floors returned by the overview may be requested.
// Unmatched departments and absent telemetry are never replaced by the sample plan.
export async function readCompany(signal: AbortSignal): Promise<Reading> {
  const overview = await read('/api/office/world/overview', signal);
  const floors = rows(overview.floors);
  const revision = text(overview.active_revision);
  const snapshots = await Promise.all(floors.map(async floor => {
    const id = text(floor.floor_id);
    if (!id || id === 'hq-unified' || id === '.' || id === '..') throw Error('INVALID_FLOOR');
    const snapshot = await read('/api/office/floors/' + encodeURIComponent(id) + '/snapshot', signal);
    if ((snapshot.floor as RecordValue)?.floor_id !== id || !revision || snapshot.layout_revision !== revision ||
      !overview.world_id || snapshot.world_id !== overview.world_id) throw Error('MIXED_WORLD');
    return snapshot;
  }));
  const agents = new Map<string, Occupant>();
  let unmatched = 0;
  for (const snapshot of snapshots) {
    const rooms = new Map(rows(snapshot.rooms).map(r => [text(r.room_id), text(r.department_slug)]));
    for (const agent of rows(snapshot.agents)) {
      const id = text(agent.agent_instance_id);
      const dept = text(agent.department_id) || text(agent.department_name) || rooms.get(text(agent.room_id)) || '';
      const zoneId = resolveHqZoneId(dept.toLowerCase().replaceAll(' ', '_'));
      if (!id || !dept || !HQ_ZONE_BY_ID.has(zoneId) || (zoneId === 'ceo' && !/ceo|orchestrator|executive|koordinasyon|orkestrat/i.test(dept))) {
        unmatched++;
        continue;
      }
      if (agents.has(id)) throw Error('DUPLICATE_OCCUPANT');
      const workId = text(agent.last_workitem_id) || null;
      agents.set(id, {
        id, zoneId, workId, name: text(agent.display_name) || id, roleLabel: text(agent.role) || 'Rol belirtilmedi',
        state: text(agent.operational_state) || 'UNKNOWN', task: workId ? 'Son iş · ' + workId : 'Görev özeti paylaşılmadı'
      });
    }
  }
  const metrics: Reading['metrics'] = {};
  if (Array.isArray(overview.zone_metrics)) {
    for (const row of rows(overview.zone_metrics)) {
      const id = text(row.zone_id);
      if (!HQ_ZONE_BY_ID.has(id)) continue;
      const slo = row.slo_percent;
      metrics[id] = {
        runs: count(row.active_runs), pending: count(row.pending_approvals), backlog: count(row.backlog),
        slo: typeof slo === 'number' && slo >= 0 && slo <= 100 ? slo + '%' : null
      };
    }
  }
  const fresh = snapshots.length > 0 && snapshots.every(s => s.freshness === 'FRESH');
  const time = new Date().toLocaleTimeString('tr-TR');
  return {
    agents: [...agents.values()], metrics,
    label: 'Şirket · ' + (fresh ? 'Anlık görüntü' : 'Güncellik belirsiz') + ' · ' + time + (unmatched ? ' · ' + unmatched + ' eşleşmedi' : '')
  };
}
