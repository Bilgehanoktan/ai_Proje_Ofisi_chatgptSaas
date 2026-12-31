"use client";
import dynamic from 'next/dynamic';
import {useCallback, useEffect, useId, useMemo, useState} from 'react';
import Office3DViewport from './Office3DViewport';
import {normalizeCanonicalAgentState, type Office3DFloorLayer} from './office3dEngine';
import FormattedReport from '../ceo-dashboard/FormattedReport';
import DigitalPersonnelDrawer from '../ceo-dashboard/DigitalPersonnelDrawer';
import {
  isSyntheticAtriumPreview,
  OFFICE_PREVIEW_POLICIES,
  type OfficePreviewMode,
} from './atrium3d/previewMode';
import {
  createSyntheticAtriumDataset,
  type SyntheticScenarioId,
} from './atrium3d/syntheticFixture';
import {adaptOfficeSnapshotsToAtrium} from './atrium3d/officeDataAdapter';
import {
  executeAuthorizedAgentAction,
  type AuthorizedAgentActionType,
} from './atrium3d/agentActionClient';
import {
  getActivityZoneColor,
  getActivityZoneShortLabel,
  resolveAgentActivityZone,
  summarizeActivityZones,
} from './atrium3d/activityZones';
import type {AtriumActiveWaveHighlight} from './atrium3d/AtriumCanvas';
import HqRosterPanel, {useHqRoster} from './atrium3d/HqRosterPanel';
import {isTemplateId} from './atrium3d/hqRoster';
import {isZoneVisibleForWing, type HqWingFilter} from './atrium3d/hqMasterPlan';

const AtriumCanvas = dynamic(() => import('./atrium3d/AtriumCanvas'), {ssr: false});

type OfficeRenderMode = 'atelier3d' | 'atrium3d' | '2d';

type FloorSummary = {
  floor_id: string;
  building_id: string;
  floor_index: number;
  name: string;
  template_id: string;
  lifecycle: string;
  layout_revision: string;
  visibility_scope: string;
  room_count: number;
  department_slugs: string[];
  visible_agent_count: number;
  running_agent_count: number;
  completed_agent_count: number;
};

type Department = {
  department_id: string;
  slug: string;
  name: string;
  color_token: string;
  lifecycle: string;
};

type PortalInfo = {
  portal_id: string;
  from_floor_id: string;
  to_floor_id: string;
  portal_type: string;
  lifecycle: string;
  layout_revision: string;
};

type WorldOverview = {
  world_id: string;
  building_id: string;
  building_name: string;
  active_revision: string;
  action_context?: {actor_principal_id: string; evidence_by_agent: Record<string, string>};
  asset_bundle_version: string;
  last_applied_seq: number;
  floor_count: number;
  active_floor_count: number;
  visible_agent_count: number;
  departments: Department[];
  floors: FloorSummary[];
  portals: PortalInfo[];
  server_time: number;
};

type FloorRoom = {
  room_id: string;
  floor_id: string;
  name: string;
  room_type: string;
  department_slug: string;
  x: number;
  y: number;
  w: number;
  h: number;
  capacity: number;
  lifecycle: string;
};

type FloorStation = {
  station_id: string;
  floor_id: string;
  room_id: string;
  anchor_x: number;
  anchor_y: number;
  station_type: string;
  capacity: number;
};

type FloorAgent = {
  agent_instance_id: string;
  display_name: string;
  role: string;
  department_id: string;
  department_name: string;
  department_color: string;
  floor_id: string;
  room_id: string;
  station_id: string;
  anchor_x: number;
  anchor_y: number;
  operational_state: string;
  canonical_state?: 'RUNNING' | 'WAITING' | 'HANDOFF' | 'MEETING' | 'VERIFYING' | 'APPROVAL_PENDING' | 'ERROR' | 'OFFLINE' | 'IDLE';
  lease_status?: 'ACTIVE' | 'STALE' | 'EXPIRED';
  last_heartbeat_at?: string | null;
  active_model?: string;
  handoff_target_room_id?: string | null;
  last_workitem_id: string | null;
  last_tokens: number;
  last_latency_ms: number;
  is_real_local_model: boolean | null;
  allowed_skills: string[];
  capabilities: string[];
};

type FloorSnapshot = {
  world_id: string;
  building_id: string;
  floor: {
    floor_id: string;
    floor_index: number;
    name: string;
    template_id: string;
    lifecycle: string;
    layout_revision: string;
    bounds_width: number;
    bounds_height: number;
    portal_anchor?: {x: number; y: number};
  };
  layout_revision: string;
  snapshot_revision: string;
  last_applied_seq: number;
  freshness: string;
  rooms: FloorRoom[];
  stations: FloorStation[];
  portals: PortalInfo[];
  agents: FloorAgent[];
};

type RouteStep = {
  floor_id: string;
  node_id: string;
  x: number;
  y: number;
  room_id: string | null;
};

type PortalHandoff = {
  wave: number;
  from_task_id: string;
  to_task_id: string;
  from_agent_id: string;
  to_agent_id: string;
  from_floor_id: string;
  to_floor_id: string;
  routable: boolean;
  step_count: number;
  portal_transitions: Array<{portal_id: string; portal_type: string; from_floor_id: string; to_floor_id: string}>;
};

type MultiAgentRunResult = {
  workitem_id: string;
  blueprint: string;
  model_name: string;
  layout_revision: string;
  concurrent_run_quota: number;
  wave_count: number;
  waves: Array<{wave: number; parallel_tasks: number; task_ids: string[]; floors_involved: string[]}>;
  floors_touched: string[];
  departments_touched: string[];
  cross_floor_handoff_count: number;
  portal_handoffs: PortalHandoff[];
  stages: Array<{
    wave: number;
    task_id: string;
    agent_instance_id: string;
    display_name: string;
    role: string;
    department_id: string;
    floor_id: string;
    room_id: string;
    input_tokens: number;
    output_tokens: number;
    latency_ms: number;
    is_real_local_model: boolean;
  }>;
  final_report: string;
  qa_verdict: {
    reviewer_id: string;
    separation_of_duties_verified: boolean;
    stages_completed: number;
    expected_stages: number;
    verdict: string;
    iv_verified: boolean;
    human_approval_required: boolean;
  };
  total_tokens: number;
  all_real_local_model: boolean;
  any_mock_used: boolean;
};

type SearchResult = {
  query: string;
  agent_count: number;
  floor_count: number;
  agents: Array<{
    agent_instance_id: string;
    display_name: string;
    role: string;
    department_name: string;
    floor_id: string | null;
    room_id: string | null;
    operational_state: string;
  }>;
};

const NEXT_LIFECYCLE_STEP: Record<string, {target: string; label: string; needsApprover?: boolean}> = {
  PLANNED: {target: 'DRAFT', label: 'Taslağa Al (DRAFT)'},
  DRAFT: {target: 'VALIDATING', label: 'Doğrulamaya Al (VALIDATING)'},
  VALIDATING: {target: 'APPROVAL_PENDING', label: 'Onaya Gönder (APPROVAL_PENDING)'},
  APPROVAL_PENDING: {target: 'PUBLISHED', label: 'Yayımla (PUBLISHED · H01 Onayı)', needsApprover: true},
  PUBLISHED: {target: 'ACTIVE', label: 'Katı Etkinleştir (ACTIVE)'},
};

const DEPT_COLORS: Record<string, string> = {
  orchestration: '#f59e0b',
  research: '#a855f7',
  engineering: '#06b6d4',
  qa: '#10b981',
  reporting: '#3b82f6',
  analytics: '#ec4899',
  finance: '#eab308',
  sales: '#f97316',
  support: '#14b8a6',
  security: '#ef4444',
  specialized: '#8b5cf6',
  core: '#64748b',
};

function stateColor(state: string): string {
  if (state === 'COMPLETED') return '#10b981';
  if (state === 'RUNNING') return '#f59e0b';
  if (state === 'BLOCKED') return '#ef4444';
  return '#94a3b8';
}

/** DEC-28B & R05 Interactive Multi-Floor Virtual Office & Multi-Agent System Command Center. */
export default function MultiFloorOfficeCenter({
  compact = false,
  previewMode = null,
}: {
  compact?: boolean;
  previewMode?: OfficePreviewMode;
}) {
  const uid = useId();
  const [preview, setPreview] = useState(previewMode === 'atelier');
  const [sampleRoute, setSampleRoute] = useState<RouteStep[]>([]);
  const isSyntheticPreview = isSyntheticAtriumPreview(previewMode);
  const [overview, setOverview] = useState<WorldOverview | null>(null);
  const [selectedFloorId, setSelectedFloorId] = useState<string>('floor-0');
  const [floorSnapshot, setFloorSnapshot] = useState<FloorSnapshot | null>(null);
  const [floorCache, setFloorCache] = useState<Record<string, FloorSnapshot>>({});
  const [renderMode, setRenderMode] = useState<OfficeRenderMode>(preview ? 'atelier3d' : 'atrium3d');
  const [hqWing, setHqWing] = useState<HqWingFilter | null>('all');
  const [dossierOpen, setDossierOpen] = useState(false);

  useEffect(() => {
    if (isSyntheticPreview || typeof window === 'undefined') return;
    try {
      const saved = window.localStorage.getItem('aios.office.renderMode.v2');
      if (saved === 'atrium3d' || saved === 'atelier3d' || saved === '2d') {
        setRenderMode(saved);
      }
    } catch {
      // ignore storage errors
    }
  }, [isSyntheticPreview]);

  useEffect(() => {
    if (isSyntheticPreview || typeof window === 'undefined') return;
    try {
      window.localStorage.setItem('aios.office.renderMode.v2', renderMode);
    } catch {
      // ignore storage errors
    }
  }, [isSyntheticPreview, renderMode]);
  const [syntheticScenario, setSyntheticScenario] = useState<SyntheticScenarioId>('baseline_8');
  const [webglFallbackNotice, setWebglFallbackNotice] = useState<string | null>(null);
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [activityFilter, setActivityFilter] = useState<'all' | 'urgent' | 'working' | 'cafe_lounge' | 'rag_library'>('all');
  const [connectivity, setConnectivity] = useState<'FRESH' | 'STALE'>('FRESH');
  const [authRequired, setAuthRequired] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Multi-Agent Execution State
  const [blueprint, setBlueprint] = useState<'multi_floor_company' | 'core_4' | 'dynamic_delegation'>('dynamic_delegation');
  const [mode, setMode] = useState<'ollama' | 'cmux_auto' | 'cmux_codex' | 'cmux_agy' | 'mock'>('ollama');
  const [modelName, setModelName] = useState('qwen2.5-coder:3b');
  const [userRequest, setUserRequest] = useState(
    "AI Company OS çok katlı ve çoklu ajan mimarisi için teknik geçiş, pazar konumu ve risk/uyum özetini hazırla."
  );
  const [running, setRunning] = useState(false);
  const [lastRun, setLastRun] = useState<MultiAgentRunResult | null>(null);

  // R05 Route / Transfer State
  const [routeSteps, setRouteSteps] = useState<RouteStep[]>([]);
  const [routeSummary, setRouteSummary] = useState<string | null>(null);
  const [transferTargetFloor, setTransferTargetFloor] = useState<string>('floor-1');

  // Search State
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResult, setSearchResult] = useState<SearchResult | null>(null);

  const loadFloorSnapshot = useCallback(async (floorId: string) => {
    if (isSyntheticPreview) {
      setFloorCache(prev => {
        const cached = prev[floorId];
        if (cached) setFloorSnapshot(cached);
        return prev;
      });
      return;
    }
    try {
      const res = await fetch(`/api/office/floors/${encodeURIComponent(floorId)}/snapshot`, {
        method: 'GET',
        cache: 'no-store',
      });
      if (res.status === 200) {
        const snap = (await res.json()) as FloorSnapshot;
        setFloorSnapshot(snap);
        setFloorCache(prev => ({...prev, [floorId]: snap}));
        setConnectivity('FRESH');
      } else {
        setConnectivity('STALE');
      }
    } catch {
      setConnectivity('STALE');
    }
  }, [isSyntheticPreview]);

  const refreshWorld = useCallback(async (floorToLoad?: string) => {
    if (isSyntheticPreview) return;
    try {
      const res = await fetch('/api/office/world/overview', {method: 'GET', cache: 'no-store'});
      if (res.status === 401 || res.status === 403) {
        setAuthRequired(true);
        setConnectivity('STALE');
        return;
      }
      if (res.status === 200) {
        const data = (await res.json()) as WorldOverview;
        setAuthRequired(false);
        setOverview(data);
        setConnectivity('FRESH');
        const target = floorToLoad ?? selectedFloorId;
        const exists = data.floors.some(f => f.floor_id === target);
        const finalFloor = exists ? target : (data.floors[0]?.floor_id ?? 'floor-0');
        setSelectedFloorId(finalFloor);
        await loadFloorSnapshot(finalFloor);
        // Pre-fetch other authorized floors in background for 3D Multi-Floor Tower view
        void Promise.all(
          data.floors
            .filter(f => f.floor_id !== finalFloor)
            .map(async f => {
              try {
                const r = await fetch(`/api/office/floors/${encodeURIComponent(f.floor_id)}/snapshot`, {
                  method: 'GET',
                  cache: 'no-store',
                });
                if (r.status === 200) {
                  const s = (await r.json()) as FloorSnapshot;
                  setFloorCache(prev => ({...prev, [f.floor_id]: s}));
                }
              } catch {
                // non-blocking tower prefetch
              }
            })
        );
      } else {
        setConnectivity('STALE');
      }
    } catch {
      setConnectivity('STALE');
    }
  }, [isSyntheticPreview, loadFloorSnapshot, selectedFloorId]);

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get('preview') === 'atelier') {
      setPreview(true);
      const controller = new AbortController();
      fetch('/atelier-preview.json', {signal: controller.signal, cache: 'no-store'})
        .then(r => {
          if (!r.ok) throw Error();
          return r.json();
        })
        .then(data => {
          if (controller.signal.aborted) return;
          setOverview(data.overview);
          setFloorCache(data.floors);
          setFloorSnapshot(data.floors['floor-0']);
          setSampleRoute(data.route.steps);
        })
        .catch(() => {
          if (!controller.signal.aborted) setErrorMsg('PREVIEW_UNAVAILABLE');
        });
      return () => controller.abort();
    }
    if (isSyntheticPreview) {
      const dataset = createSyntheticAtriumDataset(syntheticScenario);
      const snaps = dataset.snapshots as Record<string, FloorSnapshot>;
      setOverview(dataset.overview as WorldOverview);
      setFloorCache(snaps);
      setSelectedFloorId('floor-0');
      setFloorSnapshot(snaps['floor-0'] ?? null);
      setSelectedAgentId(null);
      setSearchQuery('');
      setSearchResult(null);
      setConnectivity('FRESH');
      return;
    }
    void refreshWorld('floor-0');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isSyntheticPreview, previewMode, syntheticScenario]);

  useEffect(() => {
    if (isSyntheticPreview || previewMode === 'atelier') return;
    let cursor=0, stopped=false, running=false;
    const controller = new AbortController();
    const sync = async () => {
      if (running || stopped || document.hidden) return;
      running=true;
      try {
        const response=await fetch('/api/office/projection?since='+cursor,
          {cache:'no-store',signal:controller.signal});
        if (!response.ok) {
          if (!stopped) setConnectivity('STALE');
          if (!stopped && (response.status===401 || response.status===403)) {
            setAuthRequired(true);
            setOverview(null);
            setFloorCache({});
            setFloorSnapshot(null);
          }
          cursor=0;
          return;
        }
        const projection=await response.json();
        if (stopped) return;
        if (cursor!==projection.last_seq || projection.resynced) {
          await refreshWorld(selectedFloorId);
          cursor=projection.last_seq;
        }
      } catch {cursor=0; if (!stopped) setConnectivity('STALE');}
      finally {running=false;}
    };
    const timer=window.setInterval(sync,5000);
    window.addEventListener('online',sync);
    document.addEventListener('visibilitychange',sync);
    return () => {
      stopped=true;
      controller.abort();
      window.clearInterval(timer);
      window.removeEventListener('online',sync);
      document.removeEventListener('visibilitychange',sync);
    };
  },[refreshWorld,selectedFloorId,isSyntheticPreview,previewMode]);

  // Live SSE /api/office/stream subscription for Eco-Rotunda 3D 9-state & heartbeat updates
  useEffect(() => {
    if (preview || isSyntheticPreview || typeof EventSource === 'undefined') return;
    let closed = false;
    const es = new EventSource('/api/office/stream');

    const applySsePayload = (event: MessageEvent) => {
      if (closed || typeof event.data !== 'string') return;
      try {
        const parsed = JSON.parse(event.data) as Record<string, unknown>;
        const rawItems: Array<Record<string, unknown>> = [];
        for (const key of ['agents', 'placements', 'sessions']) {
          const list = parsed[key];
          if (Array.isArray(list)) {
            for (const item of list) {
              if (item && typeof item === 'object') rawItems.push(item as Record<string, unknown>);
            }
          }
        }
        const seqVal =
          typeof parsed.seq === 'number'
            ? parsed.seq
            : typeof parsed.latest_seq === 'number'
              ? parsed.latest_seq
              : typeof parsed.last_applied_seq === 'number'
                ? parsed.last_applied_seq
                : null;
        if (seqVal !== null) {
          setConnectivity('FRESH');
          setOverview(prev => (prev && seqVal > prev.last_applied_seq ? {...prev, last_applied_seq: seqVal} : prev));
        }
        if (rawItems.length === 0) return;

        const patchMap = new Map<string, Record<string, unknown>>();
        for (const item of rawItems) {
          const id = String(item.agent_instance_id ?? item.agent_id ?? item.id ?? '').trim();
          if (id) patchMap.set(id, item);
        }
        if (patchMap.size === 0) return;

        const nowIso = new Date().toISOString();
        const patchAgentList = (agents: FloorAgent[]): FloorAgent[] => {
          let mutated = false;
          const next = agents.map(ag => {
            const p = patchMap.get(ag.agent_instance_id);
            if (!p) return ag;
            mutated = true;
            const rawState = String(p.canonical_state ?? p.operational_state ?? p.state ?? p.status ?? ag.operational_state);
            const rawLease = typeof p.lease_status === 'string' ? p.lease_status.toUpperCase() : ag.lease_status;
            const lease = rawLease === 'ACTIVE' || rawLease === 'STALE' || rawLease === 'EXPIRED' ? rawLease : ag.lease_status;
            return {
              ...ag,
              operational_state: rawState,
              canonical_state: normalizeCanonicalAgentState(rawState, lease),
              lease_status: lease,
              last_heartbeat_at: typeof p.last_heartbeat_at === 'string' ? p.last_heartbeat_at : nowIso,
              active_model: typeof p.active_model === 'string' ? p.active_model : typeof p.model_name === 'string' ? p.model_name : ag.active_model,
              handoff_target_room_id: typeof p.handoff_target_room_id === 'string' ? p.handoff_target_room_id : ag.handoff_target_room_id,
            };
          });
          return mutated ? next : agents;
        };

        setFloorSnapshot(prev => (prev ? {...prev, agents: patchAgentList(prev.agents)} : prev));
        setFloorCache(prev => {
          let anyChanged = false;
          const nextCache: Record<string, FloorSnapshot> = {};
          for (const [fid, snap] of Object.entries(prev)) {
            const patched = patchAgentList(snap.agents);
            if (patched !== snap.agents) {
              anyChanged = true;
              nextCache[fid] = {...snap, agents: patched};
            } else {
              nextCache[fid] = snap;
            }
          }
          return anyChanged ? nextCache : prev;
        });
      } catch {
        // Ignore malformed SSE frames cleanly
      }
    };

    es.addEventListener('resync', applySsePayload as EventListener);
    es.addEventListener('projection', applySsePayload as EventListener);
    es.onmessage = applySsePayload;
    return () => {
      closed = true;
      es.removeEventListener('resync', applySsePayload as EventListener);
      es.removeEventListener('projection', applySsePayload as EventListener);
      es.close();
    };
  }, [preview, isSyntheticPreview]);

  // B-AT-16: Switching floor clears prior floor visual state & lazy-loads ONLY selected floor snapshot
  async function handleSelectFloor(floorId: string) {
    // Virtual unified HQ view is never a physical floor snapshot
    if (!floorId || floorId === 'hq-unified') {
      return;
    }
    setSelectedFloorId(floorId);
    setSelectedAgentId(null);
    setRouteSteps([]);
    setRouteSummary(null);
    if (preview) {
      setSearchQuery('');
      setSearchResult(null);
      setFloorSnapshot(floorCache[floorId] ?? null);
      return;
    }
    if (isSyntheticPreview) {
      setFloorSnapshot(floorCache[floorId] ?? null);
      return;
    }
    setFloorSnapshot(null);
    await loadFloorSnapshot(floorId);
  }

  async function handleExecuteMultiAgent() {
    if (preview) {
      setErrorMsg('PREVIEW_READ_ONLY');
      return;
    }
    if (isSyntheticPreview) return;
    setRunning(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await fetch('/api/office/multi-agent/execute', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          user_request: userRequest,
          blueprint,
          mode,
          model_name:
            mode === 'ollama'
              ? modelName
              : mode === 'cmux_auto'
                ? `cmux:auto+${modelName}`
                : mode === 'cmux_codex'
                  ? 'cmux:codex'
                  : mode === 'cmux_agy'
                    ? 'cmux:agy'
                    : 'mock-v1',
          concurrent_run_quota: 3,
          max_output_tokens_per_stage: 96,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 && typeof data.workitem_id === 'string') {
        const run = data as unknown as MultiAgentRunResult;
        setLastRun(run);
        setStatusMsg(
          `Çoklu ajan görevi tamamlandı (${run.workitem_id}): ${run.stages.length} ajan, ${run.floors_touched.length} kat, ${run.cross_floor_handoff_count} katlar arası portal geçişi.`
        );
        await refreshWorld(selectedFloorId);
      } else {
        setErrorMsg(String(data.reason ?? `HTTP ${res.status}`));
      }
    } catch {
      setErrorMsg('OFFICE_BACKEND_UNREACHABLE');
      setConnectivity('STALE');
    } finally {
      setRunning(false);
    }
  }

  async function handleTransitionFloor(floor: FloorSummary) {
    if (preview) {
      setErrorMsg('PREVIEW_READ_ONLY');
      return;
    }
    if (isSyntheticPreview) return;
    const next = NEXT_LIFECYCLE_STEP[floor.lifecycle];
    if (!next || !overview) return;
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await fetch(`/api/office/floors/${encodeURIComponent(floor.floor_id)}/transition`, {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          target_state: next.target,
          base_revision: overview.active_revision,
          confirm_publish: next.needsApprover === true,
          has_validation_pass: true,
          asset_license_verified: true,
          reason: `ui_lifecycle_advance_${next.target.toLowerCase()}`,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200) {
        setStatusMsg(`Kat geçişi doğrulandı: ${floor.floor_id} (${floor.lifecycle} → ${next.target}) · revizyon ${String(data.layout_revision)}`);
        await refreshWorld(floor.floor_id);
      } else {
        setErrorMsg(String(data.reason ?? `HTTP ${res.status}`));
      }
    } catch {
      setErrorMsg('FLOOR_TRANSITION_FAILED');
    }
  }

  async function handleCrossFloorTransfer(agent: FloorAgent) {
    if (preview) {
      setErrorMsg('PREVIEW_READ_ONLY');
      return;
    }
    if (isSyntheticPreview || !overview) return;
    setErrorMsg(null);
    setStatusMsg(null);
    // Load target floor snapshot to pick first available station
    try {
      const snapRes = await fetch(`/api/office/floors/${encodeURIComponent(transferTargetFloor)}/snapshot`, {
        method: 'GET',
        cache: 'no-store',
      });
      if (snapRes.status !== 200) {
        setErrorMsg('TARGET_FLOOR_UNAVAILABLE');
        return;
      }
      const targetSnap = (await snapRes.json()) as FloorSnapshot;
      const occupiedStations = new Set(targetSnap.agents.map(a => a.station_id));
      const freeStation = targetSnap.stations.find(
        s => !occupiedStations.has(s.station_id) && s.station_type === 'WORKSTATION'
      );
      if (!freeStation) {
        setErrorMsg('TARGET_FLOOR_NO_FREE_WORKSTATION');
        return;
      }
      const moveRes = await fetch('/api/office/placements/move', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          agent_instance_id: agent.agent_instance_id,
          target_floor_id: transferTargetFloor,
          target_room_id: freeStation.room_id,
          target_station_id: freeStation.station_id,
          reason: 'cross_floor_portal_reassignment',
        }),
      });
      const moveData = (await moveRes.json()) as Record<string, unknown>;
      if (moveRes.status === 200) {
        const route = moveData.route as {steps?: RouteStep[]; portal_transitions?: Array<{portal_id: string}>} | null;
        const portalNames = (route?.portal_transitions ?? []).map(p => p.portal_id).join(', ') || 'kat içi';
        setStatusMsg(
          `${agent.display_name} başarıyla taşındı: ${agent.floor_id} → ${transferTargetFloor} (${freeStation.room_id} / ${freeStation.station_id}) · Portal: ${portalNames}`
        );
        await refreshWorld(transferTargetFloor);
        setSelectedAgentId(agent.agent_instance_id);
        if (route?.steps) {
          setRouteSteps(route.steps.filter(s => s.floor_id === transferTargetFloor));
          setRouteSummary(`R05 Portal Rotası: ${route.steps.length} düğüm · Portal: ${portalNames}`);
        }
      } else {
        setErrorMsg(String(moveData.reason ?? `HTTP ${moveRes.status}`));
      }
    } catch {
      setErrorMsg('TRANSFER_BACKEND_ERROR');
    }
  }

  async function handleComputeCrossFloorRouteDemo() {
    if (preview) {
      if (selectedFloorId !== 'floor-0') {
        setErrorMsg('PREVIEW_ROUTE_FLOOR_0');
        return;
      }
      setRouteSteps(sampleRoute.filter(s => s.floor_id === selectedFloorId));
      setRouteSummary('Katlar arası rota · ' + sampleRoute.length + ' düğüm · Kat 0 → Kat 2');
      return;
    }
    if (isSyntheticPreview || !overview) return;
    setErrorMsg(null);
    setStatusMsg(null);
    setRouteSummary('Katlar arası rota için lütfen ajan seçip hedef kata transfer başlatın.');
  }

  async function handleAuthorizedAgentAction(
    agent: FloorAgent,
    action: AuthorizedAgentActionType
  ): Promise<{ok: boolean; reason?: string}> {
    if (preview || isSyntheticPreview || !overview || !atriumSceneModel.mutationCapabilities.canApprove) {
      return {ok: false, reason: 'MUTATION_DISABLED_IN_CURRENT_MODE'};
    }
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const actorPrincipalId = overview.action_context?.actor_principal_id?.trim() ?? '';
      const evidenceDigest = overview.action_context?.evidence_by_agent?.[agent.agent_instance_id]?.trim() ?? '';
      if (!actorPrincipalId || !evidenceDigest) {
        setErrorMsg('ACTION_CONTEXT_UNAVAILABLE');
        return {ok: false, reason: 'ACTION_CONTEXT_UNAVAILABLE'};
      }
      const reason = `office_ui_${action}_${agent.agent_instance_id}`;
      const result = await executeAuthorizedAgentAction({
        agentInstanceId: agent.agent_instance_id,
        action,
        actorPrincipalId,
        evidenceDigest,
        reason,
        expectedLayoutRevision: overview.active_revision,
        isSyntheticPreview,
      });
      if (result.ok) {
        setStatusMsg(
          `Yetkili işlem doğrulandı (${result.policyRuleId ?? action.toUpperCase()}): ${agent.display_name} (${result.priorState} → ${result.nextState}) · Kanıt: ${result.decisionEvidenceDigest?.slice(0, 22) ?? 'sha256'}...`
        );
        await refreshWorld(selectedFloorId);
        return {ok: true};
      }
      const failReason = result.reason ?? `ACTION_DENIED_${result.status}`;
      setErrorMsg(failReason);
      return {ok: false, reason: failReason};
    } catch {
      setErrorMsg('AGENT_ACTION_EXECUTION_FAILED');
      return {ok: false, reason: 'AGENT_ACTION_EXECUTION_FAILED'};
    }
  }


  async function handleSearch(q: string) {
    setSearchQuery(q);
    if (preview) {
      const term = q.trim().toLocaleLowerCase('tr');
      const agents = Object.values(floorCache).flatMap(f =>
        f.agents.filter(a =>
          [f.floor.name, a.display_name, a.department_name, a.role].join(' ').toLocaleLowerCase('tr').includes(term)
        )
      );
      setSearchResult(
        term ? {query: q, agents, agent_count: agents.length, floor_count: new Set(agents.map(a => a.floor_id)).size} : null
      );
      return;
    }
    const trimmed = q.trim();
    if (!trimmed) {
      setSearchResult(null);
      return;
    }
    if (isSyntheticPreview) {
      const needle = trimmed.toLowerCase();
      const allAgents = Object.values(floorCache).flatMap(s => s.agents);
      const matched = allAgents.filter(
        a =>
          a.display_name.toLowerCase().includes(needle) ||
          a.agent_instance_id.toLowerCase().includes(needle) ||
          a.department_name.toLowerCase().includes(needle) ||
          a.role.toLowerCase().includes(needle)
      );
      const floors = new Set(matched.map(a => a.floor_id));
      setSearchResult({
        query: trimmed,
        agent_count: matched.length,
        floor_count: floors.size,
        agents: matched.map(a => ({
          agent_instance_id: a.agent_instance_id,
          display_name: a.display_name,
          role: a.role,
          department_name: a.department_name,
          floor_id: a.floor_id,
          room_id: a.room_id,
          operational_state: a.operational_state,
        })),
      });
      return;
    }
    try {
      const res = await fetch(`/api/office/search?q=${encodeURIComponent(trimmed)}`, {
        method: 'GET',
        cache: 'no-store',
      });
      if (res.status === 200) {
        setSearchResult((await res.json()) as SearchResult);
      }
    } catch {
      setSearchResult(null);
    }
  }

  const activeFloors = useMemo(
    () => (overview?.floors ?? []).filter(f => f.lifecycle === 'ACTIVE'),
    [overview]
  );

  const selectedFloorSummary = useMemo(
    () => (overview?.floors ?? []).find(f => f.floor_id === selectedFloorId) ?? null,
    [overview, selectedFloorId]
  );

  const selectedAgent = useMemo(
    () => (floorSnapshot?.agents ?? []).find(a => a.agent_instance_id === selectedAgentId) ?? null,
    [floorSnapshot, selectedAgentId]
  );

  const layers3D: Office3DFloorLayer[] = useMemo(() => {
    const snaps = Object.values(floorCache);
    if (floorSnapshot && !floorCache[floorSnapshot.floor.floor_id]) {
      snaps.push(floorSnapshot);
    }
    return snaps
      .sort((a, b) => a.floor.floor_index - b.floor.floor_index)
      .map(s => ({
        floor_id: s.floor.floor_id,
        floor_index: s.floor.floor_index,
        name: s.floor.name,
        lifecycle: s.floor.lifecycle,
        bounds_width: s.floor.bounds_width,
        bounds_height: s.floor.bounds_height,
        portal_anchor: s.floor.portal_anchor ?? {x: 6, y: 4},
        rooms: s.rooms,
        stations: s.stations,
        agents: s.agents.map(ag => ({
          ...ag,
          canonical_state: ag.canonical_state ?? normalizeCanonicalAgentState(ag.operational_state, ag.lease_status),
          lease_status: ag.lease_status,
          active_model: ag.active_model,
          handoff_target_room_id: ag.handoff_target_room_id,
        })),
      }));
  }, [floorCache, floorSnapshot]);

  const atriumSceneModel = useMemo(
    () =>
      adaptOfficeSnapshotsToAtrium({
        layers: layers3D,
        portals: overview?.portals,
        isSyntheticPreview: isSyntheticPreview || preview,
        connectivity,
        activeRevision: overview?.active_revision,
        lastAppliedSeq: overview?.last_applied_seq,
      }),
    [layers3D, overview, isSyntheticPreview, preview, connectivity]
  );

  const showCompanyHq = renderMode === 'atrium3d' && hqWing !== null && !preview && !isSyntheticPreview;
  const roster = useHqRoster(atriumSceneModel.layers, showCompanyHq && overview && floorSnapshot
    ? JSON.stringify([overview.world_id, overview.active_revision, overview.last_applied_seq, overview.visible_agent_count])
    : null);
  useEffect(() => {
    if (!isTemplateId(selectedAgentId)) return;
    const match = roster.hq?.agents.find(a => a.agent_instance_id === selectedAgentId);
    if (!match || !hqWing || !isZoneVisibleForWing(match.room_id, hqWing)) setSelectedAgentId(null);
  }, [roster.hq, selectedAgentId, hqWing]);

  // SVG scale: 12 cols x 8 rows -> 720 x 480 (60px per cell)
  const cellPx = 60;

  return (
    <section
      className="panel"
      aria-label="Çok Katlı ve Çoklu Ajan Sistemi Komuta Merkezi"
      data-testid="multi-floor-office-center"
    >
      <div className="bar">
        <div>
          <div className="eyebrow">ÇOK KATLI SANAL OFİS</div>
          <h2>
            {compact
              ? 'Çok Katlı Ofis Görünümü'
              : 'Çok Katlı AI Şirketi Binası'}
          </h2>
        </div>
        {preview && <a className="pill" href="/office">Şirket ofisine geç</a>}
        {!preview && !overview && <a className="pill" href="/office?preview=atelier">Örnek ofisi aç →</a>}
        <span className="pill" data-testid="multi-floor-connectivity-pill">
          {preview
            ? 'Örnek ofis · Salt okunur'
            : isSyntheticPreview
              ? OFFICE_PREVIEW_POLICIES.atrium3d.badgeLabel
              : overview && connectivity === 'FRESH'
                ? `CANLI · ${overview?.active_revision ?? 'rev-1'} · seq ${overview?.last_applied_seq ?? 0}`
                : 'STALE · YENİDEN EŞİTLEME GEREKLİ'}
        </span>
      </div>

      {isSyntheticPreview && (
        <div
          className="notice"
          style={{marginBottom: '0.6rem', borderLeft: '3px solid #f59e0b', display: 'block'}}
          data-testid="atrium-synthetic-banner"
        >
          <div>
            <strong>İzole Atrium 3D Önizleme (?preview=atrium3d):</strong> Gösterilen kat, oda ve ajan verileri{' '}
            <strong>sentetiktir</strong>. Canlı Office API çağrıları ile onay, ret, transfer ve yeniden deneme işlemleri bu modda kapalıdır.
          </div>
        </div>
      )}

      {/* B-08.3 Breadcrumb: Building -> Floor -> Department/Room -> Agent */}
      <div
        className="chips"
        style={{alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', marginBottom: '0.6rem'}}
        data-testid="multi-floor-breadcrumb"
      >
        <div style={{fontSize: '0.85rem', opacity: 0.92}}>
          <strong>{overview?.building_name ?? 'AI Company OS HQ'}</strong>
          {' → '}
          <span>{selectedFloorSummary?.name ?? selectedFloorId}</span>
          {selectedAgent && (
            <>
              {' → '}
              <span>{selectedAgent.department_name}</span>
              {' → '}
              <strong>{selectedAgent.display_name}</strong>
            </>
          )}
        </div>
        <div style={{fontSize: '0.8rem', opacity: 0.85}}>
          Aktif Kat: <strong>{overview?.active_floor_count ?? 0}</strong>/{overview?.floor_count ?? 0}
          {' · '}
          Atanmış ajan: <strong>{overview?.visible_agent_count ?? 0}</strong>
          {roster.hq && roster.enabled && roster.templates > 0 && (
            <> · Katalog rolü: <strong>{roster.templates}</strong> · HQ toplamı: <strong>{roster.hq.agents.length}</strong></>
          )}

        </div>
      </div>

      {/* B-08.3 & B-08.4 Authorized Search */}
      <div style={{display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.75rem', alignItems: 'center'}}>
        <input
          type="search"
          aria-label="Kat, departman veya ajan ara"
          data-testid="multi-floor-search-input"
          placeholder="Kat, departman veya ajan ara..."
          value={searchQuery}
          onChange={e => void handleSearch(e.target.value)}
          style={{
            flex: '1 1 240px',
            padding: '0.45rem 0.65rem',
            borderRadius: '6px',
            border: '1px solid var(--border, #3c465e)',
            background: 'rgba(15, 23, 42, 0.5)',
            color: 'inherit',
          }}
        />
        <button
          type="button"
          aria-pressed={renderMode === 'atelier3d'}
          data-testid="toggle-3d-office-btn"
          onClick={() => setRenderMode('atelier3d')}
        >
          Atelier 3D
        </button>
        <button
          type="button"
          aria-pressed={renderMode === 'atrium3d'}
          data-testid="toggle-atrium-3d-office-btn"
          onClick={() => {
            setWebglFallbackNotice(null);
            setRenderMode('atrium3d');
          }}
        >
          Atrium 3D
        </button>
        <button
          type="button"
          aria-pressed={renderMode === '2d'}
          data-testid="toggle-2d-office-btn"
          onClick={() => setRenderMode('2d')}
        >
          2D Kat Planı
        </button>
        <button type="button" disabled={!overview || (preview && selectedFloorId !== 'floor-0')} onClick={() => void handleComputeCrossFloorRouteDemo()} data-testid="r05-route-button">
          Rotayı göster
        </button>
        {!preview && !isSyntheticPreview && (
          <button type="button" onClick={() => void refreshWorld(selectedFloorId)}>
            Binayı yenile
          </button>
        )}
      </div>

      {searchResult && (
        <div className="notice" style={{marginBottom: '0.75rem'}} data-testid="multi-floor-search-results">
          Arama ({searchResult.query}): <strong>{searchResult.agent_count}</strong> yetkili ajan ·{' '}
          <strong>{searchResult.floor_count}</strong> yetkili kat{' '}
          {searchResult.agents.slice(0, 6).map(a => (
            <button
              key={a.agent_instance_id}
              type="button"
              style={{marginLeft: '0.4rem', fontSize: '0.78rem'}}
              onClick={() => {
                if (a.floor_id) {
                  void handleSelectFloor(a.floor_id).then(() => setSelectedAgentId(a.agent_instance_id));
                }
              }}
            >
              {a.display_name} ({overview?.floors.find(f=>f.floor_id===a.floor_id)?.name.split(' · ')[0] ?? 'Atanmamış'})
            </button>
          ))}
        </div>
      )}

      {/* B-10.1 Lazy Floor Switcher */}
      <div
        role="group"
        aria-label="Çok katlı bina kat seçici"
        className="chips"
        style={{flexWrap: 'wrap', gap: '0.45rem', marginBottom: '0.8rem'}}
        data-testid="multi-floor-selector"
      >
        {(overview?.floors ?? []).map(f => {
          const isSelected = f.floor_id === selectedFloorId;
          return (
            <button
              key={f.floor_id}
              type="button"
              aria-pressed={isSelected}
              data-testid={`floor-tab-${f.floor_id}`}
              className="floor-tab-btn"
              onClick={() => void handleSelectFloor(f.floor_id)}
            >
              <span
                className={`floor-status-dot ${f.lifecycle === 'ACTIVE' ? 'is-active' : 'is-planned'}`}
                aria-hidden="true"
              />
              {f.name} {f.lifecycle === 'PLANNED' && !f.name.includes('Planlanan') ? '· Planlanan ' : ''}({f.visible_agent_count} ajan)
            </button>
          );
        })}
      </div>

      {statusMsg && (
        <div className="notice" style={{marginBottom: '0.7rem', borderLeft: '3px solid #10b981'}} data-testid="multi-floor-status-msg">
          {statusMsg}
        </div>
      )}
      {routeSummary && (
        <div className="notice" style={{marginBottom: '0.7rem', borderLeft: '3px solid #38bdf8'}} data-testid="multi-floor-route-summary">
          {routeSummary}
        </div>
      )}
      {errorMsg && (
        <div className="notice" style={{marginBottom: '0.7rem', borderLeft: '3px solid #ef4444'}} data-testid="multi-floor-error-msg">
          İşlem durduruldu (fail-closed): <strong>{errorMsg}</strong>
        </div>
      )}

      {/* Floor Lifecycle Advancement Bar for non-ACTIVE floors (B-06.1) */}
      {!preview && !isSyntheticPreview && selectedFloorSummary && NEXT_LIFECYCLE_STEP[selectedFloorSummary.lifecycle] && (
        <div
          className="notice"
          style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.8rem'}}
          data-testid="floor-lifecycle-bar"
        >
          <span>
            Bu kat şu anda <strong>{selectedFloorSummary.lifecycle}</strong> aşamasında (canlı ajan rotası kapalı).
          </span>
          <button
            type="button"
            data-testid="floor-lifecycle-advance-btn"
            onClick={() => void handleTransitionFloor(selectedFloorSummary)}
          >
            {NEXT_LIFECYCLE_STEP[selectedFloorSummary.lifecycle].label}
          </button>
        </div>
      )}

      {webglFallbackNotice && (
        <div className="notice" style={{marginBottom: '0.7rem', borderLeft: '3px solid #f59e0b'}} data-testid="atrium-webgl-fallback-notice">
          {webglFallbackNotice}
        </div>
      )}

      {/* Interactive Atelier 3D, Atrium 3D, or 2D Architectural SVG Floor Plan */}
      <div className="office-stage-layout">
        <div className="office-stage-frame">
          {floorSnapshot ? (
            renderMode === 'atelier3d' ? (
              <Office3DViewport
                layers={layers3D}
                selectedFloorId={selectedFloorId}
                selectedAgentId={selectedAgentId}
                running={running}
                routeSteps={routeSteps}
                onSelectAgent={(aid, fid) => {
                  if (fid !== selectedFloorId) {
                    void handleSelectFloor(fid).then(() => setSelectedAgentId(aid));
                  } else {
                    setSelectedAgentId(aid);
                  }
                }}
                onSelectFloor={fid => {
                  if (fid !== selectedFloorId) void handleSelectFloor(fid);
                }}
              />
            ) : renderMode === 'atrium3d' ? (
              <AtriumCanvas
                layers={atriumSceneModel.layers}
                companyHq={roster.hq}
                onHqWingChange={setHqWing}
                selectedFloorId={selectedFloorId}
                selectedAgentId={selectedAgentId}
                isSyntheticPreview={isSyntheticPreview}
                scenario={syntheticScenario}
                onScenarioChange={isSyntheticPreview ? setSyntheticScenario : undefined}
                dataSource={atriumSceneModel.dataSource}
                freshness={atriumSceneModel.freshness}
                activeRevision={atriumSceneModel.activeRevision}
                lastAppliedSeq={atriumSceneModel.lastAppliedSeq}
                capacityReport={atriumSceneModel.capacityReport}
                mutationCapabilities={atriumSceneModel.mutationCapabilities}
                activeWaveHighlight={(
                  running || lastRun
                    ? ({
                        workitemId: lastRun?.workitem_id ?? 'live-wave',
                        blueprint: lastRun?.blueprint ?? 'multi_floor_company',
                        running,
                        waveCount: lastRun?.wave_count ?? 1,
                        handoffCount: lastRun?.cross_floor_handoff_count ?? 0,
                        waves: (lastRun?.waves ?? []).map(w => ({
                          wave: w.wave,
                          floors: w.floors_involved,
                          agentIds: (lastRun?.stages ?? [])
                            .filter(s => s.wave === w.wave)
                            .map(s => s.agent_instance_id),
                        })),
                      } satisfies AtriumActiveWaveHighlight)
                    : null
                )}
                onAuthorizedAgentAction={
                  isSyntheticPreview
                    ? undefined
                    : async (aid, action) => {
                        const allCachedAgents = Object.values(floorCache).flatMap(s => s.agents);
                        const targetAgent =
                          floorSnapshot?.agents.find(a => a.agent_instance_id === aid) ??
                          allCachedAgents.find(a => a.agent_instance_id === aid);
                        if (!targetAgent) {
                          setErrorMsg(`AGENT_NOT_FOUND_${aid}`);
                          return {ok: false, reason: 'AGENT_NOT_FOUND'};
                        }
                        return await handleAuthorizedAgentAction(targetAgent, action);
                      }
                }
                onSelectAgent={(aid, fid) => {
                  if (fid === 'hq-unified' || fid === selectedFloorId) {
                    setSelectedAgentId(aid);
                  } else {
                    void handleSelectFloor(fid).then(() => setSelectedAgentId(aid));
                  }
                }}
                onSelectFloor={fid => {
                  if (fid !== 'hq-unified' && fid !== selectedFloorId) {
                    void handleSelectFloor(fid);
                  }
                }}
                onWebGLFallback={reason => {
                  setWebglFallbackNotice(`WebGL kullanılamadı (${reason}); otomatik olarak 2D Kat Planı görünümüne geçildi.`);
                  setRenderMode('2d');
                }}
              />
            ) : (
            <svg
              viewBox={`0 0 ${floorSnapshot.floor.bounds_width * cellPx} ${floorSnapshot.floor.bounds_height * cellPx}`}
              role="img"
              aria-label={`${floorSnapshot.floor.name} kat planı`}
              data-testid="multi-floor-svg-map"
              style={{width: '100%', height: 'auto', display: 'block'}}
            >
              {/* Main corridor band (y=3..5) */}
              <rect x={0} y={3 * cellPx} width={12 * cellPx} height={2 * cellPx} fill="#162033" />
              <text x={14} y={3 * cellPx + 22} fill="#64748b" fontSize={11} fontWeight={600}>
                ANA GEÇİŞ KORİDORU · R05 PATHGRAPH ({floorSnapshot.layout_revision})
              </text>

              {/* Rooms */}
              {floorSnapshot.rooms.map(rm => {
                const accent = DEPT_COLORS[rm.department_slug] ?? '#64748b';
                const isPassive = rm.lifecycle === 'RESERVED' || rm.lifecycle === 'PLANNED' || rm.lifecycle === 'DRAFT';
                return (
                  <g key={rm.room_id}>
                    <rect
                      x={rm.x * cellPx + 4}
                      y={rm.y * cellPx + 4}
                      width={rm.w * cellPx - 8}
                      height={rm.h * cellPx - 8}
                      rx={8}
                      fill={isPassive ? '#131b2c' : '#1b263d'}
                      stroke={accent}
                      strokeWidth={isPassive ? 1.5 : 2}
                      strokeDasharray={isPassive ? '6 4' : undefined}
                    />
                    <text x={rm.x * cellPx + 12} y={rm.y * cellPx + 24} fill="#e2e8f0" fontSize={12} fontWeight={700}>
                      {rm.name}
                    </text>
                    <text x={rm.x * cellPx + 12} y={rm.y * cellPx + 40} fill={accent} fontSize={10}>
                      {rm.room_type} · {rm.lifecycle}
                    </text>
                  </g>
                );
              })}

              {/* OfficeFloorPortal (Elevator Core at corridor 6,4) */}
              {(() => {
                const px = (floorSnapshot.floor.portal_anchor?.x ?? 6) * cellPx;
                const py = (floorSnapshot.floor.portal_anchor?.y ?? 4) * cellPx;
                const activePortals = floorSnapshot.portals.filter(p => p.lifecycle === 'ACTIVE').length;
                return (
                  <g>
                    <rect
                      x={px - 24}
                      y={py - 18}
                      width={108}
                      height={46}
                      rx={6}
                      fill={activePortals > 0 ? '#0f2942' : '#1e293b'}
                      stroke={activePortals > 0 ? '#38bdf8' : '#64748b'}
                      strokeWidth={2}
                    />
                    <text x={px + 30} y={py + 2} textAnchor="middle" fill="#7dd3fc" fontSize={10} fontWeight={700}>
                      ASANSÖR PORTALI
                    </text>
                    <text x={px + 30} y={py + 16} textAnchor="middle" fill="#cbd5e1" fontSize={9}>
                      {activePortals > 0 ? `${activePortals} aktif hat` : 'PASİF / PLANLI'}
                    </text>
                  </g>
                );
              })()}

              {/* Workstations */}
              {floorSnapshot.stations.map(st => (
                <rect
                  key={st.station_id}
                  x={st.anchor_x * cellPx + 14}
                  y={st.anchor_y * cellPx + 18}
                  width={32}
                  height={24}
                  rx={4}
                  fill="#0f172a"
                  stroke="#334155"
                  strokeWidth={1}
                />
              ))}

              {/* R05 Route Overlay */}
              {routeSteps.length >= 2 && (
                <polyline
                  points={routeSteps.map(s => `${s.x * cellPx + 30},${s.y * cellPx + 30}`).join(' ')}
                  fill="none"
                  stroke="#38bdf8"
                  strokeWidth={4}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeDasharray="8 5"
                />
              )}

              {/* Live Agents on this Floor */}
              {floorSnapshot.agents.map(ag => {
                const cx = ag.anchor_x * cellPx + 30;
                const cy = ag.anchor_y * cellPx + 30;
                const isSel = ag.agent_instance_id === selectedAgentId;
                const effectiveState = running ? 'RUNNING' : ag.operational_state;
                const ring = stateColor(effectiveState);
                const isPriorityState =
                  effectiveState === 'APPROVAL_PENDING' ||
                  effectiveState === 'ERROR' ||
                  effectiveState === 'BLOCKED' ||
                  effectiveState === 'RUNNING';
                const statusTag =
                  effectiveState === 'APPROVAL_PENDING'
                    ? 'ONAY'
                    : effectiveState === 'ERROR'
                      ? 'HATA'
                      : effectiveState === 'BLOCKED'
                        ? 'BLOK'
                        : effectiveState === 'RUNNING'
                          ? 'AKTİF'
                          : null;
                const words = ag.display_name.trim().split(/\s+/).filter(w => w !== '&' && w !== 've');
                const shortName =
                  ag.display_name.length <= 13
                    ? ag.display_name
                    : words.length >= 2
                      ? `${words[0]} ${words[1].slice(0, 3)}.`
                      : `${ag.display_name.slice(0, 12)}…`;

                return (
                  <g
                    key={ag.agent_instance_id}
                    onClick={() => setSelectedAgentId(ag.agent_instance_id)}
                    style={{cursor: 'pointer'}}
                    data-testid={`svg-agent-${ag.agent_instance_id}`}
                  >
                    {isPriorityState ? (
                      <circle
                        cx={cx}
                        cy={cy}
                        r={isSel ? 25 : 21}
                        fill="none"
                        stroke={ring}
                        strokeWidth={2}
                        strokeOpacity={0.75}
                        strokeDasharray={effectiveState === 'RUNNING' ? undefined : '4 2.5'}
                      />
                    ) : null}
                    <circle
                      cx={cx}
                      cy={cy}
                      r={isSel ? 20 : 16}
                      fill={ag.department_color}
                      stroke={ring}
                      strokeWidth={isSel ? 4 : 3}
                    />
                    {isPriorityState ? (
                      <circle
                        cx={cx + 13}
                        cy={cy - 13}
                        r={5}
                        fill={ring}
                        stroke="#0b1220"
                        strokeWidth={1.5}
                      />
                    ) : null}
                    <text x={cx} y={cy + 4} textAnchor="middle" fill="#0b1220" fontSize={10} fontWeight={800}>
                      {ag.role.slice(0, 3).toUpperCase()}
                    </text>
                    <text x={cx} y={cy + 30} textAnchor="middle" fill="#f8fafc" fontSize={10} fontWeight={600}>
                      {shortName}
                    </text>
                    {statusTag ? (
                      <g data-testid={`svg-agent-status-${ag.agent_instance_id}`}>
                        <rect
                          x={cx - 21}
                          y={cy + 35}
                          width={42}
                          height={13}
                          rx={6.5}
                          fill={ring}
                        />
                        <text x={cx} y={cy + 44.5} textAnchor="middle" fill="#0b1220" fontSize={8} fontWeight={800}>
                          {statusTag}
                        </text>
                      </g>
                    ) : null}
                  </g>
                );
              })}
            </svg>
            )
          ) : (
            <div className="empty" role="status" data-testid="office-stage-empty-state">
              {authRequired
                ? 'Canlı ofisi görüntülemek için sağ üstten H01 CEO Girişi yapın.'
                : `Kat anlık görüntüsü yükleniyor (${selectedFloorId})...`}
            </div>
          )}
        </div>

        {/* Right Column: Floor Agent List + Selected Agent Context & Cross-Floor Transfer */}
        <div style={{display: 'grid', gap: '0.65rem', alignContent: 'start', maxHeight: 'clamp(620px, 78vh, 920px)', overflowY: 'auto', paddingRight: '0.2rem'}}>
          {roster.hq && hqWing && (
            <HqRosterPanel
              roster={roster}
              wing={hqWing}
              selected={selectedAgentId}
              onSelect={setSelectedAgentId}
              onActivatedAll={!preview && !isSyntheticPreview ? () => refreshWorld(selectedFloorId) : undefined}
            />
          )}
          <div className="item" data-testid="floor-agent-list">
            {(() => {
              const floorAgents = floorSnapshot?.agents ?? [];
              const floorSummary = summarizeActivityZones(
                floorAgents.map(a => ({
                  ...a,
                  operational_state: running ? 'RUNNING' : a.operational_state,
                }))
              );
              const filteredAgents = floorAgents.filter(ag => {
                const z = resolveAgentActivityZone({
                  ...ag,
                  operational_state: running ? 'RUNNING' : ag.operational_state,
                });
                if (activityFilter === 'all') return true;
                if (activityFilter === 'urgent') {
                  return z === 'ceo_approval_gate' || z === 'diagnostics_bay';
                }
                if (activityFilter === 'working') {
                  return z === 'department_desk' || z === 'sandbox_lab' || z === 'war_room';
                }
                return z === activityFilter;
              });
              const filterOptions: Array<{id: typeof activityFilter; label: string; count: number}> = [
                {id: 'all', label: 'Tümü', count: floorSummary.total},
                {id: 'urgent', label: 'Acil', count: floorSummary.ceo_approval_gate + floorSummary.diagnostics_bay},
                {id: 'working', label: 'Çalışıyor', count: floorSummary.department_desk + floorSummary.sandbox_lab + floorSummary.war_room},
                {id: 'cafe_lounge', label: 'Kafe', count: floorSummary.cafe_lounge + floorSummary.standby_pods},
                {id: 'rag_library', label: 'Kütüphane', count: floorSummary.rag_library},
              ];
              return (
                <>
                  <h3>
                    Bu Kattaki Ajanlar ({filteredAgents.length}/{floorAgents.length})
                  </h3>
                  <div style={{display: 'flex', flexWrap: 'wrap', gap: '0.3rem', marginBottom: '0.55rem'}}>
                    {filterOptions.map(opt => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setActivityFilter(opt.id)}
                        style={{
                          fontSize: '0.72rem',
                          padding: '0.2rem 0.45rem',
                          borderRadius: '999px',
                          border: activityFilter === opt.id ? '1px solid #38bdf8' : '1px solid rgba(148,163,184,0.35)',
                          background: activityFilter === opt.id ? 'rgba(56,189,248,0.18)' : 'transparent',
                          cursor: 'pointer',
                        }}
                      >
                        {opt.label} ({opt.count})
                      </button>
                    ))}
                  </div>
                  {filteredAgents.length === 0 ? (
                    <p style={{fontSize: '0.82rem', opacity: 0.8}}>
                      {floorAgents.length === 0 ? 'Bu kata henüz ajan atanmadı.' : 'Bu aktivite filtresinde ajan yok.'}
                    </p>
                  ) : (
                    <div style={{display: 'grid', gap: '0.45rem', maxHeight: 'clamp(340px, 46vh, 520px)', overflowY: 'auto', paddingRight: '0.2rem'}}>
                      {filteredAgents.map(ag => {
                        const effectiveState = running ? 'RUNNING' : ag.operational_state;
                        const zoneId = resolveAgentActivityZone({...ag, operational_state: effectiveState});
                        const zoneColor = getActivityZoneColor(zoneId);
                        return (
                          <button
                            key={ag.agent_instance_id}
                            type="button"
                            data-testid={`floor-agent-card-${ag.agent_instance_id}`}
                            onClick={() => setSelectedAgentId(ag.agent_instance_id)}
                            style={{
                              textAlign: 'left',
                              padding: '0.45rem 0.6rem',
                              borderLeft: `4px solid ${ag.department_color}`,
                              border: ag.agent_instance_id === selectedAgentId ? '2px solid #38bdf8' : undefined,
                            }}
                          >
                            <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.4rem'}}>
                              <span style={{fontWeight: 700, fontSize: '0.85rem'}}>
                                {ag.display_name} · <span style={{color: stateColor(effectiveState)}}>{effectiveState==='RUNNING' ? 'Çalışıyor' : effectiveState==='IDLE' ? 'Hazır' : effectiveState}</span>
                              </span>
                              <span
                                style={{
                                  fontSize: '0.68rem',
                                  padding: '0.1rem 0.4rem',
                                  borderRadius: '999px',
                                  border: `1px solid ${zoneColor}`,
                                  color: zoneColor,
                                  whiteSpace: 'nowrap',
                                }}
                              >
                                {getActivityZoneShortLabel(zoneId)}
                              </span>
                            </div>
                            <div style={{fontSize: '0.76rem', opacity: 0.85}}>
                              {ag.department_name}
                            </div>
                            {!preview && selectedAgentId===ag.agent_instance_id && <div style={{fontSize: '0.73rem', opacity: 0.75}}>
                              Token: {ag.last_tokens} · {ag.last_latency_ms} ms
                              {ag.is_real_local_model === true ? ' · Gerçek Yerel AI' : ag.is_real_local_model === false ? ' · Mock' : ''}
                            </div>}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </>
              );
            })()}
          </div>

          {!preview && selectedAgent && (
            <div className="item" data-testid="selected-agent-transfer-box">
              <h3>Seçili Ajan & Katlar Arası Transfer</h3>
              <p style={{fontSize: '0.8rem', marginBottom: '0.4rem'}}>
                <strong>{selectedAgent.display_name}</strong> ({selectedAgent.role}) · {selectedAgent.floor_id} / {selectedAgent.room_id}
              </p>
              <p style={{fontSize: '0.76rem', opacity: 0.8, marginBottom: '0.5rem'}}>
                Beceriler: {selectedAgent.allowed_skills.join(', ')} · Yetki transferde değişmez (B-AT-15).
              </p>
              <div style={{marginBottom: '0.5rem'}}>
                <button
                  type="button"
                  data-testid="open-agent-dossier-btn"
                  onClick={() => setDossierOpen(true)}
                >
                  Dijital Personel Dosyası (8 Sekme)
                </button>
              </div>
              {isSyntheticPreview ? (
                <p style={{fontSize: '0.76rem', opacity: 0.85}} data-testid="atrium-readonly-mutation-notice">
                  Salt okunur önizleme: kat transferi, onay, ret ve yeniden deneme işlemleri kapalıdır.
                </p>
              ) : (
                <div style={{display: 'flex', flexDirection: 'column', gap: '0.5rem'}}>
                  {atriumSceneModel.mutationCapabilities.canApprove && (
                    <div style={{display: 'flex', gap: '0.4rem', flexWrap: 'wrap'}} data-testid="faz5-policy-actions">
                      {selectedAgent.operational_state === 'APPROVAL_PENDING' && (
                        <>
                          <button
                            type="button"
                            data-testid="agent-approve-btn"
                            onClick={() => void handleAuthorizedAgentAction(selectedAgent, 'approve')}
                          >
                            Onayla (H01)
                          </button>
                          <button
                            type="button"
                            data-testid="agent-reject-btn"
                            onClick={() => void handleAuthorizedAgentAction(selectedAgent, 'reject')}
                          >
                            Reddet (H01)
                          </button>
                        </>
                      )}
                      {(selectedAgent.operational_state === 'ERROR' || selectedAgent.operational_state === 'BLOCKED') && (
                        <button
                          type="button"
                          data-testid="agent-retry-btn"
                          onClick={() => void handleAuthorizedAgentAction(selectedAgent, 'retry')}
                        >
                          Yeniden Dene (Policy)
                        </button>
                      )}
                    </div>
                  )}
                  <div style={{display: 'flex', gap: '0.4rem', flexWrap: 'wrap', alignItems: 'center'}}>
                    <select
                      aria-label="Hedef aktif kat"
                      data-testid="transfer-target-floor-select"
                      value={transferTargetFloor}
                      onChange={e => setTransferTargetFloor(e.target.value)}
                    >
                      {activeFloors
                        .filter(f => f.floor_id !== selectedAgent.floor_id)
                        .map(f => (
                          <option key={f.floor_id} value={f.floor_id}>
                            {f.name}
                          </option>
                        ))}
                    </select>
                    <button
                      type="button"
                      data-testid="transfer-agent-button"
                      onClick={() => void handleCrossFloorTransfer(selectedAgent)}
                    >
                      Portalla Kata Taşı
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Multi-Agent Parallel-Wave Multi-Floor Execution Runner (hidden in isolated read-only preview) */}
      {!preview && !isSyntheticPreview && (
      <details
        className="office-runner-drawer"
        open={Boolean(lastRun) || running}
        data-testid="multi-agent-runner-box"
      >
        <summary>
          <span>Çoklu Ajan Paralel Dalga Yürütücüsü</span>
          <span className="pill">
            {lastRun
              ? lastRun.any_mock_used
                ? 'SENTETİK MOCK · GERÇEK AI DEĞİL'
                : lastRun.all_real_local_model
                  ? 'GERÇEK YEREL OLLAMA · ÜCRETSİZ'
                  : 'CMUX AKTİF · CODEX / ANTIGRAVITY / HİBRİT'
              : 'İsteğe bağlı araç · Aç'}
          </span>
        </summary>
        <div className="office-runner-body">

        <div style={{display: 'grid', gap: '0.55rem'}}>
          <label htmlFor={`${uid}-req`} style={{fontSize: '0.82rem', fontWeight: 600}}>
            Şirket Görev Talebi (Çoklu Ajan & Çok Katlı Delegasyon)
          </label>
          <textarea
            id={`${uid}-req`}
            data-testid="multi-agent-request-input"
            rows={2}
            value={userRequest}
            onChange={e => setUserRequest(e.target.value)}
            style={{width: '100%', padding: '0.5rem', borderRadius: '6px', border: '1px solid var(--border, #444)'}}
          />
          <div className="chips" style={{flexWrap: 'wrap', gap: '0.5rem', alignItems: 'center'}}>
            <select
              aria-label="Çoklu ajan mimari şablonu"
              data-testid="multi-agent-blueprint-select"
              value={blueprint}
              onChange={e => setBlueprint(e.target.value as 'multi_floor_company' | 'core_4' | 'dynamic_delegation')}
            >
              <option value="dynamic_delegation">Dinamik Alt-Delegasyon (Orkestratör → Göreve Göre Uzman Seçimi)</option>
              <option value="multi_floor_company">Çok Katlı Şirket (6 Ajan · 3 Kat · Paralel Dalgalar)</option>
              <option value="core_4">Çekirdek Kat G0 (4 Ajan · Kat 0 · Paralel Dalga)</option>
            </select>
            <select
              aria-label="Model motoru"
              data-testid="multi-agent-mode-select"
              value={mode}
              onChange={e => setMode(e.target.value as 'ollama' | 'cmux_auto' | 'cmux_codex' | 'cmux_agy' | 'mock')}
            >
              <option value="ollama">Yerel Ollama (Gerçek AI · Ücretsiz)</option>
              <option value="cmux_auto">CMUX Otomatik Hibrit (Ollama + Codex + Antigravity)</option>
              <option value="cmux_codex">CMUX · Codex</option>
              <option value="cmux_agy">CMUX · Antigravity</option>
              <option value="mock">Sentetik Mock (Hızlı Doğrulama)</option>
            </select>
            {(mode === 'ollama' || mode === 'cmux_auto') && (
              <select
                aria-label="Yerel Ollama modeli"
                data-testid="multi-agent-model-select"
                value={modelName}
                onChange={e => setModelName(e.target.value)}
              >
                <option value="qwen2.5-coder:3b">qwen2.5-coder:3b (Hızlı)</option>
                <option value="qwen2.5-coder:7b">qwen2.5-coder:7b (Detaylı)</option>
              </select>
            )}
            <button
              type="button"
              data-testid="multi-agent-execute-button"
              disabled={running || !userRequest.trim()}
              onClick={() => void handleExecuteMultiAgent()}
            >
              {running ? 'Çoklu Ajanlar Katlar Arasında Çalışıyor...' : 'Çok Katlı Çoklu Ajan Görevini Çalıştır'}
            </button>
          </div>
        </div>

        {lastRun && (
          <div style={{marginTop: '0.8rem', display: 'grid', gap: '0.6rem'}} data-testid="multi-agent-run-result">
            <div className="bar">
              <strong>
                Çalıştırma: {lastRun.workitem_id} · {lastRun.wave_count} Dalga · {lastRun.floors_touched.length} Kat (
                {lastRun.floors_touched.join(', ')})
              </strong>
              <span className="pill">
                QA: {lastRun.qa_verdict.verdict} · IV Verified: {String(lastRun.qa_verdict.iv_verified)} · {lastRun.total_tokens} token
              </span>
            </div>

            {/* Parallel Wave & Cross-Floor Portal Handoff Strip */}
            <div className="sectiongrid">
              {lastRun.waves.map(w => (
                <article className="item" key={w.wave}>
                  <h4>
                    Dalga {w.wave} ({w.parallel_tasks > 1 ? `${w.parallel_tasks} Paralel Ajan` : '1 Ajan'})
                  </h4>
                  <p style={{fontSize: '0.8rem'}}>{w.task_ids.join(' || ')}</p>
                  <small>Katlar: {w.floors_involved.join(', ')}</small>
                </article>
              ))}
            </div>

            {lastRun.portal_handoffs.length > 0 && (
              <div className="notice" data-testid="multi-agent-portal-handoffs">
                <strong>R05 Katlar Arası Portal Devirleri ({lastRun.portal_handoffs.length}):</strong>{' '}
                {lastRun.portal_handoffs
                  .map(
                    h =>
                      `${h.from_agent_id} (${h.from_floor_id}) → ${
                        h.portal_transitions.map(p => p.portal_id).join('+') || 'portal'
                      } → ${h.to_agent_id} (${h.to_floor_id})`
                  )
                  .join(' | ')}
              </div>
            )}

            <div className="item">
              <h4>Nihai Yönetici Raporu</h4>
              <FormattedReport text={lastRun.final_report} testId="multi-agent-final-report" />
              <small>
                Model: {lastRun.model_name} · Gerçek Yerel AI: {String(lastRun.all_real_local_model)} · Mock:{' '}
                {String(lastRun.any_mock_used)} · SoD QA: {String(lastRun.qa_verdict.separation_of_duties_verified)} ·
                İnsan Onayı Gerekli: {String(lastRun.qa_verdict.human_approval_required)} · Harcama: 0 USD
              </small>
            </div>
          </div>
        )}
        </div>
      </details>
      )}

      <DigitalPersonnelDrawer
        open={dossierOpen && Boolean(selectedAgent)}
        readOnly={Boolean(preview || isSyntheticPreview)}
        agent={
          selectedAgent
            ? {
                agent_instance_id: selectedAgent.agent_instance_id,
                display_name: selectedAgent.display_name,
                role: selectedAgent.role,
                department_name: selectedAgent.department_name,
                department_color: selectedAgent.department_color,
                floor_id: selectedAgent.floor_id,
                room_id: selectedAgent.room_id,
                operational_state: running ? 'RUNNING' : selectedAgent.operational_state,
                allowed_skills: selectedAgent.allowed_skills,
                last_tokens: selectedAgent.last_tokens,
                last_latency_ms: selectedAgent.last_latency_ms,
                is_real_local_model: selectedAgent.is_real_local_model,
              }
            : null
        }
        onClose={() => setDossierOpen(false)}
      />
    </section>
  );
}
