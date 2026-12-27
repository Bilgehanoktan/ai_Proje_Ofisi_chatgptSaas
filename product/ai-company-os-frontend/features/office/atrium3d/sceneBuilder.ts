import * as THREE from 'three';
import {isTemplate, isTemplateId} from './hqRoster';
import type {Office3DAgent, Office3DFloorLayer, Office3DRoom, Office3DStation} from '../office3dEngine';
import {
  HQ_ACTIVITY_PAVILIONS,
  assignAgentsToActivityZones,
  computeActivityPavilionSlot,
} from './activityZones';
import {AgentRegistry} from './agentRegistry';
import {
  HQ_SAMPLE_HANDOFFS_12,
  HQ_ZONE_BY_ID,
  computeHeatColorBand,
  isZoneVisibleForWing,
  type HqWingFilter,
} from './hqMasterPlan';
import {FLOOR_VERTICAL_STRIDE, type AtriumViewScope} from './layoutSchema';
import {
  buildFloorNavigationGraph,
  findPath,
  getAtriumPlanterObstacles,
  isPassiveRoomLifecycle,
  type AtriumNavGraph,
  type Point2D,
} from './navigationGraph';
import type {AtriumResourceManager} from './resourceManager';

export const DETAILED_AGENT_LIMIT = 50;
export const INSTANCED_BODY_BATCH_KEY = 'atrium-instanced-agent-bodies';
export const INSTANCED_HEAD_BATCH_KEY = 'atrium-instanced-agent-heads';

export type AtriumVisualTheme = 'cyber' | 'atelier';

export type AtriumLayerVisibility = {
  glassPartitions: boolean;
  atriumPlants: boolean;
  wallKpi: boolean;
  heatmap: boolean;
  flowArcs: boolean;
  hierarchyLinks: boolean;
  roomLabels: boolean;
  agentsVisible?: boolean;
  activityZones?: boolean;
};

export type RoomLabelAnchor = {
  roomId: string;
  floorId: string;
  name: string;
  accentHex: string;
  isPassive: boolean;
  agentCount: number;
  lifecycle: string;
  worldPos: THREE.Vector3;
};

export type RoomPickMeta = {
  roomId: string;
  floorId: string;
  name: string;
  isPassive: boolean;
  centerX: number;
  centerZ: number;
  yOffset: number;
};

export type AgentRouteResult = {
  ok: boolean;
  reason?: 'PASSIVE_ROOM_BLOCKED' | 'ROOM_NOT_FOUND' | 'AGENT_NOT_ON_FLOOR' | 'NO_PATH_FOUND';
  targetRoomId: string;
  targetRoomName?: string;
  waypointCount?: number;
  distanceMeters?: number;
};

export type BuiltAtriumScene = {
  scene: THREE.Scene;
  floorCenter: THREE.Vector3;
  registry: AgentRegistry;
  navGraph: AtriumNavGraph;
  pickables: THREE.Object3D[];
  roomPickables: THREE.Object3D[];
  roomAnchors: RoomLabelAnchor[];
  setLayerVisibility: (vis: AtriumLayerVisibility) => void;
  setSelectedAgent: (agentInstanceId: string | null) => void;
  getAgentWorldPosition: (agentInstanceId: string) => THREE.Vector3 | null;
  getRoomWorldPosition: (roomId: string) => THREE.Vector3 | null;
  dispatchAgentToRoom: (agentInstanceId: string, targetRoomId: string) => AgentRouteResult;
  updateAnimation: (elapsedSec: number, reducedMotion: boolean) => void;
};

const STATE_HEX: Record<string, number> = {
  IDLE: 0x94a3b8,
  RUNNING: 0x38bdf8,
  HANDOFF: 0xa78bfa,
  MEETING: 0xc084fc,
  APPROVAL_PENDING: 0xf59e0b,
  ERROR: 0xef4444,
  COMPLETED: 0x10b981,
  BLOCKED: 0xef4444,
};

const DEPT_PALETTE_BY_SLUG: Record<string, string> = {
  ceo: '#38bdf8',
  orchestrator: '#38bdf8',
  orchestration: '#38bdf8',
  research: '#a855f7',
  product: '#6366f1',
  reporting: '#3b82f6',
  design: '#f472b6',
  engineering: '#06b6d4',
  qa: '#10b981',
  testing: '#10b981',
  security: '#ef4444',
  finance: '#eab308',
  analytics: '#ec4899',
  sales: '#f97316',
  support: '#14b8a6',
  specialized: '#8b5cf6',
};

const FALLBACK_PALETTE = ['#38bdf8', '#f472b6', '#10b981', '#a78bfa', '#f59e0b', '#22d3ee', '#fb7185'];

function parseHexColor(color: string | undefined, fallback: number): number {
  if (!color) return fallback;
  const cleaned = color.trim().replace(/^#/, '');
  if (/^[0-9a-fA-F]{6}$/.test(cleaned)) {
    return Number.parseInt(cleaned, 16);
  }
  return fallback;
}

function resolveRoomAccentHex(room: Office3DRoom, roomAgents: Office3DAgent[], index: number): string {
  if (roomAgents[0]?.department_color && /^#[0-9a-fA-F]{6}$/.test(roomAgents[0].department_color)) {
    return roomAgents[0].department_color;
  }
  const slug = (room.department_slug || room.name || '').toLowerCase();
  for (const [key, hex] of Object.entries(DEPT_PALETTE_BY_SLUG)) {
    if (slug.includes(key)) return hex;
  }
  return FALLBACK_PALETTE[index % FALLBACK_PALETTE.length];
}

function trackGeo<T extends THREE.BufferGeometry>(mgr: AtriumResourceManager, geo: T): T {
  mgr.registerDisposable(() => geo.dispose());
  return geo;
}

function trackMat<T extends THREE.Material>(mgr: AtriumResourceManager, mat: T): T {
  mgr.registerDisposable(() => mat.dispose());
  return mat;
}

function trackTex<T extends THREE.Texture>(mgr: AtriumResourceManager, tex: T): T {
  mgr.registerDisposable(() => tex.dispose());
  return tex;
}

function createKpiCanvasTexture(
  mgr: AtriumResourceManager,
  roomName: string,
  activeCount: number,
  approvalPendingCount: number,
  errorCount: number,
  accentHex: string,
  isSyntheticPreview = false
): THREE.CanvasTexture | null {
  if (typeof document === 'undefined') return null;
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 104;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;

  ctx.fillStyle = '#09111f';
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  ctx.fillStyle = accentHex;
  ctx.fillRect(0, 0, canvas.width, 6);

  ctx.strokeStyle = accentHex;
  ctx.lineWidth = 2.5;
  ctx.strokeRect(2, 2, canvas.width - 4, canvas.height - 4);

  ctx.fillStyle = '#f8fafc';
  ctx.font = 'bold 19px sans-serif';
  ctx.fillText(roomName.slice(0, 20), 12, 32);

  // Sparkline
  ctx.strokeStyle = accentHex;
  ctx.lineWidth = 2.2;
  ctx.beginPath();
  [66, 60, 64, 52, 56, 47, 50].forEach((py, idx) => {
    const px = 12 + idx * 17;
    if (idx === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  });
  ctx.stroke();

  ctx.fillStyle = '#38bdf8';
  ctx.font = 'bold 13px monospace';
  ctx.fillText(`AJAN ${activeCount}`, 136, 54);

  ctx.fillStyle = approvalPendingCount > 0 ? '#f59e0b' : '#10b981';
  ctx.fillText(`ONAY ${approvalPendingCount}`, 136, 72);

  ctx.fillStyle = errorCount > 0 ? '#ef4444' : '#94a3b8';
  ctx.fillText(`HATA ${errorCount}`, 198, 72);

  ctx.fillStyle = '#94a3b8';
  ctx.font = '10px monospace';
  ctx.fillText(isSyntheticPreview ? 'ÖRNEK VERİ · SALT OKUNUR' : 'CANLI KPI · SALT OKUNUR', 12, 92);

  const texture = new THREE.CanvasTexture(canvas);
  texture.needsUpdate = true;
  return trackTex(mgr, texture);
}

type AnimatedArcPacket = {
  curve: THREE.QuadraticBezierCurve3;
  mesh: THREE.Mesh;
  speed: number;
  offset: number;
};

type AgentPlacementInfo = {
  pos: Point2D;
  isPromenade: boolean;
  ovalCx: number;
  ovalCy: number;
  ovalRx: number;
  ovalRy: number;
  ovalAngle: number;
  ovalDir: number;
};

type DirectedWalkOrder = {
  pts: Point2D[];
  segLengths: number[];
  totalLen: number;
  startElapsedSec: number;
  speed: number;
  arrived: boolean;
  targetRoomId: string;
};

type DetailedAgentAnim = {
  agentId: string;
  group: THREE.Group;
  legL: THREE.Object3D;
  legR: THREE.Object3D;
  armL: THREE.Object3D;
  armR: THREE.Object3D;
  head: THREE.Object3D;
  ring: THREE.Mesh;
  statusGem: THREE.Mesh | null;
  baseY: number;
  yOffset: number;
  phase: number;
  active: boolean;
  urgentPulse: boolean;
  walkPath: Point2D[] | null;
  walkSegLengths: number[];
  walkTotalLen: number;
  walkSpeed: number;
  directedOrder: DirectedWalkOrder | null;
};

type InstancedPromenadeWalker = {
  instanceId: number;
  agentId: string;
  cx: number;
  cy: number;
  rx: number;
  ry: number;
  baseAngle: number;
  angularSpeed: number;
  dir: number;
  phase: number;
};

type InstancedPromenadeGroup = {
  bodyBatch: THREE.InstancedMesh;
  headBatch: THREE.InstancedMesh;
  yOffset: number;
  boundsW: number;
  boundsH: number;
  walkers: InstancedPromenadeWalker[];
};

type FloorBuildHandles = {
  navGraph: AtriumNavGraph;
  atriumHub: THREE.Mesh;
  detailedVisuals: DetailedAgentAnim[];
  instancedPromenade: InstancedPromenadeGroup | null;
  arcPackets: AnimatedArcPacket[];
  roomAnchors: RoomLabelAnchor[];
};

function buildAgentWalkLoop(
  navGraph: AtriumNavGraph,
  homeRoomId: string,
  agentIdx: number,
  boundsW: number,
  boundsH: number
): Point2D[] {
  const activeDoorEntries = Array.from(navGraph.roomDoorwayNodeId.entries());
  const homeDoorId = navGraph.roomDoorwayNodeId.get(homeRoomId);
  if (homeDoorId && activeDoorEntries.length >= 2) {
    const otherDoors = activeDoorEntries.filter(([rid]) => rid !== homeRoomId);
    const targetEntry = otherDoors[agentIdx % otherDoors.length];
    if (targetEntry) {
      const outbound = findPath(navGraph, homeDoorId, targetEntry[1]);
      const inbound = findPath(navGraph, targetEntry[1], homeDoorId);
      if (outbound.length >= 2 && inbound.length >= 2) {
        const pts: Point2D[] = outbound.map(n => ({x: n.x, y: n.y}));
        for (let i = 1; i < inbound.length; i += 1) {
          pts.push({x: inbound[i].x, y: inbound[i].y});
        }
        if (pts.length >= 3) return pts;
      }
    }
  }

  // Safe planter-free atrium boulevard oval fallback
  const cx = boundsW / 2;
  const cy = boundsH / 2;
  const rx = Math.max(3.2, boundsW * 0.4);
  const ry = Math.max(0.68, Math.min(0.8, boundsH * 0.1));
  const loop: Point2D[] = [];
  const steps = 12;
  const dir = agentIdx % 2 === 0 ? 1 : -1;
  for (let i = 0; i <= steps; i += 1) {
    const a = ((i / steps) * Math.PI * 2) * dir + agentIdx * 0.5;
    loop.push({
      x: Math.max(0.55, Math.min(boundsW - 0.55, cx + Math.cos(a) * rx)),
      y: Math.max(3.18, Math.min(boundsH - 3.18, cy + Math.sin(a) * ry)),
    });
  }
  return loop;
}

function computePathSegmentLengths(pts: Point2D[]): {segLengths: number[]; totalLen: number} {
  const segLengths: number[] = [];
  let totalLen = 0;
  for (let i = 0; i < pts.length - 1; i += 1) {
    const len = Math.hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y);
    segLengths.push(len);
    totalLen += len;
  }
  return {segLengths, totalLen};
}

function samplePathAtDistance(
  pts: Point2D[],
  segLengths: number[],
  totalLen: number,
  distAlong: number,
  loop: boolean
): {x: number; y: number; dx: number; dy: number} {
  if (pts.length < 2 || totalLen <= 1e-5) {
    const p = pts[0] ?? {x: 6, y: 4};
    return {x: p.x, y: p.y, dx: 1, dy: 0};
  }
  let d = loop
    ? ((distAlong % totalLen) + totalLen) % totalLen
    : Math.max(0, Math.min(totalLen, distAlong));
  for (let i = 0; i < segLengths.length; i += 1) {
    const seg = segLengths[i];
    if (d <= seg || i === segLengths.length - 1) {
      const t = seg > 1e-5 ? Math.min(1, d / seg) : 0;
      const a = pts[i];
      const b = pts[i + 1];
      return {
        x: a.x + (b.x - a.x) * t,
        y: a.y + (b.y - a.y) * t,
        dx: b.x - a.x,
        dy: b.y - a.y,
      };
    }
    d -= seg;
  }
  const last = pts[pts.length - 1];
  return {x: last.x, y: last.y, dx: 1, dy: 0};
}

function sampleClosedPath(
  pts: Point2D[],
  segLengths: number[],
  totalLen: number,
  distAlong: number
): {x: number; y: number; dx: number; dy: number} {
  return samplePathAtDistance(pts, segLengths, totalLen, distAlong, true);
}

function findNearestNavNodeId(graph: AtriumNavGraph, pt: Point2D): string | null {
  let bestId: string | null = null;
  let bestDist = Number.POSITIVE_INFINITY;
  for (const node of graph.nodes.values()) {
    const d = Math.hypot(node.x - pt.x, node.y - pt.y);
    if (d < bestDist) {
      bestDist = d;
      bestId = node.id;
    }
  }
  return bestId;
}

/**
 * Seats agents cleanly at their room's workstations first (behind desk chair),
 * and places overflow / transit agents neatly along the open central atrium boulevard
 * so rooms never turn into overcrowded grids on top of furniture.
 */
function assignArchitecturalAgentPositions(
  agents: Office3DAgent[],
  stations: Office3DStation[],
  boundsW: number,
  boundsH: number
): Map<string, AgentPlacementInfo> {
  const result = new Map<string, AgentPlacementInfo>();
  const stationsByRoom = new Map<string, Office3DStation[]>();
  for (const st of stations) {
    const list = stationsByRoom.get(st.room_id) ?? [];
    list.push(st);
    stationsByRoom.set(st.room_id, list);
  }

  const usedPerRoom = new Map<string, number>();
  const promenadeAgents: Office3DAgent[] = [];
  const cx = boundsW / 2;
  const cy = boundsH / 2;

  for (const agent of agents) {
    const roomStations = stationsByRoom.get(agent.room_id) ?? [];
    const idx = usedPerRoom.get(agent.room_id) ?? 0;
    if (idx < roomStations.length) {
      const st = roomStations[idx];
      usedPerRoom.set(agent.room_id, idx + 1);
      // Seat neatly at the desk chair position
      result.set(agent.agent_instance_id, {
        pos: {x: st.anchor_x, y: st.anchor_y + 0.28},
        isPromenade: false,
        ovalCx: cx,
        ovalCy: cy,
        ovalRx: 0,
        ovalRy: 0,
        ovalAngle: 0,
        ovalDir: 1,
      });
    } else {
      promenadeAgents.push(agent);
    }
  }

  // Distribute promenade / overflow agents in a clean two-lane oval boulevard around the central atrium
  const totalProm = promenadeAgents.length;
  if (totalProm > 0) {
    const laneRxOuter = Math.max(3.6, boundsW * 0.44);
    const laneRyOuter = Math.max(0.68, Math.min(0.82, boundsH * 0.1));
    const laneRxInner = Math.max(2.9, boundsW * 0.36);
    const laneRyInner = Math.max(0.42, Math.min(0.54, boundsH * 0.068));

    promenadeAgents.forEach((agent, i) => {
      const innerLane = i % 2 === 1 && totalProm > 28;
      const rx = innerLane ? laneRxInner : laneRxOuter;
      const ry = innerLane ? laneRyInner : laneRyOuter;
      const angle = (i / totalProm) * Math.PI * 2;
      const px = Math.max(0.45, Math.min(boundsW - 0.45, cx + Math.cos(angle) * rx));
      const py = Math.max(3.18, Math.min(boundsH - 3.18, cy + Math.sin(angle) * ry));
      result.set(agent.agent_instance_id, {
        pos: {x: px, y: py},
        isPromenade: true,
        ovalCx: cx,
        ovalCy: cy,
        ovalRx: rx,
        ovalRy: ry,
        ovalAngle: angle,
        ovalDir: innerLane ? -1 : 1,
      });
    });
  }

  return result;
}

function buildActivityPavilionsIntoGroup(
  activityGroup: THREE.Group,
  boundsW: number,
  boundsH: number,
  yOffset: number,
  isAtelier: boolean,
  resourceManager: AtriumResourceManager
): void {
  const scaleX = boundsW / 26;
  const scaleY = boundsH / 18;

  const bistroTopGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.24, 0.24, 0.03, 16));
  const bistroLegGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.035, 0.05, 0.26, 10));
  const counterGeo = trackGeo(resourceManager, new THREE.BoxGeometry(1.5, 0.34, 0.38));
  const shelfGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.82, 0.62, 0.16));
  const podGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.14, 0.14, 0.56, 14));
  const podMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: 0x94a3b8,
      emissive: 0x38bdf8,
      emissiveIntensity: 0.28,
      transparent: true,
      opacity: 0.42,
      roughness: 0.2,
    })
  );
  const woodMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: isAtelier ? 0xc28e5c : 0x78350f,
      roughness: 0.45,
      metalness: 0.08,
    })
  );
  const shelfMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: isAtelier ? 0x1e3a5f : 0x0f2942,
      emissive: 0x0284c7,
      emissiveIntensity: 0.25,
      roughness: 0.35,
    })
  );

  for (const pav of HQ_ACTIVITY_PAVILIONS) {
    const px = pav.x * scaleX;
    const py = pav.y * scaleY;
    const pw = pav.w * scaleX;
    const ph = pav.h * scaleY;
    const cx = px + pw * 0.5;
    const cz = py + ph * 0.5;
    const accent = parseHexColor(pav.accentHex, 0x38bdf8);

    const padGeo = trackGeo(resourceManager, new THREE.BoxGeometry(pw, 0.025, ph));
    const padMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({
        color: accent,
        emissive: accent,
        emissiveIntensity: isAtelier ? 0.12 : 0.26,
        transparent: true,
        opacity: isAtelier ? 0.24 : 0.28,
        roughness: 0.55,
        polygonOffset: true,
        polygonOffsetFactor: -1,
        polygonOffsetUnits: -1,
      })
    );
    const pad = new THREE.Mesh(padGeo, padMat);
    pad.position.set(cx, yOffset + 0.018, cz);
    activityGroup.add(pad);

    if (pav.id === 'cafe_lounge') {
      const counter = new THREE.Mesh(counterGeo, woodMat);
      counter.position.set(cx, yOffset + 0.19, py + 0.34 * scaleY);
      activityGroup.add(counter);
      for (let i = 0; i < 4; i += 1) {
        const bx = px + (0.75 + i * 1.05) * scaleX;
        const bz = cz + 0.35 * scaleY;
        const top = new THREE.Mesh(bistroTopGeo, woodMat);
        top.position.set(bx, yOffset + 0.28, bz);
        const leg = new THREE.Mesh(bistroLegGeo, shelfMat);
        leg.position.set(bx, yOffset + 0.14, bz);
        activityGroup.add(top, leg);
      }
    } else if (pav.id === 'rag_library') {
      for (let i = 0; i < 3; i += 1) {
        const sx = px + (0.95 + i * 1.35) * scaleX;
        const shelf = new THREE.Mesh(shelfGeo, shelfMat);
        shelf.position.set(sx, yOffset + 0.33, py + 0.34 * scaleY);
        activityGroup.add(shelf);
      }
    } else if (pav.id === 'standby_pods') {
      for (let i = 0; i < 4; i += 1) {
        const pz = py + (0.45 + i * 0.7) * scaleY;
        const pod = new THREE.Mesh(podGeo, podMat);
        pod.position.set(cx, yOffset + 0.29, pz);
        activityGroup.add(pod);
      }
    }
  }
}

function populateFloorIntoScene(
  layer: Office3DFloorLayer,
  yOffset: number,
  isFocusedFloor: boolean,
  theme: AtriumVisualTheme,
  viewScope: AtriumViewScope,
  wingFilter: HqWingFilter,
  isSyntheticPreview: boolean,
  resourceManager: AtriumResourceManager,
  registry: AgentRegistry,
  pickables: THREE.Object3D[],
  roomPickables: THREE.Object3D[],
  roomMetaById: Map<string, RoomPickMeta>,
  agentWorldPos: Map<string, THREE.Vector3>,
  rootGroup: THREE.Group,
  agentsGroup: THREE.Group,
  glassGroup: THREE.Group,
  plantsGroup: THREE.Group,
  kpiGroup: THREE.Group,
  heatmapGroup: THREE.Group,
  flowGroup: THREE.Group,
  hierarchyGroup: THREE.Group,
  activityGroup: THREE.Group
): FloorBuildHandles {
  const isAtelier = theme === 'atelier';
  const boundsW = Math.max(8, layer.bounds_width || 12);
  const boundsH = Math.max(6, layer.bounds_height || 8);
  const centerX = boundsW / 2;
  const centerZ = boundsH / 2;
  const navGraph = buildFloorNavigationGraph(layer);

  // 1. Architectural Floor Slab with polygonOffset (zero Z-fighting)
  const slabGeo = trackGeo(resourceManager, new THREE.BoxGeometry(boundsW + 0.7, 0.24, boundsH + 0.7));
  const slabMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: isAtelier
        ? isFocusedFloor
          ? 0xe8edf3
          : 0xcbd5e1
        : isFocusedFloor
          ? 0x111c30
          : 0x0c1525,
      roughness: isAtelier ? 0.72 : 0.82,
      metalness: isAtelier ? 0.04 : 0.14,
      transparent: !isFocusedFloor,
      opacity: isFocusedFloor ? 1.0 : 0.7,
      polygonOffset: true,
      polygonOffsetFactor: 2,
      polygonOffsetUnits: 2,
    })
  );
  const slabMesh = new THREE.Mesh(slabGeo, slabMat);
  slabMesh.position.set(centerX, yOffset - 0.13, centerZ);
  rootGroup.add(slabMesh);

  const rimGeo = trackGeo(resourceManager, new THREE.EdgesGeometry(slabGeo));
  const rimMat = trackMat(
    resourceManager,
    new THREE.LineBasicMaterial({
      color: isAtelier ? 0x94a3b8 : 0x38bdf8,
      transparent: true,
      opacity: isFocusedFloor ? 0.35 : 0.16,
    })
  );
  const rimLines = new THREE.LineSegments(rimGeo, rimMat);
  rimLines.position.copy(slabMesh.position);
  rootGroup.add(rimLines);

  if (isFocusedFloor) {
    const gridHelper = new THREE.GridHelper(
      Math.max(boundsW, boundsH) + 1.5,
      24,
      isAtelier ? 0xcbd5e1 : 0x1f3654,
      isAtelier ? 0xe2e8f0 : 0x16263d
    );
    gridHelper.position.set(centerX, yOffset + 0.002, centerZ);
    resourceManager.registerDisposable(() => {
      gridHelper.geometry.dispose();
      if (Array.isArray(gridHelper.material)) {
        gridHelper.material.forEach(m => m.dispose());
      } else {
        gridHelper.material.dispose();
      }
    });
    rootGroup.add(gridHelper);
  }

  // 2. Central Atrium Boulevard (strictly inside y: 3.15..4.85 — zero overlap with rooms!)
  const gardenW = Math.min(5.4, boundsW * 0.45);
  const gardenH = 1.48;
  const gardenGeo = trackGeo(resourceManager, new THREE.PlaneGeometry(gardenW, gardenH));
  const gardenMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: isAtelier ? 0x10b981 : 0x065f46,
      roughness: 0.85,
      transparent: true,
      opacity: isAtelier ? 0.28 : 0.48,
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 1,
    })
  );
  const gardenPad = new THREE.Mesh(gardenGeo, gardenMat);
  gardenPad.rotation.x = -Math.PI / 2;
  gardenPad.position.set(centerX, yOffset + 0.01, centerZ);
  plantsGroup.add(gardenPad);

  // Reflection Pool + Illuminated Cyan Ring
  const poolGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.64, 0.72, 0.06, 32));
  const poolMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: 0x0ea5e9,
      emissive: 0x0284c7,
      emissiveIntensity: isFocusedFloor ? 0.6 : 0.25,
      roughness: 0.16,
      metalness: 0.45,
    })
  );
  const poolMesh = new THREE.Mesh(poolGeo, poolMat);
  poolMesh.position.set(centerX, yOffset + 0.035, centerZ);
  plantsGroup.add(poolMesh);

  const hubGeo = trackGeo(resourceManager, new THREE.TorusGeometry(0.46, 0.04, 14, 36));
  const hubMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x38bdf8,
      emissiveIntensity: isFocusedFloor ? 0.95 : 0.35,
      roughness: 0.15,
    })
  );
  const atriumHub = new THREE.Mesh(hubGeo, hubMat);
  atriumHub.rotation.x = Math.PI / 2;
  atriumHub.position.set(centerX, yOffset + 0.22, centerZ);
  plantsGroup.add(atriumHub);

  // Warm Oak Atrium Benches (4 in unified HQ mode, 2 in standard floor mode)
  const benchGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.55, 0.1, 0.16));
  const benchMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0xd97706, roughness: 0.55})
  );
  if (viewScope === 'hq_unified') {
    // 4-way glass-railed atrium bridges connecting CEO core to N/S/E/W wings (#10)
    const bridgeDeckMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({color: isAtelier ? 0xe2e8f0 : 0x1e293b, roughness: 0.4, metalness: 0.2})
    );
    const bridgeRailMat = trackMat(
      resourceManager,
      new THREE.MeshPhysicalMaterial({
        color: 0x75d9d0,
        transparent: true,
        opacity: 0.38,
        roughness: 0.12,
        depthWrite: false,
      })
    );
    const nsBridgeGeo = trackGeo(resourceManager, new THREE.BoxGeometry(1.1, 0.06, 2.9));
    const ewBridgeGeo = trackGeo(resourceManager, new THREE.BoxGeometry(3.2, 0.06, 1.1));
    const nsRailGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.04, 0.24, 2.9));
    const ewRailGeo = trackGeo(resourceManager, new THREE.BoxGeometry(3.2, 0.24, 0.04));
    [centerZ - 3.0, centerZ + 3.0].forEach(bz => {
      const deck = new THREE.Mesh(nsBridgeGeo, bridgeDeckMat);
      deck.position.set(centerX, yOffset + 0.04, bz);
      const rL = new THREE.Mesh(nsRailGeo, bridgeRailMat);
      rL.position.set(centerX - 0.53, yOffset + 0.16, bz);
      const rR = new THREE.Mesh(nsRailGeo, bridgeRailMat);
      rR.position.set(centerX + 0.53, yOffset + 0.16, bz);
      glassGroup.add(deck, rL, rR);
    });
    [centerX - 3.9, centerX + 3.9].forEach(bx => {
      const deck = new THREE.Mesh(ewBridgeGeo, bridgeDeckMat);
      deck.position.set(bx, yOffset + 0.04, centerZ);
      const rN = new THREE.Mesh(ewRailGeo, bridgeRailMat);
      rN.position.set(bx, yOffset + 0.16, centerZ - 0.53);
      const rS = new THREE.Mesh(ewRailGeo, bridgeRailMat);
      rS.position.set(bx, yOffset + 0.16, centerZ + 0.53);
      glassGroup.add(deck, rN, rS);
    });
    // 4 oak benches around the central atrium courtyard (#11)
    [
      {x: centerX - 2.9, z: centerZ - 1.9, rot: 0},
      {x: centerX + 2.9, z: centerZ - 1.9, rot: 0},
      {x: centerX - 2.9, z: centerZ + 1.9, rot: 0},
      {x: centerX + 2.9, z: centerZ + 1.9, rot: 0},
    ].forEach(bp => {
      const b = new THREE.Mesh(benchGeo, benchMat);
      b.position.set(bp.x, yOffset + 0.08, bp.z);
      b.rotation.y = bp.rot;
      plantsGroup.add(b);
    });
  } else {
    const benchW = new THREE.Mesh(benchGeo, benchMat);
    benchW.position.set(centerX - 1.35, yOffset + 0.08, centerZ);
    const benchE = new THREE.Mesh(benchGeo, benchMat);
    benchE.position.set(centerX + 1.35, yOffset + 0.08, centerZ);
    plantsGroup.add(benchW, benchE);
  }

  // Sculpted Planters (8 trees in unified HQ courtyard #11, 4 aligned planters in standard floor)
  const planters = viewScope === 'hq_unified'
    ? [
        {cx: centerX - 2.6, cy: centerZ - 3.6},
        {cx: centerX + 2.6, cy: centerZ - 3.6},
        {cx: centerX - 2.6, cy: centerZ + 3.6},
        {cx: centerX + 2.6, cy: centerZ + 3.6},
        {cx: centerX - 7.4, cy: centerZ - 0.9},
        {cx: centerX + 7.4, cy: centerZ - 0.9},
        {cx: centerX - 7.4, cy: centerZ + 0.9},
        {cx: centerX + 7.4, cy: centerZ + 0.9},
      ]
    : getAtriumPlanterObstacles(boundsW, boundsH);
  const planterBaseGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.22, 0.18, 0.18, 16));
  const planterBaseMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: isAtelier ? 0xf1f5f9 : 0x475569, roughness: 0.5})
  );
  const trunkGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.038, 0.048, 0.36, 8));
  const trunkMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x92400e, roughness: 0.85})
  );
  const canopyGeo = trackGeo(resourceManager, new THREE.IcosahedronGeometry(0.24, 1));
  const canopyMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: 0x22c55e,
      emissive: 0x15803d,
      emissiveIntensity: 0.2,
      roughness: 0.55,
    })
  );

  for (const planter of planters) {
    const pGroup = new THREE.Group();
    pGroup.position.set(planter.cx, yOffset, planter.cy);

    const pot = new THREE.Mesh(planterBaseGeo, planterBaseMat);
    pot.position.y = 0.09;
    const trunk = new THREE.Mesh(trunkGeo, trunkMat);
    trunk.position.y = 0.32;
    const canopy = new THREE.Mesh(canopyGeo, canopyMat);
    canopy.position.y = 0.58;
    const topCanopy = new THREE.Mesh(canopyGeo, canopyMat);
    topCanopy.scale.set(0.68, 0.68, 0.68);
    topCanopy.position.set(0.05, 0.76, -0.04);

    pGroup.add(pot, trunk, canopy, topCanopy);
    plantsGroup.add(pGroup);
  }

  // Filter visible rooms by wing filter (hq_unified) & exclude agents from hidden/passive rooms (Prototype Risk #4)
  const visibleRooms = viewScope === 'hq_unified'
    ? layer.rooms.filter(r => isZoneVisibleForWing(r.room_id, wingFilter))
    : layer.rooms;
  const roomById = new Map<string, Office3DRoom>();
  for (const room of visibleRooms) {
    roomById.set(room.room_id, room);
  }

  const agentsByRoom = new Map<string, Office3DAgent[]>();
  const rolesByRoom = new Map<string, number>();
  const validAgents: Office3DAgent[] = [];
  for (const agent of layer.agents) {
    const room = roomById.get(agent.room_id);
    if (viewScope === 'hq_unified' && !room) {
      continue;
    }
    if (room && isPassiveRoomLifecycle(room.lifecycle)) {
      continue;
    }
    validAgents.push(agent);
    if (isTemplate(agent)) {
      rolesByRoom.set(agent.room_id, (rolesByRoom.get(agent.room_id) ?? 0) + 1);
      continue;
    }
    const list = agentsByRoom.get(agent.room_id) ?? [];
    list.push(agent);
    agentsByRoom.set(agent.room_id, list);
  }

  // 3. Rooms: tinted floor pads, thin architectural glass partitions, crisp neon top trim, manager glass pods, briefing tables, KPI screens
  const glassWallMat = trackMat(
    resourceManager,
    new THREE.MeshPhysicalMaterial({
      color: isAtelier ? 0xbae6fd : 0x7dd3fc,
      transparent: true,
      opacity: isFocusedFloor ? (isAtelier ? 0.22 : 0.14) : 0.08,
      roughness: 0.12,
      metalness: 0.06,
      depthWrite: false,
    })
  );
  const passiveWallMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: 0x475569,
      transparent: true,
      opacity: 0.16,
      roughness: 0.9,
      depthWrite: false,
    })
  );

  const kpiBackGeo = trackGeo(resourceManager, new THREE.BoxGeometry(1.16, 0.44, 0.04));
  const kpiFrameMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x1e293b, roughness: 0.4, metalness: 0.5})
  );
  const kpiFaceGeo = trackGeo(resourceManager, new THREE.PlaneGeometry(1.1, 0.4));

  const tableMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: isAtelier ? 0xd4a373 : 0x334155, roughness: 0.5})
  );
  const ceoRingMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x0284c7,
      emissiveIntensity: 0.45,
      roughness: 0.25,
    })
  );
  const rackBodyMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: isAtelier ? 0x334155 : 0x0f172a, roughness: 0.42, metalness: 0.55})
  );
  const rackLedCyanMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x38bdf8, emissive: 0x0ea5e9, emissiveIntensity: 0.95, roughness: 0.2})
  );
  const rackLedGreenMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x10b981, emissive: 0x059669, emissiveIntensity: 0.9, roughness: 0.2})
  );
  const sofaMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: isAtelier ? 0x64748b : 0x3b4963, roughness: 0.78})
  );
  const holoDiscMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x0ea5e9,
      emissiveIntensity: 0.85,
      transparent: true,
      opacity: 0.72,
      roughness: 0.15,
    })
  );
  const accentChairMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: isAtelier ? 0x475569 : 0x1e293b, roughness: 0.6})
  );

  const rackBodyGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.28, 0.68, 0.22));
  const rackLedGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.2, 0.03, 0.02));
  const sofaSeatGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.76, 0.14, 0.28));
  const sofaBackGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.76, 0.16, 0.07));
  const coffeeTableGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.56, 0.06, 0.3));
  const holoBaseGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.32, 0.38, 0.16, 20));
  const holoDiscGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.42, 0.42, 0.025, 24));
  const whiteboardGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.86, 0.44, 0.03));
  const confChairGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.08, 0.08, 0.14, 10));
  const auditPillarGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.06, 0.08, 0.62, 12));

  const roomAnchors: RoomLabelAnchor[] = [];
  const arcPackets: AnimatedArcPacket[] = [];
  const packetGeo = trackGeo(resourceManager, new THREE.SphereGeometry(0.055, 10, 10));

  visibleRooms.forEach((room, roomIdx) => {
    const isPassive = isPassiveRoomLifecycle(room.lifecycle);
    const roomAgents = agentsByRoom.get(room.room_id) ?? [];
    const approvalPendingCount = roomAgents.filter(a => a.operational_state === 'APPROVAL_PENDING').length;
    const errorCount = roomAgents.filter(
      a => a.operational_state === 'ERROR' || a.operational_state === 'BLOCKED'
    ).length;
    const pendingCount = approvalPendingCount + errorCount;

    const accentHex = isPassive ? '#64748b' : resolveRoomAccentHex(room, roomAgents, roomIdx);
    const accentNum = parseHexColor(accentHex, 0x38bdf8);

    const rcx = room.x + room.w / 2;
    const rcz = room.y + room.h / 2;

    if (isFocusedFloor) {
      // Anchor room label cleanly along the glass corridor edge to avoid overlapping seated agents & KPI boards
      const labelZ = rcz < centerZ ? room.y + room.h - 0.14 : room.y + 0.14;
      roomAnchors.push({
        roomId: room.room_id,
        floorId: layer.floor_id,
        name: room.name,
        accentHex,
        isPassive,
        agentCount: roomAgents.length + (rolesByRoom.get(room.room_id) ?? 0),
        lifecycle: room.lifecycle,
        worldPos: new THREE.Vector3(rcx, yOffset + 0.88, labelZ),
      });
    }

    const padGeo = trackGeo(resourceManager, new THREE.PlaneGeometry(room.w - 0.08, room.h - 0.08));
    const padColor = isPassive
      ? isAtelier
        ? 0xcbd5e1
        : 0x1e293b
      : new THREE.Color(isAtelier ? 0xf8fafc : 0x142034).lerp(new THREE.Color(accentNum), isAtelier ? 0.1 : 0.16);

    const padMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({
        color: padColor,
        roughness: 0.82,
        opacity: isPassive ? 0.45 : isFocusedFloor ? 0.94 : 0.6,
        transparent: true,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
      })
    );
    const pad = new THREE.Mesh(padGeo, padMat);
    pad.rotation.x = -Math.PI / 2;
    pad.position.set(rcx, yOffset + 0.008, rcz);
    if (isFocusedFloor) {
      const meta: RoomPickMeta = {
        roomId: room.room_id,
        floorId: layer.floor_id,
        name: room.name,
        isPassive,
        centerX: rcx,
        centerZ: rcz,
        yOffset,
      };
      pad.userData.atriumRoomMeta = meta;
      roomPickables.push(pad);
      roomMetaById.set(room.room_id, meta);
    }
    rootGroup.add(pad);

    const wallHeight = isPassive ? 0.42 : 0.78;
    const wallThick = 0.03;
    const wMat = isPassive ? passiveWallMat : glassWallMat;

    const northSouthGeo = trackGeo(resourceManager, new THREE.BoxGeometry(room.w, wallHeight, wallThick));
    const eastWestGeo = trackGeo(resourceManager, new THREE.BoxGeometry(wallThick, wallHeight, room.h));

    const north = new THREE.Mesh(northSouthGeo, wMat);
    north.position.set(rcx, yOffset + wallHeight / 2, room.y);
    const south = new THREE.Mesh(northSouthGeo, wMat);
    south.position.set(rcx, yOffset + wallHeight / 2, room.y + room.h);
    const west = new THREE.Mesh(eastWestGeo, wMat);
    west.position.set(room.x, yOffset + wallHeight / 2, rcz);
    const east = new THREE.Mesh(eastWestGeo, wMat);
    east.position.set(room.x + room.w, yOffset + wallHeight / 2, rcz);
    glassGroup.add(north, south, west, east);

    if (!isPassive) {
      // Sleek thin glowing top accent trim
      const trimMat = trackMat(
        resourceManager,
        new THREE.MeshStandardMaterial({
          color: accentNum,
          emissive: accentNum,
          emissiveIntensity: isFocusedFloor ? 0.85 : 0.3,
          roughness: 0.25,
        })
      );
      const trimNSGeo = trackGeo(resourceManager, new THREE.BoxGeometry(room.w + 0.03, 0.028, 0.036));
      const trimEWGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.036, 0.028, room.h + 0.03));

      const tN = new THREE.Mesh(trimNSGeo, trimMat);
      tN.position.set(rcx, yOffset + wallHeight + 0.012, room.y);
      const tS = new THREE.Mesh(trimNSGeo, trimMat);
      tS.position.set(rcx, yOffset + wallHeight + 0.012, room.y + room.h);
      const tW = new THREE.Mesh(trimEWGeo, trimMat);
      tW.position.set(room.x, yOffset + wallHeight + 0.012, rcz);
      const tE = new THREE.Mesh(trimEWGeo, trimMat);
      tE.position.set(room.x + room.w, yOffset + wallHeight + 0.012, rcz);
      glassGroup.add(tN, tS, tW, tE);

      // Room-specific signature architecture & interior furniture
      const roomHint = `${room.room_type} ${room.department_slug} ${room.name}`.toLowerCase();
      if (room.room_type === 'BRIEFING' || roomHint.includes('briefing') || roomHint.includes('giriş')) {
        const confGeo = trackGeo(resourceManager, new THREE.BoxGeometry(1.5, 0.12, 0.66));
        const confTable = new THREE.Mesh(confGeo, tableMat);
        confTable.position.set(rcx, yOffset + 0.16, rcz - 0.12);
        const tableStripGeo = trackGeo(resourceManager, new THREE.BoxGeometry(1.1, 0.02, 0.08));
        const tableStrip = new THREE.Mesh(tableStripGeo, rackLedCyanMat);
        tableStrip.position.set(rcx, yOffset + 0.23, rcz - 0.12);
        rootGroup.add(confTable, tableStrip);

        // 8 conference chairs around the briefing table (#13)
        [-0.6, -0.2, 0.2, 0.6].forEach(dx => {
          [-0.48, 0.48].forEach(dz => {
            const ch = new THREE.Mesh(confChairGeo, accentChairMat);
            ch.position.set(rcx + dx, yOffset + 0.09, rcz - 0.12 + dz);
            rootGroup.add(ch);
          });
        });

        // Welcome lounge sofa & low coffee table
        const sofaSeat = new THREE.Mesh(sofaSeatGeo, sofaMat);
        sofaSeat.position.set(rcx, yOffset + 0.08, room.y + room.h - 0.34);
        const sofaBack = new THREE.Mesh(sofaBackGeo, sofaMat);
        sofaBack.position.set(rcx, yOffset + 0.18, room.y + room.h - 0.22);
        const lowTable = new THREE.Mesh(coffeeTableGeo, glassWallMat);
        lowTable.position.set(rcx, yOffset + 0.09, room.y + room.h - 0.66);
        rootGroup.add(sofaSeat, sofaBack, lowTable);
      } else if (room.room_type === 'CONTROL_HUB' || room.room_type === 'COMMAND' || roomHint.includes('orch')) {
        const consoleGeo = trackGeo(resourceManager, new THREE.TorusGeometry(0.68, 0.07, 10, 24, Math.PI));
        const consoleMesh = new THREE.Mesh(consoleGeo, ceoRingMat);
        consoleMesh.rotation.x = Math.PI / 2;
        consoleMesh.position.set(rcx, yOffset + 0.2, rcz + 0.18);
        // Central holographic strategy table
        const holoBase = new THREE.Mesh(holoBaseGeo, rackBodyMat);
        holoBase.position.set(rcx, yOffset + 0.09, rcz - 0.26);
        const holoDisc = new THREE.Mesh(holoDiscGeo, holoDiscMat);
        holoDisc.position.set(rcx, yOffset + 0.23, rcz - 0.26);
        rootGroup.add(consoleMesh, holoBase, holoDisc);
      } else if (roomHint.includes('eng') || roomHint.includes('backend') || roomHint.includes('platform') || roomHint.includes('frontend')) {
        // Twin dark server racks with glowing cyan/emerald LED bars
        [0.34, 0.72].forEach((offsetX, rIdx) => {
          const rx = room.x + room.w - offsetX;
          const rz = room.y + 0.28;
          const rack = new THREE.Mesh(rackBodyGeo, rackBodyMat);
          rack.position.set(rx, yOffset + 0.34, rz);
          const ledTop = new THREE.Mesh(rackLedGeo, rIdx === 0 ? rackLedCyanMat : rackLedGreenMat);
          ledTop.position.set(rx, yOffset + 0.54, rz + 0.115);
          const ledMid = new THREE.Mesh(rackLedGeo, rIdx === 0 ? rackLedGreenMat : rackLedCyanMat);
          ledMid.position.set(rx, yOffset + 0.38, rz + 0.115);
          rootGroup.add(rack, ledTop, ledMid);
        });
        const podGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.95, 0.56, 0.82));
        const podMesh = new THREE.Mesh(podGeo, glassWallMat);
        podMesh.position.set(room.x + 0.56, yOffset + 0.28, room.y + 0.48);
        glassGroup.add(podMesh);
      } else if (roomHint.includes('qa') || roomHint.includes('sec') || roomHint.includes('verif') || roomHint.includes('test')) {
        // Verification diagnostic light pillars + audit glass pod
        [-0.36, 0.36].forEach(dx => {
          const pillar = new THREE.Mesh(auditPillarGeo, rackBodyMat);
          pillar.position.set(room.x + room.w - 0.52 + dx * 0.5, yOffset + 0.31, room.y + 0.28);
          const cap = new THREE.Mesh(rackLedGeo, rackLedGreenMat);
          cap.position.set(room.x + room.w - 0.52 + dx * 0.5, yOffset + 0.58, room.y + 0.36);
          rootGroup.add(pillar, cap);
        });
        const podGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.95, 0.56, 0.82));
        const podMesh = new THREE.Mesh(podGeo, glassWallMat);
        podMesh.position.set(room.x + room.w - 0.56, yOffset + 0.28, room.y + 0.52);
        glassGroup.add(podMesh);
      } else if (roomHint.includes('gis') || roomHint.includes('spatial')) {
        // GIS / Spatial Computing: Illuminated topographic map table (#17)
        const mapTable = new THREE.Mesh(coffeeTableGeo, rackBodyMat);
        mapTable.scale.set(1.6, 2.2, 1.5);
        mapTable.position.set(rcx, yOffset + 0.14, rcz);
        const mapGlow = new THREE.Mesh(holoDiscGeo, holoDiscMat);
        mapGlow.scale.set(0.95, 1, 0.95);
        mapGlow.position.set(rcx, yOffset + 0.24, rcz);
        rootGroup.add(mapTable, mapGlow);
      } else if (roomHint.includes('academic')) {
        // Academic: Dual library bookshelves (#17)
        [0.36, 0.86].forEach(ox => {
          const shelf = new THREE.Mesh(rackBodyGeo, tableMat);
          shelf.position.set(room.x + ox, yOffset + 0.34, room.y + 0.24);
          rootGroup.add(shelf);
        });
      } else if (roomHint.includes('design')) {
        // Design Studio: Color-swatched moodboard wall (#17)
        const board = new THREE.Mesh(whiteboardGeo, glassWallMat);
        board.position.set(rcx, yOffset + 0.4, room.y + 0.2);
        const swatchStrip = new THREE.Mesh(rackLedGeo, rackLedCyanMat);
        swatchStrip.scale.set(3.5, 1.2, 1);
        swatchStrip.position.set(rcx, yOffset + 0.56, room.y + 0.22);
        rootGroup.add(board, swatchStrip);
      } else {
        // Research / Analytics / General: Glass data whiteboard + manager pod
        const board = new THREE.Mesh(whiteboardGeo, glassWallMat);
        board.position.set(room.x + 0.62, yOffset + 0.38, room.y + 0.22);
        const boardEdge = new THREE.Mesh(rackLedGeo, rackLedCyanMat);
        boardEdge.scale.set(3.8, 0.6, 1);
        boardEdge.position.set(room.x + 0.62, yOffset + 0.61, room.y + 0.22);
        const podGeo = trackGeo(resourceManager, new THREE.BoxGeometry(1.0, 0.56, 0.85));
        const podMesh = new THREE.Mesh(podGeo, glassWallMat);
        podMesh.position.set(room.x + room.w - 0.58, yOffset + 0.28, room.y + 0.52);
        rootGroup.add(board, boardEdge);
        glassGroup.add(podMesh);
      }

      if (isFocusedFloor) {
        const tex = createKpiCanvasTexture(
          resourceManager,
          room.name,
          roomAgents.length,
          approvalPendingCount,
          errorCount,
          accentHex,
          isSyntheticPreview
        );
        if (tex) {
          const kpiHolder = new THREE.Group();
          kpiHolder.position.set(rcx, yOffset + 1.02, room.y + 0.06);
          const frame = new THREE.Mesh(kpiBackGeo, kpiFrameMat);
          const faceMat = trackMat(resourceManager, new THREE.MeshBasicMaterial({map: tex}));
          const frontFace = new THREE.Mesh(kpiFaceGeo, faceMat);
          frontFace.position.z = 0.024;
          const backFace = new THREE.Mesh(kpiFaceGeo, faceMat);
          backFace.position.z = -0.024;
          backFace.rotation.y = Math.PI;
          kpiHolder.add(frame, frontFace, backFace);
          kpiGroup.add(kpiHolder);
        }

        if (roomAgents.length > 0 && Math.hypot(rcx - centerX, rcz - centerZ) > 1.2) {
          const startV = new THREE.Vector3(rcx, yOffset + 0.55, rcz);
          const endV = new THREE.Vector3(centerX, yOffset + 0.45, centerZ);
          const midV = new THREE.Vector3(
            (rcx + centerX) / 2,
            yOffset + 1.45 + (roomIdx % 3) * 0.18,
            (rcz + centerZ) / 2
          );
          const curve = new THREE.QuadraticBezierCurve3(startV, midV, endV);
          const arcGeo = trackGeo(resourceManager, new THREE.BufferGeometry().setFromPoints(curve.getPoints(28)));
          const arcMat = trackMat(
            resourceManager,
            new THREE.LineBasicMaterial({color: accentNum, transparent: true, opacity: 0.48})
          );
          flowGroup.add(new THREE.Line(arcGeo, arcMat));

          const packetMat = trackMat(resourceManager, new THREE.MeshBasicMaterial({color: accentNum}));
          const packetMesh = new THREE.Mesh(packetGeo, packetMat);
          flowGroup.add(packetMesh);
          arcPackets.push({
            curve,
            mesh: packetMesh,
            speed: 0.22 + (roomIdx % 4) * 0.05,
            offset: (roomIdx * 0.19) % 1,
          });
        }
      }

      // Heatmap density overlay (#35: 0-3 green, 4-8 orange, 9+ red, unknown slate)
      const heatMetric = approvalPendingCount + errorCount;
      const heatBand = computeHeatColorBand(heatMetric);
      const loadRatio = Math.min(1, heatMetric / 12);
      const heatGeo = trackGeo(resourceManager, new THREE.PlaneGeometry(room.w - 0.14, room.h - 0.14));
      const heatMat = trackMat(
        resourceManager,
        new THREE.MeshBasicMaterial({
          color: heatBand.num,
          transparent: true,
          opacity: 0.22 + loadRatio * 0.32,
          depthWrite: false,
        })
      );
      const heatMesh = new THREE.Mesh(heatGeo, heatMat);
      heatMesh.rotation.x = -Math.PI / 2;
      heatMesh.position.set(rcx, yOffset + 0.02, rcz);
      heatmapGroup.add(heatMesh);
    }
  });

  // 3b. 12 Sample Handoff Curves in Unified HQ mode (ONLY in synthetic preview — Prototype Risk #6)
  if (viewScope === 'hq_unified' && isSyntheticPreview) {
    HQ_SAMPLE_HANDOFFS_12.forEach((link, lIdx) => {
      const fromZ = HQ_ZONE_BY_ID.get(link.fromZoneId);
      const toZ = HQ_ZONE_BY_ID.get(link.toZoneId);
      if (!fromZ || !toZ) return;
      if (!isZoneVisibleForWing(fromZ.id, wingFilter) || !isZoneVisibleForWing(toZ.id, wingFilter)) return;
      const startV = new THREE.Vector3(fromZ.x + fromZ.w / 2, yOffset + 0.55, fromZ.y + fromZ.h / 2);
      const endV = new THREE.Vector3(toZ.x + toZ.w / 2, yOffset + 0.55, toZ.y + toZ.h / 2);
      const midV = new THREE.Vector3(
        (startV.x + endV.x) / 2,
        yOffset + 1.85 + (lIdx % 4) * 0.25,
        (startV.z + endV.z) / 2
      );
      const curve = new THREE.QuadraticBezierCurve3(startV, midV, endV);
      const accentNum = parseHexColor(fromZ.targetColor, 0x38bdf8);
      const arcGeo = trackGeo(resourceManager, new THREE.BufferGeometry().setFromPoints(curve.getPoints(30)));
      const arcMat = trackMat(
        resourceManager,
        new THREE.LineBasicMaterial({color: accentNum, transparent: true, opacity: 0.58})
      );
      flowGroup.add(new THREE.Line(arcGeo, arcMat));

      const packetMat = trackMat(resourceManager, new THREE.MeshBasicMaterial({color: accentNum}));
      const packetMesh = new THREE.Mesh(packetGeo, packetMat);
      flowGroup.add(packetMesh);
      arcPackets.push({
        curve,
        mesh: packetMesh,
        speed: 0.18 + (lIdx % 4) * 0.04,
        offset: (lIdx * 0.13) % 1,
      });
    });
  }

  // 4. Proportionate Instanced Workstations (Desks + Dual Monitors + Chairs)
  const workStations = layer.stations.filter(s => {
    const r = roomById.get(s.room_id);
    return r && r.room_type !== 'BRIEFING';
  });
  if (workStations.length > 0) {
    const count = workStations.length;
    const deskTopGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.54, 0.04, 0.28));
    const deskTopMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({
        color: isAtelier ? 0xd4a373 : 0xcbd5e1,
        roughness: 0.45,
        metalness: 0.08,
      })
    );
    const deskBaseGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.46, 0.18, 0.22));
    const deskBaseMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({color: isAtelier ? 0x475569 : 0x1e293b, roughness: 0.7})
    );
    const monitorGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.18, 0.13, 0.025));
    const monitorMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({
        color: 0x38bdf8,
        emissive: 0x0ea5e9,
        emissiveIntensity: 0.85,
        roughness: 0.15,
      })
    );
    const chairGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.085, 0.085, 0.14, 10));
    const chairMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({color: 0x334155, roughness: 0.6})
    );
    const keyboardGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.22, 0.012, 0.068));
    const keyboardMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({color: 0x0f172a, roughness: 0.45, metalness: 0.25})
    );
    const mugGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.018, 0.016, 0.036, 8));
    const mugMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({color: isAtelier ? 0xf59e0b : 0xf8fafc, roughness: 0.35})
    );
    const lampShadeGeo = trackGeo(resourceManager, new THREE.ConeGeometry(0.032, 0.045, 8));
    const lampShadeMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({
        color: 0xfef3c7,
        emissive: 0xfde68a,
        emissiveIntensity: isAtelier ? 0.55 : 0.85,
        roughness: 0.25,
      })
    );

    const deskTops = new THREE.InstancedMesh(deskTopGeo, deskTopMat, count);
    const deskBases = new THREE.InstancedMesh(deskBaseGeo, deskBaseMat, count);
    const monitorsLeft = new THREE.InstancedMesh(monitorGeo, monitorMat, count);
    const monitorsRight = new THREE.InstancedMesh(monitorGeo, monitorMat, count);
    const chairs = new THREE.InstancedMesh(chairGeo, chairMat, count);
    const keyboards = new THREE.InstancedMesh(keyboardGeo, keyboardMat, count);
    const coffeeMugs = new THREE.InstancedMesh(mugGeo, mugMat, count);
    const deskLamps = new THREE.InstancedMesh(lampShadeGeo, lampShadeMat, count);

    const dummy = new THREE.Object3D();
    workStations.forEach((st, idx) => {
      dummy.rotation.set(0, 0, 0);

      dummy.position.set(st.anchor_x, yOffset + 0.2, st.anchor_y);
      dummy.updateMatrix();
      deskTops.setMatrixAt(idx, dummy.matrix);

      dummy.position.set(st.anchor_x, yOffset + 0.09, st.anchor_y);
      dummy.updateMatrix();
      deskBases.setMatrixAt(idx, dummy.matrix);

      dummy.position.set(st.anchor_x - 0.11, yOffset + 0.29, st.anchor_y - 0.06);
      dummy.updateMatrix();
      monitorsLeft.setMatrixAt(idx, dummy.matrix);

      dummy.position.set(st.anchor_x + 0.11, yOffset + 0.29, st.anchor_y - 0.06);
      dummy.updateMatrix();
      monitorsRight.setMatrixAt(idx, dummy.matrix);

      dummy.position.set(st.anchor_x, yOffset + 0.09, st.anchor_y + 0.22);
      dummy.updateMatrix();
      chairs.setMatrixAt(idx, dummy.matrix);

      dummy.position.set(st.anchor_x, yOffset + 0.226, st.anchor_y + 0.045);
      dummy.updateMatrix();
      keyboards.setMatrixAt(idx, dummy.matrix);

      dummy.position.set(st.anchor_x + 0.21, yOffset + 0.238, st.anchor_y + 0.055);
      dummy.updateMatrix();
      coffeeMugs.setMatrixAt(idx, dummy.matrix);

      dummy.position.set(st.anchor_x - 0.22, yOffset + 0.275, st.anchor_y - 0.065);
      dummy.updateMatrix();
      deskLamps.setMatrixAt(idx, dummy.matrix);
    });

    deskTops.instanceMatrix.needsUpdate = true;
    deskBases.instanceMatrix.needsUpdate = true;
    monitorsLeft.instanceMatrix.needsUpdate = true;
    monitorsRight.instanceMatrix.needsUpdate = true;
    chairs.instanceMatrix.needsUpdate = true;
    keyboards.instanceMatrix.needsUpdate = true;
    coffeeMugs.instanceMatrix.needsUpdate = true;
    deskLamps.instanceMatrix.needsUpdate = true;

    rootGroup.add(deskBases, deskTops, monitorsLeft, monitorsRight, chairs, keyboards, coffeeMugs, deskLamps);
  }

  // 5. Architectural Agent Placement + Living/Activity Pavilions (RES-01 visual-only)
  const assignedAgents = validAgents.filter(a => !isTemplate(a));
  const agentPositionById = assignArchitecturalAgentPositions(
    assignedAgents,
    layer.stations,
    boundsW,
    boundsH
  );
  if (viewScope === 'hq_unified' || layer.floor_id === 'hq-unified') {
    buildActivityPavilionsIntoGroup(activityGroup, boundsW, boundsH, yOffset, isAtelier, resourceManager);
    const activityAssignments = assignAgentsToActivityZones(assignedAgents);
    for (const agent of assignedAgents) {
      const assigned = activityAssignments.get(agent.agent_instance_id);
      if (!assigned || assigned.zoneId === 'department_desk') continue;
      const slotPos = computeActivityPavilionSlot(assigned.zoneId, assigned.slotIndex, boundsW, boundsH);
      const prevPlacement = agentPositionById.get(agent.agent_instance_id);
      if (prevPlacement) {
        agentPositionById.set(agent.agent_instance_id, {
          ...prevPlacement,
          pos: slotPos,
          isPromenade: assigned.zoneId === 'cafe_lounge' || assigned.zoneId === 'rag_library',
        });
      }
    }
  }

  // 6. Tailored Executive & Specialist Humanoid Agents (Hybrid 50 Detailed + InstancedMesh)
  const detailedLimit = isFocusedFloor ? DETAILED_AGENT_LIMIT : 16;
  const detailedAgents = assignedAgents.slice(0, detailedLimit);
  // Visual roles have no station or activity. Their fixed department coordinates
  // are shared by the instanced geometry, hit testing and minimap.
  const instancedAgents = [...assignedAgents.slice(detailedLimit), ...validAgents.filter(isTemplate)];

  const shadowGeo = trackGeo(resourceManager, new THREE.CircleGeometry(0.128, 20));
  const legGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.024, 0.019, 0.145, 10));
  const shoeGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.034, 0.022, 0.06));
  const shoulderGeo = trackGeo(resourceManager, new THREE.SphereGeometry(0.024, 10, 10));
  const armGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.019, 0.015, 0.125, 10));
  const handGeo = trackGeo(resourceManager, new THREE.SphereGeometry(0.016, 8, 8));
  const torsoGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.066, 0.05, 0.168, 14));
  const beltGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.053, 0.052, 0.022, 14));
  const buckleGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.022, 0.016, 0.012));
  const neckGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.019, 0.022, 0.028, 10));
  const collarGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.031, 0.038, 0.032, 10));
  const tieGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.016, 0.092, 0.008));
  const badgeGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.026, 0.034, 0.008));
  const briefcaseGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.022, 0.068, 0.09));
  const headGeo = trackGeo(resourceManager, new THREE.SphereGeometry(0.054, 16, 16));
  const hairGeo = trackGeo(resourceManager, new THREE.SphereGeometry(0.058, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.58));
  const hairBackGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.088, 0.062, 0.036));
  const hairBunGeo = trackGeo(resourceManager, new THREE.SphereGeometry(0.025, 10, 10));
  const headsetBandGeo = trackGeo(resourceManager, new THREE.TorusGeometry(0.058, 0.006, 8, 16, Math.PI));
  const earcupGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.016, 0.016, 0.012, 10));
  const visorGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.078, 0.02, 0.026));
  const eyeGeo = trackGeo(resourceManager, new THREE.SphereGeometry(0.0075, 8, 8));
  const eyeHighlightGeo = trackGeo(resourceManager, new THREE.SphereGeometry(0.0028, 6, 6));
  const haloGeo = trackGeo(resourceManager, new THREE.TorusGeometry(0.068, 0.008, 10, 24));
  const tabletGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.054, 0.072, 0.008));
  const statusGemGeo = trackGeo(resourceManager, new THREE.OctahedronGeometry(0.03, 0));
  const gemRingGeo = trackGeo(resourceManager, new THREE.TorusGeometry(0.044, 0.004, 6, 18));
  const ringGeo = trackGeo(resourceManager, new THREE.RingGeometry(0.102, 0.136, 24));
  const innerGlowRingGeo = trackGeo(resourceManager, new THREE.CircleGeometry(0.102, 24));

  const shadowMat = trackMat(
    resourceManager,
    new THREE.MeshBasicMaterial({color: 0x020617, transparent: true, opacity: isAtelier ? 0.18 : 0.38, depthWrite: false})
  );
  const legMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x1e293b, roughness: 0.62, metalness: 0.1})
  );
  const shoeMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x0f172a, roughness: 0.42, metalness: 0.28})
  );
  const beltMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x0f172a, roughness: 0.45, metalness: 0.25})
  );
  const buckleMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0xe2e8f0, roughness: 0.25, metalness: 0.78})
  );
  const collarMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0xf8fafc, roughness: 0.42})
  );
  const goldTieMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0xfacc15, emissive: 0xca8a04, emissiveIntensity: 0.25, roughness: 0.3, metalness: 0.45})
  );
  const navyTieMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x1e3a8a, roughness: 0.4, metalness: 0.15})
  );
  const briefcaseMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x334155, roughness: 0.4, metalness: 0.35})
  );
  const eyeMat = trackMat(
    resourceManager,
    new THREE.MeshBasicMaterial({color: 0x0f172a})
  );
  const eyeHighlightMat = trackMat(
    resourceManager,
    new THREE.MeshBasicMaterial({color: 0xffffff})
  );
  const arVisorMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x38bdf8, emissive: 0x0ea5e9, emissiveIntensity: 0.95, roughness: 0.1, metalness: 0.68})
  );
  const qaVisorMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x10b981, emissive: 0x059669, emissiveIntensity: 0.9, roughness: 0.12, metalness: 0.55})
  );
  const ceoHaloMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0xfacc15, emissive: 0xeab308, emissiveIntensity: 0.9, roughness: 0.18, metalness: 0.75})
  );
  const tabletMat = trackMat(
    resourceManager,
    new THREE.MeshStandardMaterial({color: 0x38bdf8, emissive: 0x0284c7, emissiveIntensity: 0.85, roughness: 0.18})
  );

  const SKIN_HEXES = [0xf5d0b5, 0xe8b896, 0xd49b76, 0xb87a56, 0x8d5538];
  const skinMats = SKIN_HEXES.map(hex =>
    trackMat(resourceManager, new THREE.MeshStandardMaterial({color: hex, roughness: 0.52}))
  );
  const HAIR_HEXES = [0x1e293b, 0x3b1f0e, 0x6b3a19, 0x854d0e, 0x94a3b8, 0x334155];
  const hairMats = HAIR_HEXES.map(hex =>
    trackMat(resourceManager, new THREE.MeshStandardMaterial({color: hex, roughness: 0.58, metalness: 0.06}))
  );

  const detailedVisuals: DetailedAgentAnim[] = [];
  const walkModulo = detailedAgents.length <= 12 ? 2 : 3;

  detailedAgents.forEach((agent, idx) => {
    const placement = agentPositionById.get(agent.agent_instance_id);
    const pos = placement?.pos ?? {x: agent.anchor_x, y: agent.anchor_y};
    const meshKey = `detailed-${layer.floor_id}-${agent.agent_instance_id}`;
    const group = new THREE.Group();
    group.name = meshKey;
    group.userData.atriumAgentMeshKey = meshKey;
    group.position.set(pos.x, yOffset + 0.015, pos.y);
    const agentVisualScale = layer.floor_id === 'hq-unified' ? 2.1 : 1.45;
    group.scale.setScalar(agentVisualScale);

    const deptColor = parseHexColor(agent.department_color, 0x38bdf8);
    const stateColor = STATE_HEX[agent.operational_state] ?? 0x94a3b8;
    const roleLow = `${agent.role} ${agent.department_name}`.toLowerCase();
    const isCeoOrOrch = roleLow.includes('ceo') || roleLow.includes('orch');
    const isEngineer = roleLow.includes('eng') || roleLow.includes('arch') || roleLow.includes('dev') || roleLow.includes('spatial') || roleLow.includes('game');
    const isQaOrSec = roleLow.includes('qa') || roleLow.includes('sec') || roleLow.includes('comp') || roleLow.includes('test') || roleLow.includes('legal');
    const isResearchOrProd = roleLow.includes('res') || roleLow.includes('anal') || roleLow.includes('prod') || roleLow.includes('rep') || roleLow.includes('data') || roleLow.includes('acad');
    const isDesignOrCreative = roleLow.includes('design') || roleLow.includes('ui') || roleLow.includes('ux') || roleLow.includes('brand') || roleLow.includes('creative');
    const isFinanceOrSales = roleLow.includes('fin') || roleLow.includes('sale') || roleLow.includes('ops') || roleLow.includes('pm') || roleLow.includes('mark');

    const skinMat = skinMats[idx % skinMats.length];
    const hairMat = hairMats[(idx * 3 + 1) % hairMats.length];

    const torsoMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({
        color: deptColor,
        emissive: deptColor,
        emissiveIntensity: 0.18,
        roughness: 0.36,
        metalness: 0.12,
      })
    );
    const badgeMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({color: 0xffffff, emissive: deptColor, emissiveIntensity: 0.9, roughness: 0.2})
    );
    const ringMat = trackMat(
      resourceManager,
      new THREE.MeshBasicMaterial({color: stateColor, side: THREE.DoubleSide})
    );

    // Soft floor contact shadow
    const shadowDisc = new THREE.Mesh(shadowGeo, shadowMat);
    shadowDisc.rotation.x = -Math.PI / 2;
    shadowDisc.position.y = 0.004;

    // Hip-pivoted articulated legs + shoes
    const legL = new THREE.Group();
    legL.position.set(-0.032, 0.15, 0);
    const legLMesh = new THREE.Mesh(legGeo, legMat);
    legLMesh.position.y = -0.07;
    legLMesh.userData.atriumAgentMeshKey = meshKey;
    const shoeL = new THREE.Mesh(shoeGeo, shoeMat);
    shoeL.position.set(0, -0.14, 0.012);
    legL.add(legLMesh, shoeL);

    const legR = new THREE.Group();
    legR.position.set(0.032, 0.15, 0);
    const legRMesh = new THREE.Mesh(legGeo, legMat);
    legRMesh.position.y = -0.07;
    legRMesh.userData.atriumAgentMeshKey = meshKey;
    const shoeR = new THREE.Mesh(shoeGeo, shoeMat);
    shoeR.position.set(0, -0.14, 0.012);
    legR.add(legRMesh, shoeR);

    // Sculpted blazer torso + belt/buckle + neck + crisp shirt collar + executive tie + chest ID badge
    const torso = new THREE.Mesh(torsoGeo, torsoMat);
    torso.scale.set(1.2, 1, 0.7);
    torso.position.y = 0.234;
    torso.userData.atriumAgentMeshKey = meshKey;

    const belt = new THREE.Mesh(beltGeo, beltMat);
    belt.scale.set(1.16, 1, 0.72);
    belt.position.y = 0.156;
    const buckle = new THREE.Mesh(buckleGeo, buckleMat);
    buckle.position.set(0, 0.156, 0.042);

    const neck = new THREE.Mesh(neckGeo, skinMat);
    neck.position.set(0, 0.324, 0);

    const collar = new THREE.Mesh(collarGeo, collarMat);
    collar.position.set(0, 0.312, 0.006);
    collar.userData.atriumAgentMeshKey = meshKey;

    const badge = new THREE.Mesh(badgeGeo, badgeMat);
    badge.position.set(0.03, 0.258, 0.047);

    if (isCeoOrOrch || isFinanceOrSales) {
      const tie = new THREE.Mesh(tieGeo, isCeoOrOrch ? goldTieMat : navyTieMat);
      tie.position.set(0, 0.25, 0.046);
      group.add(tie);
    }

    // Rounded shoulder-pivoted arms + hands (+ role props: tablet / briefcase)
    const armL = new THREE.Group();
    armL.position.set(-0.086, 0.296, 0);
    const shoulderL = new THREE.Mesh(shoulderGeo, torsoMat);
    const armLMesh = new THREE.Mesh(armGeo, torsoMat);
    armLMesh.position.y = -0.062;
    armLMesh.userData.atriumAgentMeshKey = meshKey;
    const handL = new THREE.Mesh(handGeo, skinMat);
    handL.position.y = -0.132;
    armL.add(shoulderL, armLMesh, handL);
    if (isFinanceOrSales && !isCeoOrOrch) {
      const briefcase = new THREE.Mesh(briefcaseGeo, briefcaseMat);
      briefcase.position.set(-0.012, -0.165, 0.008);
      armL.add(briefcase);
    }

    const armR = new THREE.Group();
    armR.position.set(0.086, 0.296, 0);
    const shoulderR = new THREE.Mesh(shoulderGeo, torsoMat);
    const armRMesh = new THREE.Mesh(armGeo, torsoMat);
    armRMesh.position.y = -0.062;
    armRMesh.userData.atriumAgentMeshKey = meshKey;
    const handR = new THREE.Mesh(handGeo, skinMat);
    handR.position.y = -0.132;
    armR.add(shoulderR, armRMesh, handR);
    if (isResearchOrProd) {
      const tablet = new THREE.Mesh(tabletGeo, tabletMat);
      tablet.position.set(0, -0.125, 0.038);
      tablet.rotation.x = -0.45;
      armR.add(tablet);
    }

    // Head group: natural skin + 4-style sculpted hair + expressive eyes / role visor / studio headset + CEO halo
    const head = new THREE.Group();
    head.position.set(0, 0.372, 0);
    const headMesh = new THREE.Mesh(headGeo, skinMat);
    headMesh.userData.atriumAgentMeshKey = meshKey;
    const hairCap = new THREE.Mesh(hairGeo, hairMat);
    hairCap.position.set(0, 0.009, -0.005);
    hairCap.rotation.x = -0.18;
    hairCap.userData.atriumAgentMeshKey = meshKey;
    head.add(headMesh, hairCap);

    const hairStyle = idx % 4;
    if (hairStyle === 2) {
      const hairBack = new THREE.Mesh(hairBackGeo, hairMat);
      hairBack.position.set(0, -0.012, -0.036);
      head.add(hairBack);
    } else if (hairStyle === 3) {
      const hairBun = new THREE.Mesh(hairBunGeo, hairMat);
      hairBun.position.set(0, 0.056, -0.032);
      head.add(hairBun);
    }

    if (isDesignOrCreative) {
      const headsetBand = new THREE.Mesh(headsetBandGeo, torsoMat);
      headsetBand.position.set(0, 0.008, 0);
      const earL = new THREE.Mesh(earcupGeo, torsoMat);
      earL.rotation.z = Math.PI / 2;
      earL.position.set(-0.058, 0.002, 0);
      const earR = new THREE.Mesh(earcupGeo, torsoMat);
      earR.rotation.z = Math.PI / 2;
      earR.position.set(0.058, 0.002, 0);
      head.add(headsetBand, earL, earR);
    }

    if (isEngineer) {
      const visor = new THREE.Mesh(visorGeo, arVisorMat);
      visor.position.set(0, 0.005, 0.047);
      head.add(visor);
    } else if (isQaOrSec) {
      const visor = new THREE.Mesh(visorGeo, qaVisorMat);
      visor.position.set(0, 0.005, 0.047);
      head.add(visor);
    } else {
      const eyeL = new THREE.Mesh(eyeGeo, eyeMat);
      eyeL.position.set(-0.018, 0.005, 0.05);
      const eyeR = new THREE.Mesh(eyeGeo, eyeMat);
      eyeR.position.set(0.018, 0.005, 0.05);
      const hiL = new THREE.Mesh(eyeHighlightGeo, eyeHighlightMat);
      hiL.position.set(-0.016, 0.008, 0.056);
      const hiR = new THREE.Mesh(eyeHighlightGeo, eyeHighlightMat);
      hiR.position.set(0.02, 0.008, 0.056);
      head.add(eyeL, eyeR, hiL, hiR);
    }
    if (isCeoOrOrch) {
      const halo = new THREE.Mesh(haloGeo, ceoHaloMat);
      halo.rotation.x = Math.PI / 2;
      halo.position.y = 0.082;
      head.add(halo);
    }

    const innerGlowMat = trackMat(
      resourceManager,
      new THREE.MeshBasicMaterial({color: stateColor, transparent: true, opacity: isAtelier ? 0.14 : 0.22, depthWrite: false})
    );
    const innerGlow = new THREE.Mesh(innerGlowRingGeo, innerGlowMat);
    innerGlow.rotation.x = -Math.PI / 2;
    innerGlow.position.y = 0.01;

    const ring = new THREE.Mesh(ringGeo, ringMat);
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = 0.012;
    ring.userData.atriumAgentMeshKey = meshKey;

    const isActiveTask = agent.operational_state === 'RUNNING' || agent.operational_state === 'HANDOFF';
    const isUrgent = agent.operational_state === 'APPROVAL_PENDING' || agent.operational_state === 'ERROR' || agent.operational_state === 'BLOCKED';

    let statusGem: THREE.Mesh | null = null;
    const gemIntensity = isActiveTask || isUrgent ? 1.05 : 0.65;
    const gemMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({
        color: stateColor,
        emissive: stateColor,
        emissiveIntensity: gemIntensity,
        roughness: 0.14,
      })
    );
    statusGem = new THREE.Mesh(statusGemGeo, gemMat);
    statusGem.position.set(0, 0.505, 0);
    if (isActiveTask || isUrgent) {
      const gemHalo = new THREE.Mesh(gemRingGeo, gemMat);
      gemHalo.rotation.x = Math.PI / 2.6;
      statusGem.add(gemHalo);
    }
    group.add(statusGem);

    group.add(shadowDisc, innerGlow, legL, legR, armL, armR, torso, belt, buckle, neck, collar, badge, head, ring);
    agentsGroup.add(group);
    pickables.push(torso, headMesh);

    registry.registerDetailedMesh(meshKey, {
      agentInstanceId: agent.agent_instance_id,
      floorId: agent.floor_id,
      roomId: agent.room_id,
      stationId: agent.station_id,
      displayName: agent.display_name,
      role: agent.role,
      departmentName: agent.department_name,
      operationalState: agent.operational_state,
    });

    const shouldWalk = isActiveTask || placement?.isPromenade === true || (!isUrgent && idx % walkModulo === 0);
    const walkPath = shouldWalk ? buildAgentWalkLoop(navGraph, agent.room_id, idx, boundsW, boundsH) : null;
    const {segLengths, totalLen} = walkPath ? computePathSegmentLengths(walkPath) : {segLengths: [], totalLen: 0};

    agentWorldPos.set(agent.agent_instance_id, new THREE.Vector3(pos.x, yOffset + 0.025, pos.y));
    detailedVisuals.push({
      agentId: agent.agent_instance_id,
      group,
      legL,
      legR,
      armL,
      armR,
      head,
      ring,
      statusGem,
      baseY: yOffset + 0.015,
      yOffset,
      phase: idx * 0.73,
      active: isActiveTask,
      urgentPulse: isUrgent,
      walkPath,
      walkSegLengths: segLengths,
      walkTotalLen: totalLen,
      walkSpeed: isActiveTask ? 1.15 : 0.72 + (idx % 4) * 0.09,
      directedOrder: null,
    });
  });

  // 6b. 3D Command & Reporting Hierarchy Layer (H01 -> Lead Orchestrator -> Department Specialists -> QA)
  if (detailedAgents.length > 0) {
    const h01BeaconPos = new THREE.Vector3(centerX, yOffset + 1.08, centerZ);
    const h01BeaconGeo = trackGeo(resourceManager, new THREE.OctahedronGeometry(0.11, 0));
    const h01BeaconMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({
        color: 0xfacc15,
        emissive: 0xeab308,
        emissiveIntensity: 0.95,
        roughness: 0.15,
        metalness: 0.5,
      })
    );
    const h01Beacon = new THREE.Mesh(h01BeaconGeo, h01BeaconMat);
    h01Beacon.position.copy(h01BeaconPos);
    hierarchyGroup.add(h01Beacon);

    const goldLineMat = trackMat(
      resourceManager,
      new THREE.LineBasicMaterial({color: 0xfacc15, transparent: true, opacity: 0.88})
    );
    const cyanLineMat = trackMat(
      resourceManager,
      new THREE.LineBasicMaterial({color: 0x38bdf8, transparent: true, opacity: 0.72})
    );
    const emeraldLineMat = trackMat(
      resourceManager,
      new THREE.LineBasicMaterial({color: 0x10b981, transparent: true, opacity: 0.78})
    );

    const orchAgent = detailedAgents.find(a => {
      const rl = `${a.role} ${a.display_name}`.toLowerCase();
      return rl.includes('orch') || rl.includes('ceo');
    });
    const orchPosRaw = orchAgent ? agentWorldPos.get(orchAgent.agent_instance_id) : null;
    const commandAnchor = orchPosRaw
      ? new THREE.Vector3(orchPosRaw.x, orchPosRaw.y + 0.58, orchPosRaw.z)
      : h01BeaconPos;

    if (orchPosRaw) {
      const h01Mid = new THREE.Vector3(
        (h01BeaconPos.x + commandAnchor.x) / 2,
        Math.max(h01BeaconPos.y, commandAnchor.y) + 0.42,
        (h01BeaconPos.z + commandAnchor.z) / 2
      );
      const h01Curve = new THREE.QuadraticBezierCurve3(h01BeaconPos, h01Mid, commandAnchor);
      const h01Geo = trackGeo(resourceManager, new THREE.BufferGeometry().setFromPoints(h01Curve.getPoints(20)));
      hierarchyGroup.add(new THREE.Line(h01Geo, goldLineMat));
    }

    detailedAgents.forEach((ag, hIdx) => {
      if (orchAgent && ag.agent_instance_id === orchAgent.agent_instance_id) return;
      const targetPos = agentWorldPos.get(ag.agent_instance_id);
      if (!targetPos) return;
      const endPt = new THREE.Vector3(targetPos.x, targetPos.y + 0.54, targetPos.z);
      const midPt = new THREE.Vector3(
        (commandAnchor.x + endPt.x) / 2,
        Math.max(commandAnchor.y, endPt.y) + 0.48 + (hIdx % 3) * 0.1,
        (commandAnchor.z + endPt.z) / 2
      );
      const rl = `${ag.role} ${ag.department_name}`.toLowerCase();
      const isQa = rl.includes('qa') || rl.includes('comp') || rl.includes('sec') || rl.includes('verif');
      const curve = new THREE.QuadraticBezierCurve3(commandAnchor, midPt, endPt);
      const lineGeo = trackGeo(resourceManager, new THREE.BufferGeometry().setFromPoints(curve.getPoints(22)));
      hierarchyGroup.add(new THREE.Line(lineGeo, isQa ? emeraldLineMat : cyanLineMat));
    });
  }

  let instancedPromenade: InstancedPromenadeGroup | null = null;

  if (instancedAgents.length > 0) {
    const bodyBatchKey = `${INSTANCED_BODY_BATCH_KEY}-${layer.floor_id}`;
    const headBatchKey = `${INSTANCED_HEAD_BATCH_KEY}-${layer.floor_id}`;

    const instBodyGeo = trackGeo(resourceManager, new THREE.CylinderGeometry(0.058, 0.044, 0.25, 12));
    const instBodyMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({color: 0xffffff, roughness: 0.34, metalness: 0.16})
    );
    const instHeadGeo = trackGeo(resourceManager, new THREE.SphereGeometry(0.052, 12, 12));
    const instHeadMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({color: 0xffffff, roughness: 0.46})
    );

    const bodyBatch = new THREE.InstancedMesh(instBodyGeo, instBodyMat, instancedAgents.length);
    bodyBatch.name = bodyBatchKey;
    bodyBatch.userData.atriumInstancedBatchKey = bodyBatchKey;

    const headBatch = new THREE.InstancedMesh(instHeadGeo, instHeadMat, instancedAgents.length);
    headBatch.name = headBatchKey;
    headBatch.userData.atriumInstancedBatchKey = headBatchKey;

    const dummy = new THREE.Object3D();
    const color = new THREE.Color();
    const walkers: InstancedPromenadeWalker[] = [];

    instancedAgents.forEach((agent, instanceId) => {
      const placement = agentPositionById.get(agent.agent_instance_id);
      const pos = placement?.pos ?? {x: agent.anchor_x, y: agent.anchor_y};

      dummy.position.set(pos.x, yOffset + 0.14, pos.y);
      dummy.rotation.set(0, 0, 0);
      dummy.updateMatrix();
      bodyBatch.setMatrixAt(instanceId, dummy.matrix);

      color.setHex(parseHexColor(agent.department_color, STATE_HEX[agent.operational_state] ?? 0x38bdf8));
      bodyBatch.setColorAt(instanceId, color);

      dummy.position.set(pos.x, yOffset + 0.31, pos.y);
      dummy.updateMatrix();
      headBatch.setMatrixAt(instanceId, dummy.matrix);

      color.setHex(SKIN_HEXES[instanceId % SKIN_HEXES.length]);
      headBatch.setColorAt(instanceId, color);

      if (placement?.isPromenade) {
        walkers.push({
          instanceId,
          agentId: agent.agent_instance_id,
          cx: placement.ovalCx,
          cy: placement.ovalCy,
          rx: placement.ovalRx,
          ry: placement.ovalRy,
          baseAngle: placement.ovalAngle,
          angularSpeed: 0.16 + (instanceId % 5) * 0.025,
          dir: placement.ovalDir,
          phase: instanceId * 0.41,
        });
      }

      const recordInput = {
        agentInstanceId: agent.agent_instance_id,
        floorId: agent.floor_id,
        roomId: agent.room_id,
        stationId: agent.station_id,
        displayName: agent.display_name,
        role: agent.role,
        departmentName: agent.department_name,
        operationalState: agent.operational_state,
      };
      registry.registerInstancedSlot(bodyBatchKey, instanceId, recordInput);
      registry.registerInstancedSlot(headBatchKey, instanceId, recordInput);
      agentWorldPos.set(agent.agent_instance_id, new THREE.Vector3(pos.x, yOffset + 0.025, pos.y));
    });

    bodyBatch.instanceMatrix.needsUpdate = true;
    if (bodyBatch.instanceColor) bodyBatch.instanceColor.needsUpdate = true;
    headBatch.instanceMatrix.needsUpdate = true;
    if (headBatch.instanceColor) headBatch.instanceColor.needsUpdate = true;

    if (walkers.length > 0) {
      instancedPromenade = {bodyBatch, headBatch, yOffset, boundsW, boundsH, walkers};
    }

    agentsGroup.add(bodyBatch, headBatch);
    pickables.push(bodyBatch, headBatch);
  }

  return {navGraph, atriumHub, detailedVisuals, instancedPromenade, arcPackets, roomAnchors};
}

export function buildAtriumWorldScene(
  layers: Office3DFloorLayer[],
  selectedFloorId: string,
  viewScope: AtriumViewScope,
  resourceManager: AtriumResourceManager,
  initialVisibility: AtriumLayerVisibility,
  theme: AtriumVisualTheme = 'cyber',
  wingFilter: HqWingFilter = 'all',
  isSyntheticPreview = false
): BuiltAtriumScene {
  const isAtelier = theme === 'atelier';
  const sortedLayers = [...layers].sort((a, b) => a.floor_index - b.floor_index);
  const selectedLayer =
    sortedLayers.find(l => l.floor_id === selectedFloorId) ?? sortedLayers[0];

  const targetLayers =
    viewScope === 'tower_cutaway' && sortedLayers.length > 1
      ? sortedLayers
      : selectedLayer
        ? [selectedLayer]
        : [];

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(isAtelier ? 0xeef4fb : 0x070e1c);

  const refBoundsW = Math.max(8, selectedLayer?.bounds_width || 12);
  const refBoundsH = Math.max(6, selectedLayer?.bounds_height || 8);

  const hemiLight = new THREE.HemisphereLight(
    isAtelier ? 0xffffff : 0xe0f2fe,
    isAtelier ? 0xcbd5e1 : 0x1e293b,
    isAtelier ? 1.35 : 1.25
  );
  scene.add(hemiLight);

  const dirLight = new THREE.DirectionalLight(0xffffff, isAtelier ? 1.25 : 1.3);
  dirLight.position.set(refBoundsW * 0.9, 18, refBoundsH * 0.95);
  scene.add(dirLight);

  const rimLight = new THREE.DirectionalLight(0x38bdf8, isAtelier ? 0.3 : 0.6);
  rimLight.position.set(-6, 10, -5);
  scene.add(rimLight);

  const registry = new AgentRegistry();
  const pickables: THREE.Object3D[] = [];
  const roomPickables: THREE.Object3D[] = [];
  const roomMetaById = new Map<string, RoomPickMeta>();
  const agentWorldPos = new Map<string, THREE.Vector3>();

  const rootGroup = new THREE.Group();
  const agentsGroup = new THREE.Group();
  agentsGroup.name = 'layer-agents';
  const glassGroup = new THREE.Group();
  glassGroup.name = 'layer-glass-partitions';
  const plantsGroup = new THREE.Group();
  plantsGroup.name = 'layer-atrium-plants';
  const kpiGroup = new THREE.Group();
  kpiGroup.name = 'layer-wall-kpi';
  const heatmapGroup = new THREE.Group();
  heatmapGroup.name = 'layer-heatmap';
  const flowGroup = new THREE.Group();
  flowGroup.name = 'layer-flow-arcs';
  const hierarchyGroup = new THREE.Group();
  hierarchyGroup.name = 'layer-hierarchy';
  const activityGroup = new THREE.Group();
  activityGroup.name = 'layer-activity-pavilions';
  scene.add(rootGroup, activityGroup, agentsGroup, glassGroup, plantsGroup, kpiGroup, heatmapGroup, flowGroup, hierarchyGroup);

  const hubs: Array<{mesh: THREE.Mesh; baseY: number}> = [];
  const allDetailedVisuals: DetailedAgentAnim[] = [];
  const allInstancedPromenades: InstancedPromenadeGroup[] = [];
  const allArcPackets: AnimatedArcPacket[] = [];
  const allRoomAnchors: RoomLabelAnchor[] = [];
  let activeNavGraph: AtriumNavGraph | null = null;

  targetLayers.forEach((layer, idx) => {
    const yOffset = viewScope === 'tower_cutaway' ? idx * FLOOR_VERTICAL_STRIDE : 0;
    const isFocused = layer.floor_id === selectedLayer?.floor_id;
    const handles = populateFloorIntoScene(
      layer,
      yOffset,
      isFocused,
      theme,
      viewScope,
      wingFilter,
      isSyntheticPreview,
      resourceManager,
      registry,
      pickables,
      roomPickables,
      roomMetaById,
      agentWorldPos,
      rootGroup,
      agentsGroup,
      glassGroup,
      plantsGroup,
      kpiGroup,
      heatmapGroup,
      flowGroup,
      hierarchyGroup,
      activityGroup
    );
    if (isFocused || !activeNavGraph) {
      activeNavGraph = handles.navGraph;
    }
    hubs.push({mesh: handles.atriumHub, baseY: yOffset + 0.22});
    allDetailedVisuals.push(...handles.detailedVisuals);
    if (handles.instancedPromenade) {
      allInstancedPromenades.push(handles.instancedPromenade);
    }
    allArcPackets.push(...handles.arcPackets);
    allRoomAnchors.push(...handles.roomAnchors);
  });

  // Glass Elevator Shaft + Animated Cabin in Tower Cutaway mode
  let elevatorCabin: THREE.Mesh | null = null;
  let towerMaxY = 0;
  if (viewScope === 'tower_cutaway' && targetLayers.length > 1) {
    towerMaxY = (targetLayers.length - 1) * FLOOR_VERTICAL_STRIDE;
    const anchor = selectedLayer?.portal_anchor ?? {x: refBoundsW / 2, y: refBoundsH / 2};
    const shaftHeight = towerMaxY + 2.0;

    const shaftGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.82, shaftHeight, 0.82));
    const shaftMat = trackMat(
      resourceManager,
      new THREE.MeshPhysicalMaterial({
        color: 0x38bdf8,
        transparent: true,
        opacity: 0.2,
        roughness: 0.15,
        depthWrite: false,
      })
    );
    const shaftMesh = new THREE.Mesh(shaftGeo, shaftMat);
    shaftMesh.position.set(anchor.x, shaftHeight / 2 - 0.1, anchor.y);
    glassGroup.add(shaftMesh);

    const cabinGeo = trackGeo(resourceManager, new THREE.BoxGeometry(0.62, 0.75, 0.62));
    const cabinMat = trackMat(
      resourceManager,
      new THREE.MeshStandardMaterial({
        color: 0x38bdf8,
        emissive: 0x0284c7,
        emissiveIntensity: 0.75,
        roughness: 0.25,
      })
    );
    elevatorCabin = new THREE.Mesh(cabinGeo, cabinMat);
    elevatorCabin.position.set(anchor.x, 0.5, anchor.y);
    rootGroup.add(elevatorCabin);
  }

  const floorCenter = new THREE.Vector3(
    refBoundsW / 2,
    viewScope === 'tower_cutaway' ? towerMaxY / 2 : 0.2,
    refBoundsH / 2
  );

  // Selection Halo Ring
  const selGeo = trackGeo(resourceManager, new THREE.RingGeometry(0.16, 0.24, 24));
  const selMat = trackMat(
    resourceManager,
    new THREE.MeshBasicMaterial({color: 0xfacc15, side: THREE.DoubleSide})
  );
  const selectionRing = new THREE.Mesh(selGeo, selMat);
  selectionRing.rotation.x = -Math.PI / 2;
  selectionRing.visible = false;
  scene.add(selectionRing);

  // Interactive A* Click-to-Walk Route Line + Destination Beacon
  const routeLineMat = trackMat(
    resourceManager,
    new THREE.LineBasicMaterial({color: 0x38bdf8, transparent: true, opacity: 0.92})
  );
  let routeLineGeo = new THREE.BufferGeometry();
  const routeLine = new THREE.Line(routeLineGeo, routeLineMat);
  routeLine.visible = false;
  scene.add(routeLine);
  resourceManager.registerDisposable(() => {
    routeLineGeo.dispose();
  });

  const beaconGeo = trackGeo(resourceManager, new THREE.RingGeometry(0.18, 0.28, 28));
  const beaconMat = trackMat(
    resourceManager,
    new THREE.MeshBasicMaterial({color: 0x38bdf8, side: THREE.DoubleSide, transparent: true, opacity: 0.85})
  );
  const routeBeacon = new THREE.Mesh(beaconGeo, beaconMat);
  routeBeacon.rotation.x = -Math.PI / 2;
  routeBeacon.visible = false;
  scene.add(routeBeacon);

  let currentSelectedAgentId: string | null = null;
  let activeRouteAgentId: string | null = null;
  let lastElapsedSec = 0;
  const instAnimDummy = new THREE.Object3D();
  const detailedById = new Map<string, DetailedAgentAnim>();
  for (const item of allDetailedVisuals) {
    detailedById.set(item.agentId, item);
  }

  const setLayerVisibility = (vis: AtriumLayerVisibility): void => {
    glassGroup.visible = vis.glassPartitions;
    plantsGroup.visible = vis.atriumPlants;
    kpiGroup.visible = vis.wallKpi;
    heatmapGroup.visible = vis.heatmap;
    flowGroup.visible = vis.flowArcs;
    hierarchyGroup.visible = vis.hierarchyLinks;
    agentsGroup.visible = vis.agentsVisible !== false;
    activityGroup.visible = vis.activityZones !== false;
  };
  setLayerVisibility(initialVisibility);

  const setSelectedAgent = (agentInstanceId: string | null): void => {
    currentSelectedAgentId = agentInstanceId;
    if (!agentInstanceId) {
      selectionRing.visible = false;
      return;
    }
    const pos = agentWorldPos.get(agentInstanceId);
    if (!pos) {
      selectionRing.visible = false;
      return;
    }
    selectionRing.position.set(pos.x, pos.y + 0.015, pos.z);
    selectionRing.visible = true;
  };

  const dispatchAgentToRoom = (agentInstanceId: string, targetRoomId: string): AgentRouteResult => {
    if (isTemplateId(agentInstanceId)) return {ok: false, reason: 'AGENT_NOT_ON_FLOOR', targetRoomId};
    const meta = roomMetaById.get(targetRoomId);
    if (!meta) {
      return {ok: false, reason: 'ROOM_NOT_FOUND', targetRoomId};
    }
    if (meta.isPassive) {
      return {ok: false, reason: 'PASSIVE_ROOM_BLOCKED', targetRoomId, targetRoomName: meta.name};
    }
    const item = detailedById.get(agentInstanceId);
    const curPos = agentWorldPos.get(agentInstanceId);
    if (!item || !curPos || !activeNavGraph) {
      return {ok: false, reason: 'AGENT_NOT_ON_FLOOR', targetRoomId, targetRoomName: meta.name};
    }
    const startNodeId = findNearestNavNodeId(activeNavGraph, {x: curPos.x, y: curPos.z});
    const goalDoorId = activeNavGraph.roomDoorwayNodeId.get(targetRoomId);
    if (!startNodeId || !goalDoorId) {
      return {ok: false, reason: 'NO_PATH_FOUND', targetRoomId, targetRoomName: meta.name};
    }
    const aStarNodes = findPath(activeNavGraph, startNodeId, goalDoorId);
    if (aStarNodes.length === 0) {
      return {ok: false, reason: 'NO_PATH_FOUND', targetRoomId, targetRoomName: meta.name};
    }

    const pts: Point2D[] = [{x: curPos.x, y: curPos.z}];
    for (const n of aStarNodes) {
      pts.push({x: n.x, y: n.y});
    }
    pts.push({x: meta.centerX, y: meta.centerZ});
    const {segLengths, totalLen} = computePathSegmentLengths(pts);

    item.directedOrder = {
      pts,
      segLengths,
      totalLen,
      startElapsedSec: lastElapsedSec,
      speed: 1.65,
      arrived: false,
      targetRoomId,
    };
    activeRouteAgentId = agentInstanceId;

    // Draw glowing 3D A* route line & destination beacon
    const lineVecs = pts.map(p => new THREE.Vector3(p.x, meta.yOffset + 0.06, p.y));
    const nextGeo = new THREE.BufferGeometry().setFromPoints(lineVecs);
    routeLineGeo.dispose();
    routeLineGeo = nextGeo;
    routeLine.geometry = routeLineGeo;
    routeLine.visible = true;

    routeBeacon.position.set(meta.centerX, meta.yOffset + 0.035, meta.centerZ);
    routeBeacon.visible = true;

    return {
      ok: true,
      targetRoomId,
      targetRoomName: meta.name,
      waypointCount: pts.length,
      distanceMeters: Number(totalLen.toFixed(1)),
    };
  };

  const updateAnimation = (elapsedSec: number, reducedMotion: boolean): void => {
    lastElapsedSec = elapsedSec;
    if (reducedMotion) return;
    for (const h of hubs) {
      h.mesh.rotation.z = elapsedSec * 0.45;
      h.mesh.position.y = h.baseY + Math.sin(elapsedSec * 2.1) * 0.025;
    }
    for (const item of allDetailedVisuals) {
      if (item.directedOrder) {
        const order = item.directedOrder;
        const dist = (elapsedSec - order.startElapsedSec) * order.speed;
        if (dist >= order.totalLen) {
          const dest = order.pts[order.pts.length - 1];
          item.group.position.set(dest.x, item.baseY, dest.y);
          item.legL.rotation.x = 0;
          item.legR.rotation.x = 0;
          item.armL.rotation.x = -0.35;
          item.armR.rotation.x = -0.35;
          item.head.rotation.y = Math.sin(elapsedSec * 1.1 + item.phase) * 0.24;
          const tracked = agentWorldPos.get(item.agentId);
          if (tracked) { tracked.set(dest.x, item.yOffset + 0.025, dest.y); }
          if (!order.arrived) {
            order.arrived = true;
            if (activeRouteAgentId === item.agentId) {
              routeLine.visible = false;
              routeBeacon.visible = false;
              activeRouteAgentId = null;
            }
          }
        } else {
          const sample = samplePathAtDistance(order.pts, order.segLengths, order.totalLen, dist, false);
          const stride = elapsedSec * 9.5 + item.phase;
          const bounce = Math.abs(Math.sin(stride)) * 0.02;
          item.group.position.set(sample.x, item.baseY + bounce, sample.y);
          if (Math.hypot(sample.dx, sample.dy) > 1e-4) {
            item.group.rotation.y = Math.atan2(sample.dx, sample.dy);
          }
          item.legL.rotation.x = Math.sin(stride) * 0.52;
          item.legR.rotation.x = -Math.sin(stride) * 0.52;
          item.armL.rotation.x = -Math.sin(stride) * 0.4;
          item.armR.rotation.x = Math.sin(stride) * 0.4;
          item.head.rotation.y = 0;
          const tracked = agentWorldPos.get(item.agentId);
          if (tracked) { tracked.set(sample.x, item.yOffset + 0.025, sample.y); }
        }
      } else if (item.walkPath && item.walkTotalLen > 0.2) {
        const dist = (elapsedSec * item.walkSpeed + item.phase * 2.4) % item.walkTotalLen;
        const sample = sampleClosedPath(item.walkPath, item.walkSegLengths, item.walkTotalLen, dist);
        const stride = elapsedSec * (item.active ? 8.2 : 6.4) + item.phase;
        const bounce = Math.abs(Math.sin(stride)) * 0.018;

        item.group.position.set(sample.x, item.baseY + bounce, sample.y);
        if (Math.hypot(sample.dx, sample.dy) > 1e-4) {
          item.group.rotation.y = Math.atan2(sample.dx, sample.dy);
        }
        item.legL.rotation.x = Math.sin(stride) * 0.48;
        item.legR.rotation.x = -Math.sin(stride) * 0.48;
        item.armL.rotation.x = -Math.sin(stride) * 0.36;
        item.armR.rotation.x = Math.sin(stride) * 0.36;
        item.head.rotation.y = Math.sin(elapsedSec * 1.1 + item.phase) * 0.12;

        const tracked = agentWorldPos.get(item.agentId);
        if (tracked) { tracked.set(sample.x, item.yOffset + 0.025, sample.y); }
      } else {
        // Seated workstation micro-animation: typing + glancing between dual monitors
        const typeCycle = elapsedSec * 5.2 + item.phase;
        item.armL.rotation.x = -0.58 + Math.sin(typeCycle) * 0.09;
        item.armR.rotation.x = -0.58 + Math.cos(typeCycle * 1.1) * 0.09;
        item.head.rotation.y = Math.sin(elapsedSec * 0.95 + item.phase) * 0.26;
        item.legL.rotation.x = 0;
        item.legR.rotation.x = 0;
        if (item.active) {
          item.group.position.y = item.baseY + Math.sin(elapsedSec * 3.0 + item.phase) * 0.015;
        }
      }
      if (item.urgentPulse || item.active) {
        const ringPulse = 1 + Math.sin(elapsedSec * (item.urgentPulse ? 5.5 : 3.2) + item.phase) * 0.16;
        item.ring.scale.set(ringPulse, ringPulse, 1);
      }
      if (item.statusGem) {
        item.statusGem.rotation.y = elapsedSec * 2.4 + item.phase;
        item.statusGem.position.y = 0.495 + Math.sin(elapsedSec * 3.4 + item.phase) * 0.025;
      }
    }
    if (routeBeacon.visible) {
      const bPulse = 1 + Math.sin(elapsedSec * 6.0) * 0.18;
      routeBeacon.scale.set(bPulse, bPulse, 1);
    }
    for (const prom of allInstancedPromenades) {
      for (const w of prom.walkers) {
        const angle = w.baseAngle + elapsedSec * w.angularSpeed * w.dir;
        const px = Math.max(0.45, Math.min(prom.boundsW - 0.45, prom.walkers.length ? w.cx + Math.cos(angle) * w.rx : w.cx));
        const py = Math.max(3.18, Math.min(prom.boundsH - 3.18, w.cy + Math.sin(angle) * w.ry));
        const bob = Math.abs(Math.sin(elapsedSec * 6.0 + w.phase)) * 0.015;
        const heading = Math.atan2(-Math.sin(angle) * w.rx * w.dir, Math.cos(angle) * w.ry * w.dir);

        instAnimDummy.position.set(px, prom.yOffset + 0.14 + bob, py);
        instAnimDummy.rotation.set(0, heading, 0);
        instAnimDummy.updateMatrix();
        prom.bodyBatch.setMatrixAt(w.instanceId, instAnimDummy.matrix);

        instAnimDummy.position.set(px, prom.yOffset + 0.31 + bob, py);
        instAnimDummy.updateMatrix();
        prom.headBatch.setMatrixAt(w.instanceId, instAnimDummy.matrix);

        const tracked = agentWorldPos.get(w.agentId);
        if (tracked) { tracked.set(px, prom.yOffset + 0.025, py); }
      }
      prom.bodyBatch.instanceMatrix.needsUpdate = true;
      prom.headBatch.instanceMatrix.needsUpdate = true;
    }
    for (const pkt of allArcPackets) {
      const t = (elapsedSec * pkt.speed + pkt.offset) % 1;
      pkt.curve.getPoint(t, pkt.mesh.position);
    }
    if (elevatorCabin && towerMaxY > 0) {
      const t = (Math.sin(elapsedSec * 0.65) + 1) / 2;
      elevatorCabin.position.y = 0.45 + t * towerMaxY;
    }
    if (selectionRing.visible) {
      if (currentSelectedAgentId) {
        const selPos = agentWorldPos.get(currentSelectedAgentId);
        if (selPos) {
          selectionRing.position.set(selPos.x, selPos.y + 0.015, selPos.z);
        }
      }
      const pulse = 1 + Math.sin(elapsedSec * 5) * 0.08;
      selectionRing.scale.set(pulse, pulse, 1);
    }
  };

  return {
    scene,
    floorCenter,
    registry,
    navGraph:
      activeNavGraph ??
      buildFloorNavigationGraph({
        floor_id: selectedFloorId,
        floor_index: 0,
        name: 'Empty',
        lifecycle: 'ACTIVE',
        bounds_width: 12,
        bounds_height: 8,
        portal_anchor: {x: 6, y: 4},
        rooms: [],
        stations: [],
        agents: [],
      }),
    pickables,
    roomPickables,
    roomAnchors: allRoomAnchors,
    setLayerVisibility,
    setSelectedAgent,
    getAgentWorldPosition: (agentInstanceId: string) => agentWorldPos.get(agentInstanceId) ?? null,
    getRoomWorldPosition: (roomId: string) => {
      const m = roomMetaById.get(roomId);
      return m ? new THREE.Vector3(m.centerX, m.yOffset + 0.2, m.centerZ) : null;
    },
    dispatchAgentToRoom,
    updateAnimation,
  };
}

export function buildAtriumFloorScene(
  layer: Office3DFloorLayer,
  resourceManager: AtriumResourceManager,
  initialVisibility: AtriumLayerVisibility,
  theme: AtriumVisualTheme = 'cyber'
): BuiltAtriumScene {
  return buildAtriumWorldScene(
    [layer],
    layer.floor_id,
    'single_floor',
    resourceManager,
    initialVisibility,
    theme
  );
}
