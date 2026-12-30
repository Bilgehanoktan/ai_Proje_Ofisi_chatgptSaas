/** Eco-Rotunda Digital Twin & 4-Floor Circular Tower 3D Engine for AI Company OS.
 *
 * Binds live `Office3DFloorLayer[]` snapshot data (all 4 floors, real rooms, and 267-catalog agents)
 * onto a 2.4x expanded biophilic circular island with:
 *   - 3D cylindrical glass pavilion pods arranged in two concentric corridor tiers
 *   - 17 bespoke department 3D interior designs (`resolveDepartmentInterior` + `drawPodInterior`)
 *   - 9-state canonical runtime visualization (RUNNING, WAITING, HANDOFF, MEETING, VERIFYING,
 *     APPROVAL_PENDING, ERROR, OFFLINE, IDLE)
 *   - Toggleable geodesic transparent Glass Dome & 4-Floor Circular Tower mode
 *   - Live `routeSteps` / `HANDOFF` Neural Flow arcs, Rotunda Huddle decision ring,
 *     focused Department Mini HUD, and 08:00-23:00 dynamic lighting
 */
import {
  drawAtelierCharacter,
  normalizeCanonicalAgentState,
  type AgentHitBox,
  type AtelierLabelMode,
  type Camera3D,
  type CanonicalAgentState,
  type FloorHitLabel,
  type Office3DAgent,
  type Office3DFloorLayer,
  type Office3DRouteStep,
  type Projected2D,
} from './office3dEngine';

export type RotundaInteriorId =
  | 'p_eng'
  | 'p_ai'
  | 'p_plat'
  | 'p_data'
  | 'p_ux'
  | 'p_qa1'
  | 'p_fin'
  | 'p_sales'
  | 'p_mkt'
  | 'p_ops'
  | 'p_sup'
  | 'p_hr'
  | 'p_ceo'
  | 'p_orch'
  | 'p_sec'
  | 'p_qa0'
  | 'p_legal';

export type DepartmentInteriorSpec = {
  id: RotundaInteriorId;
  label: string;
  floorTone: string;
  accent: string;
};

export type RotundaPodLayout = {
  room_id: string;
  floor_id: string;
  floor_index: number;
  name: string;
  department_slug: string;
  cx: number;
  cy: number;
  rx: number;
  ry: number;
  z: number;
  color: string;
  interior: DepartmentInteriorSpec;
  agentCount: number;
  activeCount: number;
  blockedCount: number;
  totalTokens: number;
};

export type RotundaPlacedAgent = {
  agent: Office3DAgent;
  canonicalState: CanonicalAgentState;
  podId: string;
  x: number;
  y: number;
  z: number;
  bridgeIdx: number;
  socialZone: 'rotunda' | 'cafe' | 'garden' | null;
  huddleSlot: number;
  walkPhase: number;
};

export type PodHitPolygon = {
  podId: string;
  floorId: string;
  name: string;
  cx: number;
  cy: number;
  pts: Array<{x: number; y: number}>;
};

export type RotundaRenderResult = {
  agentHits: AgentHitBox[];
  floorLabels: FloorHitLabel[];
  podHits: PodHitPolygon[];
};

type Pt2 = {x: number; y: number; depth: number};

const INTERIORS: Record<RotundaInteriorId, DepartmentInteriorSpec> = {
  p_eng: {id: 'p_eng', label: 'Çift Sunucu Kulesi & U-Konsol', floorTone: '#ddd8e8', accent: '#735aa0'},
  p_ai: {id: 'p_ai', label: 'Holografik Nöral Çekirdek & GPU', floorTone: '#d2e5e2', accent: '#27796e'},
  p_plat: {id: 'p_plat', label: '3 Panelli NOC Telemetri Duvarı', floorTone: '#d4e0ec', accent: '#3b6ea5'},
  p_data: {id: 'p_data', label: '3B Hologram Grafik Masası', floorTone: '#e6d9e3', accent: '#8e4c7a'},
  p_ux: {id: 'p_ux', label: 'Çizim Stüdyosu & Wireframe Panosu', floorTone: '#f0e4d7', accent: '#b45c36'},
  p_qa1: {id: 'p_qa1', label: 'Otomatik Test Tezgâhı & Prob', floorTone: '#e8dfd5', accent: '#98613e'},
  p_fin: {id: 'p_fin', label: 'Pirinç Detaylı Bütçe Masası & Kasa', floorTone: '#efe8d5', accent: '#9a7b2c'},
  p_sales: {id: 'p_sales', label: 'Sunum Sahnesi & Gelir Hunisi', floorTone: '#f1e3d8', accent: '#b45c36'},
  p_mkt: {id: 'p_mkt', label: 'Medya Duvarı & Yaratıcı Stüdyo', floorTone: '#eadce7', accent: '#8e4c7a'},
  p_ops: {id: 'p_ops', label: 'Işıklı Lojistik Rota Harita Masası', floorTone: '#d6e7e6', accent: '#2b7a78'},
  p_sup: {id: 'p_sup', label: 'Dairesel Konukseverlik & Destek Barı', floorTone: '#dae5f0', accent: '#3b6ea5'},
  p_hr: {id: 'p_hr', label: 'İç Mekân Ağacı & Biyofilik Lounge', floorTone: '#e2def0', accent: '#5f5298'},
  p_ceo: {id: 'p_ceo', label: 'Yuvarlak Komuta Masası & Holo Küre', floorTone: '#dce2ec', accent: '#34496b'},
  p_orch: {id: 'p_orch', label: 'Paralel Dalga Radar Halkası', floorTone: '#d5e6e3', accent: '#27796e'},
  p_sec: {id: 'p_sec', label: 'SOC Kalkan Çekirdeği & Duvarı', floorTone: '#ead9dc', accent: '#9b3b49'},
  p_qa0: {id: 'p_qa0', label: 'H01 Onay Kemeri & Doğrulama Kürsüsü', floorTone: '#ebe1d6', accent: '#98613e'},
  p_legal: {id: 'p_legal', label: 'Maun Hukuk Kütüphanesi & Masa', floorTone: '#e5e0ec', accent: '#5f5298'},
};

export function resolveDepartmentInterior(slug?: string, name?: string): DepartmentInteriorSpec {
  const key = `${slug || ''} ${name || ''}`.toLowerCase();
  if (key.includes('ceo') || key.includes('strateji') || key.includes('executive') || key.includes('yönetim')) return INTERIORS.p_ceo;
  if (key.includes('orch') || key.includes('orkest')) return INTERIORS.p_orch;
  if (key.includes('sec') || key.includes('güvenlik') || key.includes('guvenlik')) return INTERIORS.p_sec;
  if (key.includes('legal') || key.includes('hukuk') || key.includes('uyum') || key.includes('compliance')) return INTERIORS.p_legal;
  if (key.includes('qa0') || key.includes('kapı') || key.includes('kapi') || key.includes('gate')) return INTERIORS.p_qa0;
  if (key.includes('qa') || key.includes('otomasyon') || key.includes('test') || key.includes('kalite')) return INTERIORS.p_qa1;
  if (key.includes('ai') || key.includes('rag') || key.includes('research') || key.includes('araştırma') || key.includes('arastirma')) return INTERIORS.p_ai;
  if (key.includes('plat') || key.includes('infra') || key.includes('devops') || key.includes('sre')) return INTERIORS.p_plat;
  if (key.includes('data') || key.includes('veri') || key.includes('analitik') || key.includes('analytics')) return INTERIORS.p_data;
  if (key.includes('ux') || key.includes('tasarım') || key.includes('tasarim') || key.includes('ürün') || key.includes('product')) return INTERIORS.p_ux;
  if (key.includes('eng') || key.includes('müh') || key.includes('muh') || key.includes('dev')) return INTERIORS.p_eng;
  if (key.includes('fin') || key.includes('bütçe') || key.includes('butce')) return INTERIORS.p_fin;
  if (key.includes('sales') || key.includes('satış') || key.includes('satis') || key.includes('growth') || key.includes('büyüme')) return INTERIORS.p_sales;
  if (key.includes('mkt') || key.includes('pazarlama') || key.includes('marketing')) return INTERIORS.p_mkt;
  if (key.includes('sup') || key.includes('müşteri') || key.includes('musteri') || key.includes('destek')) return INTERIORS.p_sup;
  if (key.includes('hr') || key.includes('insan') || key.includes('kültür') || key.includes('people')) return INTERIORS.p_hr;
  if (key.includes('ops') || key.includes('tedarik') || key.includes('operasyon')) return INTERIORS.p_ops;
  return INTERIORS.p_eng;
}

const BRIDGES = [
  {x1: -3.2, y1: -2.8, z1: 0.42, x2: -9.4, y2: -6.2, z2: 0.65},
  {x1: 3.8, y1: 0.8, z1: 0.42, x2: 10.2, y2: 2.6, z2: 0.85},
  {x1: -2.6, y1: 3.0, z1: 0.42, x2: -8.6, y2: 8.6, z2: 1.1},
];

const KOI_FISH = [
  {r: 6.2, speed: 0.26, phase: 0.2, color: '#f97316'},
  {r: 6.9, speed: -0.21, phase: 1.9, color: '#fb923c'},
  {r: 5.8, speed: 0.30, phase: 3.4, color: '#f8fafc'},
  {r: 7.4, speed: -0.24, phase: 4.8, color: '#ea580c'},
  {r: 6.5, speed: 0.19, phase: 5.7, color: '#fbbf24'},
];

const SOCIAL_SPOTS: Array<{zone: 'rotunda' | 'cafe' | 'garden'; x: number; y: number; z: number}> = (() => {
  const spots: Array<{zone: 'rotunda' | 'cafe' | 'garden'; x: number; y: number; z: number}> = [];
  for (let i = 0; i < 12; i += 1) {
    const a = (i / 12) * Math.PI * 2 + 0.25;
    spots.push({zone: 'rotunda', x: Math.cos(a) * 3.35, y: Math.sin(a) * 3.2, z: 0.42});
  }
  for (let i = 0; i < 10; i += 1) {
    const col = i % 5;
    const row = Math.floor(i / 5);
    spots.push({zone: 'cafe', x: 4.55 + col * 0.88, y: 6.15 + row * 1.15, z: 0.36});
  }
  [
    [-7.6, -7.8], [7.8, -6.8], [-8.8, 2.2], [2.4, 11.4],
    [-1.8, -11.6], [10.4, -4.4], [-3.2, 11.2],
  ].forEach(([gx, gy]) => {
    spots.push({zone: 'garden', x: gx, y: gy, z: 0.04});
  });
  return spots;
})();

function hashStr(str: string): number {
  let h = 2166136261;
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

function lerpHex(a: string, b: string, t: number): string {
  const ca = parseInt(a.slice(1), 16);
  const cb = parseInt(b.slice(1), 16);
  const r = Math.round(((ca >> 16) & 255) + (((cb >> 16) & 255) - ((ca >> 16) & 255)) * t);
  const g = Math.round(((ca >> 8) & 255) + (((cb >> 8) & 255) - ((ca >> 8) & 255)) * t);
  const bl = Math.round((ca & 255) + ((cb & 255) - (ca & 255)) * t);
  return '#' + ((1 << 24) + (r << 16) + (g << 8) + bl).toString(16).slice(1);
}

/** Deterministically maps live `Office3DFloorLayer[]` rooms and agents onto the 2.4x expanded Eco-Rotunda island. */
export function buildRotundaCampusLayout(
  layers: Office3DFloorLayer[],
  runningOverride = false
): {pods: RotundaPodLayout[]; agents: RotundaPlacedAgent[]} {
  const sortedLayers = [...layers].sort((a, b) => a.floor_index - b.floor_index);
  type RawRoom = {
    room_id: string;
    floor_id: string;
    floor_index: number;
    name: string;
    department_slug: string;
    agents: Office3DAgent[];
  };
  const rawRooms: RawRoom[] = [];

  for (const layer of sortedLayers) {
    const byRoom = new Map<string, Office3DAgent[]>();
    for (const ag of layer.agents) {
      const list = byRoom.get(ag.room_id) ?? [];
      list.push(ag);
      byRoom.set(ag.room_id, list);
    }
    const layerRooms = layer.rooms.length > 0 ? layer.rooms : [];
    for (const rm of layerRooms) {
      rawRooms.push({
        room_id: rm.room_id,
        floor_id: layer.floor_id,
        floor_index: layer.floor_index,
        name: rm.name,
        department_slug: rm.department_slug,
        agents: byRoom.get(rm.room_id) ?? [],
      });
    }
    // Catch any agents whose room_id wasn't in layer.rooms
    const knownIds = new Set(layerRooms.map(r => r.room_id));
    for (const [rid, agList] of byRoom.entries()) {
      if (!knownIds.has(rid) && agList.length > 0) {
        rawRooms.push({
          room_id: rid,
          floor_id: layer.floor_id,
          floor_index: layer.floor_index,
          name: agList[0].department_name || rid,
          department_slug: agList[0].department_name || 'core',
          agents: agList,
        });
      }
    }
  }

  const totalPods = rawRooms.length;
  const innerPodCount = totalPods <= 6 ? totalPods : Math.min(5, Math.max(3, Math.floor(totalPods * 0.28)));
  const outerPodCount = Math.max(0, totalPods - innerPodCount);

  const pods: RotundaPodLayout[] = [];
  const placedAgents: RotundaPlacedAgent[] = [];
  let walkerSlot = 0;
  let socialSlot = 0;
  let huddleSlot = 0;

  rawRooms.forEach((rm, pIdx) => {
    const interior = resolveDepartmentInterior(rm.department_slug, rm.name);
    const agCount = rm.agents.length;
    const isInner = pIdx < innerPodCount;
    const ringRadius = isInner ? 14.2 : 22.4;
    const angle = isInner
      ? (pIdx / Math.max(1, innerPodCount)) * Math.PI * 2 - Math.PI * 0.72
      : ((pIdx - innerPodCount + 0.5) / Math.max(1, outerPodCount)) * Math.PI * 2 - Math.PI * 0.85;

    const rx = agCount >= 18 ? 5.1 : agCount >= 12 ? 4.5 : 3.8;
    const ry = rx * 0.81;
    const cx = Math.cos(angle) * ringRadius;
    const cy = Math.sin(angle) * ringRadius * 0.96;
    const z = rm.floor_index === 0 ? 1.05 : rm.floor_index === 2 ? 0.85 : 0.65;

    let activeCount = 0;
    let blockedCount = 0;
    let totalTokens = 0;
    const seatedInPod: Array<{ag: Office3DAgent; st: CanonicalAgentState; hSlot: number}> = [];

    rm.agents.forEach((ag, k) => {
      const st = normalizeCanonicalAgentState(
        ag.canonical_state ?? (runningOverride && ag.operational_state === 'RUNNING' ? 'RUNNING' : ag.operational_state),
        ag.lease_status
      );
      if (st === 'RUNNING' || st === 'HANDOFF' || st === 'VERIFYING') activeCount += 1;
      if (st === 'ERROR' || st === 'APPROVAL_PENDING') blockedCount += 1;
      totalTokens += ag.last_tokens || 0;

      const isLead = k === 0;
      const myHuddleSlot = (isLead || st === 'MEETING') && huddleSlot < 10 ? huddleSlot++ : -1;

      // Distribute ~15% of IDLE agents from crowded pods into social zones to keep pods spacious
      if (st === 'IDLE' && agCount >= 12 && k === agCount - 1 && walkerSlot < 9 && pIdx % 2 === 0) {
        const bIdx = walkerSlot % BRIDGES.length;
        const lane = Math.floor(walkerSlot / BRIDGES.length);
        const br = BRIDGES[bIdx];
        const t = 0.24 + ((lane + 0.5) / 3) * 0.52;
        placedAgents.push({
          agent: ag,
          canonicalState: st,
          podId: rm.room_id,
          x: br.x1 + (br.x2 - br.x1) * t,
          y: br.y1 + (br.y2 - br.y1) * t,
          z: br.z1 + (br.z2 - br.z1) * t,
          bridgeIdx: bIdx,
          socialZone: null,
          huddleSlot: -1,
          walkPhase: walkerSlot * 0.41,
        });
        walkerSlot += 1;
      } else if (st === 'IDLE' && agCount >= 14 && k >= agCount - 3 && socialSlot < SOCIAL_SPOTS.length) {
        const sp = SOCIAL_SPOTS[socialSlot++];
        placedAgents.push({
          agent: ag,
          canonicalState: st,
          podId: rm.room_id,
          x: sp.x,
          y: sp.y,
          z: sp.z,
          bridgeIdx: -1,
          socialZone: sp.zone,
          huddleSlot: -1,
          walkPhase: 0,
        });
      } else {
        seatedInPod.push({ag, st, hSlot: myHuddleSlot});
      }
    });

    // Spacious dual-ring seating inside the glass pavilion (zero shoulder overlap + clearance for bespoke interior)
    const totalSeated = seatedInPod.length;
    const innerN = totalSeated <= 5 ? totalSeated : Math.max(2, Math.min(6, Math.round(totalSeated * 0.30)));
    const outerN = Math.max(0, totalSeated - innerN);

    seatedInPod.forEach((entry, idx) => {
      let ax: number;
      let ay: number;
      if (idx < innerN) {
        const a = (idx / Math.max(1, innerN)) * Math.PI * 2 + pIdx * 0.4;
        ax = cx + Math.cos(a) * rx * 0.48;
        ay = cy + Math.sin(a) * ry * 0.50;
      } else {
        const oIdx = idx - innerN;
        const a = ((oIdx + 0.5) / Math.max(1, outerN)) * Math.PI * 2 + pIdx * 0.4 + Math.PI / Math.max(2, innerN);
        ax = cx + Math.cos(a) * rx * 0.80;
        ay = cy + Math.sin(a) * ry * 0.84;
      }
      placedAgents.push({
        agent: entry.ag,
        canonicalState: entry.st,
        podId: rm.room_id,
        x: ax,
        y: ay,
        z,
        bridgeIdx: -1,
        socialZone: null,
        huddleSlot: entry.hSlot,
        walkPhase: 0,
      });
    });

    const firstColor = rm.agents[0]?.department_color;
    pods.push({
      room_id: rm.room_id,
      floor_id: rm.floor_id,
      floor_index: rm.floor_index,
      name: rm.name,
      department_slug: rm.department_slug,
      cx,
      cy,
      rx,
      ry,
      z,
      color: firstColor && firstColor.startsWith('#') ? firstColor : interior.accent,
      interior,
      agentCount: agCount,
      activeCount,
      blockedCount,
      totalTokens,
    });
  });

  return {pods, agents: placedAgents};
}

function getDynamicPalette(dayHour: number) {
  let nightAmt = 0;
  let goldenAmt = 0;
  if (dayHour >= 19.5) {
    nightAmt = Math.min(1, (dayHour - 19.5) / 2.0);
    goldenAmt = Math.max(0, 1 - nightAmt);
  } else if (dayHour >= 16.5) {
    goldenAmt = Math.min(1, (dayHour - 16.5) / 2.0);
  } else if (dayHour < 10.0) {
    goldenAmt = Math.max(0, (10.0 - dayHour) / 2.5) * 0.45;
  }
  const bg0 = lerpHex(lerpHex('#dbe9f4', '#f7e1c4', goldenAmt), '#10283d', nightAmt);
  const bg1 = lerpHex(lerpHex('#bfd4e4', '#dfba94', goldenAmt), '#06111d', nightAmt);
  return {
    bg0,
    bg1,
    nightAmt,
    goldenAmt,
    campusTop: lerpHex(lerpHex('#7da87b', '#7ea16b', goldenAmt), '#3c6848', nightAmt),
    campusWalk: lerpHex(lerpHex('#f3f1ec', '#f2e6d5', goldenAmt), '#cad3ce', nightAmt),
    campusSide: lerpHex(lerpHex('#b5c2cc', '#c9b296', goldenAmt), '#1c3542', nightAmt),
    campusStroke: nightAmt > 0.5 ? 'rgba(125,211,252,0.55)' : goldenAmt > 0.4 ? 'rgba(146,64,14,0.34)' : 'rgba(37,99,235,0.32)',
    waterTop: lerpHex(lerpHex('#38a3b8', '#3b8291', goldenAmt), '#164e68', nightAmt),
    waterRing: nightAmt > 0.5 ? 'rgba(103,232,249,0.48)' : 'rgba(255,255,255,0.52)',
    rotundaTop: lerpHex('#e7dac6', '#d7cfc2', nightAmt),
    rotundaSide: lerpHex('#c6b398', '#9d8f7d', nightAmt),
    podSide: lerpHex('#d8d2c6', '#b8b0a2', nightAmt),
    glassWall: nightAmt > 0.5 ? 'rgba(186,230,253,0.16)' : goldenAmt > 0.4 ? 'rgba(254,243,199,0.22)' : 'rgba(224,242,254,0.24)',
    glassRim: nightAmt > 0.5 ? 'rgba(224,242,254,0.74)' : goldenAmt > 0.4 ? 'rgba(251,191,36,0.72)' : 'rgba(59,130,246,0.58)',
    bridgeTop: nightAmt > 0.5 ? 'rgba(186,230,253,0.48)' : goldenAmt > 0.4 ? 'rgba(253,230,138,0.55)' : 'rgba(186,230,253,0.62)',
    bridgeEdge: nightAmt > 0.5 ? '#38bdf8' : goldenAmt > 0.4 ? '#d97706' : '#2563eb',
    pillBg: nightAmt > 0.5 ? 'rgba(241,248,252,0.94)' : 'rgba(255,255,255,0.96)',
    pillFg: '#0c1c2c',
  };
}

function drawPoly(ctx: CanvasRenderingContext2D, pts: Pt2[], fill: string | null, stroke: string | null, lw = 1) {
  if (pts.length === 0) return;
  ctx.beginPath();
  ctx.moveTo(pts[0].x, pts[0].y);
  for (let i = 1; i < pts.length; i += 1) ctx.lineTo(pts[i].x, pts[i].y);
  ctx.closePath();
  if (fill) {
    ctx.fillStyle = fill;
    ctx.fill();
  }
  if (stroke) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = lw;
    ctx.stroke();
  }
}

function ellipsePoly(
  p: (x: number, y: number, z: number) => Pt2,
  cx: number,
  cy: number,
  rx: number,
  ry: number,
  z: number,
  steps: number
): Pt2[] {
  const pts: Pt2[] = [];
  for (let i = 0; i < steps; i += 1) {
    const a = (i / steps) * Math.PI * 2;
    pts.push(p(cx + Math.cos(a) * rx, cy + Math.sin(a) * ry, z));
  }
  return pts;
}

function drawExtrudedEllipse(
  ctx: CanvasRenderingContext2D,
  p: (x: number, y: number, z: number) => Pt2,
  cx: number,
  cy: number,
  rx: number,
  ry: number,
  z0: number,
  z1: number,
  topFill: string,
  sideFill: string,
  stroke: string | null,
  lw = 1.2
) {
  const steps = 26;
  const bot = ellipsePoly(p, cx, cy, rx, ry, z0, steps);
  const top = ellipsePoly(p, cx, cy, rx, ry, z1, steps);
  for (let i = 0; i < steps; i += 1) {
    const n = (i + 1) % steps;
    drawPoly(ctx, [bot[i], bot[n], top[n], top[i]], sideFill, null, 0);
  }
  drawPoly(ctx, top, topFill, stroke, lw);
}

function drawBox(
  ctx: CanvasRenderingContext2D,
  p: (x: number, y: number, z: number) => Pt2,
  x: number,
  y: number,
  w: number,
  h: number,
  z0: number,
  z1: number,
  topFill: string,
  sideA: string,
  sideB: string,
  stroke: string | null
) {
  const b0 = p(x, y, z0), b1 = p(x + w, y, z0), b2 = p(x + w, y + h, z0), b3 = p(x, y + h, z0);
  const t0 = p(x, y, z1), t1 = p(x + w, y, z1), t2 = p(x + w, y + h, z1), t3 = p(x, y + h, z1);
  drawPoly(ctx, [b1, b2, t2, t1], sideA, stroke, 0.65);
  drawPoly(ctx, [b2, b3, t3, t2], sideB, stroke, 0.65);
  drawPoly(ctx, [t0, t1, t2, t3], topFill, stroke, 0.75);
}

function drawTree(
  ctx: CanvasRenderingContext2D,
  p: (x: number, y: number, z: number) => Pt2,
  x: number,
  y: number,
  z: number,
  scaleMul = 1
) {
  const b = p(x, y, z);
  ctx.beginPath();
  ctx.ellipse(b.x + 2, b.y + 3, 11 * scaleMul, 5 * scaleMul, 0, 0, Math.PI * 2);
  ctx.fillStyle = 'rgba(15,23,42,0.16)';
  ctx.fill();
  const trunkTop = p(x, y, z + 0.62 * scaleMul);
  ctx.strokeStyle = '#78350f';
  ctx.lineWidth = 3 * scaleMul;
  ctx.beginPath();
  ctx.moveTo(b.x, b.y);
  ctx.lineTo(trunkTop.x, trunkTop.y);
  ctx.stroke();
  const c1 = p(x, y, z + 1.08 * scaleMul);
  const c2 = p(x - 0.34 * scaleMul, y + 0.2 * scaleMul, z + 0.8 * scaleMul);
  const c3 = p(x + 0.34 * scaleMul, y - 0.18 * scaleMul, z + 0.84 * scaleMul);
  ctx.fillStyle = '#166534';
  ctx.beginPath(); ctx.arc(c2.x, c2.y, 7.2 * scaleMul, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = '#16a34a';
  ctx.beginPath(); ctx.arc(c3.x, c3.y, 7.2 * scaleMul, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = '#22c55e';
  ctx.beginPath(); ctx.arc(c1.x, c1.y, 8.4 * scaleMul, 0, Math.PI * 2); ctx.fill();
}

function drawStatusPill(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  text: string,
  bg: string,
  fg: string,
  dotColor: string,
  border: string
) {
  ctx.font = '600 11px Inter, system-ui, sans-serif';
  const tw = ctx.measureText(text).width;
  const pw = tw + 22;
  const ph = 20;
  ctx.beginPath();
  ctx.roundRect(x - pw / 2, y - ph / 2, pw, ph, 10);
  ctx.fillStyle = bg;
  ctx.fill();
  ctx.strokeStyle = border;
  ctx.lineWidth = 1.1;
  ctx.stroke();
  ctx.fillStyle = dotColor;
  ctx.beginPath();
  ctx.arc(x - pw / 2 + 9, y, 3.1, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = fg;
  ctx.textAlign = 'left';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, x - pw / 2 + 16, y + 0.5);
}

function drawGlassPavilionWall(
  ctx: CanvasRenderingContext2D,
  p: (x: number, y: number, z: number) => Pt2,
  cx: number,
  cy: number,
  rx: number,
  ry: number,
  z0: number,
  z1: number,
  glassWall: string,
  glassRim: string,
  accentColor: string,
  isHighlighted: boolean
) {
  const steps = 26;
  const bot = ellipsePoly(p, cx, cy, rx, ry, z0, steps);
  const top = ellipsePoly(p, cx, cy, rx, ry, z1, steps);
  for (let i = 0; i < steps; i += 1) {
    const n = (i + 1) % steps;
    drawPoly(ctx, [bot[i], bot[n], top[n], top[i]], glassWall, null, 0);
    if (i % 4 === 0) {
      ctx.strokeStyle = 'rgba(255,255,255,0.20)';
      ctx.lineWidth = 0.75;
      ctx.beginPath();
      ctx.moveTo(bot[i].x, bot[i].y);
      ctx.lineTo(top[i].x, top[i].y);
      ctx.stroke();
    }
  }
  drawPoly(ctx, top, null, isHighlighted ? '#22d3ee' : glassRim, isHighlighted ? 2.1 : 1.3);
  drawPoly(ctx, bot, null, accentColor, isHighlighted ? 1.9 : 1.1);
}

function drawGlassDome(
  ctx: CanvasRenderingContext2D,
  p: (x: number, y: number, z: number) => Pt2,
  cx: number,
  cy: number,
  baseZ: number,
  radius: number,
  height: number,
  openAmt: number,
  nightAmt: number
) {
  if (openAmt <= 0.02) return;
  const h = height * openAmt;
  const glassFill = nightAmt > 0.5 ? 'rgba(56,189,248,0.09)' : 'rgba(224,242,254,0.18)';
  const ribStroke = nightAmt > 0.5 ? 'rgba(125,211,252,0.58)' : 'rgba(37,99,235,0.42)';
  const ringStroke = nightAmt > 0.5 ? 'rgba(165,180,252,0.38)' : 'rgba(96,165,250,0.34)';

  ctx.save();
  ctx.globalAlpha = Math.min(1, openAmt * 1.15);
  const bands = [
    {r0: 1.0, z0: 0.0, r1: 0.84, z1: 0.44},
    {r0: 0.84, z0: 0.44, r1: 0.56, z1: 0.80},
    {r0: 0.56, z0: 0.80, r1: 0.24, z1: 0.98},
  ];
  const segs = 24;
  for (const b of bands) {
    const lower = ellipsePoly(p, cx, cy, radius * b.r0, radius * 0.96 * b.r0, baseZ + h * b.z0, segs);
    const upper = ellipsePoly(p, cx, cy, radius * b.r1, radius * 0.96 * b.r1, baseZ + h * b.z1, segs);
    for (let i = 0; i < segs; i += 1) {
      const n = (i + 1) % segs;
      drawPoly(ctx, [lower[i], lower[n], upper[n], upper[i]], glassFill, null, 0);
    }
    drawPoly(ctx, upper, null, ringStroke, 1.0);
  }
  drawPoly(ctx, ellipsePoly(p, cx, cy, radius, radius * 0.96, baseZ, 30), null, ribStroke, 1.4);
  for (let i = 0; i < 8; i += 1) {
    const a = (i / 8) * Math.PI * 2;
    const ca = Math.cos(a), sa = Math.sin(a);
    ctx.beginPath();
    for (let step = 0; step <= 10; step += 1) {
      const t = step / 10;
      const phi = t * Math.PI * 0.42;
      const rr = radius * Math.cos(phi);
      const zz = baseZ + h * Math.sin(phi) * 1.04;
      const pt = p(cx + ca * rr, cy + sa * rr * 0.96, zz);
      if (step === 0) ctx.moveTo(pt.x, pt.y);
      else ctx.lineTo(pt.x, pt.y);
    }
    ctx.strokeStyle = ribStroke;
    ctx.lineWidth = 1.3;
    ctx.stroke();
  }
  drawPoly(
    ctx,
    ellipsePoly(p, cx, cy, radius * 0.24, radius * 0.23, baseZ + h * 0.98, 22),
    nightAmt > 0.5 ? 'rgba(56,189,248,0.16)' : 'rgba(255,255,255,0.28)',
    ribStroke,
    1.5
  );
  ctx.restore();
}

function drawPodInterior(
  ctx: CanvasRenderingContext2D,
  p: (x: number, y: number, z: number) => Pt2,
  interiorId: RotundaInteriorId,
  cx: number,
  cy: number,
  rx: number,
  ry: number,
  z: number,
  timeSec: number
) {
  const s = Math.min(rx, ry) / 4.2;
  const zb = z + 0.03;
  const pulse = 0.5 + 0.5 * Math.sin(timeSec * 3.2 + cx);

  switch (interiorId) {
    case 'p_eng': {
      drawBox(ctx, p, cx - 1.2 * s, cy - 0.95 * s, 0.7 * s, 0.52 * s, zb, zb + 1.3 * s, '#312e81', '#1e1b4b', '#172554', '#818cf8');
      drawBox(ctx, p, cx + 0.5 * s, cy - 0.95 * s, 0.7 * s, 0.52 * s, zb, zb + 1.3 * s, '#312e81', '#1e1b4b', '#172554', '#818cf8');
      const l1 = p(cx - 0.85 * s, cy - 0.42 * s, zb + 0.9 * s);
      const l2 = p(cx + 0.85 * s, cy - 0.42 * s, zb + 0.9 * s);
      ctx.fillStyle = pulse > 0.4 ? '#38bdf8' : '#a855f7';
      ctx.beginPath(); ctx.arc(l1.x, l1.y, 2.1, 0, Math.PI * 2); ctx.arc(l2.x, l2.y, 2.1, 0, Math.PI * 2); ctx.fill();
      drawBox(ctx, p, cx - 0.82 * s, cy + 0.1 * s, 1.64 * s, 0.62 * s, zb, zb + 0.42 * s, '#6366f1', '#4338ca', '#312e81', '#c7d2fe');
      break;
    }
    case 'p_ai': {
      drawExtrudedEllipse(ctx, p, cx, cy, 1.0 * s, 0.84 * s, zb, zb + 0.32 * s, '#0f766e', '#115e59', '#2dd4bf', 1.2);
      drawExtrudedEllipse(ctx, p, cx, cy, 0.44 * s, 0.38 * s, zb + 0.32 * s, zb + 1.42 * s, 'rgba(45,212,191,0.55)', 'rgba(20,184,166,0.34)', '#5eead4', 1.2);
      const orbR = 0.8 * s + Math.sin(timeSec * 3) * 0.08 * s;
      drawPoly(ctx, ellipsePoly(p, cx, cy, orbR, orbR * 0.88, zb + 0.92 * s, 18), null, '#22d3ee', 1.4);
      break;
    }
    case 'p_plat': {
      [-1.1, 0, 1.1].forEach((ox, idx) => {
        drawBox(ctx, p, cx + (ox - 0.4) * s, cy + (idx === 1 ? -1.1 : -0.8) * s, 0.8 * s, 0.16 * s, zb + 0.15 * s, zb + 1.15 * s, '#0284c7', '#0369a1', '#0c4a6e', '#7dd3fc');
      });
      drawExtrudedEllipse(ctx, p, cx, cy + 0.28 * s, 0.96 * s, 0.66 * s, zb, zb + 0.42 * s, '#1e3a5f', '#0f2942', '#38bdf8', 1.1);
      break;
    }
    case 'p_data': {
      drawExtrudedEllipse(ctx, p, cx, cy, 1.2 * s, 0.92 * s, zb, zb + 0.38 * s, '#3b1d45', '#2a1233', '#e879f9', 1.1);
      [0.55, 0.95, 1.28, 0.78].forEach((hh, idx) => {
        const bx = cx + (-0.7 + idx * 0.44) * s;
        const animH = hh * (0.85 + 0.15 * Math.sin(timeSec * 2.5 + idx));
        drawBox(ctx, p, bx, cy - 0.16 * s, 0.26 * s, 0.26 * s, zb + 0.38 * s, zb + (0.38 + animH) * s, idx % 2 === 0 ? '#f0abfc' : '#38bdf8', '#c026d3', '#701a75', null);
      });
      break;
    }
    case 'p_ux': {
      drawBox(ctx, p, cx - 0.96 * s, cy - 0.42 * s, 1.92 * s, 0.84 * s, zb, zb + 0.44 * s, '#fde68a', '#d97706', '#b45309', '#fffbeb');
      drawBox(ctx, p, cx - 0.9 * s, cy - 1.1 * s, 0.78 * s, 0.14 * s, zb + 0.2 * s, zb + 1.1 * s, '#fb923c', '#ea580c', '#9a3412', '#ffedd5');
      drawBox(ctx, p, cx + 0.14 * s, cy - 1.1 * s, 0.78 * s, 0.14 * s, zb + 0.2 * s, zb + 1.1 * s, '#38bdf8', '#0284c7', '#075985', '#e0f2fe');
      break;
    }
    case 'p_qa1': {
      drawBox(ctx, p, cx - 1.1 * s, cy - 0.38 * s, 2.2 * s, 0.76 * s, zb, zb + 0.46 * s, '#78350f', '#451a03', '#29180d', '#fbbf24');
      drawBox(ctx, p, cx - 0.86 * s, cy - 0.18 * s, 0.68 * s, 0.2 * s, zb + 0.46 * s, zb + 0.86 * s, '#10b981', '#059669', '#047857', '#a7f3d0');
      drawBox(ctx, p, cx + 0.18 * s, cy - 0.18 * s, 0.68 * s, 0.2 * s, zb + 0.46 * s, zb + 0.86 * s, '#f59e0b', '#d97706', '#b45309', '#fde68a');
      break;
    }
    case 'p_fin': {
      drawExtrudedEllipse(ctx, p, cx, cy, 1.3 * s, 0.82 * s, zb, zb + 0.44 * s, '#78350f', '#451a03', '#fbbf24', 1.35);
      drawBox(ctx, p, cx - 0.62 * s, cy - 1.2 * s, 1.24 * s, 0.2 * s, zb + 0.1 * s, zb + 1.0 * s, '#ca8a04', '#854d0e', '#422006', '#fef08a');
      break;
    }
    case 'p_sales': {
      drawExtrudedEllipse(ctx, p, cx, cy + 0.2 * s, 1.2 * s, 0.86 * s, zb, zb + 0.26 * s, '#c2410c', '#9a3412', '#fdba74', 1.1);
      [0.92, 0.66, 0.40].forEach((rFrac, idx) => {
        drawExtrudedEllipse(ctx, p, cx, cy - 0.62 * s, rFrac * s, rFrac * 0.75 * s, zb + (0.26 + idx * 0.34) * s, zb + (0.56 + idx * 0.34) * s, idx === 2 ? '#fbbf24' : '#f97316', '#9a3412', '#ffedd5', 0.9);
      });
      break;
    }
    case 'p_mkt': {
      drawBox(ctx, p, cx - 1.2 * s, cy - 1.0 * s, 2.4 * s, 0.22 * s, zb + 0.1 * s, zb + 1.18 * s, '#c026d3', '#86198f', '#4a044e', '#f5d0fe');
      drawExtrudedEllipse(ctx, p, cx, cy + 0.34 * s, 1.0 * s, 0.7 * s, zb, zb + 0.34 * s, '#a21caf', '#701a75', '#f0abfc', 1.0);
      break;
    }
    case 'p_ops': {
      drawBox(ctx, p, cx - 1.15 * s, cy - 0.72 * s, 2.3 * s, 1.44 * s, zb, zb + 0.44 * s, '#0f766e', '#115e59', '#134e4a', '#5eead4');
      const pA = p(cx - 0.8 * s, cy - 0.28 * s, zb + 0.47 * s);
      const pB = p(cx, cy + 0.24 * s, zb + 0.47 * s);
      const pC = p(cx + 0.8 * s, cy - 0.24 * s, zb + 0.47 * s);
      ctx.strokeStyle = '#67e8f9'; ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.moveTo(pA.x, pA.y); ctx.lineTo(pB.x, pB.y); ctx.lineTo(pC.x, pC.y); ctx.stroke();
      break;
    }
    case 'p_sup': {
      drawExtrudedEllipse(ctx, p, cx, cy, 1.15 * s, 0.92 * s, zb, zb + 0.46 * s, '#2563eb', '#1d4ed8', '#93c5fd', 1.25);
      drawExtrudedEllipse(ctx, p, cx, cy, 0.6 * s, 0.48 * s, zb + 0.46 * s, zb + 0.52 * s, '#e0f2fe', '#bae6fd', '#38bdf8', 0.9);
      break;
    }
    case 'p_hr': {
      drawExtrudedEllipse(ctx, p, cx, cy, 1.24 * s, 1.0 * s, zb, zb + 0.22 * s, '#7c3aed', '#5b21b6', '#ddd6fe', 1.0);
      drawTree(ctx, p, cx, cy, zb + 0.28 * s, 0.82 * s);
      break;
    }
    case 'p_ceo': {
      drawExtrudedEllipse(ctx, p, cx, cy, 1.12 * s, 0.9 * s, zb, zb + 0.46 * s, '#1e293b', '#0f172a', '#f59e0b', 1.45);
      const gl = p(cx, cy, zb + 1.0 * s);
      ctx.save();
      ctx.fillStyle = 'rgba(34,211,238,0.28)'; ctx.strokeStyle = '#38bdf8'; ctx.lineWidth = 1.35;
      ctx.beginPath(); ctx.arc(gl.x, gl.y, 9.5 * s, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.restore();
      break;
    }
    case 'p_orch': {
      drawExtrudedEllipse(ctx, p, cx, cy, 1.16 * s, 0.94 * s, zb, zb + 0.42 * s, '#0f292e', '#081c20', '#2dd4bf', 1.35);
      const rA = timeSec * 2.2;
      const r0 = p(cx, cy, zb + 0.46 * s);
      const r1 = p(cx + Math.cos(rA) * 1.0 * s, cy + Math.sin(rA) * 0.84 * s, zb + 0.46 * s);
      ctx.strokeStyle = '#5eead4'; ctx.lineWidth = 1.7;
      ctx.beginPath(); ctx.moveTo(r0.x, r0.y); ctx.lineTo(r1.x, r1.y); ctx.stroke();
      break;
    }
    case 'p_sec': {
      drawExtrudedEllipse(ctx, p, cx, cy, 1.02 * s, 0.84 * s, zb, zb + 0.4 * s, '#4c0519', '#2b0510', '#f43f5e', 1.45);
      const shPt = p(cx, cy, zb + 1.02 * s + Math.sin(timeSec * 3) * 0.1);
      ctx.save();
      ctx.fillStyle = 'rgba(244,63,94,0.34)'; ctx.strokeStyle = '#fb7185'; ctx.lineWidth = 1.45;
      ctx.beginPath();
      ctx.moveTo(shPt.x, shPt.y - 9.5 * s); ctx.lineTo(shPt.x + 7.5 * s, shPt.y - 4.5 * s);
      ctx.lineTo(shPt.x + 6.5 * s, shPt.y + 4.5 * s); ctx.lineTo(shPt.x, shPt.y + 10.5 * s);
      ctx.lineTo(shPt.x - 6.5 * s, shPt.y + 4.5 * s); ctx.lineTo(shPt.x - 7.5 * s, shPt.y - 4.5 * s);
      ctx.closePath(); ctx.fill(); ctx.stroke();
      ctx.restore();
      break;
    }
    case 'p_qa0': {
      drawBox(ctx, p, cx - 0.96 * s, cy - 0.28 * s, 0.26 * s, 0.34 * s, zb, zb + 1.3 * s, '#d97706', '#92400e', '#78350f', '#fde68a');
      drawBox(ctx, p, cx + 0.7 * s, cy - 0.28 * s, 0.26 * s, 0.34 * s, zb, zb + 1.3 * s, '#d97706', '#92400e', '#78350f', '#fde68a');
      drawBox(ctx, p, cx - 0.96 * s, cy - 0.28 * s, 1.92 * s, 0.34 * s, zb + 1.15 * s, zb + 1.42 * s, '#10b981', '#059669', '#047857', '#a7f3d0');
      break;
    }
    case 'p_legal': {
      drawBox(ctx, p, cx - 1.05 * s, cy - 0.9 * s, 2.1 * s, 0.3 * s, zb, zb + 1.2 * s, '#581c87', '#4c1d95', '#3b0764', '#d8b4fe');
      drawExtrudedEllipse(ctx, p, cx, cy + 0.24 * s, 1.0 * s, 0.62 * s, zb, zb + 0.44 * s, '#78350f', '#451a03', '#d97706', 1.2);
      break;
    }
  }
}

export function renderEcoRotundaFrame(params: {
  ctx: CanvasRenderingContext2D;
  width: number;
  height: number;
  camera: Camera3D;
  layers: Office3DFloorLayer[];
  towerMode: boolean;
  showDome: boolean;
  domeAnim: number;
  dayHour: number;
  huddleAnim: number;
  densityFocus: boolean;
  showHandoffs: boolean;
  labelMode: AtelierLabelMode;
  selectedFloorId: string;
  focusedPodId: string | null;
  selectedAgentId: string | null;
  hoveredAgentId: string | null;
  running: boolean;
  routeSteps: Office3DRouteStep[];
  timeSec: number;
  reducedMotion: boolean;
}): RotundaRenderResult {
  const {
    ctx,
    width,
    height,
    camera,
    layers,
    towerMode,
    domeAnim,
    dayHour,
    huddleAnim,
    densityFocus,
    showHandoffs,
    labelMode,
    selectedFloorId,
    focusedPodId,
    selectedAgentId,
    hoveredAgentId,
    running,
    routeSteps,
    timeSec,
    reducedMotion,
  } = params;

  const pal = getDynamicPalette(dayHour);
  const grad = ctx.createRadialGradient(width * 0.5, height * 0.45, 36, width * 0.5, height * 0.5, Math.max(width, height) * 0.75);
  grad.addColorStop(0, pal.bg0);
  grad.addColorStop(1, pal.bg1);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, width, height);

  const agentHits: AgentHitBox[] = [];
  const floorLabels: FloorHitLabel[] = [];
  const podHits: PodHitPolygon[] = [];
  if (layers.length === 0) return {agentHits, floorLabels, podHits};

  const {pods, agents} = buildRotundaCampusLayout(layers, running);
  const isVisibleInDensity = (item: RotundaPlacedAgent) => {
    if (!densityFocus) return true;
    return (
      item.canonicalState !== 'IDLE' ||
      item.huddleSlot >= 0 ||
      item.bridgeIdx >= 0 ||
      item.socialZone !== null ||
      item.agent.agent_instance_id === selectedAgentId
    );
  };

  const cosY = Math.cos(camera.yaw);
  const sinY = Math.sin(camera.yaw);
  const sinP = Math.sin(camera.pitch);
  const cosP = Math.cos(camera.pitch);

  // 4-FLOOR CIRCULAR TOWER MODE
  if (towerMode) {
    const cx = width * 0.5;
    const cy = height * 0.68;
    const scale = (Math.min(width * 0.88, height * 0.96) / 56) * camera.zoom;
    const p = (x: number, y: number, z: number): Pt2 => {
      const rx = x * cosY - y * sinY;
      const ry = x * sinY + y * cosY;
      return {x: cx + camera.panX + rx * scale, y: cy + camera.panY + ry * sinP * scale - z * cosP * scale, depth: ry};
    };

    const sortedLayers = [...layers].sort((a, b) => a.floor_index - b.floor_index);
    const tierStep = 6.4;
    const topZ = Math.max(1, sortedLayers.length - 1) * tierStep;

    drawPoly(ctx, ellipsePoly(p, 0, 0, 24.6, 23.8, -1.1, 34), 'rgba(2,12,22,0.48)', null, 0);
    drawBox(ctx, p, -1.4, -1.2, 2.8, 2.4, 0, topZ + 1.4, 'rgba(186,230,253,0.34)', 'rgba(56,189,248,0.18)', 'rgba(99,102,241,0.18)', pal.bridgeEdge);
    const cabZ = 0.8 + (reducedMotion ? 0.5 : Math.sin(timeSec * 0.9) * 0.5 + 0.5) * Math.max(1, topZ - 1.2);
    drawBox(ctx, p, -0.98, -0.85, 1.96, 1.7, cabZ, cabZ + 0.9, '#38bdf8', '#0284c7', '#0369a1', '#e0f2fe');

    const bodyScale = Math.max(0.22, Math.min(0.92, (scale / 24) * 0.42 * (0.9 + 0.14 * Math.min(2.2, camera.zoom))));

    sortedLayers.forEach((layer, idx) => {
      const isSel = layer.floor_id === selectedFloorId;
      const tierR = idx === sortedLayers.length - 1 && layer.agents.length === 0 ? 14.4 : idx === 1 ? 23.4 : 21.8;
      const tierZ = idx * tierStep;

      ctx.save();
      ctx.globalAlpha = isSel ? 1 : 0.42;
      drawExtrudedEllipse(ctx, p, 0, 0, tierR, tierR * 0.96, tierZ - 0.6, tierZ, pal.campusWalk, pal.campusSide, isSel ? pal.bridgeEdge : pal.campusStroke, isSel ? 1.9 : 1.1);
      drawPoly(ctx, ellipsePoly(p, 0, 0, tierR - 1.1, (tierR - 1.1) * 0.96, tierZ + 0.01, 32), pal.campusTop, null, 0);

      const tierPods = pods.filter(pd => pd.floor_id === layer.floor_id);
      const podRingR = tierR * 0.64;
      const tierAgents: Array<{item: RotundaPlacedAgent; pt: Pt2}> = [];

      tierPods.forEach((pd, pIdx) => {
        const a = (pIdx / Math.max(1, tierPods.length)) * Math.PI * 2 + idx * 0.5;
        const px = Math.cos(a) * podRingR;
        const py = Math.sin(a) * podRingR * 0.96;
        const prx = Math.min(4.6, tierR * 0.21);
        const pry = prx * 0.84;
        const pts = ellipsePoly(p, px, py, prx, pry, tierZ + 0.18, 20);
        if (isSel) podHits.push({podId: pd.room_id, floorId: pd.floor_id, name: pd.name, cx: px, cy: py, pts: pts.map(q => ({x: q.x, y: q.y}))});

        drawExtrudedEllipse(ctx, p, px, py, prx, pry, tierZ + 0.02, tierZ + 0.18, pd.interior.floorTone, pal.podSide, pd.color, 1.2);
        drawPodInterior(ctx, p, pd.interior.id, px, py, prx, pry, tierZ + 0.18, timeSec);
        drawGlassPavilionWall(ctx, p, px, py, prx, pry, tierZ + 0.18, tierZ + 1.2, pal.glassWall, pal.glassRim, pd.color, false);

        const podAgents = agents.filter(ag => ag.podId === pd.room_id && isVisibleInDensity(ag));
        const innerN = podAgents.length <= 5 ? podAgents.length : Math.max(2, Math.min(6, Math.round(podAgents.length * 0.3)));
        const outerN = Math.max(0, podAgents.length - innerN);
        podAgents.forEach((item, k) => {
          const ax =
            k < innerN
              ? px + Math.cos((k / Math.max(1, innerN)) * Math.PI * 2) * prx * 0.48
              : px + Math.cos(((k - innerN + 0.5) / Math.max(1, outerN)) * Math.PI * 2) * prx * 0.80;
          const ay =
            k < innerN
              ? py + Math.sin((k / Math.max(1, innerN)) * Math.PI * 2) * pry * 0.50
              : py + Math.sin(((k - innerN + 0.5) / Math.max(1, outerN)) * Math.PI * 2) * pry * 0.84;
          tierAgents.push({item, pt: p(ax, ay, tierZ + 0.2)});
        });
      });

      tierAgents
        .sort((a, b) => a.pt.depth - b.pt.depth)
        .forEach(({item, pt}) => {
          const feet: Projected2D = {sx: pt.x, sy: pt.y, depth: pt.depth, scale: bodyScale};
          drawAtelierCharacter(
            ctx,
            feet,
            bodyScale,
            item.agent,
            item.canonicalState,
            selectedAgentId === item.agent.agent_instance_id,
            hoveredAgentId === item.agent.agent_instance_id,
            timeSec,
            reducedMotion
          );
          if (isSel) {
            agentHits.push({
              agent_instance_id: item.agent.agent_instance_id,
              floor_id: item.agent.floor_id,
              sx: pt.x,
              sy: pt.y - 18 * bodyScale,
              radius: Math.max(9, 16 * bodyScale),
              depth: pt.depth,
            });
          }
        });

      const flPt = p(tierR + 1.8, 0, tierZ + 0.3);
      const labelText = `${layer.name} (${layer.agents.length})`;
      drawStatusPill(ctx, flPt.x, flPt.y, labelText, pal.pillBg, pal.pillFg, isSel ? pal.bridgeEdge : '#94a3b8', isSel ? pal.bridgeEdge : 'rgba(148,163,184,0.35)');
      floorLabels.push({floor_id: layer.floor_id, sx: flPt.x - 85, sy: flPt.y - 12, w: 170, h: 24});
      ctx.restore();
    });

    drawGlassDome(ctx, p, 0, 0, topZ, 14.0, 8.2, domeAnim, pal.nightAmt);
    return {agentHits, floorLabels, podHits};
  }

  // ECO-ROTUNDA DIGITAL TWIN MODE
  const cx = width * 0.5;
  const cy = height * 0.53;
  const scale = (Math.min(width * 0.95, height * 1.18) / 60) * camera.zoom;
  const p = (x: number, y: number, z: number): Pt2 => {
    const rx = x * cosY - y * sinY;
    const ry = x * sinY + y * cosY;
    return {x: cx + camera.panX + rx * scale, y: cy + camera.panY + ry * sinP * scale - z * cosP * scale, depth: ry};
  };

  // Surrounding water ripples & 4 outer access bridges
  [35.2, 32.2].forEach((wr, idx) => {
    drawPoly(ctx, ellipsePoly(p, 0, 0, wr, wr * 0.96, -0.9, 40), null, idx === 0 ? 'rgba(56,189,248,0.12)' : 'rgba(103,232,249,0.22)', 1.15);
  });
  [
    [29.0, -5.0, 37.5, -7.2],
    [-29.0, -4.5, -37.5, -6.5],
    [22.0, 21.0, 29.5, 27.5],
    [-21.5, 21.5, -29.0, 28.0],
  ].forEach(([x1, y1, x2, y2]) => {
    const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
    const nx = (-dy / len) * 1.4, ny = (dx / len) * 1.4;
    drawPoly(
      ctx,
      [p(x1 + nx, y1 + ny, -0.05), p(x2 + nx, y2 + ny, -0.45), p(x2 - nx, y2 - ny, -0.45), p(x1 - nx, y1 - ny, -0.05)],
      pal.campusWalk,
      pal.bridgeEdge,
      0.95
    );
  });

  // Biophilic Eco-Island (radius 29.8)
  drawPoly(ctx, ellipsePoly(p, 0, 0, 30.8, 29.9, -1.35, 42), 'rgba(2,12,22,0.44)', null, 0);
  drawExtrudedEllipse(ctx, p, 0, 0, 29.8, 28.9, -0.95, 0, pal.campusWalk, pal.campusSide, pal.campusStroke, 1.5);
  drawPoly(ctx, ellipsePoly(p, 0, 0, 28.4, 27.5, 0.01, 42), pal.campusTop, 'rgba(255,255,255,0.16)', 1.0);
  [21.6, 13.8].forEach(rad => {
    drawPoly(ctx, ellipsePoly(p, 0, 0, rad, rad * 0.96, 0.018, 42), null, pal.campusWalk, 6.2);
  });

  // Reflecting water pool + Koi fish + Waterfront Cafe + Central Rotunda Amfi
  drawPoly(ctx, ellipsePoly(p, 0, 0, 8.8, 8.4, 0.02, 34), pal.waterTop, pal.bridgeEdge, 1.1);
  if (!reducedMotion) {
    for (const f of KOI_FISH) {
      const a = timeSec * f.speed + f.phase;
      const pt = p(Math.cos(a) * f.r, Math.sin(a) * f.r * 0.95, 0.04);
      ctx.fillStyle = f.color;
      ctx.beginPath();
      ctx.ellipse(pt.x, pt.y, 3.4, 1.7, a, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  drawBox(ctx, p, 3.9, 5.2, 5.0, 3.0, 0.05, 0.34, '#c89f74', '#a4754d', '#78350f', 'rgba(15,23,42,0.22)');
  drawExtrudedEllipse(ctx, p, 0, 0, 4.6, 4.4, 0.02, 0.4, pal.rotundaTop, pal.rotundaSide, pal.bridgeEdge, 1.1);
  drawBox(ctx, p, -0.85, -0.75, 1.7, 1.5, 0.42, 3.0, 'rgba(186,230,253,0.42)', 'rgba(56,189,248,0.24)', 'rgba(99,102,241,0.22)', pal.bridgeEdge);

  // 3 Glass Skybridges
  for (const br of BRIDGES) {
    const dx = br.x2 - br.x1, dy = br.y2 - br.y1, len = Math.hypot(dx, dy) || 1;
    const nx = (-dy / len) * 0.65, ny = (dx / len) * 0.65;
    drawPoly(
      ctx,
      [p(br.x1 + nx, br.y1 + ny, br.z1), p(br.x2 + nx, br.y2 + ny, br.z2), p(br.x2 - nx, br.y2 - ny, br.z2), p(br.x1 - nx, br.y1 - ny, br.z1)],
      pal.bridgeTop,
      pal.bridgeEdge,
      1.25
    );
  }

  // Lush park trees
  [
    [-7.2, -8.8], [8.2, -6.2], [-8.4, 4.0], [1.6, 10.6],
    [-15.8, 1.6], [14.6, -15.4], [7.2, 12.6], [-2.2, -13.4],
    [15.4, 16.2], [-15.2, 12.8], [24.4, -7.2], [-24.4, -10.8],
  ].forEach(([tx, ty]) => drawTree(ctx, p, tx, ty, 0.05, 0.88));

  // Build Neural Flow arcs from live routeSteps or active HANDOFF/RUNNING pods
  const podMap = new Map(pods.map(pd => [pd.room_id, pd]));
  const flowPairs: Array<{from: RotundaPodLayout; to: RotundaPodLayout; color: string}> = [];
  if (showHandoffs) {
    if (routeSteps.length >= 2) {
      const floorToFirstPod = new Map<string, RotundaPodLayout>();
      for (const pd of pods) {
        if (!floorToFirstPod.has(pd.floor_id)) floorToFirstPod.set(pd.floor_id, pd);
      }
      for (let i = 0; i < routeSteps.length - 1; i += 1) {
        const a = floorToFirstPod.get(routeSteps[i].floor_id);
        const b = floorToFirstPod.get(routeSteps[i + 1].floor_id);
        if (a && b && a.room_id !== b.room_id) flowPairs.push({from: a, to: b, color: '#22d3ee'});
      }
    }
    if (flowPairs.length === 0) {
      for (const item of agents) {
        if (item.agent.handoff_target_room_id) {
          const from = podMap.get(item.podId);
          const to = podMap.get(item.agent.handoff_target_room_id);
          if (from && to) flowPairs.push({from, to, color: '#10b981'});
        }
      }
    }
    if (flowPairs.length === 0 && running && pods.length >= 2) {
      for (let i = 0; i < Math.min(4, pods.length - 1); i += 1) {
        flowPairs.push({from: pods[i], to: pods[(i + 2) % pods.length], color: i % 2 === 0 ? '#22d3ee' : '#10b981'});
      }
    }
  }

  const podPulseMap = new Map<string, number>();
  flowPairs.forEach((fp, idx) => {
    const t = (timeSec * 0.34 + idx * 0.21) % 1;
    if (t > 0.82) podPulseMap.set(fp.to.room_id, (t - 0.82) / 0.18);
  });

  // Render all 3D Glass Pavilion Pods back-to-front
  const podLabelsToDraw: Array<{x: number; y: number; text: string; color: string; alpha: number}> = [];
  const sortedPods = [...pods].sort((a, b) => p(a.cx, a.cy, a.z).depth - p(b.cx, b.cy, b.z).depth);
  for (const pd of sortedPods) {
    const isFocused = focusedPodId === pd.room_id;
    const alpha = !focusedPodId || isFocused ? 1 : 0.24;
    const pts = ellipsePoly(p, pd.cx, pd.cy, pd.rx, pd.ry, pd.z, 22);
    podHits.push({podId: pd.room_id, floorId: pd.floor_id, name: pd.name, cx: pd.cx, cy: pd.cy, pts: pts.map(q => ({x: q.x, y: q.y}))});

    ctx.save();
    ctx.globalAlpha = alpha;
    drawExtrudedEllipse(ctx, p, pd.cx, pd.cy, pd.rx, pd.ry, 0.02, pd.z, pd.interior.floorTone, pal.podSide, pd.color, isFocused ? 2.4 : 1.35);
    if (pal.nightAmt > 0.15 || pal.goldenAmt > 0.25) {
      ctx.save();
      ctx.globalAlpha = alpha * Math.max(pal.nightAmt * 0.22, pal.goldenAmt * 0.16);
      drawPoly(ctx, ellipsePoly(p, pd.cx, pd.cy, pd.rx * 0.92, pd.ry * 0.92, pd.z + 0.025, 20), '#fde68a', null, 0);
      ctx.restore();
    }
    drawPodInterior(ctx, p, pd.interior.id, pd.cx, pd.cy, pd.rx, pd.ry, pd.z, timeSec);
    const rxPulse = podPulseMap.get(pd.room_id) ?? 0;
    drawGlassPavilionWall(ctx, p, pd.cx, pd.cy, pd.rx, pd.ry, pd.z, pd.z + 1.35, pal.glassWall, pal.glassRim, rxPulse > 0.2 ? '#22d3ee' : pd.color, isFocused || rxPulse > 0.35);
    ctx.restore();

    if (isFocused || camera.zoom >= 0.78) {
      const lp = p(pd.cx, pd.cy + pd.ry * 1.06, pd.z + 0.14);
      podLabelsToDraw.push({x: lp.x, y: lp.y, text: `${pd.name} · ${pd.agentCount}`, color: pd.color, alpha});
    }
  }

  // Render Neural Flow parabolic arcs
  if (showHandoffs) {
    flowPairs.forEach((fp, idx) => {
      const a = p(fp.from.cx, fp.from.cy, fp.from.z + 0.6);
      const b = p(fp.to.cx, fp.to.cy, fp.to.z + 0.6);
      const mx = (a.x + b.x) * 0.5;
      const my = (a.y + b.y) * 0.5 - 56 - (idx % 3) * 10;
      ctx.save();
      ctx.strokeStyle = fp.color;
      ctx.lineWidth = 1.6;
      ctx.setLineDash([5, 5]);
      ctx.lineDashOffset = reducedMotion ? 0 : -timeSec * 28;
      ctx.globalAlpha = 0.75;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.quadraticCurveTo(mx, my, b.x, b.y);
      ctx.stroke();
      const t = reducedMotion ? 0.5 : (timeSec * 0.34 + idx * 0.21) % 1;
      const px = (1 - t) * (1 - t) * a.x + 2 * (1 - t) * t * mx + t * t * b.x;
      const py = (1 - t) * (1 - t) * a.y + 2 * (1 - t) * t * my + t * t * b.y;
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;
      ctx.beginPath();
      ctx.arc(px, py, 4.0, 0, Math.PI * 2);
      ctx.fillStyle = fp.color;
      ctx.fill();
      ctx.restore();
    });
  }

  // Render all real Atelier characters sorted back-to-front
  const bodyScale = Math.max(0.24, Math.min(1.08, (scale / 24) * 0.40 * (0.88 + 0.16 * Math.min(2.2, camera.zoom))));
  const projAgents = agents
    .filter(isVisibleInDensity)
    .map(item => {
      let ax = item.x;
      let ay = item.y;
      let az = item.z;
      if (huddleAnim > 0.01 && item.huddleSlot >= 0) {
        const ha = (item.huddleSlot / 10) * Math.PI * 2 + 0.18;
        ax = item.x + (Math.cos(ha) * 2.55 - item.x) * huddleAnim;
        ay = item.y + (Math.sin(ha) * 2.45 - item.y) * huddleAnim;
        az = item.z + (0.44 - item.z) * huddleAnim;
      } else if (!reducedMotion && item.bridgeIdx >= 0) {
        const br = BRIDGES[item.bridgeIdx];
        const t = Math.sin(timeSec * 0.55 + item.walkPhase) * 0.5 + 0.5;
        ax = br.x1 + (br.x2 - br.x1) * t;
        ay = br.y1 + (br.y2 - br.y1) * t;
        az = br.z1 + (br.z2 - br.z1) * t;
      }
      return {item, pt: p(ax, ay, az + 0.03)};
    })
    .sort((a, b) => a.pt.depth - b.pt.depth);

  const pillsToDraw: Array<{x: number; y: number; text: string; color: string; sel: boolean}> = [];
  for (const {item, pt} of projAgents) {
    const active = !focusedPodId || focusedPodId === item.podId;
    const isSel = selectedAgentId === item.agent.agent_instance_id;
    const isHov = hoveredAgentId === item.agent.agent_instance_id;
    const feet: Projected2D = {sx: pt.x, sy: pt.y, depth: pt.depth, scale: bodyScale};

    ctx.save();
    ctx.globalAlpha = active ? 1 : 0.18;
    drawAtelierCharacter(ctx, feet, bodyScale, item.agent, item.canonicalState, isSel, isHov, timeSec, reducedMotion);
    ctx.restore();

    agentHits.push({
      agent_instance_id: item.agent.agent_instance_id,
      floor_id: item.agent.floor_id,
      sx: pt.x,
      sy: pt.y - 20 * bodyScale,
      radius: Math.max(9, 18 * bodyScale),
      depth: pt.depth,
    });

    const isUrgent = item.canonicalState === 'ERROR' || item.canonicalState === 'APPROVAL_PENDING';
    const showPill =
      labelMode === 'all' ||
      (labelMode === 'smart' && (isSel || isHov || isUrgent || (camera.zoom >= 1.55 && item.canonicalState === 'RUNNING')));
    if (showPill && active) {
      pillsToDraw.push({
        x: pt.x,
        y: pt.y - 48 * bodyScale - 8,
        text: item.agent.display_name,
        color: isUrgent ? (item.canonicalState === 'ERROR' ? '#ef4444' : '#f59e0b') : '#22d3ee',
        sel: isSel || isHov,
      });
    }
  }

  // Geodesic Glass Dome over Rotunda & Reflecting Pool
  drawGlassDome(ctx, p, 0, 0, 0.08, 10.2, 8.4, domeAnim, pal.nightAmt);

  // Rotunda Huddle decision ring OR CEO BURADA holographic beacon OR Focused Department Mini HUD
  if (huddleAnim > 0.15) {
    const hPulse = 2.95 + (reducedMotion ? 0 : Math.sin(timeSec * 4.5) * 0.16);
    drawPoly(ctx, ellipsePoly(p, 0, 0, hPulse, hPulse * 0.96, 0.45, 26), 'rgba(245,158,11,0.18)', '#f59e0b', 2.1);
  }
  if (!focusedPodId) {
    const tipPt = p(0, 0, 3.2 + (reducedMotion ? 0 : Math.sin(timeSec * 2.4) * 0.22));
    drawPoly(ctx, ellipsePoly(p, 0, 0, 4.9, 4.7, 0.42, 30), null, 'rgba(251,191,36,0.72)', 1.9);
    ctx.save();
    ctx.beginPath();
    ctx.arc(tipPt.x, tipPt.y - 8, 7, 0, Math.PI * 2);
    ctx.fillStyle = '#fbbf24';
    ctx.fill();
    ctx.strokeStyle = '#a5f3fc';
    ctx.lineWidth = 1.6;
    ctx.stroke();
    ctx.beginPath();
    ctx.roundRect(tipPt.x + 14, tipPt.y - 44, 152, 42, 9);
    ctx.fillStyle = 'rgba(10,25,41,0.92)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(34,211,238,0.58)';
    ctx.lineWidth = 1.2;
    ctx.stroke();
    ctx.fillStyle = '#67e8f9';
    ctx.font = '700 9px Inter, system-ui, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText('CEO BURADA', tipPt.x + 24, tipPt.y - 31);
    ctx.fillStyle = '#f8fafc';
    ctx.font = '700 11.5px Inter, system-ui, sans-serif';
    ctx.fillText('AI Company OS HQ', tipPt.x + 24, tipPt.y - 16);
    ctx.restore();
  } else {
    const fPod = podMap.get(focusedPodId);
    if (fPod) {
      const topPt = p(fPod.cx, fPod.cy - fPod.ry * 0.65, fPod.z + 2.6);
      const hw = 230, hh = 74;
      const hx = Math.max(12, Math.min(width - hw - 12, topPt.x - hw / 2));
      const hy = Math.max(14, topPt.y - hh - 10);
      ctx.save();
      ctx.beginPath();
      ctx.roundRect(hx, hy, hw, hh, 10);
      ctx.fillStyle = 'rgba(8,22,36,0.92)';
      ctx.fill();
      ctx.strokeStyle = '#22d3ee';
      ctx.lineWidth = 1.3;
      ctx.stroke();
      ctx.fillStyle = '#67e8f9';
      ctx.font = '700 9px Inter, system-ui, sans-serif';
      ctx.textAlign = 'left';
      ctx.fillText('DEPARTMAN MİNİ HUD · YEREL OLLAMA ($0)', hx + 11, hy + 14);
      ctx.fillStyle = '#f8fafc';
      ctx.font = '700 12px Inter, system-ui, sans-serif';
      ctx.fillText(`${fPod.name} (${fPod.agentCount} ajan)`, hx + 11, hy + 30);
      ctx.fillStyle = '#94a3b8';
      ctx.font = '500 10px Inter, system-ui, sans-serif';
      ctx.fillText(fPod.interior.label, hx + 11, hy + 45);
      ctx.fillStyle = '#10b981';
      ctx.font = '700 10px Inter, system-ui, sans-serif';
      ctx.fillText(`● Çalışan: ${fPod.activeCount}`, hx + 11, hy + 62);
      ctx.fillStyle = fPod.blockedCount > 0 ? '#f59e0b' : '#94a3b8';
      ctx.fillText(`● H01/Engel: ${fPod.blockedCount}`, hx + 105, hy + 62);
      ctx.restore();
    }
  }

  // Unobstructed Pod Labels above agents
  for (const pl of podLabelsToDraw) {
    ctx.save();
    ctx.globalAlpha = pl.alpha;
    drawStatusPill(ctx, pl.x, pl.y, pl.text, pal.pillBg, pal.pillFg, pl.color, 'rgba(56,189,248,0.32)');
    ctx.restore();
  }

  // Collision-free Smart LOD agent nameplates
  const placedBoxes: Array<{x: number; y: number; w: number; h: number}> = [];
  let drawn = 0;
  const maxPills = labelMode === 'smart' ? 18 : 36;
  for (const pl of pillsToDraw) {
    if (drawn >= maxPills && !pl.sel) continue;
    const pw = pl.text.length * 6.5 + 24;
    const ph = 21;
    let py = pl.y;
    let collides = true;
    let tries = 0;
    while (collides && tries < 3) {
      collides = placedBoxes.some(b => Math.abs(pl.x - b.x) < (pw + b.w) * 0.52 && Math.abs(py - b.y) < (ph + b.h) * 0.52);
      if (collides) {
        py -= 22;
        tries += 1;
      }
    }
    if (collides && !pl.sel && labelMode === 'smart') continue;
    placedBoxes.push({x: pl.x, y: py, w: pw, h: ph});
    drawn += 1;
    drawStatusPill(ctx, pl.x, py, pl.text, pal.pillBg, pal.pillFg, pl.color, pl.color);
  }

  // Subtle ambient reference hash check to keep helper used cleanly
  void hashStr;
  return {agentHits, floorLabels, podHits};
}
