"use client";
import {useEffect, useMemo, useRef, useState, type CSSProperties} from 'react';
import * as THREE from 'three';
import type {Office3DFloorLayer} from '../office3dEngine';
import {isTemplate, isTemplateId} from './hqRoster';
import {
  HQ_ACTIVITY_PAVILIONS,
  getActivityPavilionCenter,
  getActivityReasonText,
  getActivityZoneColor,
  getActivityZoneShortLabel,
  resolveAgentActivityZone,
  summarizeActivityZones,
  type ActivityPavilionId,
} from './activityZones';
import type {AuthorizedAgentActionType} from './agentActionClient';
import {
  HQ_ZONE_BY_ID,
  buildUnifiedHqLayer,
  isZoneVisibleForWing,
  type HqScalePreset,
  type HqWingFilter,
} from './hqMasterPlan';
import type {AtriumViewScope, BuildingCapacityReport} from './layoutSchema';
import type {AtriumDataSource, AtriumFreshness, AtriumMutationCapabilities} from './officeDataAdapter';
import {AtriumPerformanceMonitor} from './performanceMonitor';
import {AtriumResourceManager, detectWebGLSupport} from './resourceManager';
import {
  buildAtriumWorldScene,
  type AtriumLayerVisibility,
  type AtriumVisualTheme,
  type BuiltAtriumScene,
  type RoomPickMeta,
} from './sceneBuilder';
import type {SyntheticScenarioId} from './syntheticFixture';

export type AtriumActiveWaveHighlight = {
  workitemId: string;
  blueprint: string;
  running: boolean;
  waveCount: number;
  handoffCount: number;
  waves: Array<{
    wave: number;
    floors: string[];
    agentIds: string[];
  }>;
};

export type AtriumCanvasProps = {
  layers: Office3DFloorLayer[];
  companyHq?: Office3DFloorLayer;
  onHqWingChange?: (wing: HqWingFilter | null) => void;
  selectedFloorId: string;
  selectedAgentId: string | null;
  isSyntheticPreview: boolean;
  scenario?: SyntheticScenarioId;
  onScenarioChange?: (scenario: SyntheticScenarioId) => void;
  onSelectAgent: (agentId: string, floorId: string) => void;
  onSelectFloor: (floorId: string) => void;
  onWebGLFallback: (reason: string) => void;
  dataSource?: AtriumDataSource;
  freshness?: AtriumFreshness;
  activeRevision?: string;
  lastAppliedSeq?: number;
  capacityReport?: BuildingCapacityReport;
  mutationCapabilities?: AtriumMutationCapabilities;
  onAuthorizedAgentAction?: (
    agentInstanceId: string,
    action: AuthorizedAgentActionType
  ) => Promise<{ok: boolean; reason?: string} | void> | void;
  activeWaveHighlight?: AtriumActiveWaveHighlight | null;
};

type OrbitState = {
  theta: number;
  phi: number;
  distance: number;
};

type ProjectedLabel = {
  roomId: string;
  name: string;
  accentHex: string;
  isPassive: boolean;
  agentCount: number;
  x: number;
  y: number;
};

type ProjectedAgentBadge = {
  agentId: string;
  floorId: string;
  label: string;
  state: string;
  color: string;
  isSelected: boolean;
  x: number;
  y: number;
};

function stateBadgeColor(state: string): string {
  switch (state) {
    case 'APPROVAL_PENDING':
      return '#f59e0b';
    case 'ERROR':
    case 'BLOCKED':
      return '#ef4444';
    case 'RUNNING':
      return '#38bdf8';
    case 'HANDOFF':
    case 'MEETING':
      return '#a78bfa';
    case 'COMPLETED':
      return '#10b981';
    default:
      return '#94a3b8';
  }
}

type PerfSnapshot = {
  fps: number;
  avgFps: number;
  geometries: number;
  textures: number;
  calls: number;
  detailedAgents: number;
  instancedAgents: number;
  leakWarning: boolean;
};

const DEFAULT_SINGLE_ORBIT: OrbitState = {
  theta: 0.68,
  phi: 0.94,
  distance: 9.8,
};

const DEFAULT_TOWER_ORBIT: OrbitState = {
  theta: 0.82,
  phi: 1.04,
  distance: 18.5,
};

const DEFAULT_HQ_ORBIT: OrbitState = {
  theta: 0.72,
  phi: 0.96,
  distance: 22.5,
};

const DEFAULT_LAYERS: AtriumLayerVisibility = {
  glassPartitions: true,
  atriumPlants: true,
  wallKpi: true,
  heatmap: false,
  flowArcs: false,
  hierarchyLinks: false,
  roomLabels: true,
  agentsVisible: true,
  activityZones: true,
};

const WING_FILTER_OPTIONS: ReadonlyArray<{id: HqWingFilter; label: string}> = [
  {id: 'all', label: 'Tümü (23)'},
  {id: 'core', label: 'Merkez'},
  {id: 'north', label: 'Kuzey · Ürün'},
  {id: 'west', label: 'Batı · Ar-Ge'},
  {id: 'east', label: 'Doğu · Büyüme'},
  {id: 'south', label: 'Güney · Uyum'},
];

type AtriumEventItem = {
  id: string;
  ts: string;
  text: string;
  tone: 'info' | 'warn' | 'ok';
};

function toolbarBtnStyle(active: boolean, isAtelier: boolean): CSSProperties {
  if (isAtelier) {
    return {
      background: active ? '#0284c7' : '#ffffff',
      color: active ? '#ffffff' : '#0f172a',
      border: active ? '1px solid #0284c7' : '1px solid #cbd5e1',
      borderRadius: '8px',
      padding: '4px 10px',
      fontSize: '12px',
      fontWeight: 600,
      cursor: 'pointer',
      lineHeight: 1.3,
    };
  }
  return {
    background: active ? '#0284c7' : 'rgba(30, 41, 59, 0.92)',
    color: active ? '#ffffff' : '#e2e8f0',
    border: active ? '1px solid #38bdf8' : '1px solid rgba(148, 163, 184, 0.3)',
    borderRadius: '8px',
    padding: '4px 10px',
    fontSize: '12px',
    fontWeight: 600,
    cursor: 'pointer',
    lineHeight: 1.3,
  };
}

export default function AtriumCanvas({
  layers,
  companyHq,
  onHqWingChange,
  selectedFloorId,
  selectedAgentId,
  isSyntheticPreview,
  scenario = 'baseline_8',
  onScenarioChange,
  onSelectAgent,
  onSelectFloor,
  onWebGLFallback,
  dataSource,
  freshness = 'UNKNOWN',
  activeRevision = 'rev-1',
  lastAppliedSeq = 0,
  capacityReport,
  mutationCapabilities,
  onAuthorizedAgentAction,
  activeWaveHighlight = null,
}: AtriumCanvasProps) {
  const shellRef = useRef<HTMLDivElement | null>(null);
  // Keep the scene and camera alive when selecting a roster entry in the parent.
  const callbacks = useRef({onSelectAgent, onWebGLFallback});
  callbacks.current = {onSelectAgent, onWebGLFallback};
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const builtSceneRef = useRef<BuiltAtriumScene | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const perfMonitorRef = useRef<AtriumPerformanceMonitor>(new AtriumPerformanceMonitor());
  const orbitRef = useRef<OrbitState>({...DEFAULT_SINGLE_ORBIT});
  const cameraTargetRef = useRef<THREE.Vector3>(new THREE.Vector3(6, 0, 4));
  const flyToGoalRef = useRef<{target: THREE.Vector3; distance: number} | null>(null);
  const projectedLabelsRef = useRef<ProjectedLabel[]>([]);
  const jumpCursorRef = useRef<{pending: number; error: number}>({pending: 0, error: 0});
  const dragRef = useRef<{
    active: boolean;
    mode: 'orbit' | 'pan';
    moved: boolean;
    startX: number;
    startY: number;
    startTheta: number;
    startPhi: number;
    startTargetX: number;
    startTargetZ: number;
  }>({
    active: false,
    mode: 'orbit',
    moved: false,
    startX: 0,
    startY: 0,
    startTheta: DEFAULT_SINGLE_ORBIT.theta,
    startPhi: DEFAULT_SINGLE_ORBIT.phi,
    startTargetX: 6,
    startTargetZ: 4,
  });

  const [viewScope, setViewScope] = useState<AtriumViewScope>('hq_unified');
  const [visualTheme, setVisualTheme] = useState<AtriumVisualTheme>('cyber');
  const [layerVis, setLayerVis] = useState<AtriumLayerVisibility>(DEFAULT_LAYERS);
  const [agentMotion, setAgentMotion] = useState<boolean>(true);
  const [prefsLoaded, setPrefsLoaded] = useState<boolean>(false);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    try {
      const raw = window.localStorage.getItem('aios.atrium.prefs');
      if (raw) {
        const parsed = JSON.parse(raw) as Partial<{
          viewScope: AtriumViewScope;
          visualTheme: AtriumVisualTheme;
          layerVis: Partial<AtriumLayerVisibility>;
          agentMotion: boolean;
        }>;
        if (parsed.viewScope === 'single_floor' || parsed.viewScope === 'tower_cutaway' || parsed.viewScope === 'hq_unified') {
          setViewScope(parsed.viewScope);
        }
        if (parsed.visualTheme === 'cyber' || parsed.visualTheme === 'atelier') {
          setVisualTheme(parsed.visualTheme);
        }
        if (parsed.layerVis && typeof parsed.layerVis === 'object') {
          setLayerVis(prev => ({...prev, ...parsed.layerVis}));
        }
        if (typeof parsed.agentMotion === 'boolean') {
          setAgentMotion(parsed.agentMotion);
        }
      }
    } catch {
      // ignore storage errors
    } finally {
      setPrefsLoaded(true);
    }
  }, []);

  useEffect(() => {
    if (!prefsLoaded || typeof window === 'undefined') return;
    try {
      window.localStorage.setItem(
        'aios.atrium.prefs',
        JSON.stringify({viewScope, visualTheme, layerVis, agentMotion})
      );
    } catch {
      // ignore storage errors
    }
  }, [prefsLoaded, viewScope, visualTheme, layerVis, agentMotion]);
  const [actionBusy, setActionBusy] = useState<boolean>(false);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [wingFilter, setWingFilter] = useState<HqWingFilter>('all');
  const [hqScale, setHqScale] = useState<HqScalePreset>(50);
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null);
  const [focusedWaveNo, setFocusedWaveNo] = useState<number | null>(null);
  const [followSelectedAgent, setFollowSelectedAgent] = useState<boolean>(false);
  const [tickerExpanded, setTickerExpanded] = useState<boolean>(false);
  const [eventLog, setEventLog] = useState<AtriumEventItem[]>([]);
  const [webglLabel, setWebglLabel] = useState<string>('WebGL doğrulanıyor...');
  const [hoveredAgentLabel, setHoveredAgentLabel] = useState<string | null>(null);
  const [routeStatus, setRouteStatus] = useState<string | null>(null);
  const [projectedLabels, setProjectedLabels] = useState<ProjectedLabel[]>([]);
  const [projectedAgentBadges, setProjectedAgentBadges] = useState<ProjectedAgentBadge[]>([]);
  const [perf, setPerf] = useState<PerfSnapshot>({
    fps: 0,
    avgFps: 0,
    geometries: 0,
    textures: 0,
    calls: 0,
    detailedAgents: 0,
    instancedAgents: 0,
    leakWarning: false,
  });

  const layerVisRef = useRef(layerVis);
  layerVisRef.current = layerVis;

  const agentMotionRef = useRef(agentMotion);
  agentMotionRef.current = agentMotion;

  const selectedAgentIdRef = useRef(selectedAgentId);
  selectedAgentIdRef.current = selectedAgentId;

  const followSelectedAgentRef = useRef(followSelectedAgent);
  followSelectedAgentRef.current = followSelectedAgent;

  const pushEvent = (text: string, tone: AtriumEventItem['tone'] = 'info'): void => {
    const now = new Date();
    const ts = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}:${String(now.getSeconds()).padStart(2, '0')}`;
    setEventLog(prev => [{id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`, ts, text, tone}, ...prev].slice(0, 20));
  };

  useEffect(() => {
    onHqWingChange?.(viewScope === 'hq_unified' ? wingFilter : null);
  }, [onHqWingChange, viewScope, wingFilter]);

  const unifiedHqLayer = useMemo(
    () => companyHq ?? buildUnifiedHqLayer(layers, isSyntheticPreview, hqScale),
    [companyHq, layers, isSyntheticPreview, hqScale]
  );

  const effectiveLayers = useMemo(
    () => (viewScope === 'hq_unified' ? [unifiedHqLayer] : layers),
    [viewScope, unifiedHqLayer, layers]
  );

  const effectiveFloorId = viewScope === 'hq_unified' ? unifiedHqLayer.floor_id : selectedFloorId;

  const currentWaveObj = useMemo(() => {
    if (!activeWaveHighlight || activeWaveHighlight.waves.length === 0) return null;
    if (focusedWaveNo !== null) {
      const matched = activeWaveHighlight.waves.find(w => w.wave === focusedWaveNo);
      if (matched) return matched;
    }
    return activeWaveHighlight.waves[activeWaveHighlight.waves.length - 1];
  }, [activeWaveHighlight, focusedWaveNo]);

  const highlightedWaveAgents = useMemo(
    () => new Set(currentWaveObj?.agentIds ?? []),
    [currentWaveObj]
  );

  const activeLayer = useMemo(
    () =>
      viewScope === 'hq_unified'
        ? unifiedHqLayer
        : (layers.find(l => l.floor_id === selectedFloorId) ?? layers[0] ?? null),
    [viewScope, unifiedHqLayer, layers, selectedFloorId]
  );

  const stateCounters = useMemo(() => {
    const rawList = activeLayer?.agents ?? [];
    const list =
      viewScope === 'hq_unified' && wingFilter !== 'all'
        ? rawList.filter(ag => isZoneVisibleForWing(ag.room_id, wingFilter))
        : rawList;
    let running = 0;
    let handoff = 0;
    let meeting = 0;
    let pending = 0;
    let error = 0;
    let completed = 0;
    let idle = 0;
    let catalog = 0;
    for (const ag of list) {
      if (isTemplate(ag)) catalog += 1;
      else if (ag.operational_state === 'APPROVAL_PENDING') pending += 1;
      else if (ag.operational_state === 'ERROR' || ag.operational_state === 'BLOCKED') error += 1;
      else if (ag.operational_state === 'HANDOFF') handoff += 1;
      else if (ag.operational_state === 'MEETING') meeting += 1;
      else if (ag.operational_state === 'COMPLETED') completed += 1;
      else if (ag.operational_state === 'RUNNING') running += 1;
      else idle += 1;
    }
    return {total: list.length, catalog, running, handoff, meeting, pending, error, completed, idle};
  }, [activeLayer, viewScope, wingFilter]);

  useEffect(() => {
    orbitRef.current =
      viewScope === 'hq_unified'
        ? {...DEFAULT_HQ_ORBIT}
        : viewScope === 'tower_cutaway'
          ? {...DEFAULT_TOWER_ORBIT}
          : {...DEFAULT_SINGLE_ORBIT};
    flyToGoalRef.current = null;
    setSelectedZoneId(null);
    setFollowSelectedAgent(false);
  }, [viewScope]);

  // Prototype Risk #4: Clear stale zone selection when wing filter hides that zone
  useEffect(() => {
    if (viewScope === 'hq_unified' && selectedZoneId && !isZoneVisibleForWing(selectedZoneId, wingFilter)) {
      setSelectedZoneId(null);
    }
  }, [viewScope, wingFilter, selectedZoneId]);

  useEffect(() => {
    builtSceneRef.current?.setLayerVisibility(layerVis);
  }, [layerVis]);

  useEffect(() => {
    const built = builtSceneRef.current;
    if (!built) return;
    built.setSelectedAgent(selectedAgentId);
    if (!selectedAgentId) {
      setFollowSelectedAgent(false);
      return;
    }
    if (viewScope === 'single_floor' || viewScope === 'hq_unified') {
      const pos = built.getAgentWorldPosition(selectedAgentId);
      if (pos) {
        flyToGoalRef.current = {
          target: new THREE.Vector3(pos.x, pos.y + 0.15, pos.z),
          distance: Math.min(orbitRef.current.distance, viewScope === 'hq_unified' ? 11.5 : 7.2),
        };
      }
    }
  }, [selectedAgentId, viewScope]);

  // Fullscreen sync (#02)
  useEffect(() => {
    if (typeof document === 'undefined') return;
    const onFsChange = (): void => {
      setIsFullscreen(Boolean(document.fullscreenElement));
    };
    document.addEventListener('fullscreenchange', onFsChange);
    return () => document.removeEventListener('fullscreenchange', onFsChange);
  }, []);

  // Keyboard shortcuts: 1/2/3 zoom tiers (#19), Space pause/resume (#33), WASD/Arrows pan (#18), Escape (#02)
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const onKeyDown = (e: KeyboardEvent): void => {
      const tag = (e.target as HTMLElement | null)?.tagName?.toLowerCase() ?? '';
      if (tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target as HTMLElement | null)?.isContentEditable) {
        return;
      }
      if (e.key === '1') {
        flyToGoalRef.current = {
          target: builtSceneRef.current?.floorCenter.clone() ?? cameraTargetRef.current.clone(),
          distance: viewScope === 'hq_unified' ? 22.5 : 13.5,
        };
      } else if (e.key === '2') {
        flyToGoalRef.current = {
          target: cameraTargetRef.current.clone(),
          distance: viewScope === 'hq_unified' ? 12.0 : 8.5,
        };
      } else if (e.key === '3') {
        flyToGoalRef.current = {
          target: cameraTargetRef.current.clone(),
          distance: 5.4,
        };
      } else if (e.code === 'Space') {
        e.preventDefault();
        setAgentMotion(prev => !prev);
      } else if (e.key === 'Escape') {
        if (document.fullscreenElement) {
          void document.exitFullscreen?.();
        } else {
          setSelectedZoneId(null);
        }
      } else if (['w', 'a', 's', 'd', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(e.key)) {
        const step = viewScope === 'hq_unified' ? 1.15 : 0.65;
        const theta = orbitRef.current.theta;
        const fwdX = -Math.sin(theta);
        const fwdZ = -Math.cos(theta);
        const rightX = Math.cos(theta);
        const rightZ = -Math.sin(theta);
        let dx = 0;
        let dz = 0;
        if (e.key === 'w' || e.key === 'ArrowUp') { dx += fwdX * step; dz += fwdZ * step; }
        if (e.key === 's' || e.key === 'ArrowDown') { dx -= fwdX * step; dz -= fwdZ * step; }
        if (e.key === 'd' || e.key === 'ArrowRight') { dx += rightX * step; dz += rightZ * step; }
        if (e.key === 'a' || e.key === 'ArrowLeft') { dx -= rightX * step; dz -= rightZ * step; }
        if (dx !== 0 || dz !== 0) {
          e.preventDefault();
          setFollowSelectedAgent(false);
          flyToGoalRef.current = null;
          cameraTargetRef.current.x += dx;
          cameraTargetRef.current.z += dz;
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [viewScope]);

  useEffect(() => {
    const report = detectWebGLSupport();
    if (!report.supported) {
      callbacks.current.onWebGLFallback(report.reason ?? 'WEBGL_CONTEXT_UNAVAILABLE');
      return;
    }
    setWebglLabel(report.contextType === 'webgl2' ? 'WebGL2 · Three.js' : 'WebGL · Three.js');

    const canvas = canvasRef.current;
    if (!canvas || effectiveLayers.length === 0) return;

    const mgr = new AtriumResourceManager();
    const reducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        canvas,
        antialias: true,
        alpha: false,
        powerPreference: 'high-performance',
      });
    } catch {
      mgr.disposeAll();
      callbacks.current.onWebGLFallback('THREE_WEBGL_INIT_FAILED');
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    mgr.registerDisposable(() => {
      renderer.dispose();
    });

    const built = buildAtriumWorldScene(
      effectiveLayers,
      effectiveFloorId,
      viewScope,
      mgr,
      layerVisRef.current,
      visualTheme,
      wingFilter,
      isSyntheticPreview
    );
    built.setSelectedAgent(selectedAgentIdRef.current);
    builtSceneRef.current = built;
    cameraTargetRef.current.copy(built.floorCenter);
    flyToGoalRef.current = null;

    const camera = new THREE.PerspectiveCamera(44, 16 / 9, 0.1, 180);
    cameraRef.current = camera;

    const tmpProj = new THREE.Vector3();
    const projectRoomLabels = (): void => {
      if (!layerVisRef.current.roomLabels || built.roomAnchors.length === 0) {
        projectedLabelsRef.current = [];
        setProjectedLabels([]);
        return;
      }
      const w = canvas.clientWidth || 960;
      const h = canvas.clientHeight || 520;
      const next: ProjectedLabel[] = [];
      for (const anchor of built.roomAnchors) {
        tmpProj.copy(anchor.worldPos).project(camera);
        if (tmpProj.z > 1) continue;
        const sx = (tmpProj.x * 0.5 + 0.5) * w;
        const sy = (-tmpProj.y * 0.5 + 0.5) * h;
        if (sx < 40 || sx > w - 40 || sy < 24 || sy > h - 52) continue;
        next.push({
          roomId: anchor.roomId,
          name: anchor.name,
          accentHex: anchor.accentHex,
          isPassive: anchor.isPassive,
          agentCount: anchor.agentCount,
          x: Math.round(sx),
          y: Math.round(sy),
        });
      }
      // Ekran uzayında çakışan oda etiketlerini (ör. Paid Media / Sales) dikeyde ayır.
      next.sort((a, b) => a.y - b.y || a.x - b.x);
      const minGapY = 24;
      const minGapX = 112;
      for (let i = 1; i < next.length; i += 1) {
        const cur = next[i];
        for (let j = 0; j < i; j += 1) {
          const prev = next[j];
          if (Math.abs(cur.x - prev.x) < minGapX && cur.y - prev.y < minGapY) {
            cur.y = Math.min(h - 52, prev.y + minGapY);
          }
        }
      }
      projectedLabelsRef.current = next;
      setProjectedLabels(next);
    };

    const focusedFloorLayer = effectiveLayers.find(l => l.floor_id === effectiveFloorId) ?? effectiveLayers[0] ?? null;
    const projectAgentBadges = (): void => {
      if (!focusedFloorLayer || layerVisRef.current.agentsVisible === false) {
        setProjectedAgentBadges([]);
        return;
      }
      const w = canvas.clientWidth || 960;
      const h = canvas.clientHeight || 520;
      const selId = selectedAgentIdRef.current;
      const priorityCandidates = focusedFloorLayer.agents.filter(
        ag =>
          ag.agent_instance_id === selId ||
          ag.operational_state === 'APPROVAL_PENDING' ||
          ag.operational_state === 'ERROR' ||
          ag.operational_state === 'BLOCKED' ||
          ag.operational_state === 'RUNNING'
      );
      const candidates =
        priorityCandidates.length > 0
          ? priorityCandidates
          : focusedFloorLayer.agents;
      const capped = candidates.slice(0, 8);
      if (selId && !capped.some(c => c.agent_instance_id === selId)) {
        const selAgent = focusedFloorLayer.agents.find(a => a.agent_instance_id === selId);
        if (selAgent) capped.unshift(selAgent);
      }
      const roomBoxes = projectedLabelsRef.current;
      const badges: ProjectedAgentBadge[] = [];
      for (const ag of capped) {
        const pos = built.getAgentWorldPosition(ag.agent_instance_id);
        if (!pos) continue;
        tmpProj.set(pos.x, pos.y + 0.68, pos.z).project(camera);
        if (tmpProj.z > 1) continue;
        const sx = Math.max(76, Math.min(w - 76, (tmpProj.x * 0.5 + 0.5) * w));
        let sy = Math.max(28, Math.min(h - 58, (-tmpProj.y * 0.5 + 0.5) * h));

        for (let pass = 0; pass < 3; pass += 1) {
          let nudged = false;
          for (const lbl of roomBoxes) {
            if (Math.abs(sx - lbl.x) < 116 && Math.abs(sy - lbl.y) < 28) {
              sy = Math.max(26, lbl.y - 28);
              nudged = true;
            }
          }
          for (const prev of badges) {
            if (Math.abs(sx - prev.x) < 112 && Math.abs(sy - prev.y) < 26) {
              sy = Math.max(26, prev.y - 26);
              nudged = true;
            }
          }
          if (!nudged) break;
        }

        badges.push({
          agentId: ag.agent_instance_id,
          floorId: ag.floor_id,
          label: ag.display_name,
          state: isTemplate(ag) ? 'Katalog' : ag.operational_state,
          color: stateBadgeColor(ag.operational_state),
          isSelected: ag.agent_instance_id === selId,
          x: Math.round(sx),
          y: Math.round(sy),
        });
      }
      setProjectedAgentBadges(badges);
    };

    const updateCameraPosition = (): void => {
      const {theta, phi, distance} = orbitRef.current;
      const clampedPhi = Math.max(0.28, Math.min(1.42, phi));
      const sinPhi = Math.sin(clampedPhi);
      const target = cameraTargetRef.current;
      camera.position.set(
        target.x + distance * sinPhi * Math.sin(theta),
        target.y + distance * Math.cos(clampedPhi),
        target.z + distance * sinPhi * Math.cos(theta)
      );
      camera.lookAt(target);
      camera.updateMatrixWorld();
      projectRoomLabels();
      projectAgentBadges();
    };

    const syncSize = (): void => {
      const parent = canvas.parentElement;
      const width = Math.max(320, Math.floor(parent?.clientWidth ?? canvas.clientWidth ?? 960));
      const height = Math.max(320, Math.floor(canvas.clientHeight || 540));
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      projectRoomLabels();
    };

    syncSize();
    updateCameraPosition();
    if (canvas.parentElement) {
      mgr.observeResize(canvas.parentElement, () => {
        syncSize();
      });
    }

    const handleContextLost = (ev: Event): void => {
      ev.preventDefault();
      callbacks.current.onWebGLFallback('WEBGL_CONTEXT_LOST');
    };
    mgr.addListener(canvas, 'webglcontextlost', handleContextLost, false);

    const raycaster = new THREE.Raycaster();
    const pointerNdc = new THREE.Vector2();

    const pickAgentAtClient = (clientX: number, clientY: number) => {
      const rect = canvas.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return null;
      pointerNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      pointerNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointerNdc, camera);
      const hits = raycaster.intersectObjects(built.pickables, false);
      for (const hit of hits) {
        const resolved = built.registry.resolveRaycasterHit(hit);
        if (resolved) return resolved;
      }
      return null;
    };

    const onContextMenu = (ev: Event): void => {
      ev.preventDefault();
    };

    const onPointerDown = (ev: Event): void => {
      const e = ev as PointerEvent;
      const isPan = e.button === 2 || e.shiftKey;
      dragRef.current = {
        active: true,
        mode: isPan ? 'pan' : 'orbit',
        moved: false,
        startX: e.clientX,
        startY: e.clientY,
        startTheta: orbitRef.current.theta,
        startPhi: orbitRef.current.phi,
        startTargetX: cameraTargetRef.current.x,
        startTargetZ: cameraTargetRef.current.z,
      };
    };

    const onPointerMove = (ev: Event): void => {
      const e = ev as PointerEvent;
      if (dragRef.current.active) {
        const dx = e.clientX - dragRef.current.startX;
        const dy = e.clientY - dragRef.current.startY;
        if (Math.hypot(dx, dy) > 4) {
          dragRef.current.moved = true;
          flyToGoalRef.current = null;
          setFollowSelectedAgent(false);
        }
        if (dragRef.current.mode === 'pan') {
          const panScale = orbitRef.current.distance * 0.0018;
          const theta = orbitRef.current.theta;
          const rightX = Math.cos(theta);
          const rightZ = -Math.sin(theta);
          const fwdX = -Math.sin(theta);
          const fwdZ = -Math.cos(theta);
          cameraTargetRef.current.x = dragRef.current.startTargetX - dx * panScale * rightX + dy * panScale * fwdX;
          cameraTargetRef.current.z = dragRef.current.startTargetZ - dx * panScale * rightZ + dy * panScale * fwdZ;
        } else {
          orbitRef.current.theta = dragRef.current.startTheta - dx * 0.008;
          orbitRef.current.phi = Math.max(0.28, Math.min(1.42, dragRef.current.startPhi - dy * 0.006));
        }
        updateCameraPosition();
        return;
      }
      const hovered = pickAgentAtClient(e.clientX, e.clientY);
      setHoveredAgentLabel(hovered ? `${hovered.displayName} (${hovered.operationalState})` : null);
    };

    const pickRoomAtClient = (clientX: number, clientY: number): RoomPickMeta | null => {
      const rect = canvas.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return null;
      pointerNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      pointerNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointerNdc, camera);
      const hits = raycaster.intersectObjects(built.roomPickables, false);
      for (const hit of hits) {
        const meta = hit.object.userData?.atriumRoomMeta as RoomPickMeta | undefined;
        if (meta) return meta;
      }
      return null;
    };

    const onPointerUp = (ev: Event): void => {
      const e = ev as PointerEvent;
      const wasMoved = dragRef.current.moved;
      dragRef.current.active = false;
      if (!wasMoved && e.button === 0) {
        const hit = pickAgentAtClient(e.clientX, e.clientY);
        if (hit) {
          setSelectedZoneId(null);
          callbacks.current.onSelectAgent(hit.agentInstanceId, hit.floorId);
          setRouteStatus(null);
          pushEvent(`Ajan seçildi: ${hit.displayName} (${hit.operationalState})`, 'info');
          return;
        }
        const roomMeta = pickRoomAtClient(e.clientX, e.clientY);
        if (roomMeta) {
          const activeId = selectedAgentIdRef.current;
          if (activeId && !isTemplateId(activeId) && !e.altKey) {
            const res = built.dispatchAgentToRoom(activeId, roomMeta.roomId);
            if (res.ok) {
              setAgentMotion(true);
              const msg = `A* Rota → ${res.targetRoomName ?? roomMeta.roomId} (${res.distanceMeters ?? 0}m · ${res.waypointCount ?? 0} düğüm)`;
              setRouteStatus(msg);
              pushEvent(msg, 'ok');
            } else if (res.reason === 'PASSIVE_ROOM_BLOCKED') {
              const msg = `Pasif oda kilitli: ${res.targetRoomName ?? roomMeta.roomId}`;
              setRouteStatus(msg);
              pushEvent(msg, 'warn');
            } else {
              setSelectedZoneId(roomMeta.roomId);
            }
          } else {
            setSelectedZoneId(roomMeta.roomId);
            pushEvent(`Bölge inceleniyor: ${roomMeta.name}`, 'info');
          }
        }
      }
    };

    const onWheel = (ev: Event): void => {
      const e = ev as WheelEvent;
      e.preventDefault();
      flyToGoalRef.current = null;
      setFollowSelectedAgent(false);
      orbitRef.current.distance = Math.max(
        4.2,
        Math.min(36, orbitRef.current.distance + e.deltaY * 0.012)
      );
      updateCameraPosition();
    };

    mgr.addListener(canvas, 'contextmenu', onContextMenu);
    mgr.addListener(canvas, 'pointerdown', onPointerDown);
    mgr.addListener(window, 'pointermove', onPointerMove);
    mgr.addListener(window, 'pointerup', onPointerUp);
    mgr.addListener(canvas, 'wheel', onWheel, {passive: false});

    perfMonitorRef.current.markViewSwitch(
      renderer.info.memory.geometries,
      renderer.info.memory.textures
    );

    const startTs = performance.now();
    let lastPerfSample = startTs;
    let lastBadgeSample = startTs;
    let framesSinceSample = 0;
    const counts = built.registry.getCounts();

    const tick = (now: number): void => {
      const elapsedSec = (now - startTs) / 1000;
      built.updateAnimation(elapsedSec, reducedMotion || !agentMotionRef.current);

      const goal = flyToGoalRef.current;
      if (goal) {
        cameraTargetRef.current.lerp(goal.target, 0.1);
        orbitRef.current.distance += (goal.distance - orbitRef.current.distance) * 0.1;
        updateCameraPosition();
        if (
          cameraTargetRef.current.distanceTo(goal.target) < 0.02 &&
          Math.abs(orbitRef.current.distance - goal.distance) < 0.04
        ) {
          cameraTargetRef.current.copy(goal.target);
          orbitRef.current.distance = goal.distance;
          updateCameraPosition();
          flyToGoalRef.current = null;
        }
      } else if (followSelectedAgentRef.current && selectedAgentIdRef.current) {
        const livePos = built.getAgentWorldPosition(selectedAgentIdRef.current);
        if (livePos) {
          cameraTargetRef.current.lerp(new THREE.Vector3(livePos.x, livePos.y + 0.15, livePos.z), 0.12);
          updateCameraPosition();
        }
      }

      renderer.render(built.scene, camera);

      if (now - lastBadgeSample >= 140) {
        projectAgentBadges();
        lastBadgeSample = now;
      }

      framesSinceSample += 1;
      const deltaMs = now - lastPerfSample;
      if (deltaMs >= 500) {
        const fps = Math.round((framesSinceSample * 1000) / deltaMs);
        perfMonitorRef.current.recordSample({
          fps,
          drawCalls: renderer.info.render.calls,
          geometries: renderer.info.memory.geometries,
          textures: renderer.info.memory.textures,
          agentCount: counts.total,
          timestampMs: now,
        });
        const pReport = perfMonitorRef.current.getReport();
        setPerf({
          fps,
          avgFps: pReport.avgFps,
          geometries: renderer.info.memory.geometries,
          textures: renderer.info.memory.textures,
          calls: renderer.info.render.calls,
          detailedAgents: counts.detailed,
          instancedAgents: counts.instanced,
          leakWarning: pReport.geometryLeakDetected || pReport.textureLeakDetected,
        });
        framesSinceSample = 0;
        lastPerfSample = now;
      }

      mgr.requestFrame(tick);
    };

    mgr.requestFrame(tick);

    return () => {
      builtSceneRef.current = null;
      cameraRef.current = null;
      built.registry.clear();
      mgr.disposeAll();
    };
  }, [effectiveLayers, effectiveFloorId, viewScope, visualTheme, wingFilter, isSyntheticPreview]);

  const toggleLayer = (key: keyof AtriumLayerVisibility): void => {
    setLayerVis(prev => {
      const current =
        key === 'agentsVisible'
          ? prev.agentsVisible !== false
          : key === 'activityZones'
            ? prev.activityZones !== false
            : Boolean(prev[key]);
      const next = {...prev, [key]: !current};
      if (key === 'roomLabels' && !next.roomLabels) {
        setProjectedLabels([]);
      }
      if (key === 'agentsVisible' && !next.agentsVisible) {
        setProjectedAgentBadges([]);
      }
      return next;
    });
  };

  const toggleFullscreen = (): void => {
    if (typeof document === 'undefined') return;
    if (document.fullscreenElement) {
      void document.exitFullscreen?.();
    } else if (shellRef.current?.requestFullscreen) {
      void shellRef.current.requestFullscreen();
    }
  };

  const activitySummary = useMemo(
    () => summarizeActivityZones((activeLayer?.agents ?? []).filter(a =>
      !isTemplate(a) && (viewScope !== 'hq_unified' || isZoneVisibleForWing(a.room_id, wingFilter)))),
    [activeLayer, viewScope, wingFilter]
  );

  const focusActivityPavilion = (pavilionId: ActivityPavilionId): void => {
    setFollowSelectedAgent(false);
    const bw = activeLayer?.bounds_width || 26;
    const bh = activeLayer?.bounds_height || 18;
    const center = getActivityPavilionCenter(pavilionId, bw, bh);
    flyToGoalRef.current = {
      target: new THREE.Vector3(center.x, 0.35, center.z),
      distance: 7.4,
    };
    pushEvent(`Pavyon odağı: ${getActivityZoneShortLabel(pavilionId)}`, 'info');
  };

  const applyZoomTier = (tier: 'company' | 'department' | 'desk'): void => {
    setFollowSelectedAgent(false);
    const dist =
      tier === 'company'
        ? viewScope === 'hq_unified'
          ? 22.5
          : 13.5
        : tier === 'department'
          ? viewScope === 'hq_unified'
            ? 12.0
            : 8.5
          : 5.4;
    flyToGoalRef.current = {
      target:
        tier === 'company'
          ? (builtSceneRef.current?.floorCenter.clone() ?? cameraTargetRef.current.clone())
          : cameraTargetRef.current.clone(),
      distance: dist,
    };
  };

  const jumpToStateAgent = (kind: 'pending' | 'error'): void => {
    if (!activeLayer) return;
    const matches = activeLayer.agents.filter(ag =>
      viewScope !== 'hq_unified' || isZoneVisibleForWing(ag.room_id, wingFilter)).filter(ag =>
      kind === 'pending'
        ? ag.operational_state === 'APPROVAL_PENDING'
        : ag.operational_state === 'ERROR' || ag.operational_state === 'BLOCKED'
    );
    if (matches.length === 0) return;
    const idx = jumpCursorRef.current[kind] % matches.length;
    jumpCursorRef.current[kind] = idx + 1;
    const target = matches[idx];
    setSelectedZoneId(null);
    onSelectAgent(target.agent_instance_id, target.floor_id);
    focusSelectedAgent(target.agent_instance_id);
    pushEvent(
      `${kind === 'pending' ? 'Onay bekleyen' : 'Hatalı'} ajana odaklanıldı: ${target.display_name}`,
      'warn'
    );
  };

  const resetCamera = (): void => {
    const built = builtSceneRef.current;
    setFollowSelectedAgent(false);
    const defaultOrbit =
      viewScope === 'hq_unified'
        ? {...DEFAULT_HQ_ORBIT}
        : viewScope === 'tower_cutaway'
          ? {...DEFAULT_TOWER_ORBIT}
          : {...DEFAULT_SINGLE_ORBIT};
    orbitRef.current.theta = defaultOrbit.theta;
    orbitRef.current.phi = defaultOrbit.phi;
    if (built) {
      flyToGoalRef.current = {
        target: built.floorCenter.clone(),
        distance: defaultOrbit.distance,
      };
    } else {
      orbitRef.current.distance = defaultOrbit.distance;
      flyToGoalRef.current = null;
    }
  };

  const focusSelectedAgent = (agentId: string): void => {
    const built = builtSceneRef.current;
    if (!built) return;
    const pos = built.getAgentWorldPosition(agentId);
    if (!pos) return;
    flyToGoalRef.current = {
      target: new THREE.Vector3(pos.x, pos.y + 0.15, pos.z),
      distance: 6.4,
    };
  };

  const focusRoomZone = (roomId: string): void => {
    const built = builtSceneRef.current;
    if (!built) return;
    const pos = built.getRoomWorldPosition(roomId);
    if (!pos) return;
    setFollowSelectedAgent(false);
    flyToGoalRef.current = {
      target: pos.clone(),
      distance: viewScope === 'hq_unified' ? 10.5 : 7.5,
    };
  };

  const effectiveSource = dataSource ?? (isSyntheticPreview ? 'SYNTHETIC_PREVIEW' : 'LIVE_SNAPSHOT');
  const isAtelier = visualTheme === 'atelier';
  const canExecuteLiveActions =
    !isSyntheticPreview &&
    effectiveSource === 'LIVE_SNAPSHOT' &&
    freshness === 'FRESH' &&
    mutationCapabilities?.canApprove === true &&
    typeof onAuthorizedAgentAction === 'function';

  const handleCardAgentAction = async (
    agentInstanceId: string,
    action: AuthorizedAgentActionType
  ): Promise<void> => {
    if (!canExecuteLiveActions || !onAuthorizedAgentAction || actionBusy) return;
    setActionBusy(true);
    try {
      const result = await onAuthorizedAgentAction(agentInstanceId, action);
      if (result && typeof result === 'object' && 'ok' in result) {
        if (result.ok) {
          pushEvent(`Yetkili aksiyon uygulandı: ${action.toUpperCase()} → ${agentInstanceId}`, 'ok');
        } else {
          pushEvent(
            `Aksiyon reddedildi (${result.reason ?? 'UNKNOWN'}): ${action.toUpperCase()} → ${agentInstanceId}`,
            'warn'
          );
        }
      } else {
        pushEvent(
          `Aksiyon sonucu doğrulanamadı: ${action.toUpperCase()} → ${agentInstanceId}`,
          'warn'
        );
      }
    } catch {
      pushEvent(`Aksiyon hatası: ${action.toUpperCase()} → ${agentInstanceId}`, 'warn');
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <div
      ref={shellRef}
      className="office-3d-shell atrium-3d-theme-scope"
      data-testid="atrium-3d-canvas-shell"
      data-atrium-theme={visualTheme}
      style={{
        background: isAtelier ? '#f8fafc' : '#0b1324',
        border: isAtelier ? '1px solid #cbd5e1' : '1px solid rgba(56, 189, 248, 0.25)',
        borderRadius: isFullscreen ? '0px' : '14px',
        overflow: 'hidden',
        display: 'flex',
        flexDirection: 'column',
        height: isFullscreen ? '100dvh' : undefined,
      }}
    >
      <style>{`
        .atrium-3d-theme-scope .office-3d-toolbar button[aria-pressed="true"] {
          background: #0284c7 !important;
          color: #ffffff !important;
          border-color: #38bdf8 !important;
        }
        .atrium-3d-theme-scope[data-atrium-theme="cyber"] .office-3d-toolbar button[aria-pressed="false"] {
          background: rgba(30, 41, 59, 0.95) !important;
          color: #e2e8f0 !important;
          border-color: rgba(148, 163, 184, 0.35) !important;
        }
        .atrium-3d-theme-scope[data-atrium-theme="atelier"] .office-3d-toolbar button[aria-pressed="false"] {
          background: #ffffff !important;
          color: #0f172a !important;
          border-color: #cbd5e1 !important;
        }
      `}</style>
      <div
        className="office-3d-toolbar"
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'flex-start',
          gap: '6px',
          padding: '8px 10px',
          background: isAtelier ? '#f1f5f9' : '#0f172a',
          color: isAtelier ? '#0f172a' : '#e2e8f0',
          borderBottom: isAtelier ? '1px solid #cbd5e1' : '1px solid rgba(148, 163, 184, 0.2)',
        }}
      >
        <span
          data-testid="atrium-3d-engine-badge"
          title={
            viewScope === 'hq_unified'
              ? 'Tek HQ Planı · 23 Bölge'
              : viewScope === 'tower_cutaway'
                ? `Kule (${layers.length} Kat)`
                : (activeLayer?.name ?? 'Kat yok')
          }
          style={{
            fontSize: '12px',
            fontWeight: 700,
            color: isAtelier ? '#0369a1' : '#38bdf8',
            maxWidth: '290px',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
        >
          {webglLabel} ·{' '}
          {viewScope === 'hq_unified'
            ? 'Tek HQ Planı · 23 Bölge'
            : viewScope === 'tower_cutaway'
              ? `Kule (${layers.length} Kat)`
              : (activeLayer?.name ?? 'Kat yok')}
        </span>

        <span
          data-testid="atrium-3d-source-badge"
          style={{
            fontSize: '11px',
            fontWeight: 600,
            padding: '2px 8px',
            borderRadius: '999px',
            background: effectiveSource === 'SYNTHETIC_PREVIEW' ? 'rgba(245, 158, 11, 0.18)' : 'rgba(16, 185, 129, 0.18)',
            color: effectiveSource === 'SYNTHETIC_PREVIEW' ? (isAtelier ? '#b45309' : '#fbbf24') : (isAtelier ? '#047857' : '#34d399'),
            border: effectiveSource === 'SYNTHETIC_PREVIEW' ? '1px solid rgba(245, 158, 11, 0.4)' : '1px solid rgba(16, 185, 129, 0.4)',
          }}
        >
          {effectiveSource === 'SYNTHETIC_PREVIEW'
            ? 'SENTETİK · SALT OKUNUR'
            : freshness === 'FRESH' ? `CANLI · ${activeRevision} · seq ${lastAppliedSeq}`
            : freshness === 'STALE' ? 'ESKİ VERİ · BAĞLANTIYI KONTROL ET' : 'VERİ BEKLENİYOR'}
        </span>

        <div style={{display: 'inline-flex', gap: '4px'}}>
          <button
            type="button"
            style={toolbarBtnStyle(visualTheme === 'cyber', isAtelier)}
            onClick={() => setVisualTheme('cyber')}
          >
            Siber
          </button>
          <button
            type="button"
            style={toolbarBtnStyle(visualTheme === 'atelier', isAtelier)}
            onClick={() => setVisualTheme('atelier')}
          >
            Atelier
          </button>
        </div>

        <div style={{display: 'inline-flex', gap: '4px', flexWrap: 'wrap'}}>
          <button
            type="button"
            data-testid="atrium-scope-single-btn"
            style={toolbarBtnStyle(viewScope === 'single_floor', isAtelier)}
            onClick={() => setViewScope('single_floor')}
            aria-pressed={viewScope === 'single_floor'}
          >
            Tek Kat
          </button>
          {layers.length > 1 ? (
            <button
              type="button"
              data-testid="atrium-scope-tower-btn"
              style={toolbarBtnStyle(viewScope === 'tower_cutaway', isAtelier)}
              onClick={() => setViewScope('tower_cutaway')}
              aria-pressed={viewScope === 'tower_cutaway'}
            >
              Çok Katlı Kule
            </button>
          ) : null}
          <button
            type="button"
            data-testid="atrium-scope-hq-btn"
            style={toolbarBtnStyle(viewScope === 'hq_unified', isAtelier)}
            onClick={() => setViewScope('hq_unified')}
            aria-pressed={viewScope === 'hq_unified'}
          >
            Tek HQ Planı (23 Bölge)
          </button>
        </div>

        {isSyntheticPreview && onScenarioChange && viewScope !== 'hq_unified' ? (
          <div style={{display: 'inline-flex', gap: '4px'}}>
            <button
              type="button"
              data-testid="atrium-scenario-baseline-btn"
              style={toolbarBtnStyle(scenario === 'baseline_8', isAtelier)}
              onClick={() => onScenarioChange('baseline_8')}
              aria-pressed={scenario === 'baseline_8'}
            >
              8 Ajan
            </button>
            <button
              type="button"
              data-testid="atrium-scenario-267-btn"
              style={toolbarBtnStyle(scenario === 'scale_267', isAtelier)}
              onClick={() => onScenarioChange('scale_267')}
              aria-pressed={scenario === 'scale_267'}
            >
              267 Ajan
            </button>
          </div>
        ) : null}

        <div style={{display: 'inline-flex', gap: '4px', flexWrap: 'wrap'}}>
          <button
            type="button"
            data-testid="atrium-layer-glass-btn"
            style={toolbarBtnStyle(layerVis.glassPartitions, isAtelier)}
            onClick={() => toggleLayer('glassPartitions')}
            aria-pressed={layerVis.glassPartitions}
          >
            Cam Bölmeler
          </button>
          <button
            type="button"
            data-testid="atrium-layer-plants-btn"
            style={toolbarBtnStyle(layerVis.atriumPlants, isAtelier)}
            onClick={() => toggleLayer('atriumPlants')}
            aria-pressed={layerVis.atriumPlants}
          >
            Atrium Bitki
          </button>
          <button
            type="button"
            data-testid="atrium-layer-kpi-btn"
            style={toolbarBtnStyle(layerVis.wallKpi, isAtelier)}
            onClick={() => toggleLayer('wallKpi')}
            aria-pressed={layerVis.wallKpi}
          >
            Duvar KPI
          </button>
          <button
            type="button"
            data-testid="atrium-layer-flow-btn"
            style={toolbarBtnStyle(layerVis.flowArcs, isAtelier)}
            onClick={() => toggleLayer('flowArcs')}
            aria-pressed={layerVis.flowArcs}
          >
            Görev Akışları
          </button>
          <button
            type="button"
            data-testid="atrium-layer-hierarchy-btn"
            style={toolbarBtnStyle(layerVis.hierarchyLinks, isAtelier)}
            onClick={() => toggleLayer('hierarchyLinks')}
            aria-pressed={layerVis.hierarchyLinks}
          >
            Hiyerarşi
          </button>
          <button
            type="button"
            data-testid="atrium-layer-heatmap-btn"
            style={toolbarBtnStyle(layerVis.heatmap, isAtelier)}
            onClick={() => toggleLayer('heatmap')}
            aria-pressed={layerVis.heatmap}
          >
            Isı Haritası
          </button>
          <button
            type="button"
            data-testid="atrium-layer-labels-btn"
            style={toolbarBtnStyle(layerVis.roomLabels, isAtelier)}
            onClick={() => toggleLayer('roomLabels')}
            aria-pressed={layerVis.roomLabels}
          >
            Etiketler
          </button>
          <button
            type="button"
            data-testid="atrium-layer-agents-btn"
            style={toolbarBtnStyle(layerVis.agentsVisible !== false, isAtelier)}
            onClick={() => toggleLayer('agentsVisible')}
            aria-pressed={layerVis.agentsVisible !== false}
          >
            Ajanlar
          </button>
          <button
            type="button"
            data-testid="atrium-layer-activity-btn"
            style={toolbarBtnStyle(layerVis.activityZones !== false, isAtelier)}
            onClick={() => toggleLayer('activityZones')}
            aria-pressed={layerVis.activityZones !== false}
          >
            Yaşam Alanları
          </button>
          <button
            type="button"
            data-testid="atrium-agent-motion-btn"
            style={toolbarBtnStyle(agentMotion, isAtelier)}
            onClick={() => setAgentMotion(prev => !prev)}
            aria-pressed={agentMotion}
          >
            {agentMotion ? 'Akış: Açık' : 'Duraklatıldı'}
          </button>
          <button
            type="button"
            data-testid="atrium-zoom-company-btn"
            style={toolbarBtnStyle(false, isAtelier)}
            onClick={() => applyZoomTier('company')}
            title="Kısayol: 1"
          >
            1:Şirket
          </button>
          <button
            type="button"
            data-testid="atrium-zoom-dept-btn"
            style={toolbarBtnStyle(false, isAtelier)}
            onClick={() => applyZoomTier('department')}
            title="Kısayol: 2"
          >
            2:Dept
          </button>
          <button
            type="button"
            data-testid="atrium-zoom-desk-btn"
            style={toolbarBtnStyle(false, isAtelier)}
            onClick={() => applyZoomTier('desk')}
            title="Kısayol: 3"
          >
            3:Masa
          </button>
          <button
            type="button"
            data-testid="atrium-camera-reset-btn"
            style={toolbarBtnStyle(false, isAtelier)}
            onClick={resetCamera}
          >
            Sıfırla
          </button>
          <button
            type="button"
            data-testid="atrium-fullscreen-btn"
            style={toolbarBtnStyle(isFullscreen, isAtelier)}
            onClick={toggleFullscreen}
            aria-pressed={isFullscreen}
          >
            {isFullscreen ? '✕ Tam Ekrandan Çık' : '⛶ Tam Ekran'}
          </button>
        </div>

        {stateCounters.pending > 0 ? (
          <button
            type="button"
            data-testid="atrium-jump-pending-btn"
            onClick={() => jumpToStateAgent('pending')}
            style={{
              background: '#d97706',
              color: '#ffffff',
              border: '1px solid #fbbf24',
              borderRadius: '8px',
              padding: '4px 9px',
              fontSize: '11px',
              fontWeight: 700,
              cursor: 'pointer',
            }}
          >
            Onay Bekleyen ({stateCounters.pending})
          </button>
        ) : null}
        {stateCounters.error > 0 ? (
          <button
            type="button"
            data-testid="atrium-jump-error-btn"
            onClick={() => jumpToStateAgent('error')}
            style={{
              background: '#dc2626',
              color: '#ffffff',
              border: '1px solid #f87171',
              borderRadius: '8px',
              padding: '4px 9px',
              fontSize: '11px',
              fontWeight: 700,
              cursor: 'pointer',
            }}
          >
            Hata / Blok ({stateCounters.error})
          </button>
        ) : null}

        {layers.length > 1 && viewScope !== 'hq_unified' ? (
          <div style={{display: 'inline-flex', gap: '4px', flexWrap: 'wrap'}}>
            {layers.map(layer => (
              <button
                key={layer.floor_id}
                type="button"
                style={toolbarBtnStyle(layer.floor_id === activeLayer?.floor_id, isAtelier)}
                onClick={() => onSelectFloor(layer.floor_id)}
                aria-pressed={layer.floor_id === activeLayer?.floor_id}
              >
                K{layer.floor_index}
              </button>
            ))}
          </div>
        ) : null}
      </div>

      {/* Unified HQ Wing Filter + Per-State Counters + Synthetic 8/50/267 Scale Bar (#05, #21, #27, #29) */}
      <div
        data-testid="atrium-wing-filter-bar"
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '8px',
          padding: '6px 10px',
          background: isAtelier ? '#e2e8f0' : '#0b1528',
          borderBottom: isAtelier ? '1px solid #cbd5e1' : '1px solid rgba(148, 163, 184, 0.16)',
          fontSize: '11px',
          color: isAtelier ? '#0f172a' : '#cbd5e1',
        }}
      >
        {viewScope === 'hq_unified' ? (
          <div style={{display: 'inline-flex', gap: '4px', flexWrap: 'wrap', alignItems: 'center'}}>
            {WING_FILTER_OPTIONS.map(opt => (
              <button
                key={opt.id}
                type="button"
                data-testid={`atrium-wing-${opt.id}-btn`}
                style={toolbarBtnStyle(wingFilter === opt.id, isAtelier)}
                onClick={() => {
                  setWingFilter(opt.id);
                  pushEvent(`Kanat filtresi: ${opt.label}`, 'info');
                }}
                aria-pressed={wingFilter === opt.id}
              >
                {opt.label}
              </button>
            ))}
            {isSyntheticPreview ? (
              <div style={{display: 'inline-flex', gap: '4px', marginLeft: '6px'}}>
                {([8, 50, 267] as HqScalePreset[]).map(sc => (
                  <button
                    key={sc}
                    type="button"
                    data-testid={`atrium-hq-scale-${sc}-btn`}
                    style={toolbarBtnStyle(hqScale === sc, isAtelier)}
                    onClick={() => setHqScale(sc)}
                    aria-pressed={hqScale === sc}
                  >
                    {sc} Ajan
                  </button>
                ))}
              </div>
            ) : null}
            <div
              data-testid="atrium-activity-pavilion-bar"
              style={{display: 'inline-flex', gap: '4px', flexWrap: 'wrap', alignItems: 'center', marginLeft: '6px'}}
            >
              {HQ_ACTIVITY_PAVILIONS.map(pav => {
                const count = activitySummary[pav.id];
                return (
                  <button
                    key={pav.id}
                    type="button"
                    data-testid={`atrium-pavilion-focus-${pav.id}`}
                    onClick={() => focusActivityPavilion(pav.id)}
                    title={pav.description}
                    style={{
                      ...toolbarBtnStyle(count > 0, isAtelier),
                      borderColor: count > 0 ? pav.accentHex : undefined,
                    }}
                  >
                    {pav.shortLabel} ({count})
                  </button>
                );
              })}
            </div>
          </div>
        ) : (
          <span style={{opacity: 0.78}}>
            İpucu: Sağ tık / Shift+Sürükle pan · WASD gezin · 1/2/3 yakınlaş · Space duraklat
          </span>
        )}

        <div
          data-testid="atrium-state-counters"
          style={{display: 'inline-flex', gap: '8px', flexWrap: 'wrap', fontWeight: 700}}
        >
          <span style={{color: '#38bdf8'}}>Çalışan: {stateCounters.running}</span>
          <span style={{color: '#a78bfa'}}>Devir: {stateCounters.handoff}</span>
          <span style={{color: '#2dd4bf'}}>Toplantı: {stateCounters.meeting}</span>
          <span style={{color: '#f59e0b'}}>Onay: {stateCounters.pending}</span>
          <span style={{color: '#ef4444'}}>Hata: {stateCounters.error}</span>
          <span style={{color: '#10b981'}}>Bitti: {stateCounters.completed}</span>
          <span style={{color: '#94a3b8'}}>Boşta: {stateCounters.idle}</span>
          {stateCounters.catalog > 0 && <span style={{color: isAtelier ? '#475569' : '#c4b5fd'}}>Katalog: {stateCounters.catalog}</span>}
          <span style={{opacity: 0.8}}>Toplam: {stateCounters.total}</span>
        </div>
      </div>

      <div
        className="office-3d-canvas-wrap"
        style={{
          position: 'relative',
          flex: isFullscreen ? '1 1 0' : undefined,
          minHeight: isFullscreen ? '0' : undefined,
          height: isFullscreen ? 'auto' : 'clamp(580px, 74vh, 860px)',
          width: '100%',
          overflow: 'hidden',
        }}
      >
        <canvas
          ref={canvasRef}
          className="office-3d-canvas"
          data-testid="atrium-3d-webgl-canvas"
          aria-label="Atrium 3D Ofis Görünümü (Salt Okunur)"
          style={{width: '100%', height: '100%', display: 'block'}}
        />

        {/* Floating 3D-projected Room & Department Pills */}
        {layerVis.roomLabels && projectedLabels.length > 0 ? (
          <div
            style={{
              position: 'absolute',
              inset: 0,
              pointerEvents: 'none',
              overflow: 'hidden',
            }}
          >
            {projectedLabels.map(lbl => (
              <button
                key={lbl.roomId}
                type="button"
                onClick={() => {
                  if (!builtSceneRef.current) return;
                  if (selectedAgentId) {
                    const res = builtSceneRef.current.dispatchAgentToRoom(selectedAgentId, lbl.roomId);
                    if (res.ok) {
                      setAgentMotion(true);
                      const msg = `A* Rota → ${res.targetRoomName ?? lbl.name} (${res.distanceMeters ?? 0}m · ${res.waypointCount ?? 0} düğüm)`;
                      setRouteStatus(msg);
                      pushEvent(msg, 'ok');
                    } else if (res.reason === 'PASSIVE_ROOM_BLOCKED') {
                      setRouteStatus(`Pasif oda kilitli: ${res.targetRoomName ?? lbl.name}`);
                    } else {
                      setSelectedZoneId(lbl.roomId);
                    }
                  } else {
                    setSelectedZoneId(lbl.roomId);
                    focusRoomZone(lbl.roomId);
                  }
                }}
                style={{
                  position: 'absolute',
                  left: `${lbl.x}px`,
                  top: `${lbl.y}px`,
                  transform: 'translate(-50%, -50%)',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '6px',
                  padding: '3px 9px',
                  borderRadius: '999px',
                  fontSize: '11px',
                  fontWeight: 600,
                  whiteSpace: 'nowrap',
                  pointerEvents: 'auto',
                  cursor: lbl.isPassive ? 'not-allowed' : 'pointer',
                  background: isAtelier ? 'rgba(255, 255, 255, 0.92)' : 'rgba(15, 23, 42, 0.86)',
                  color: isAtelier ? '#0f172a' : '#f1f5f9',
                  border: `1px solid ${lbl.isPassive ? 'rgba(148,163,184,0.4)' : lbl.accentHex}`,
                  boxShadow: '0 4px 12px rgba(2, 6, 23, 0.35)',
                  opacity: lbl.isPassive ? 0.68 : 0.96,
                }}
              >
                <span
                  style={{
                    width: '7px',
                    height: '7px',
                    borderRadius: '50%',
                    background: lbl.accentHex,
                    display: 'inline-block',
                  }}
                />
                <span>{lbl.name}</span>
                {lbl.agentCount > 0 ? (
                  <span style={{opacity: 0.72, fontSize: '10px'}}>({lbl.agentCount})</span>
                ) : null}
              </button>
            ))}
          </div>
        ) : null}

        {/* Interactive Mini-Map Overlay (Bottom-Right) */}
        {activeLayer ? (
          <div
            data-testid="atrium-3d-minimap"
            style={{
              position: 'absolute',
              right: '12px',
              bottom: '42px',
              width: '176px',
              padding: '8px',
              borderRadius: '10px',
              background: isAtelier ? 'rgba(255,255,255,0.92)' : 'rgba(15, 23, 42, 0.88)',
              border: isAtelier ? '1px solid #cbd5e1' : '1px solid rgba(56, 189, 248, 0.32)',
              boxShadow: '0 8px 20px rgba(2, 6, 23, 0.45)',
              color: isAtelier ? '#0f172a' : '#e2e8f0',
              fontSize: '10px',
            }}
          >
            <div style={{display: 'flex', justifyContent: 'space-between', marginBottom: '4px', fontWeight: 700}}>
              <span>KAT MİNİ HARİTASI</span>
              <span style={{opacity: 0.7}}>K{activeLayer.floor_index}</span>
            </div>
            <svg
              viewBox={`0 0 ${Math.max(8, activeLayer.bounds_width)} ${Math.max(6, activeLayer.bounds_height)}`}
              style={{
                width: '100%',
                height: '96px',
                display: 'block',
                background: isAtelier ? '#e2e8f0' : '#081020',
                borderRadius: '6px',
              }}
            >
              {/* Central Atrium */}
              <circle
                cx={Math.max(8, activeLayer.bounds_width) / 2}
                cy={Math.max(6, activeLayer.bounds_height) / 2}
                r={0.85}
                fill="#0ea5e9"
                fillOpacity={0.35}
                stroke="#38bdf8"
                strokeWidth={0.1}
              />
              {activeLayer.rooms
                .filter(room => viewScope !== 'hq_unified' || wingFilter === 'all' || isZoneVisibleForWing(room.room_id, wingFilter))
                .map(room => {
                  const passive = room.lifecycle !== 'ACTIVE';
                  const zoneHex = viewScope === 'hq_unified' ? (HQ_ZONE_BY_ID.get(room.room_id)?.targetColor ?? '#38bdf8') : '#38bdf8';
                  return (
                    <rect
                      key={room.room_id}
                      x={room.x}
                      y={room.y}
                      width={room.w}
                      height={room.h}
                      rx={0.18}
                      fill={passive ? '#475569' : zoneHex}
                      fillOpacity={passive ? 0.25 : 0.28}
                      stroke={passive ? '#64748b' : zoneHex}
                      strokeWidth={0.1}
                      style={{cursor: 'pointer'}}
                      onClick={() => {
                        if (!selectedAgentId || isTemplateId(selectedAgentId) || !builtSceneRef.current) {
                          focusRoomZone(room.room_id);
                          return;
                        }
                        const res = builtSceneRef.current.dispatchAgentToRoom(selectedAgentId, room.room_id);
                        if (res.ok) {
                          setAgentMotion(true);
                          setRouteStatus(
                            `A* Rota → ${res.targetRoomName ?? room.name} (${res.distanceMeters ?? 0}m · ${res.waypointCount ?? 0} düğüm)`
                          );
                        } else if (res.reason === 'PASSIVE_ROOM_BLOCKED') {
                          setRouteStatus(`Pasif oda kilitli: ${res.targetRoomName ?? room.name}`);
                        }
                      }}
                    />
                  );
                })}
              {layerVis.agentsVisible !== false
                ? activeLayer.agents
                    .filter(ag => viewScope !== 'hq_unified' || wingFilter === 'all' || isZoneVisibleForWing(ag.room_id, wingFilter))
                    .map(ag => {
                      const inWave = highlightedWaveAgents.has(ag.agent_instance_id);
                      return (
                        <circle
                          key={ag.agent_instance_id}
                          cx={ag.anchor_x}
                          cy={ag.anchor_y}
                          r={ag.agent_instance_id === selectedAgentId ? 0.28 : inWave ? 0.24 : isTemplate(ag) ? 0.1 : 0.16}
                          fill={ag.agent_instance_id === selectedAgentId ? '#facc15' : inWave ? '#38bdf8' : isTemplate(ag) ? ag.department_color : '#f8fafc'}
                          stroke={inWave ? '#0ea5e9' : 'none'}
                          strokeWidth={inWave ? 0.08 : 0}
                          style={{cursor: 'pointer'}}
                          onClick={() => onSelectAgent(ag.agent_instance_id, ag.floor_id)}
                        />
                      );
                    })
                : null}
            </svg>
          </div>
        ) : null}

        {/* Floating 3D Priority & Selected Agent Status Badges */}
        {projectedAgentBadges.length > 0 ? (
          <div
            data-testid="atrium-3d-agent-badges"
            style={{
              position: 'absolute',
              inset: 0,
              pointerEvents: 'none',
              overflow: 'hidden',
            }}
          >
            {projectedAgentBadges.map(b => {
              const inWave = highlightedWaveAgents.has(b.agentId);
              return (
                <button
                  key={b.agentId}
                  type="button"
                  onClick={() => onSelectAgent(b.agentId, b.floorId)}
                  style={{
                    position: 'absolute',
                    left: `${b.x}px`,
                    top: `${b.y}px`,
                    transform: 'translate(-50%, -100%)',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '5px',
                    padding: '2px 7px',
                    borderRadius: '999px',
                    fontSize: '10px',
                    fontWeight: 700,
                    whiteSpace: 'nowrap',
                    pointerEvents: 'auto',
                    cursor: 'pointer',
                    background: isAtelier ? 'rgba(255,255,255,0.95)' : 'rgba(9, 14, 28, 0.9)',
                    color: isAtelier ? '#0f172a' : '#f8fafc',
                    border: `1.5px solid ${b.isSelected ? '#facc15' : inWave ? '#38bdf8' : b.color}`,
                    boxShadow: inWave
                      ? '0 0 14px rgba(56, 189, 248, 0.72), 0 3px 10px rgba(2, 6, 23, 0.45)'
                      : '0 3px 10px rgba(2, 6, 23, 0.45)',
                  }}
                >
                  <span
                    style={{
                      width: '6px',
                      height: '6px',
                      borderRadius: '50%',
                      background: inWave ? '#38bdf8' : b.color,
                      display: 'inline-block',
                    }}
                  />
                  <span>{b.label}</span>
                  {inWave && currentWaveObj ? (
                    <span style={{color: '#38bdf8', fontSize: '9px'}}>D{currentWaveObj.wave}</span>
                  ) : null}
                  <span style={{color: b.color, fontSize: '9px'}}>{b.state}</span>
                </button>
              );
            })}
          </div>
        ) : null}

        {/* Live / Latest Multi-Agent Wave Highlight Banner (Top-Center) */}
        {activeWaveHighlight ? (
          <div
            data-testid="atrium-live-wave-banner"
            style={{
              position: 'absolute',
              top: '12px',
              left: '50%',
              transform: 'translateX(-50%)',
              zIndex: 18,
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              gap: '6px',
              padding: '6px 10px',
              borderRadius: '10px',
              maxWidth: 'min(92%, 680px)',
              fontSize: '11px',
              fontWeight: 600,
              background: isAtelier ? 'rgba(255, 255, 255, 0.94)' : 'rgba(11, 21, 40, 0.92)',
              color: isAtelier ? '#0f172a' : '#e2e8f0',
              border: activeWaveHighlight.running
                ? '1.5px solid #38bdf8'
                : '1px solid rgba(16, 185, 129, 0.55)',
              boxShadow: '0 6px 20px rgba(2, 6, 23, 0.42)',
              backdropFilter: 'blur(8px)',
            }}
          >
            <span
              style={{
                width: '8px',
                height: '8px',
                borderRadius: '50%',
                background: activeWaveHighlight.running ? '#38bdf8' : '#10b981',
                display: 'inline-block',
              }}
            />
            <span>
              {activeWaveHighlight.running ? 'CANLI DALGA YÜRÜTÜLÜYOR' : 'SON GÖREV DALGASI'} ·{' '}
              {activeWaveHighlight.waveCount} dalga · {activeWaveHighlight.handoffCount} portal
            </span>
            {activeWaveHighlight.waves.map(w => {
              const active = currentWaveObj?.wave === w.wave;
              return (
                <button
                  key={w.wave}
                  type="button"
                  data-testid={`atrium-wave-step-${w.wave}`}
                  style={toolbarBtnStyle(active, isAtelier)}
                  onClick={() => {
                    setFocusedWaveNo(w.wave);
                    if (w.agentIds[0]) {
                      const targetLayer = effectiveLayers.find(l => l.agents.some(a => a.agent_instance_id === w.agentIds[0]));
                      if (targetLayer) {
                        onSelectAgent(w.agentIds[0], targetLayer.floor_id);
                      }
                    }
                  }}
                >
                  Dalga {w.wave} ({w.agentIds.length})
                </button>
              );
            })}
          </div>
        ) : null}

        {selectedAgentId ? (
          <div
            data-testid="atrium-astar-route-status"
            style={{
              position: 'absolute',
              left: '12px',
              top: '12px',
              maxWidth: 'calc(100% - 300px)',
              padding: '5px 10px',
              borderRadius: '8px',
              fontSize: '11px',
              fontWeight: 600,
              background: isAtelier ? 'rgba(255, 255, 255, 0.94)' : 'rgba(15, 23, 42, 0.9)',
              color: isAtelier ? '#0369a1' : '#7dd3fc',
              border: isAtelier ? '1px solid #38bdf8' : '1px solid rgba(56, 189, 248, 0.45)',
              boxShadow: '0 4px 14px rgba(2, 6, 23, 0.35)',
              backdropFilter: 'blur(8px)',
              zIndex: 10,
              pointerEvents: 'none',
            }}
          >
            {routeStatus ?? 'A* Yönlendirme: Seçili ajanı yürütmek için herhangi bir aktif odaya tıkla'}
          </div>
        ) : null}

        {/* Floating Interactive Agent Detail & Quick A* Dispatch Card */}
        {selectedAgentId && activeLayer ? (() => {
          const selAg = activeLayer.agents.find(a => a.agent_instance_id === selectedAgentId);
          if (!selAg || (viewScope === 'hq_unified' && !isZoneVisibleForWing(selAg.room_id, wingFilter))) return null;
          const activeRoomsOnFloor = activeLayer.rooms.filter(r => r.lifecycle === 'ACTIVE');
          const stColor = stateBadgeColor(selAg.operational_state);
          return (
            <div
              data-testid="atrium-3d-agent-card"
              style={{
                position: 'absolute',
                left: '12px',
                bottom: '42px',
                width: '256px',
                maxWidth: 'calc(100% - 24px)',
                maxHeight: '62%',
                overflowY: 'auto',
                padding: '10px 12px',
                borderRadius: '10px',
                background: isAtelier ? 'rgba(255,255,255,0.95)' : 'rgba(15, 23, 42, 0.92)',
                border: isAtelier ? '1px solid #cbd5e1' : '1px solid rgba(56, 189, 248, 0.38)',
                boxShadow: '0 10px 24px rgba(2, 6, 23, 0.5)',
                backdropFilter: 'blur(8px)',
                zIndex: 12,
                color: isAtelier ? '#0f172a' : '#f1f5f9',
                fontSize: '11px',
              }}
            >
              <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '6px'}}>
                <strong style={{fontSize: '12px'}}>{selAg.display_name}</strong>
                <div style={{display: 'inline-flex', alignItems: 'center', gap: '4px'}}>
                  <button
                    type="button"
                    data-testid="atrium-flyto-agent-btn"
                    onClick={() => focusSelectedAgent(selAg.agent_instance_id)}
                    style={{
                      padding: '1px 6px',
                      borderRadius: '6px',
                      fontSize: '9px',
                      fontWeight: 700,
                      cursor: 'pointer',
                      background: isAtelier ? '#e0f2fe' : 'rgba(56, 189, 248, 0.2)',
                      color: isAtelier ? '#0369a1' : '#7dd3fc',
                      border: '1px solid rgba(56, 189, 248, 0.45)',
                    }}
                  >
                    Odakla
                  </button>
                  <button
                    type="button"
                    data-testid="atrium-follow-agent-btn"
                    onClick={() => setFollowSelectedAgent(prev => !prev)}
                    style={{
                      padding: '1px 6px',
                      borderRadius: '6px',
                      fontSize: '9px',
                      fontWeight: 700,
                      cursor: 'pointer',
                      background: followSelectedAgent ? '#0284c7' : (isAtelier ? '#f1f5f9' : 'rgba(30, 41, 59, 0.9)'),
                      color: followSelectedAgent ? '#ffffff' : (isAtelier ? '#0f172a' : '#e2e8f0'),
                      border: '1px solid rgba(56, 189, 248, 0.45)',
                    }}
                  >
                    {followSelectedAgent ? 'Takibi Bırak' : 'Takip Et'}
                  </button>
                  <span
                    style={{
                      padding: '1px 6px',
                      borderRadius: '999px',
                      fontSize: '9px',
                      fontWeight: 700,
                      color: '#ffffff',
                      background: stColor,
                    }}
                  >
                    {isTemplate(selAg) ? 'Katalog' : selAg.operational_state}
                  </span>
                </div>
              </div>
              <div style={{opacity: 0.78, marginTop: '2px', fontSize: '10px'}}>
                {selAg.department_name} · {selAg.role}
              </div>
              {isTemplate(selAg) ? (
                <div data-testid="hq-template-info" style={{marginTop: 6}}>
                  Atanmamış uzman rolü · {selAg.agent_instance_id.slice('hq-template:'.length)}
                  <div>Temsili konum · Görev ve işlem yetkisi yok</div>
                </div>
              ) : <>
              <div
                data-testid="atrium-agent-activity-reason"
                style={{
                  marginTop: '4px',
                  padding: '3px 6px',
                  borderRadius: '6px',
                  fontSize: '10px',
                  background: isAtelier ? '#f1f5f9' : 'rgba(15, 23, 42, 0.72)',
                  borderLeft: `3px solid ${getActivityZoneColor(resolveAgentActivityZone(selAg))}`,
                }}
              >
                <strong>{getActivityZoneShortLabel(resolveAgentActivityZone(selAg))}</strong>:{' '}
                {getActivityReasonText(selAg)}
              </div>
              <div style={{opacity: 0.85, marginTop: '2px', fontSize: '10px', color: isAtelier ? '#b45309' : '#fcd34d'}}>
                {(() => {
                  const rl = `${selAg.role} ${selAg.display_name}`.toLowerCase();
                  if (rl.includes('orch') || rl.includes('ceo')) return "Hiyerarşi: L1 · Baş Orkestratör (H01'e bağlı)";
                  if (rl.includes('qa') || rl.includes('comp') || rl.includes('sec')) return 'Hiyerarşi: L3 · Bağımsız Denetim / QA (SoD)';
                  return 'Hiyerarşi: L2 · Uzman (Orkestratöre bağlı)';
                })()}
              </div>
              <div style={{opacity: 0.68, marginTop: '2px', fontSize: '10px'}}>
                Oda: {selAg.room_id} · İstasyon: {selAg.station_id}
              </div>
              {isSyntheticPreview ? (
                <div
                  data-testid="atrium-3d-card-readonly-badge"
                  style={{marginTop: '6px', fontSize: '9px', opacity: 0.72}}
                >
                  Salt okunur önizleme · Faz 5 aksiyonları kapalı
                </div>
              ) : (selAg.operational_state === 'APPROVAL_PENDING' ||
                  selAg.operational_state === 'ERROR' ||
                  selAg.operational_state === 'BLOCKED') ? (
                canExecuteLiveActions ? (
                  <div
                    data-testid="atrium-3d-card-faz5-actions"
                    style={{display: 'flex', flexWrap: 'wrap', gap: '5px', marginTop: '7px'}}
                  >
                    {selAg.operational_state === 'APPROVAL_PENDING' ? (
                      <>
                        <button
                          type="button"
                          data-testid="atrium-3d-card-approve-btn"
                          disabled={actionBusy}
                          onClick={() => void handleCardAgentAction(selAg.agent_instance_id, 'approve')}
                          style={{
                            padding: '3px 8px',
                            borderRadius: '6px',
                            fontSize: '10px',
                            fontWeight: 700,
                            cursor: actionBusy ? 'wait' : 'pointer',
                            background: '#059669',
                            color: '#ffffff',
                            border: '1px solid #34d399',
                            opacity: actionBusy ? 0.6 : 1,
                          }}
                        >
                          Onayla (H01)
                        </button>
                        <button
                          type="button"
                          data-testid="atrium-3d-card-reject-btn"
                          disabled={actionBusy}
                          onClick={() => void handleCardAgentAction(selAg.agent_instance_id, 'reject')}
                          style={{
                            padding: '3px 8px',
                            borderRadius: '6px',
                            fontSize: '10px',
                            fontWeight: 700,
                            cursor: actionBusy ? 'wait' : 'pointer',
                            background: '#dc2626',
                            color: '#ffffff',
                            border: '1px solid #f87171',
                            opacity: actionBusy ? 0.6 : 1,
                          }}
                        >
                          Reddet (H01)
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        data-testid="atrium-3d-card-retry-btn"
                        disabled={actionBusy}
                        onClick={() => void handleCardAgentAction(selAg.agent_instance_id, 'retry')}
                        style={{
                          padding: '3px 8px',
                          borderRadius: '6px',
                          fontSize: '10px',
                          fontWeight: 700,
                          cursor: actionBusy ? 'wait' : 'pointer',
                          background: '#0284c7',
                          color: '#ffffff',
                          border: '1px solid #38bdf8',
                          opacity: actionBusy ? 0.6 : 1,
                        }}
                      >
                        Yeniden Dene (Policy)
                      </button>
                    )}
                  </div>
                ) : (
                  <div
                    data-testid="atrium-3d-card-stale-lock"
                    style={{marginTop: '6px', fontSize: '9px', color: '#f59e0b', fontWeight: 600}}
                  >
                    Canlı/FRESH bağlantı bekleniyor · aksiyonlar kilitli
                  </div>
                )
              ) : null}
              {activeRoomsOnFloor.length > 0 ? (
                <div style={{marginTop: '7px'}}>
                  <div style={{fontSize: '9px', fontWeight: 700, opacity: 0.75, marginBottom: '4px'}}>
                    ODAYA YÜRÜT (A*)
                  </div>
                  <div style={{display: 'flex', flexWrap: 'wrap', gap: '4px'}}>
                    {activeRoomsOnFloor.slice(0, 6).map(rm => (
                      <button
                        key={rm.room_id}
                        type="button"
                        onClick={() => {
                          if (!builtSceneRef.current) return;
                          const res = builtSceneRef.current.dispatchAgentToRoom(selAg.agent_instance_id, rm.room_id);
                          if (res.ok) {
                            setAgentMotion(true);
                            setRouteStatus(
                              `A* Rota → ${res.targetRoomName ?? rm.name} (${res.distanceMeters ?? 0}m · ${res.waypointCount ?? 0} düğüm)`
                            );
                          }
                        }}
                        style={{
                          padding: '2px 6px',
                          borderRadius: '6px',
                          fontSize: '10px',
                          fontWeight: 600,
                          cursor: 'pointer',
                          background: isAtelier ? '#f1f5f9' : 'rgba(30, 41, 59, 0.95)',
                          color: isAtelier ? '#0f172a' : '#e2e8f0',
                          border: isAtelier ? '1px solid #cbd5e1' : '1px solid rgba(56, 189, 248, 0.35)',
                        }}
                      >
                        {rm.name.slice(0, 16)}
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}
              </>}
            </div>
          );
        })() : null}

        {/* Zone / Department Inspector Card (#06, #37) */}
        {selectedZoneId && activeLayer ? (() => {
          const hqZone = HQ_ZONE_BY_ID.get(selectedZoneId);
          const roomObj = activeLayer.rooms.find(r => r.room_id === selectedZoneId);
          if (!hqZone && !roomObj) return null;
          const inZone = activeLayer.agents.filter(a => a.room_id === selectedZoneId);
          const liveInZone = inZone.filter(a => !isTemplate(a));
          return (
            <div
              data-testid="atrium-3d-zone-card"
              style={{
                position: 'absolute',
                right: '12px',
                top: '12px',
                width: '268px',
                maxWidth: 'calc(100% - 24px)',
                maxHeight: '58%',
                overflowY: 'auto',
                padding: '10px 12px',
                borderRadius: '10px',
                background: isAtelier ? 'rgba(255,255,255,0.96)' : 'rgba(15, 23, 42, 0.94)',
                border: `1px solid ${hqZone?.targetColor ?? '#38bdf8'}`,
                boxShadow: '0 10px 24px rgba(2, 6, 23, 0.5)',
                backdropFilter: 'blur(8px)',
                zIndex: 11,
                color: isAtelier ? '#0f172a' : '#f1f5f9',
                fontSize: '11px',
              }}
            >
              <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '6px'}}>
                <strong style={{fontSize: '12px'}}>{hqZone?.name ?? roomObj?.name}</strong>
                <div style={{display: 'inline-flex', gap: '4px'}}>
                  <button
                    type="button"
                    data-testid="atrium-zone-flyto-btn"
                    onClick={() => focusRoomZone(selectedZoneId)}
                    style={{
                      padding: '1px 6px',
                      borderRadius: '6px',
                      fontSize: '9px',
                      fontWeight: 700,
                      cursor: 'pointer',
                      background: '#0284c7',
                      color: '#ffffff',
                      border: 'none',
                    }}
                  >
                    Yakınlaş
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedZoneId(null)}
                    style={{
                      padding: '1px 6px',
                      borderRadius: '6px',
                      fontSize: '9px',
                      fontWeight: 700,
                      cursor: 'pointer',
                      background: 'transparent',
                      color: isAtelier ? '#475569' : '#94a3b8',
                      border: '1px solid rgba(148,163,184,0.35)',
                    }}
                  >
                    ✕
                  </button>
                </div>
              </div>
              <div style={{marginTop: '4px', fontSize: '10px', opacity: 0.85}}>
                Atanmış ajan: <strong>{liveInZone.length}</strong>
                {inZone.length > liveInZone.length && <> · Katalog: {inZone.length - liveInZone.length}</>}
                {hqZone && hqZone.roleCapacity > 0 ? ` · Katalog Kapasite: ${hqZone.roleCapacity} rol` : ' · Ortak Alan'}
              </div>
              {hqZone ? (
                <>
                  <div style={{marginTop: '5px', fontSize: '10px', opacity: 0.8}}>
                    <strong>Donanım:</strong> {hqZone.furnitureSpec}
                  </div>
                  <div style={{marginTop: '4px', fontSize: '10px', opacity: 0.8}}>
                    <strong>Göstergeler:</strong> {hqZone.kpiSpec}
                  </div>
                </>
              ) : null}
            </div>
          );
        })() : null}

        {/* Expandable 20-Item Event Ticker (#07, #42) */}
        {eventLog.length > 0 ? (
          <div
            data-testid="atrium-3d-event-ticker"
            style={{
              position: 'absolute',
              left: selectedAgentId ? '280px' : '12px',
              right: '12px',
              bottom: '42px',
              maxWidth: selectedAgentId ? 'calc(100% - 292px)' : '520px',
              padding: '5px 9px',
              borderRadius: '8px',
              background: isAtelier ? 'rgba(255,255,255,0.93)' : 'rgba(9, 14, 28, 0.9)',
              border: isAtelier ? '1px solid #cbd5e1' : '1px solid rgba(56, 189, 248, 0.28)',
              boxShadow: '0 6px 18px rgba(2, 6, 23, 0.35)',
              backdropFilter: 'blur(8px)',
              zIndex: 10,
              color: isAtelier ? '#0f172a' : '#e2e8f0',
              fontSize: '10px',
              pointerEvents: 'auto',
            }}
          >
            <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px'}}>
              <span style={{overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}}>
                <strong>[{eventLog[0].ts}]</strong> {eventLog[0].text}
              </span>
              <button
                type="button"
                data-testid="atrium-ticker-toggle-btn"
                onClick={() => setTickerExpanded(prev => !prev)}
                style={{
                  padding: '1px 6px',
                  borderRadius: '6px',
                  fontSize: '9px',
                  fontWeight: 700,
                  cursor: 'pointer',
                  background: 'transparent',
                  color: '#38bdf8',
                  border: '1px solid rgba(56, 189, 248, 0.4)',
                  whiteSpace: 'nowrap',
                }}
              >
                {tickerExpanded ? 'Daralt' : `Akış (${eventLog.length}/20)`}
              </button>
            </div>
            {tickerExpanded ? (
              <div style={{marginTop: '5px', maxHeight: '130px', overflowY: 'auto', display: 'grid', gap: '3px'}}>
                {eventLog.map(ev => (
                  <div key={ev.id} style={{opacity: 0.88}}>
                    <span style={{opacity: 0.65}}>[{ev.ts}]</span> {ev.text}
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}

        {/* Crisp Bottom Telemetry HUD */}
        <div
          className="office-3d-hud"
          data-testid="atrium-3d-perf-hud"
          style={{
            position: 'absolute',
            left: '10px',
            right: '10px',
            bottom: '8px',
            display: 'flex',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '8px',
            padding: '5px 10px',
            borderRadius: '8px',
            fontSize: '11px',
            fontWeight: 600,
            background: isAtelier ? 'rgba(255, 255, 255, 0.92)' : 'rgba(15, 23, 42, 0.88)',
            color: isAtelier ? '#0f172a' : '#e2e8f0',
            border: isAtelier ? '1px solid #cbd5e1' : '1px solid rgba(148, 163, 184, 0.25)',
          }}
        >
          <span>
            {perf.fps} FPS (ort {perf.avgFps}) · Draw: {perf.calls} · Geo: {perf.geometries} · Tex: {perf.textures}
            {perf.leakWarning ? ' · GPU BELLEK UYARISI' : ''}
          </span>
          <span>
            Ajan: {perf.detailedAgents} detaylı + {perf.instancedAgents} instanced
          </span>
          {viewScope === 'hq_unified' && activeLayer ? (
            <span data-testid="atrium-3d-capacity-hud">
              HQ Bölge: {activeLayer.rooms.length} · İstasyon: {activeLayer.stations.length} · Toplam: {stateCounters.total}
            </span>
          ) : capacityReport ? (
            <span data-testid="atrium-3d-capacity-hud">
              Oda: {capacityReport.activeRooms} aktif / {capacityReport.passiveRooms} pasif · İstasyon: {capacityReport.totalStations}
              {capacityReport.totalOverflowAgents > 0 ? ` · Taşma: ${capacityReport.totalOverflowAgents}` : ''}
            </span>
          ) : null}
          {hoveredAgentLabel ? <span style={{color: '#38bdf8'}}>Seçim adayı: {hoveredAgentLabel}</span> : null}
        </div>
      </div>
    </div>
  );
}
