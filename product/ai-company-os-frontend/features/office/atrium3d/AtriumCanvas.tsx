"use client";
import {useEffect, useMemo, useRef, useState, type CSSProperties} from 'react';
import * as THREE from 'three';
import type {Office3DFloorLayer} from '../office3dEngine';
import type {AuthorizedAgentActionType} from './agentActionClient';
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

export type AtriumCanvasProps = {
  layers: Office3DFloorLayer[];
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
  onAuthorizedAgentAction?: (agentInstanceId: string, action: AuthorizedAgentActionType) => Promise<void> | void;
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

const DEFAULT_LAYERS: AtriumLayerVisibility = {
  glassPartitions: true,
  atriumPlants: true,
  wallKpi: true,
  heatmap: false,
  flowArcs: true,
  hierarchyLinks: true,
  roomLabels: true,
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
  selectedFloorId,
  selectedAgentId,
  isSyntheticPreview,
  scenario = 'baseline_8',
  onScenarioChange,
  onSelectAgent,
  onSelectFloor,
  onWebGLFallback,
  dataSource,
  freshness = 'FRESH',
  activeRevision = 'rev-1',
  lastAppliedSeq = 0,
  capacityReport,
  mutationCapabilities,
  onAuthorizedAgentAction,
}: AtriumCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const builtSceneRef = useRef<BuiltAtriumScene | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const perfMonitorRef = useRef<AtriumPerformanceMonitor>(new AtriumPerformanceMonitor());
  const orbitRef = useRef<OrbitState>({...DEFAULT_SINGLE_ORBIT});
  const cameraTargetRef = useRef<THREE.Vector3>(new THREE.Vector3(6, 0, 4));
  const flyToGoalRef = useRef<{target: THREE.Vector3; distance: number} | null>(null);
  const projectedLabelsRef = useRef<ProjectedLabel[]>([]);
  const dragRef = useRef<{
    active: boolean;
    moved: boolean;
    startX: number;
    startY: number;
    startTheta: number;
    startPhi: number;
  }>({
    active: false,
    moved: false,
    startX: 0,
    startY: 0,
    startTheta: DEFAULT_SINGLE_ORBIT.theta,
    startPhi: DEFAULT_SINGLE_ORBIT.phi,
  });

  const [viewScope, setViewScope] = useState<AtriumViewScope>('single_floor');
  const [visualTheme, setVisualTheme] = useState<AtriumVisualTheme>('cyber');
  const [layerVis, setLayerVis] = useState<AtriumLayerVisibility>(DEFAULT_LAYERS);
  const [agentMotion, setAgentMotion] = useState<boolean>(true);
  const [actionBusy, setActionBusy] = useState<boolean>(false);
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

  const activeLayer = useMemo(
    () => layers.find(l => l.floor_id === selectedFloorId) ?? layers[0] ?? null,
    [layers, selectedFloorId]
  );

  useEffect(() => {
    orbitRef.current =
      viewScope === 'tower_cutaway' ? {...DEFAULT_TOWER_ORBIT} : {...DEFAULT_SINGLE_ORBIT};
    flyToGoalRef.current = null;
  }, [viewScope]);

  useEffect(() => {
    builtSceneRef.current?.setLayerVisibility(layerVis);
  }, [layerVis]);

  useEffect(() => {
    const built = builtSceneRef.current;
    if (!built) return;
    built.setSelectedAgent(selectedAgentId);
    if (selectedAgentId && viewScope === 'single_floor') {
      const pos = built.getAgentWorldPosition(selectedAgentId);
      if (pos) {
        flyToGoalRef.current = {
          target: new THREE.Vector3(pos.x, pos.y + 0.15, pos.z),
          distance: Math.min(orbitRef.current.distance, 7.2),
        };
      }
    }
  }, [selectedAgentId, viewScope]);

  useEffect(() => {
    const report = detectWebGLSupport();
    if (!report.supported) {
      onWebGLFallback(report.reason ?? 'WEBGL_CONTEXT_UNAVAILABLE');
      return;
    }
    setWebglLabel(report.contextType === 'webgl2' ? 'WebGL2 · Three.js' : 'WebGL · Three.js');

    const canvas = canvasRef.current;
    if (!canvas || layers.length === 0) return;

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
      onWebGLFallback('THREE_WEBGL_INIT_FAILED');
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    mgr.registerDisposable(() => {
      renderer.dispose();
    });

    const built = buildAtriumWorldScene(
      layers,
      selectedFloorId,
      viewScope,
      mgr,
      layerVisRef.current,
      visualTheme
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
      projectedLabelsRef.current = next;
      setProjectedLabels(next);
    };

    const focusedFloorLayer = layers.find(l => l.floor_id === selectedFloorId) ?? layers[0] ?? null;
    const projectAgentBadges = (): void => {
      if (!focusedFloorLayer) {
        setProjectedAgentBadges([]);
        return;
      }
      const w = canvas.clientWidth || 960;
      const h = canvas.clientHeight || 520;
      const selId = selectedAgentIdRef.current;
      const candidates = focusedFloorLayer.agents.filter(
        ag =>
          ag.agent_instance_id === selId ||
          ag.operational_state === 'APPROVAL_PENDING' ||
          ag.operational_state === 'ERROR' ||
          ag.operational_state === 'BLOCKED' ||
          ag.operational_state === 'RUNNING'
      );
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
          state: ag.operational_state,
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
      onWebGLFallback('WEBGL_CONTEXT_LOST');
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

    const onPointerDown = (ev: Event): void => {
      const e = ev as PointerEvent;
      dragRef.current = {
        active: true,
        moved: false,
        startX: e.clientX,
        startY: e.clientY,
        startTheta: orbitRef.current.theta,
        startPhi: orbitRef.current.phi,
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
        }
        orbitRef.current.theta = dragRef.current.startTheta - dx * 0.008;
        orbitRef.current.phi = Math.max(0.28, Math.min(1.42, dragRef.current.startPhi - dy * 0.006));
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
      if (!wasMoved) {
        const hit = pickAgentAtClient(e.clientX, e.clientY);
        if (hit) {
          onSelectAgent(hit.agentInstanceId, hit.floorId);
          setRouteStatus(null);
          return;
        }
        const activeId = selectedAgentIdRef.current;
        if (activeId) {
          const roomMeta = pickRoomAtClient(e.clientX, e.clientY);
          if (roomMeta) {
            const res = built.dispatchAgentToRoom(activeId, roomMeta.roomId);
            if (res.ok) {
              setAgentMotion(true);
              setRouteStatus(
                `A* Rota → ${res.targetRoomName ?? roomMeta.roomId} (${res.distanceMeters ?? 0}m · ${res.waypointCount ?? 0} düğüm)`
              );
            } else if (res.reason === 'PASSIVE_ROOM_BLOCKED') {
              setRouteStatus(`Pasif oda kilitli: ${res.targetRoomName ?? roomMeta.roomId}`);
            } else {
              setRouteStatus(`Rota oluşturulamadı (${res.reason ?? 'UNKNOWN'})`);
            }
          }
        }
      }
    };

    const onWheel = (ev: Event): void => {
      const e = ev as WheelEvent;
      e.preventDefault();
      flyToGoalRef.current = null;
      orbitRef.current.distance = Math.max(
        4.8,
        Math.min(30, orbitRef.current.distance + e.deltaY * 0.01)
      );
      updateCameraPosition();
    };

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
  }, [layers, selectedFloorId, viewScope, visualTheme, onSelectAgent, onWebGLFallback]);

  const toggleLayer = (key: keyof AtriumLayerVisibility): void => {
    setLayerVis(prev => {
      const next = {...prev, [key]: !prev[key]};
      if (key === 'roomLabels' && !next.roomLabels) {
        setProjectedLabels([]);
      }
      return next;
    });
  };

  const resetCamera = (): void => {
    const built = builtSceneRef.current;
    const defaultOrbit =
      viewScope === 'tower_cutaway' ? {...DEFAULT_TOWER_ORBIT} : {...DEFAULT_SINGLE_ORBIT};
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
      await onAuthorizedAgentAction(agentInstanceId, action);
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <div
      className="office-3d-shell atrium-3d-theme-scope"
      data-testid="atrium-3d-canvas-shell"
      data-atrium-theme={visualTheme}
      style={{
        background: isAtelier ? '#f8fafc' : '#0b1324',
        border: isAtelier ? '1px solid #cbd5e1' : '1px solid rgba(56, 189, 248, 0.25)',
        borderRadius: '14px',
        overflow: 'hidden',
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
          title={viewScope === 'tower_cutaway' ? `Kule (${layers.length} Kat)` : (activeLayer?.name ?? 'Kat yok')}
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
          {webglLabel} · {viewScope === 'tower_cutaway' ? `Kule (${layers.length} Kat)` : (activeLayer?.name ?? 'Kat yok')}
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
            : `CANLI · ${freshness} · ${activeRevision} · seq ${lastAppliedSeq}`}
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

        {layers.length > 1 ? (
          <div style={{display: 'inline-flex', gap: '4px'}}>
            <button
              type="button"
              data-testid="atrium-scope-single-btn"
              style={toolbarBtnStyle(viewScope === 'single_floor', isAtelier)}
              onClick={() => setViewScope('single_floor')}
              aria-pressed={viewScope === 'single_floor'}
            >
              Tek Kat
            </button>
            <button
              type="button"
              data-testid="atrium-scope-tower-btn"
              style={toolbarBtnStyle(viewScope === 'tower_cutaway', isAtelier)}
              onClick={() => setViewScope('tower_cutaway')}
              aria-pressed={viewScope === 'tower_cutaway'}
            >
              Çok Katlı Kule
            </button>
          </div>
        ) : null}

        {isSyntheticPreview && onScenarioChange ? (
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
            data-testid="atrium-agent-motion-btn"
            style={toolbarBtnStyle(agentMotion, isAtelier)}
            onClick={() => setAgentMotion(prev => !prev)}
            aria-pressed={agentMotion}
          >
            Ajan Hareketi
          </button>
          <button
            type="button"
            data-testid="atrium-camera-reset-btn"
            style={toolbarBtnStyle(false, isAtelier)}
            onClick={resetCamera}
          >
            Sıfırla
          </button>
        </div>

        {layers.length > 1 ? (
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

      <div
        className="office-3d-canvas-wrap"
        style={{position: 'relative', height: '560px', width: '100%', overflow: 'hidden'}}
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
                  if (!selectedAgentId || !builtSceneRef.current) return;
                  const res = builtSceneRef.current.dispatchAgentToRoom(selectedAgentId, lbl.roomId);
                  if (res.ok) {
                    setAgentMotion(true);
                    setRouteStatus(
                      `A* Rota → ${res.targetRoomName ?? lbl.name} (${res.distanceMeters ?? 0}m · ${res.waypointCount ?? 0} düğüm)`
                    );
                  } else if (res.reason === 'PASSIVE_ROOM_BLOCKED') {
                    setRouteStatus(`Pasif oda kilitli: ${res.targetRoomName ?? lbl.name}`);
                  } else {
                    setRouteStatus(`Rota oluşturulamadı (${res.reason ?? 'UNKNOWN'})`);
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
                  pointerEvents: selectedAgentId ? 'auto' : 'none',
                  cursor: selectedAgentId ? (lbl.isPassive ? 'not-allowed' : 'pointer') : 'default',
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
              {activeLayer.rooms.map(room => {
                const passive = room.lifecycle !== 'ACTIVE';
                return (
                  <rect
                    key={room.room_id}
                    x={room.x}
                    y={room.y}
                    width={room.w}
                    height={room.h}
                    rx={0.18}
                    fill={passive ? '#475569' : '#38bdf8'}
                    fillOpacity={passive ? 0.25 : 0.32}
                    stroke={passive ? '#64748b' : '#38bdf8'}
                    strokeWidth={0.1}
                    style={{cursor: selectedAgentId && !passive ? 'pointer' : 'default'}}
                    onClick={() => {
                      if (!selectedAgentId || !builtSceneRef.current) return;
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
              {activeLayer.agents.map(ag => (
                <circle
                  key={ag.agent_instance_id}
                  cx={ag.anchor_x}
                  cy={ag.anchor_y}
                  r={ag.agent_instance_id === selectedAgentId ? 0.28 : 0.16}
                  fill={ag.agent_instance_id === selectedAgentId ? '#facc15' : '#f8fafc'}
                  style={{cursor: 'pointer'}}
                  onClick={() => onSelectAgent(ag.agent_instance_id, ag.floor_id)}
                />
              ))}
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
            {projectedAgentBadges.map(b => (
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
                  border: `1.5px solid ${b.isSelected ? '#facc15' : b.color}`,
                  boxShadow: '0 3px 10px rgba(2, 6, 23, 0.45)',
                }}
              >
                <span
                  style={{
                    width: '6px',
                    height: '6px',
                    borderRadius: '50%',
                    background: b.color,
                    display: 'inline-block',
                  }}
                />
                <span>{b.label}</span>
                <span style={{color: b.color, fontSize: '9px'}}>{b.state}</span>
              </button>
            ))}
          </div>
        ) : null}

        {selectedAgentId ? (
          <div
            data-testid="atrium-astar-route-status"
            style={{
              position: 'absolute',
              left: '12px',
              top: '12px',
              padding: '5px 10px',
              borderRadius: '8px',
              fontSize: '11px',
              fontWeight: 600,
              background: isAtelier ? 'rgba(255, 255, 255, 0.94)' : 'rgba(15, 23, 42, 0.9)',
              color: isAtelier ? '#0369a1' : '#7dd3fc',
              border: isAtelier ? '1px solid #38bdf8' : '1px solid rgba(56, 189, 248, 0.45)',
              boxShadow: '0 4px 14px rgba(2, 6, 23, 0.35)',
              pointerEvents: 'none',
            }}
          >
            {routeStatus ?? 'A* Yönlendirme: Seçili ajanı yürütmek için herhangi bir aktif odaya tıkla'}
          </div>
        ) : null}

        {/* Floating Interactive Agent Detail & Quick A* Dispatch Card */}
        {selectedAgentId && activeLayer ? (() => {
          const selAg = activeLayer.agents.find(a => a.agent_instance_id === selectedAgentId);
          if (!selAg) return null;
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
                padding: '10px 12px',
                borderRadius: '10px',
                background: isAtelier ? 'rgba(255,255,255,0.95)' : 'rgba(15, 23, 42, 0.92)',
                border: isAtelier ? '1px solid #cbd5e1' : '1px solid rgba(56, 189, 248, 0.38)',
                boxShadow: '0 10px 24px rgba(2, 6, 23, 0.5)',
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
                    {selAg.operational_state}
                  </span>
                </div>
              </div>
              <div style={{opacity: 0.78, marginTop: '2px', fontSize: '10px'}}>
                {selAg.department_name} · {selAg.role}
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
            </div>
          );
        })() : null}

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
          {capacityReport ? (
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
