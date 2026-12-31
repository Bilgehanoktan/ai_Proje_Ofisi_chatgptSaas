"use client";
import {useCallback, useEffect, useMemo, useState} from 'react';
import {
  normalizeCanonicalAgentState,
  type CanonicalAgentState,
} from '../office/office3dEngine';
import DigitalPersonnelDrawer, {
  isIndependentOversightDepartment,
  type PersonnelDossierRecord,
} from './DigitalPersonnelDrawer';

export type CanonicalRosterSummary = {
  targetRoster: number;
  total: number;
  running: number;
  idle: number;
  waiting: number;
  verifying: number;
  handoff: number;
  meeting: number;
  blocked: number;
  offline: number;
  independentCount: number;
};

export function summarizeCanonicalRoster(
  agents: ReadonlyArray<Pick<PersonnelDossierRecord, 'operational_state' | 'canonical_state' | 'lease_status' | 'department_id' | 'department_name' | 'ai_ceo_managed'>>,
  targetRoster = 267,
): CanonicalRosterSummary {
  const summary: CanonicalRosterSummary = {
    targetRoster,
    total: agents.length,
    running: 0,
    idle: 0,
    waiting: 0,
    verifying: 0,
    handoff: 0,
    meeting: 0,
    blocked: 0,
    offline: 0,
    independentCount: 0,
  };
  for (const ag of agents) {
    const st = ag.canonical_state ?? normalizeCanonicalAgentState(ag.operational_state, ag.lease_status);
    if (st === 'RUNNING') summary.running += 1;
    else if (st === 'IDLE') summary.idle += 1;
    else if (st === 'WAITING') summary.waiting += 1;
    else if (st === 'VERIFYING') summary.verifying += 1;
    else if (st === 'HANDOFF') summary.handoff += 1;
    else if (st === 'MEETING') summary.meeting += 1;
    else if (st === 'ERROR' || st === 'APPROVAL_PENDING') summary.blocked += 1;
    else if (st === 'OFFLINE') summary.offline += 1;

    if (
      ag.ai_ceo_managed === false ||
      isIndependentOversightDepartment(ag.department_id, ag.department_name)
    ) {
      summary.independentCount += 1;
    }
  }
  return summary;
}

export function filterOperationalAgents<T extends PersonnelDossierRecord>(
  agents: ReadonlyArray<T>,
  opts: {
    stateFilter?: 'ALL' | 'INTERVENTION' | CanonicalAgentState;
    deptFilter?: string;
    query?: string;
  },
): T[] {
  const q = (opts.query || '').trim().toLowerCase();
  const dept = (opts.deptFilter || 'ALL').trim().toLowerCase();
  const stFilter = opts.stateFilter || 'ALL';

  return agents.filter(ag => {
    const st = ag.canonical_state ?? normalizeCanonicalAgentState(ag.operational_state, ag.lease_status);
    if (stFilter === 'INTERVENTION') {
      if (st !== 'ERROR' && st !== 'APPROVAL_PENDING' && st !== 'OFFLINE' && st !== 'WAITING') {
        return false;
      }
    } else if (stFilter !== 'ALL' && st !== stFilter) {
      return false;
    }

    if (dept !== 'all') {
      const agDept = `${ag.department_id || ''} ${ag.department_name || ''}`.toLowerCase();
      if (!agDept.includes(dept)) return false;
    }

    if (q) {
      const hay = `${ag.agent_instance_id} ${ag.display_name} ${ag.role} ${ag.department_name} ${ag.active_model || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

type RunSummaryItem = {
  run_id?: string;
  workitem_id?: string;
  directive?: string;
  status?: string;
  wave_count?: number;
  cross_floor_handoff_count?: number;
  stages?: Array<{
    wave?: number;
    agent_instance_id?: string;
    display_name?: string;
    role?: string;
    department_id?: string;
    latency_ms?: number;
    model_name?: string;
  }>;
  handoffs?: Array<{
    from_agent_id?: string;
    to_agent_id?: string;
    from_floor_id?: string;
    to_floor_id?: string;
  }>;
};

type MonitorActionItem = {
  action_id: string;
  rule_code: string;
  severity: string;
  title: string;
  recommended_behavior: string;
  target_authority: string;
  agent_ids: string[];
  department_id?: string | null;
  auto_execute: boolean;
  h01_approval_required: boolean;
};

const STATE_FILTER_PILLS: Array<{id: 'ALL' | 'INTERVENTION' | CanonicalAgentState; label: string}> = [
  {id: 'ALL', label: 'Tümü'},
  {id: 'RUNNING', label: 'Çalışıyor'},
  {id: 'IDLE', label: 'Hazır'},
  {id: 'WAITING', label: 'Bekliyor'},
  {id: 'VERIFYING', label: 'Doğruluyor'},
  {id: 'HANDOFF', label: 'Devir'},
  {id: 'MEETING', label: 'Toplantı'},
  {id: 'INTERVENTION', label: 'Müdahale / Engel'},
  {id: 'OFFLINE', label: 'Çevrimdışı'},
];

const STATE_BADGE_COLORS: Record<CanonicalAgentState, string> = {
  RUNNING: '#10b981',
  WAITING: '#38bdf8',
  HANDOFF: '#22d3ee',
  MEETING: '#a78bfa',
  VERIFYING: '#06b6d4',
  APPROVAL_PENDING: '#f59e0b',
  ERROR: '#ef4444',
  OFFLINE: '#94a3b8',
  IDLE: '#64748b',
};

export type OfficeSseStatus = 'IDLE' | 'CONNECTING' | 'LIVE' | 'FALLBACK';

type SseAgentPatch = {
  agent_instance_id?: string;
  agent_id?: string;
  id?: string;
  display_name?: string;
  role?: string;
  department_id?: string;
  department_name?: string;
  canonical_state?: string;
  operational_state?: string;
  state?: string;
  status?: string;
  lease_status?: string;
  last_heartbeat_at?: string;
  updated_at?: string;
  heartbeat_at?: string;
  active_model?: string;
  model_name?: string;
  handoff_target_room_id?: string | null;
};

function normalizeLeaseStatus(raw?: string | null): 'ACTIVE' | 'STALE' | 'EXPIRED' | undefined {
  const v = (raw || '').trim().toUpperCase();
  if (v === 'ACTIVE' || v === 'STALE' || v === 'EXPIRED') return v;
  return undefined;
}

export function applyOfficeSseEvent<T extends PersonnelDossierRecord>(
  agents: ReadonlyArray<T>,
  payload: unknown,
  nowIso?: string,
): T[] {
  if (!payload || typeof payload !== 'object') return agents as T[];
  const obj = payload as Record<string, unknown>;
  const collections: SseAgentPatch[] = [];

  for (const key of ['agents', 'placements', 'sessions']) {
    const val = obj[key];
    if (Array.isArray(val)) {
      for (const item of val) {
        if (item && typeof item === 'object') collections.push(item as SseAgentPatch);
      }
    }
  }
  if (obj.agent && typeof obj.agent === 'object') {
    collections.push(obj.agent as SseAgentPatch);
  } else if (typeof obj.agent_instance_id === 'string' || typeof obj.agent_id === 'string') {
    collections.push(obj as unknown as SseAgentPatch);
  }

  if (collections.length === 0) return agents as T[];

  const map = new Map<string, T>();
  for (const ag of agents) {
    map.set(ag.agent_instance_id, ag);
  }

  let changed = false;
  for (const patch of collections) {
    const agentId = (patch.agent_instance_id || patch.agent_id || patch.id || '').trim();
    if (!agentId) continue;

    const existing = map.get(agentId);
    const rawState =
      patch.canonical_state ?? patch.operational_state ?? patch.state ?? patch.status;
    const nextLease = normalizeLeaseStatus(patch.lease_status) ?? existing?.lease_status;
    const nextCanonical = normalizeCanonicalAgentState(
      rawState ?? existing?.canonical_state ?? existing?.operational_state ?? 'IDLE',
      nextLease,
    );
    const nextHeartbeat =
      patch.last_heartbeat_at ??
      patch.heartbeat_at ??
      patch.updated_at ??
      nowIso ??
      existing?.last_heartbeat_at;
    const nextModel = patch.active_model ?? patch.model_name ?? existing?.active_model;

    if (existing) {
      map.set(agentId, {
        ...existing,
        operational_state: rawState ? String(rawState) : existing.operational_state,
        canonical_state: nextCanonical,
        lease_status: nextLease,
        last_heartbeat_at: nextHeartbeat,
        active_model: nextModel,
      });
      changed = true;
    } else if (patch.display_name && patch.department_id) {
      map.set(agentId, {
        agent_instance_id: agentId,
        display_name: patch.display_name,
        role: patch.role || 'Agent',
        department_id: patch.department_id,
        department_name: patch.department_name || patch.department_id,
        operational_state: rawState ? String(rawState) : nextCanonical,
        canonical_state: nextCanonical,
        lease_status: nextLease,
        last_heartbeat_at: nextHeartbeat,
        active_model: nextModel,
      } as T);
      changed = true;
    }
  }

  return changed ? Array.from(map.values()) : (agents as T[]);
}

export default function AgentOperationsCenter({
  liveAgents,
  readOnly = false,
}: {
  liveAgents?: PersonnelDossierRecord[];
  readOnly?: boolean;
}) {
  const [fetchedAgents, setFetchedAgents] = useState<PersonnelDossierRecord[]>([]);
  const [runs, setRuns] = useState<RunSummaryItem[]>([]);
  const [monitorActions, setMonitorActions] = useState<MonitorActionItem[]>([]);
  const [activeSubView, setActiveSubView] = useState<'roster' | 'dag' | 'scorecard' | 'monitor'>('roster');
  const [stateFilter, setStateFilter] = useState<'ALL' | 'INTERVENTION' | CanonicalAgentState>('ALL');
  const [deptFilter, setDeptFilter] = useState<string>('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedAgent, setSelectedAgent] = useState<PersonnelDossierRecord | null>(null);
  const [authNotice, setAuthNotice] = useState(false);
  const [sseStatus, setSseStatus] = useState<OfficeSseStatus>('IDLE');
  const [lastSseSeq, setLastSseSeq] = useState<number | null>(null);

  const loadLiveOperations = useCallback(async () => {
    if (readOnly) return;
    try {
      const [agentsRes, scoreRes, runsRes, monitorRes] = await Promise.all([
        fetch('/api/ceo/operations/agents', {method: 'GET', cache: 'no-store'}).catch(() => null),
        fetch('/api/ceo/operations/scorecard', {method: 'GET', cache: 'no-store'}).catch(() => null),
        fetch('/api/office/multi-agent/runs?limit=8', {method: 'GET', cache: 'no-store'}).catch(() => null),
        fetch('/api/ceo/operations/ai-ceo-monitor', {method: 'GET', cache: 'no-store'}).catch(() => null),
      ]);

      if (scoreRes?.status === 401 || runsRes?.status === 401) {
        setAuthNotice(true);
      } else {
        setAuthNotice(false);
      }

      const merged = new Map<string, PersonnelDossierRecord>();

      if (agentsRes && agentsRes.ok) {
        const data = (await agentsRes.json()) as {items?: PersonnelDossierRecord[]};
        if (Array.isArray(data.items)) {
          for (const item of data.items) {
            merged.set(item.agent_instance_id, item);
          }
        }
      }

      if (scoreRes && scoreRes.ok) {
        const data = (await scoreRes.json()) as {
          items?: Array<{
            agent_instance_id: string;
            display_name: string;
            role: string;
            department_id: string;
            runs: number;
            total_tokens: number;
            avg_latency_ms: number;
            h01_approved_runs: number;
            revision_requested_runs: number;
            approval_rate_pct: number;
          }>;
        };
        if (Array.isArray(data.items)) {
          for (const r of data.items) {
            const existing = merged.get(r.agent_instance_id);
            merged.set(r.agent_instance_id, {
              ...(existing || {
                agent_instance_id: r.agent_instance_id,
                display_name: r.display_name,
                role: r.role,
                department_id: r.department_id,
                department_name: r.department_id,
                operational_state: 'IDLE',
              }),
              runs: r.runs,
              total_tokens: r.total_tokens,
              avg_latency_ms: r.avg_latency_ms,
              h01_approved_runs: r.h01_approved_runs,
              revision_requested_runs: r.revision_requested_runs,
              approval_rate_pct: r.approval_rate_pct,
            });
          }
        }
      }

      if (runsRes && runsRes.ok) {
        const data = (await runsRes.json()) as {items?: RunSummaryItem[]; runs?: RunSummaryItem[]};
        const list = Array.isArray(data.items) ? data.items : Array.isArray(data.runs) ? data.runs : [];
        setRuns(list);
      }

      if (monitorRes && monitorRes.ok) {
        const data = (await monitorRes.json()) as {actions?: MonitorActionItem[]};
        if (Array.isArray(data.actions)) setMonitorActions(data.actions);
      }

      setFetchedAgents(Array.from(merged.values()));
    } catch {
      // Fail-closed: preserve empty/prior state without fabricating rows
    }
  }, [readOnly]);

  useEffect(() => {
    void loadLiveOperations();
    const onAuth = () => void loadLiveOperations();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadLiveOperations]);

  useEffect(() => {
    if (readOnly || typeof EventSource === 'undefined') return;
    let closed = false;
    setSseStatus('CONNECTING');
    const es = new EventSource('/api/office/stream');

    const handleSseFrame = (event: MessageEvent) => {
      if (closed || typeof event.data !== 'string') return;
      try {
        const parsed = JSON.parse(event.data) as Record<string, unknown>;
        const seqVal =
          typeof parsed.seq === 'number'
            ? parsed.seq
            : typeof parsed.latest_seq === 'number'
              ? parsed.latest_seq
              : typeof parsed.last_applied_seq === 'number'
                ? parsed.last_applied_seq
                : null;
        if (seqVal !== null) setLastSseSeq(seqVal);
        setSseStatus('LIVE');
        const nowIso = new Date().toISOString();
        setFetchedAgents(prev => applyOfficeSseEvent(prev, parsed, nowIso));
      } catch {
        // Ignore malformed SSE frames cleanly
      }
    };

    es.onopen = () => {
      if (!closed) setSseStatus('LIVE');
    };
    es.onmessage = handleSseFrame;
    es.addEventListener('resync', handleSseFrame as EventListener);
    es.addEventListener('projection', handleSseFrame as EventListener);
    es.onerror = () => {
      if (!closed) setSseStatus('FALLBACK');
    };

    return () => {
      closed = true;
      es.removeEventListener('resync', handleSseFrame as EventListener);
      es.removeEventListener('projection', handleSseFrame as EventListener);
      es.close();
    };
  }, [readOnly]);

  const allAgents = useMemo(() => {
    const map = new Map<string, PersonnelDossierRecord>();
    for (const ag of fetchedAgents) map.set(ag.agent_instance_id, ag);
    for (const ag of liveAgents || []) {
      const prev = map.get(ag.agent_instance_id);
      map.set(ag.agent_instance_id, prev ? {...prev, ...ag} : ag);
    }
    return Array.from(map.values());
  }, [fetchedAgents, liveAgents]);

  const summary = useMemo(() => summarizeCanonicalRoster(allAgents, 267), [allAgents]);

  const departments = useMemo(() => {
    const set = new Set<string>();
    for (const ag of allAgents) {
      if (ag.department_name) set.add(ag.department_name);
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b, 'tr'));
  }, [allAgents]);

  const filteredAgents = useMemo(
    () => filterOperationalAgents(allAgents, {stateFilter, deptFilter, query: searchQuery}),
    [allAgents, stateFilter, deptFilter, searchQuery],
  );

  return (
    <section
      className="panel"
      aria-label="Merkezi Ajan Operasyon Merkezi"
      data-testid="agent-operations-center"
    >
      <div className="bar">
        <div>
          <div className="eyebrow">AGENT OPERATIONS CENTER · 9 KANONİK DURUM</div>
          <h2>Merkezi Ajan Takip, DAG Akışı &amp; Dijital Personel Dosyası</h2>
          <p className="sub">
            267 ajanlık hedef organizasyonun canlı durumunu, departmanlar arası görev devirlerini ve modele bağımlı olmayan personel kayıtlarını tek noktadan yönetin.
            Güvenlik ve Bağımsız Doğrulama (IV) birimleri AI CEO yönetim yetkisine tabi değildir.
          </p>
        </div>
        <div className="chips" style={{gap: '0.35rem'}}>
          <button
            type="button"
            aria-pressed={activeSubView === 'roster'}
            data-testid="aoc-view-roster-btn"
            onClick={() => setActiveSubView('roster')}
          >
            Ajan Listesi ({allAgents.length})
          </button>
          <button
            type="button"
            aria-pressed={activeSubView === 'dag'}
            data-testid="aoc-view-dag-btn"
            onClick={() => setActiveSubView('dag')}
          >
            DAG &amp; Handoff ({runs.length})
          </button>
          <button
            type="button"
            aria-pressed={activeSubView === 'scorecard'}
            data-testid="aoc-view-scorecard-btn"
            onClick={() => setActiveSubView('scorecard')}
          >
            Performans Karnesi
          </button>
          <button
            type="button"
            aria-pressed={activeSubView === 'monitor'}
            data-testid="aoc-view-monitor-btn"
            onClick={() => setActiveSubView('monitor')}
          >
            AI CEO Takip ({monitorActions.length})
          </button>
          {!readOnly && (
            <span
              className="pill"
              data-testid="aoc-sse-status"
              style={{
                fontSize: '0.72rem',
                borderColor: sseStatus === 'LIVE' ? '#10b981' : '#64748b',
                color: sseStatus === 'LIVE' ? '#10b981' : undefined,
              }}
            >
              {sseStatus === 'LIVE'
                ? `SSE Canlı${lastSseSeq !== null ? ` · seq ${lastSseSeq}` : ''}`
                : sseStatus === 'CONNECTING'
                  ? 'SSE Bağlanıyor'
                  : 'Anlık Yenileme'}
            </span>
          )}
          {!readOnly && (
            <button type="button" onClick={() => void loadLiveOperations()}>
              Yenile
            </button>
          )}
        </div>
      </div>

      {/* 9-State KPI Summary Strip */}
      <div
        data-testid="aoc-kpi-strip"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))',
          gap: '0.45rem',
          marginTop: '0.7rem',
        }}
      >
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Hedef Kadro</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800}}>{summary.targetRoster}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Çalışıyor</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800, color: '#10b981'}}>{summary.running}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Hazır</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800}}>{summary.idle}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Bekliyor</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800, color: '#38bdf8'}}>{summary.waiting}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Doğruluyor</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800, color: '#06b6d4'}}>{summary.verifying}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Engelli / Onay</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800, color: '#f59e0b'}}>{summary.blocked}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Çevrimdışı</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800, color: '#94a3b8'}}>{summary.offline}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Bağımsız (Sec/IV)</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800, color: '#fda4af'}}>{summary.independentCount}</div>
        </div>
      </div>

      {authNotice && (
        <div className="empty" style={{marginTop: '0.65rem'}}>
          Canlı ajan ve DAG verilerini görüntülemek için sağ üstten H01 CEO Girişi yapın.
        </div>
      )}

      {activeSubView === 'roster' && (
        <div style={{marginTop: '0.75rem', display: 'grid', gap: '0.6rem'}}>
          {/* Filter Bar */}
          <div style={{display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center'}}>
            {STATE_FILTER_PILLS.map(pill => (
              <button
                key={pill.id}
                type="button"
                aria-pressed={stateFilter === pill.id}
                data-testid={`aoc-state-filter-${pill.id.toLowerCase()}`}
                onClick={() => setStateFilter(pill.id)}
                style={{fontSize: '0.75rem', padding: '0.24rem 0.55rem'}}
              >
                {pill.label}
              </button>
            ))}
            <select
              aria-label="Departman filtresi"
              data-testid="aoc-dept-filter"
              value={deptFilter}
              onChange={e => setDeptFilter(e.target.value)}
              style={{fontSize: '0.78rem', padding: '0.26rem 0.45rem'}}
            >
              <option value="ALL">Tüm Departmanlar</option>
              {departments.map(d => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <input
              type="search"
              aria-label="Ajan ara"
              data-testid="aoc-search-input"
              placeholder="Ajan, rol veya model ara..."
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              style={{fontSize: '0.78rem', padding: '0.28rem 0.55rem', minWidth: '180px'}}
            />
          </div>

          {filteredAgents.length === 0 ? (
            <div className="empty">
              {allAgents.length === 0
                ? 'Canlı ajan kaydı henüz yüklenmedi. Direktif çalıştırdığınızda veya Sanal Ofis snapshot bağlandığında ajanlar burada listelenir.'
                : 'Seçili filtrelere uyan ajan bulunamadı.'}
            </div>
          ) : (
            <div className="sectiongrid" data-testid="aoc-agent-list">
              {filteredAgents.slice(0, 60).map(ag => {
                const st = ag.canonical_state ?? normalizeCanonicalAgentState(ag.operational_state, ag.lease_status);
                const badgeColor = STATE_BADGE_COLORS[st];
                const isIndep =
                  ag.ai_ceo_managed === false ||
                  isIndependentOversightDepartment(ag.department_id, ag.department_name);
                return (
                  <button
                    key={ag.agent_instance_id}
                    type="button"
                    className="item"
                    data-testid={`aoc-agent-row-${ag.agent_instance_id}`}
                    onClick={() => setSelectedAgent(ag)}
                    style={{
                      textAlign: 'left',
                      cursor: 'pointer',
                      borderLeft: `4px solid ${badgeColor}`,
                    }}
                  >
                    <div className="bar">
                      <strong>{ag.display_name}</strong>
                      <span style={{fontSize: '0.72rem', fontWeight: 700, color: badgeColor}}>{st}</span>
                    </div>
                    <small style={{display: 'block', opacity: 0.85}}>
                      {ag.agent_instance_id} · {ag.department_name} · {ag.role}
                    </small>
                    <div style={{fontSize: '0.74rem', marginTop: '0.3rem', opacity: 0.8}}>
                      Model: <strong>{ag.active_model || (ag.is_real_local_model ? 'Yerel Ollama' : 'Gateway')}</strong>
                      {typeof ag.approval_rate_pct === 'number' ? ` · %${ag.approval_rate_pct} H01` : ''}
                      {isIndep ? ' · Bağımsız Denetim' : ''}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      {activeSubView === 'dag' && (
        <div style={{marginTop: '0.75rem', display: 'grid', gap: '0.55rem'}} data-testid="aoc-dag-view">
          {runs.length === 0 ? (
            <div className="empty">
              Henüz kaydedilmiş çoklu ajan DAG yürütmesi yok. Bir direktif veya paralel dalga başlattığınızda devir zinciri burada izlenir.
            </div>
          ) : (
            runs.map((run, idx) => (
              <article key={run.run_id || run.workitem_id || idx} className="item">
                <div className="bar">
                  <strong>{run.directive || run.workitem_id || `Yürütme #${idx + 1}`}</strong>
                  <span className="pill">
                    {run.wave_count ?? 1} Dalga · {run.cross_floor_handoff_count ?? run.handoffs?.length ?? 0} Handoff
                  </span>
                </div>
                {Array.isArray(run.stages) && run.stages.length > 0 && (
                  <div style={{display: 'flex', flexWrap: 'wrap', gap: '0.35rem', marginTop: '0.45rem'}}>
                    {run.stages.map((st, sIdx) => (
                      <span
                        key={`${st.agent_instance_id || sIdx}-${sIdx}`}
                        style={{
                          fontSize: '0.74rem',
                          padding: '0.18rem 0.5rem',
                          borderRadius: '0.4rem',
                          border: '1px solid rgba(56,189,248,0.35)',
                        }}
                      >
                        W{st.wave ?? 1}: {st.display_name || st.agent_instance_id}
                        {st.latency_ms ? ` (${st.latency_ms} ms)` : ''}
                      </span>
                    ))}
                  </div>
                )}
              </article>
            ))
          )}
        </div>
      )}

      {activeSubView === 'scorecard' && (
        <div style={{marginTop: '0.75rem'}} data-testid="aoc-scorecard-view">
          {allAgents.filter(a => (a.runs ?? 0) > 0).length === 0 ? (
            <div className="empty">
              Henüz ölçülmüş performans karnesi satırı yok. Ajanlar görev tamamladıkça rol bazlı KPI metrikleri burada sıralanır.
            </div>
          ) : (
            <div className="sectiongrid">
              {allAgents
                .filter(a => (a.runs ?? 0) > 0)
                .map(ag => (
                  <button
                    key={ag.agent_instance_id}
                    type="button"
                    className="item"
                    onClick={() => setSelectedAgent(ag)}
                    style={{textAlign: 'left', cursor: 'pointer'}}
                  >
                    <div className="bar">
                      <strong>{ag.display_name}</strong>
                      <span className="pill">%{ag.approval_rate_pct ?? 0} H01</span>
                    </div>
                    <small>
                      {ag.department_name} · {ag.runs ?? 0} aşama · {(ag.total_tokens ?? 0).toLocaleString('tr-TR')} token · ort. {ag.avg_latency_ms ?? 0} ms
                    </small>
                  </button>
                ))}
            </div>
          )}
        </div>
      )}

      {activeSubView === 'monitor' && (
        <div style={{marginTop: '0.75rem', display: 'grid', gap: '0.55rem'}} data-testid="aoc-monitor-view">
          <div style={{fontSize: '0.78rem', opacity: 0.85}}>
            AI CEO otomatik takip önerileri mevcut yetki sınırları içindedir (<code>auto_execute=false</code>, <code>spend_allowed=false</code>, Security/IV geçersiz kılınamaz).
          </div>
          {monitorActions.length === 0 ? (
            <div className="empty">
              Aktif duraksama, kapasite taşması, mükerrer görev, maliyet sapması veya eskalasyon uyarısı bulunmuyor.
            </div>
          ) : (
            <div className="sectiongrid">
              {monitorActions.map(act => (
                <article
                  key={act.action_id}
                  className="item"
                  style={{
                    borderLeft: `4px solid ${
                      act.severity === 'CRITICAL'
                        ? '#f43f5e'
                        : act.severity === 'HIGH'
                          ? '#f59e0b'
                          : '#38bdf8'
                    }`,
                  }}
                >
                  <div className="bar">
                    <strong>{act.title}</strong>
                    <span className="pill">{act.rule_code}</span>
                  </div>
                  <p style={{fontSize: '0.8rem', margin: '0.35rem 0'}}>{act.recommended_behavior}</p>
                  <small style={{opacity: 0.8}}>
                    Hedef Otorite: <strong>{act.target_authority}</strong> · Otomatik Yürütme: <strong>Kapalı</strong>
                  </small>
                </article>
              ))}
            </div>
          )}
        </div>
      )}

      <DigitalPersonnelDrawer
        agent={selectedAgent}
        open={Boolean(selectedAgent)}
        readOnly={readOnly}
        onClose={() => setSelectedAgent(null)}
      />
    </section>
  );
}
