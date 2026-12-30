/** Real-time 3D Isometric/Perspective Multi-Floor AI Office Engine — Atelier Architectural & Cyber Themes.
 *
 * Zero external dependencies — deterministic, high-DPI HTML5 Canvas 3D renderer supporting:
 *   - Default "Atelier Mimari 3D" executive architectural aesthetic (warm oak parquet, slate stone zones,
 *     panoramic cyan-blue sky windows, frosted glass partitions, warm oak desks + widescreen monitors,
 *     ergonomic chairs, boardroom tables, lounge sofas, rugs, potted plants, strategy wall displays,
 *     and realistic corporate-suited articulated human characters for ALL live & hired 267-catalog agents).
 *   - Selectable "Gece Siber 3D" dark architectural alternative theme.
 *   - Full 360° azimuth orbit (yaw), elevation tilt (pitch), smooth perspective zoom, dynamic back-wall culling.
 *   - Single Active Floor 3D studio AND Multi-Floor 3D Tower Cutaway view (4 floors + animated glass elevator).
 *   - R05 3D cross-floor route beams and exact screen-space click hit-testing.
 *
 * All artwork is 100% original procedural Canvas geometry (Star-Office-UI commercial-license compliant).
 */

export type Vec3 = {x: number; y: number; z: number};
export type Projected2D = {sx: number; sy: number; depth: number; scale: number};
export type Office3DTheme = 'atelier' | 'cyber';
export type Office3DViewStyle = 'rotunda' | 'architectural';
export type AtelierLabelMode = 'smart' | 'all' | 'off';
export type AtelierLayoutScale = 'auto' | 'expanded' | 'compact';
export type CanonicalAgentState =
  | 'RUNNING'
  | 'WAITING'
  | 'HANDOFF'
  | 'MEETING'
  | 'VERIFYING'
  | 'APPROVAL_PENDING'
  | 'ERROR'
  | 'OFFLINE'
  | 'IDLE';

export function normalizeCanonicalAgentState(
  rawState?: string | null,
  leaseStatus?: string | null
): CanonicalAgentState {
  const lease = (leaseStatus || '').trim().toUpperCase();
  if (lease === 'EXPIRED' || lease === 'LOST') return 'OFFLINE';
  const s = (rawState || 'IDLE').trim().toUpperCase();
  if (s === 'RUNNING' || s === 'WORKING' || s === 'EXECUTING' || s === 'TOOL_RUNNING' || s === 'IN_PROGRESS') return 'RUNNING';
  if (s === 'WAITING' || s === 'THINKING' || s === 'PLANNING' || s === 'QUEUED_LLM') return 'WAITING';
  if (s === 'HANDOFF' || s === 'DELEGATING') return 'HANDOFF';
  if (s === 'MEETING' || s === 'HUDDLE') return 'MEETING';
  if (s === 'VERIFYING' || s === 'QA_REVIEW') return 'VERIFYING';
  if (s === 'APPROVAL_PENDING' || s === 'NEEDS_APPROVAL' || s === 'WAITING_FOR_YOU' || s === 'HOLD') return 'APPROVAL_PENDING';
  if (s === 'ERROR' || s === 'BLOCKED' || s === 'FAILED') return 'ERROR';
  if (s === 'OFFLINE' || s === 'DISCONNECTED') return 'OFFLINE';
  return 'IDLE';
}

export type Camera3D = {
  yaw: number;    // radians around Z axis
  pitch: number;  // radians elevation (0.28 .. 1.38)
  zoom: number;   // 0.45 .. 2.8
  panX: number;
  panY: number;
};

export type Office3DRoom = {
  room_id: string;
  floor_id: string;
  name: string;
  room_type: string;
  department_slug: string;
  x: number;
  y: number;
  w: number;
  h: number;
  lifecycle: string;
};

export type Office3DStation = {
  station_id: string;
  floor_id: string;
  room_id: string;
  anchor_x: number;
  anchor_y: number;
  station_type: string;
};

export type Office3DAgent = {
  agent_instance_id: string;
  display_name: string;
  role: string;
  department_name: string;
  department_color: string;
  floor_id: string;
  room_id: string;
  station_id: string;
  anchor_x: number;
  anchor_y: number;
  operational_state: string;
  last_tokens: number;
  canonical_state?: CanonicalAgentState;
  active_model?: string;
  lease_status?: 'ACTIVE' | 'STALE' | 'EXPIRED';
  handoff_target_room_id?: string | null;
};

export type Office3DFloorLayer = {
  floor_id: string;
  floor_index: number;
  name: string;
  lifecycle: string;
  bounds_width: number;
  bounds_height: number;
  portal_anchor: {x: number; y: number};
  rooms: Office3DRoom[];
  stations: Office3DStation[];
  agents: Office3DAgent[];
};

export type Office3DRouteStep = {
  floor_id: string;
  node_id: string;
  x: number;
  y: number;
};

export type AgentHitBox = {
  agent_instance_id: string;
  floor_id: string;
  sx: number;
  sy: number;
  radius: number;
  depth: number;
};

export type FloorHitLabel = {
  floor_id: string;
  sx: number;
  sy: number;
  w: number;
  h: number;
};

const DEPT_COLORS: Record<string, string> = {
  orchestration: '#34496b',
  research: '#27796e',
  engineering: '#735aa0',
  qa: '#98613e',
  reporting: '#3b6ea5',
  analytics: '#8e4c7a',
  finance: '#9a7b2c',
  sales: '#b45c36',
  support: '#2b7a78',
  security: '#9b3b49',
  specialized: '#5f5298',
  core: '#5c6b7e',
};

const CYBER_DEPT_COLORS: Record<string, string> = {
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

export function hexToRgba(hex: string, alpha: number): string {
  const clean = hex.replace('#', '');
  if (clean.length !== 6) return `rgba(56,189,248,${alpha})`;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return `rgba(${r},${g},${b},${alpha})`;
}

export function shadeHex(hex: string, factor: number): string {
  const clean = hex.replace('#', '');
  if (clean.length !== 6) return hex;
  const r = Math.max(0, Math.min(255, Math.round(parseInt(clean.slice(0, 2), 16) * factor)));
  const g = Math.max(0, Math.min(255, Math.round(parseInt(clean.slice(2, 4), 16) * factor)));
  const b = Math.max(0, Math.min(255, Math.round(parseInt(clean.slice(4, 6), 16) * factor)));
  return `rgb(${r},${g},${b})`;
}

export function stateHaloColor(state: string): string {
  const norm = normalizeCanonicalAgentState(state);
  if (norm === 'RUNNING') return '#10b981';
  if (norm === 'HANDOFF') return '#22d3ee';
  if (norm === 'VERIFYING') return '#2dd4bf';
  if (norm === 'WAITING') return '#60a5fa';
  if (norm === 'MEETING') return '#a78bfa';
  if (norm === 'APPROVAL_PENDING') return '#f59e0b';
  if (norm === 'ERROR') return '#ef4444';
  if (norm === 'OFFLINE') return '#94a3b8';
  if ((state || '').toUpperCase() === 'COMPLETED') return '#10b981';
  return '#b6a6ff';
}

function hashId(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

type CharacterAppearance = {
  skin: string;
  shade: string;
  hair: string;
  jacket: string;
  light: string;
  shirt: string;
  pants: string;
  longHair: boolean;
  glasses: boolean;
};

const SKIN_TONES: Array<[string, string]> = [
  ['#d49a73', '#a96b4f'],
  ['#a96f50', '#79462f'],
  ['#efc49c', '#b98666'],
  ['#c88d65', '#945c43'],
  ['#e3b590', '#b17c5b'],
  ['#9b6346', '#6d3e28'],
];

const HAIR_COLORS = ['#292633', '#292024', '#674433', '#342c27', '#4b362b', '#1e2430'];
const SHIRT_COLORS = ['#e2e8ef', '#e0d9c7', '#eee7de', '#e6e4dc', '#dce7f2'];
const PANTS_COLORS = ['#263449', '#293c43', '#323449', '#343e4b', '#273142'];

function characterProfile(ag: Office3DAgent): CharacterAppearance {
  const roleLow = `${ag.role} ${ag.agent_instance_id}`.toLowerCase();
  if (roleLow.includes('orchestrator')) {
    return {
      skin: '#d49a73',
      shade: '#a96b4f',
      hair: '#292633',
      jacket: '#34496b',
      light: '#647c9e',
      shirt: '#e2e8ef',
      pants: '#263449',
      longHair: false,
      glasses: false,
    };
  }
  if (roleLow.includes('research')) {
    return {
      skin: '#a96f50',
      shade: '#79462f',
      hair: '#292024',
      jacket: '#27796e',
      light: '#64b4a0',
      shirt: '#e0d9c7',
      pants: '#293c43',
      longHair: true,
      glasses: false,
    };
  }
  if (roleLow.includes('engineer')) {
    return {
      skin: '#efc49c',
      shade: '#b98666',
      hair: '#674433',
      jacket: '#735aa0',
      light: '#aa92d5',
      shirt: '#eee7de',
      pants: '#323449',
      longHair: true,
      glasses: true,
    };
  }
  if (roleLow.includes('qa') || roleLow.includes('quality')) {
    return {
      skin: '#c88d65',
      shade: '#945c43',
      hair: '#342c27',
      jacket: '#98613e',
      light: '#d29b64',
      shirt: '#e6e4dc',
      pants: '#343e4b',
      longHair: false,
      glasses: false,
    };
  }

  const h = hashId(ag.agent_instance_id + ':' + ag.display_name);
  const [skin, shade] = SKIN_TONES[h % SKIN_TONES.length];
  const baseJacket = ag.department_color && ag.department_color.startsWith('#')
    ? shadeHex(ag.department_color, 0.72)
    : '#3b5575';
  const lightJacket = ag.department_color && ag.department_color.startsWith('#')
    ? shadeHex(ag.department_color, 1.08)
    : '#6e8eb2';

  return {
    skin,
    shade,
    hair: HAIR_COLORS[(h >> 3) % HAIR_COLORS.length],
    jacket: baseJacket,
    light: lightJacket,
    shirt: SHIRT_COLORS[(h >> 6) % SHIRT_COLORS.length],
    pants: PANTS_COLORS[(h >> 9) % PANTS_COLORS.length],
    longHair: (h % 3) === 1,
    glasses: (h % 4) === 2 || roleLow.includes('sec') || roleLow.includes('data') || roleLow.includes('arch'),
  };
}

export function projectPoint3D(
  p: Vec3,
  cam: Camera3D,
  width: number,
  height: number,
  centerWorld: Vec3
): Projected2D {
  const dx = p.x - centerWorld.x;
  const dy = p.y - centerWorld.y;
  const dz = p.z - centerWorld.z;

  const cosY = Math.cos(cam.yaw);
  const sinY = Math.sin(cam.yaw);
  const rx = dx * cosY - dy * sinY;
  const ry = dx * sinY + dy * cosY;

  const cosP = Math.cos(cam.pitch);
  const sinP = Math.sin(cam.pitch);
  const camY = ry * cosP - dz * sinP;
  const camZ = ry * sinP + dz * cosP;

  const cameraDist = 28;
  const persp = cameraDist / Math.max(4, cameraDist - camZ * 0.42);
  const baseScale = Math.min(width, height) * 0.068 * cam.zoom;
  const scale = baseScale * persp;

  return {
    sx: width * 0.5 + cam.panX + rx * scale,
    sy: height * 0.54 + cam.panY + camY * scale,
    depth: camZ,
    scale,
  };
}

type DrawCmd = {
  ghost?: boolean;
  depth: number;
  draw: (ctx: CanvasRenderingContext2D) => void;
};

function drawQuad(
  ctx: CanvasRenderingContext2D,
  pts: Projected2D[],
  fill: string,
  stroke?: string,
  lineWidth = 1
) {
  ctx.beginPath();
  ctx.moveTo(pts[0].sx, pts[0].sy);
  for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i].sx, pts[i].sy);
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.fill();
  if (stroke) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = lineWidth;
    ctx.stroke();
  }
}

function enqueueBox3D(
  cmds: DrawCmd[],
  proj: (v: Vec3) => Projected2D,
  x0: number,
  y0: number,
  z0: number,
  w: number,
  d: number,
  h: number,
  colors: {top: string; sideA: string; sideB: string; stroke?: string; lineWidth?: number},
  depthBias = 0
) {
  const x1 = x0 + w;
  const y1 = y0 + d;
  const z1 = z0 + h;

  const b00 = proj({x: x0, y: y0, z: z0});
  const b10 = proj({x: x1, y: y0, z: z0});
  const b11 = proj({x: x1, y: y1, z: z0});
  const b01 = proj({x: x0, y: y1, z: z0});

  const t00 = proj({x: x0, y: y0, z: z1});
  const t10 = proj({x: x1, y: y0, z: z1});
  const t11 = proj({x: x1, y: y1, z: z1});
  const t01 = proj({x: x0, y: y1, z: z1});

  const faces: Array<{pts: Projected2D[]; fill: string; depth: number}> = [
    {pts: [b00, b10, t10, t00], fill: colors.sideA, depth: (b00.depth + b10.depth + t10.depth + t00.depth) * 0.25},
    {pts: [b10, b11, t11, t10], fill: colors.sideB, depth: (b10.depth + b11.depth + t11.depth + t10.depth) * 0.25},
    {pts: [b11, b01, t01, t11], fill: colors.sideA, depth: (b11.depth + b01.depth + t01.depth + t11.depth) * 0.25},
    {pts: [b01, b00, t00, t01], fill: colors.sideB, depth: (b01.depth + b00.depth + t00.depth + t01.depth) * 0.25},
    {pts: [t00, t10, t11, t01], fill: colors.top, depth: (t00.depth + t10.depth + t11.depth + t01.depth) * 0.25 + 0.01},
  ];
  faces.sort((a, b) => a.depth - b.depth);
  const centerDepth = (b00.depth + t11.depth) * 0.5 + depthBias;

  cmds.push({
    depth: centerDepth,
    draw: ctx => {
      for (const f of faces) {
        drawQuad(ctx, f.pts, f.fill, colors.stroke, colors.lineWidth ?? 0.8);
      }
    },
  });
}

function enqueuePlant3D(
  cmds: DrawCmd[],
  proj: (v: Vec3) => Projected2D,
  x: number,
  y: number,
  fz: number
) {
  enqueueBox3D(
    cmds,
    proj,
    x - 0.17,
    y - 0.17,
    fz,
    0.34,
    0.34,
    0.36,
    {top: '#d6c4ac', sideA: '#887463', sideB: '#6f5b4a', stroke: 'rgba(37,44,57,0.35)'},
    0.15
  );
  const top = proj({x, y, z: fz + 0.42});
  const sc = Math.max(0.55, Math.min(1.5, top.scale / 36));
  cmds.push({
    depth: top.depth + 0.22,
    draw: c => {
      c.save();
      c.translate(top.sx, top.sy);
      c.fillStyle = '#4c8e78';
      c.beginPath();
      c.ellipse(-5 * sc, -6 * sc, 4.2 * sc, 11.5 * sc, -0.58, 0, Math.PI * 2);
      c.fill();
      c.beginPath();
      c.ellipse(5 * sc, -8 * sc, 4.8 * sc, 12.2 * sc, 0.52, 0, Math.PI * 2);
      c.fill();
      c.fillStyle = '#83b99a';
      c.beginPath();
      c.ellipse(0, -11 * sc, 4.2 * sc, 13 * sc, 0, 0, Math.PI * 2);
      c.fill();
      c.restore();
    },
  });
}

function enqueueAtelierDesk(
  cmds: DrawCmd[],
  proj: (v: Vec3) => Projected2D,
  sx: number,
  sy: number,
  fz: number,
  isExecutive = false
) {
  const dw = isExecutive ? 0.92 : 0.78;
  const dd = 0.52;
  // Metallic legs
  enqueueBox3D(cmds, proj, sx + 0.05, sy + 0.05, fz, 0.07, 0.07, 0.36, {
    top: '#8791a0',
    sideA: '#394452',
    sideB: '#283340',
  });
  enqueueBox3D(cmds, proj, sx + dw - 0.12, sy + dd - 0.12, fz, 0.07, 0.07, 0.36, {
    top: '#8791a0',
    sideA: '#394452',
    sideB: '#283340',
  });
  // Warm oak tabletop
  enqueueBox3D(
    cmds,
    proj,
    sx,
    sy,
    fz + 0.36,
    dw,
    dd,
    0.07,
    {
      top: isExecutive ? '#d9bd96' : '#d2b694',
      sideA: '#947656',
      sideB: '#6d5645',
      stroke: 'rgba(37,44,57,0.28)',
    },
    0.04
  );
  // Dark-framed widescreen monitor with glowing cyan screen
  const mx = sx + dw * 0.5 - 0.21;
  const my = sy + 0.08;
  enqueueBox3D(
    cmds,
    proj,
    mx,
    my,
    fz + 0.43,
    0.42,
    0.07,
    0.29,
    {
      top: '#263b50',
      sideA: '#132538',
      sideB: '#0c1725',
      stroke: '#3a556e',
    },
    0.08
  );
  // Glowing display glass front face
  const p0 = proj({x: mx + 0.03, y: my + 0.075, z: fz + 0.47});
  const p1 = proj({x: mx + 0.39, y: my + 0.075, z: fz + 0.47});
  const p2 = proj({x: mx + 0.39, y: my + 0.075, z: fz + 0.69});
  const p3 = proj({x: mx + 0.03, y: my + 0.075, z: fz + 0.69});
  cmds.push({
    depth: (p0.depth + p2.depth) * 0.5 + 0.12,
    draw: c => {
      drawQuad(c, [p0, p1, p2, p3], '#3e7790', '#77d7cf', 0.9);
      // Telemetry UI line on monitor
      const l0 = proj({x: mx + 0.06, y: my + 0.078, z: fz + 0.58});
      const l1 = proj({x: mx + 0.31, y: my + 0.078, z: fz + 0.58});
      c.beginPath();
      c.moveTo(l0.sx, l0.sy);
      c.lineTo(l1.sx, l1.sy);
      c.strokeStyle = '#c5eee7';
      c.lineWidth = 1.2;
      c.stroke();
    },
  });

  // Ergonomic slate office chair tucked in front of desk
  const cx = sx + dw * 0.5 - 0.16;
  const cy = sy + dd + 0.08;
  enqueueBox3D(
    cmds,
    proj,
    cx,
    cy,
    fz + 0.16,
    0.32,
    0.3,
    0.09,
    {top: '#546d85', sideA: '#364859', sideB: '#263746', stroke: 'rgba(25,35,48,0.4)'},
    0.06
  );
  enqueueBox3D(
    cmds,
    proj,
    cx,
    cy + 0.24,
    fz + 0.25,
    0.32,
    0.07,
    0.3,
    {top: '#5f7992', sideA: '#354859', sideB: '#253444', stroke: 'rgba(25,35,48,0.4)'},
    0.09
  );
}

function enqueueSofa3D(
  cmds: DrawCmd[],
  proj: (v: Vec3) => Projected2D,
  x: number,
  y: number,
  w: number,
  fz: number
) {
  enqueueBox3D(cmds, proj, x, y, fz, w, 0.48, 0.22, {
    top: '#758a9b',
    sideA: '#485c70',
    sideB: '#36495b',
    stroke: 'rgba(25,35,48,0.35)',
  });
  enqueueBox3D(cmds, proj, x, y, fz + 0.22, w, 0.12, 0.24, {
    top: '#8fa3b2',
    sideA: '#5a7082',
    sideB: '#3d5467',
    stroke: 'rgba(25,35,48,0.35)',
  }, 0.04);
  enqueueBox3D(cmds, proj, x, y, fz + 0.22, 0.12, 0.48, 0.17, {
    top: '#8fa3b2',
    sideA: '#5a7082',
    sideB: '#3d5467',
  }, 0.05);
  enqueueBox3D(cmds, proj, x + w - 0.12, y, fz + 0.22, 0.12, 0.48, 0.17, {
    top: '#8fa3b2',
    sideA: '#5a7082',
    sideB: '#3d5467',
  }, 0.05);
}

function enqueueStrategyBoard(
  cmds: DrawCmd[],
  proj: (v: Vec3) => Projected2D,
  x: number,
  y: number,
  w: number,
  fz: number
) {
  enqueueBox3D(
    cmds,
    proj,
    x,
    y,
    fz + 0.28,
    w,
    0.08,
    0.82,
    {top: '#bcc7d4', sideA: '#202f43', sideB: '#18273b', stroke: '#9ab0c7'},
    0.05
  );
  const p0 = proj({x: x + 0.08, y: y + 0.09, z: fz + 0.36});
  const p1 = proj({x: x + w - 0.08, y: y + 0.09, z: fz + 0.36});
  const p2 = proj({x: x + w - 0.08, y: y + 0.09, z: fz + 1.02});
  const p3 = proj({x: x + 0.08, y: y + 0.09, z: fz + 1.02});
  cmds.push({
    depth: (p0.depth + p2.depth) * 0.5 + 0.09,
    draw: c => {
      drawQuad(c, [p0, p1, p2, p3], '#22374d', '#b1cde2', 1);
      const bars: Array<[number, number, string]> = [
        [0.84, 0.78, '#7ac8c4'],
        [0.68, 0.56, '#af9cff'],
        [0.52, 0.68, '#74889e'],
      ];
      for (const [zFrac, lenFrac, color] of bars) {
        const a = proj({x: x + 0.16, y: y + 0.095, z: fz + zFrac});
        const b = proj({x: x + 0.16 + (w - 0.32) * lenFrac, y: y + 0.095, z: fz + zFrac});
        c.beginPath();
        c.moveTo(a.sx, a.sy);
        c.lineTo(b.sx, b.sy);
        c.strokeStyle = color;
        c.lineWidth = 2;
        c.stroke();
      }
    },
  });
}

function enqueueGlassPartition(
  cmds: DrawCmd[],
  proj: (v: Vec3) => Projected2D,
  x: number,
  y: number,
  w: number,
  d: number,
  fz: number,
  h: number
) {
  enqueueBox3D(cmds, proj, x, y, fz, w, d, 0.08, {
    top: '#a9b7c4',
    sideA: '#526376',
    sideB: '#394a5c',
  }, -0.2);
  enqueueBox3D(cmds, proj, x, y, fz + 0.08, w, d, h, {
    top: 'rgba(184,224,239,0.28)',
    sideA: 'rgba(117,179,206,0.20)',
    sideB: 'rgba(131,183,215,0.24)',
    stroke: 'rgba(194,203,213,0.45)',
  }, -0.18);
  enqueueBox3D(cmds, proj, x, y, fz + 0.08 + h, w, d, 0.06, {
    top: '#c2cbd5',
    sideA: '#728399',
    sideB: '#55687b',
  }, -0.16);
}

/** Realistic corporate human character rig matching the Executive Atelier reference aesthetic. */
export function drawAtelierCharacter(
  c: CanvasRenderingContext2D,
  feet: Projected2D,
  scale: number,
  ag: Office3DAgent,
  effState: string,
  isSelected: boolean,
  isHovered: boolean,
  timeSec: number,
  reducedMotion: boolean
) {
  const prof = characterProfile(ag);
  const normState = normalizeCanonicalAgentState(ag.canonical_state ?? effState, ag.lease_status);
  const ink = '#252c39';
  const s = scale * 0.56;
  const working = normState === 'RUNNING' || normState === 'HANDOFF' || normState === 'VERIFYING';
  const offline = normState === 'OFFLINE';
  const wave = reducedMotion || offline ? 0 : Math.sin(timeSec * (working ? 7.5 : 2.2) + feet.sx * 0.03);
  const bob = reducedMotion || offline ? 0 : (working ? Math.abs(wave) * 1.4 : wave * 0.7);
  const armWave = working && !reducedMotion ? wave * 2.4 : 0;

  c.save();
  if (offline) c.globalAlpha *= 0.42;
  c.translate(feet.sx, feet.sy);

  // Soft contact shadow
  c.beginPath();
  c.ellipse(1 * s, 2 * s, 16 * s, 5.5 * s, 0, 0, Math.PI * 2);
  c.fillStyle = 'rgba(23, 32, 46, 0.32)';
  c.fill();

  // Selection or active status ring at feet (matching reference lavender halo)
  if (isSelected || isHovered || working || effState === 'COMPLETED') {
    const pulse = working && !reducedMotion ? 1 + Math.sin(timeSec * 6) * 0.12 : 1;
    c.beginPath();
    c.ellipse(0, 2 * s, 21 * s * pulse, 8 * s * pulse, 0, 0, Math.PI * 2);
    c.strokeStyle = isSelected || isHovered ? '#e4cbff' : stateHaloColor(effState);
    c.lineWidth = isSelected ? 2.4 : 1.7;
    c.stroke();
  }

  c.scale(s, s);
  c.lineJoin = 'round';
  c.lineCap = 'round';

  const hip = -31 - bob;
  const sh = -59 - bob;
  const head = sh - 15;

  // Tailored trousers (two legs)
  c.strokeStyle = ink;
  c.lineWidth = 1.25;
  c.fillStyle = prof.pants;
  c.beginPath();
  c.moveTo(-9, hip);
  c.lineTo(-2, hip + 1);
  c.lineTo(-3, -13);
  c.lineTo(-4, -2);
  c.lineTo(-12, -2);
  c.lineTo(-12, -17);
  c.closePath();
  c.fill();
  c.stroke();

  c.beginPath();
  c.moveTo(1, hip);
  c.lineTo(10, hip);
  c.lineTo(12, -13);
  c.lineTo(13, -2);
  c.lineTo(5, -2);
  c.lineTo(2, -16);
  c.closePath();
  c.fill();
  c.stroke();

  // Corporate shoes
  c.fillStyle = '#202733';
  c.beginPath();
  c.roundRect(-14, -4, 13, 6, 3);
  c.roundRect(4, -4, 13, 6, 3);
  c.fill();

  // Back long hair layer (for long-hair profiles)
  if (prof.longHair) {
    c.fillStyle = prof.hair;
    c.beginPath();
    c.moveTo(-13, head - 8);
    c.quadraticCurveTo(-20, head + 5, -14, head + 18);
    c.lineTo(14, head + 18);
    c.quadraticCurveTo(19, head + 5, 13, head - 8);
    c.closePath();
    c.fill();
    c.strokeStyle = ink;
    c.lineWidth = 1.1;
    c.stroke();
  }

  // Tailored Blazer / Suit Jacket
  c.fillStyle = prof.jacket;
  c.strokeStyle = ink;
  c.lineWidth = 1.25;
  c.beginPath();
  c.moveTo(-13, sh + 3);
  c.quadraticCurveTo(0, sh - 6, 13, sh + 3);
  c.lineTo(11, hip);
  c.quadraticCurveTo(0, hip + 5, -11, hip);
  c.closePath();
  c.fill();
  c.stroke();

  // Crisp V-neck shirt collar
  c.fillStyle = prof.shirt;
  c.beginPath();
  c.moveTo(-5, sh);
  c.lineTo(0, sh + 19);
  c.lineTo(7, sh);
  c.lineTo(3, sh - 3);
  c.lineTo(-3, sh - 3);
  c.closePath();
  c.fill();

  // Blazer lapel highlights
  c.strokeStyle = prof.light;
  c.lineWidth = 2.1;
  c.beginPath();
  c.moveTo(-12, sh + 4);
  c.lineTo(-7, sh + 1);
  c.lineTo(-3, sh + 16);
  c.moveTo(12, sh + 4);
  c.lineTo(8, sh + 1);
  c.lineTo(3, sh + 16);
  c.stroke();

  // ID badge / pocket square
  c.fillStyle = '#e8e4dd';
  c.beginPath();
  c.roundRect(5, sh + 10, 5, 3, 1);
  c.fill();

  // Articulated arms + hands
  c.lineWidth = 7.2;
  c.strokeStyle = prof.jacket;
  c.beginPath();
  c.moveTo(-12, sh + 5);
  c.quadraticCurveTo(-20, sh + 15, -14, hip + 1 + armWave);
  c.stroke();

  c.strokeStyle = prof.light;
  c.lineWidth = 6.5;
  c.beginPath();
  c.moveTo(13, sh + 5);
  c.quadraticCurveTo(20, sh + 14, 14, hip + 1 - armWave);
  c.stroke();

  // Hands
  c.fillStyle = prof.skin;
  c.strokeStyle = ink;
  c.lineWidth = 1;
  c.beginPath();
  c.arc(-14, hip + 1 + armWave, 3.6, 0, Math.PI * 2);
  c.fill();
  c.stroke();
  c.beginPath();
  c.arc(14, hip + 1 - armWave, 3.6, 0, Math.PI * 2);
  c.fill();
  c.stroke();

  // Neck
  c.fillStyle = prof.shade;
  c.beginPath();
  c.moveTo(-5, head + 10);
  c.lineTo(-5, sh);
  c.quadraticCurveTo(0, sh + 4, 5, sh);
  c.lineTo(5, head + 10);
  c.closePath();
  c.fill();

  // Head / Face silhouette
  c.fillStyle = prof.skin;
  c.strokeStyle = ink;
  c.lineWidth = 1.2;
  c.beginPath();
  c.moveTo(-12, head - 4);
  c.quadraticCurveTo(-11, head - 16, 0, head - 16);
  c.quadraticCurveTo(13, head - 15, 13, head - 2);
  c.lineTo(10, head + 8);
  c.quadraticCurveTo(4, head + 15, -3, head + 12);
  c.lineTo(-10, head + 6);
  c.closePath();
  c.fill();
  c.stroke();

  // Hair crown
  c.fillStyle = prof.hair;
  c.beginPath();
  c.moveTo(-12, head + 2);
  c.quadraticCurveTo(-18, head - 13, -7, head - 18);
  c.quadraticCurveTo(5, head - 23, 13, head - 13);
  c.lineTo(15, head - 5);
  c.lineTo(7, head - 8);
  c.lineTo(2, head - 13);
  c.lineTo(-7, head - 6);
  c.lineTo(-10, head + 3);
  c.closePath();
  c.fill();
  c.strokeStyle = ink;
  c.lineWidth = 1;
  c.stroke();

  // Eyes
  c.fillStyle = ink;
  c.beginPath();
  c.ellipse(-4, head - 1, 1.4, 1.8, 0, 0, Math.PI * 2);
  c.ellipse(6, head - 1, 1.4, 1.8, 0, 0, Math.PI * 2);
  c.fill();

  // Subtle nose & confident smile
  c.strokeStyle = prof.shade;
  c.lineWidth = 1.25;
  c.beginPath();
  c.moveTo(2, head);
  c.lineTo(3.8, head + 4);
  c.lineTo(1.2, head + 4.8);
  c.moveTo(-2, head + 8);
  c.quadraticCurveTo(2, head + 10.5, 6, head + 7.2);
  c.stroke();

  // Smart glasses for technical/engineering specialists
  if (prof.glasses) {
    c.strokeStyle = '#2c3d52';
    c.lineWidth = 1.3;
    c.strokeRect(-8.5, head - 4.5, 7.8, 5.8);
    c.strokeRect(1.8, head - 4.5, 7.8, 5.8);
    c.beginPath();
    c.moveTo(-0.7, head - 1.5);
    c.lineTo(1.8, head - 1.5);
    c.stroke();
  }

  c.restore();
}

function getAtelierFloorPalette(rm: Office3DRoom): {
  fill: string;
  plank: boolean;
  rug?: string;
  isExecutive: boolean;
} {
  const slug = rm.department_slug;
  if (rm.lifecycle === 'RESERVED' || rm.lifecycle === 'PLANNED' || rm.lifecycle === 'DRAFT') {
    return {fill: '#8996a4', plank: false, isExecutive: false};
  }
  if (slug === 'orchestration' || rm.room_type === 'EXECUTIVE') {
    return {fill: '#b8a58d', plank: true, rug: '#696b85', isExecutive: true};
  }
  if (rm.room_type === 'BRIEFING' || slug === 'reporting' || slug === 'sales' || slug === 'finance') {
    return {fill: '#9daab5', plank: false, rug: '#76889d', isExecutive: false};
  }
  if (slug === 'qa' || slug === 'security' || slug === 'support') {
    return {fill: '#a6a9b7', plank: false, rug: '#777b94', isExecutive: false};
  }
  return {fill: '#aeb9bf', plank: false, isExecutive: false};
}

/** Deterministically expands an Atelier floorplate (12x8 -> 20x14 or 26x18) so 40-117 agents never stack. */
export function expandAtelierFloorLayer(
  layer: Office3DFloorLayer,
  layoutScale: AtelierLayoutScale = 'auto'
): {layer: Office3DFloorLayer; scaleX: number; scaleY: number; expanded: boolean} {
  const baseW = Math.max(12, layer.bounds_width || 12);
  const baseH = Math.max(8, layer.bounds_height || 8);
  const count = layer.agents.length;

  let targetW = baseW;
  let targetH = baseH;
  if (layoutScale === 'expanded') {
    targetW = Math.max(baseW, 26);
    targetH = Math.max(baseH, 18);
  } else if (layoutScale === 'auto') {
    if (count > 50) {
      targetW = Math.max(baseW, 26);
      targetH = Math.max(baseH, 18);
    } else if (count > 12) {
      targetW = Math.max(baseW, 20);
      targetH = Math.max(baseH, 14);
    }
  }

  const scaleX = targetW / baseW;
  const scaleY = targetH / baseH;
  const expanded = scaleX > 1.01 || scaleY > 1.01;
  if (!expanded) {
    return {layer, scaleX: 1, scaleY: 1, expanded: false};
  }

  const rooms: Office3DRoom[] = layer.rooms.map(rm => ({
    ...rm,
    x: rm.x * scaleX,
    y: rm.y * scaleY,
    w: rm.w * scaleX,
    h: rm.h * scaleY,
  }));
  const roomById = new Map(rooms.map(r => [r.room_id, r]));
  const portal_anchor = {
    x: layer.portal_anchor.x * scaleX,
    y: layer.portal_anchor.y * scaleY,
  };

  const byRoom = new Map<string, Office3DAgent[]>();
  const unplaced: Office3DAgent[] = [];
  for (const ag of layer.agents) {
    if (roomById.has(ag.room_id)) {
      const arr = byRoom.get(ag.room_id) ?? [];
      arr.push(ag);
      byRoom.set(ag.room_id, arr);
    } else {
      unplaced.push(ag);
    }
  }

  const placedAgents: Office3DAgent[] = [];
  const expandedStations: Office3DStation[] = [];
  const MAX_SYNTH_DESKS = 38;

  for (const [roomId, roomAgents] of byRoom.entries()) {
    const rm = roomById.get(roomId)!;
    const padX = Math.min(0.75, rm.w * 0.1);
    const padY = Math.min(0.75, rm.h * 0.12);
    const innerW = Math.max(1.2, rm.w - padX * 2);
    const innerH = Math.max(1.0, rm.h - padY * 2);
    const aspect = innerW / innerH;
    const cols = Math.max(1, Math.ceil(Math.sqrt(roomAgents.length * aspect)));
    const rows = Math.max(1, Math.ceil(roomAgents.length / cols));
    const stepX = innerW / cols;
    const stepY = innerH / rows;

    roomAgents.forEach((ag, idx) => {
      const col = idx % cols;
      const row = Math.floor(idx / cols);
      const gx = rm.x + padX + (col + 0.5) * stepX - 0.48;
      const gy = rm.y + padY + (row + 0.5) * stepY - 0.74;
      placedAgents.push({
        ...ag,
        anchor_x: gx,
        anchor_y: gy,
      });
      if (expandedStations.length < MAX_SYNTH_DESKS && (roomAgents.length <= 16 || idx % 2 === 0)) {
        expandedStations.push({
          station_id: `exp-st-${ag.agent_instance_id}`,
          floor_id: layer.floor_id,
          room_id: roomId,
          anchor_x: gx + 0.04,
          anchor_y: Math.max(rm.y + 0.25, gy - 0.16),
          station_type: 'WORKSTATION',
        });
      }
    });
  }

  if (unplaced.length > 0) {
    const spineY0 = targetH * (3.15 / 8);
    const spineY1 = targetH * (4.85 / 8);
    const cols = Math.max(2, Math.ceil(unplaced.length / 2));
    unplaced.forEach((ag, idx) => {
      const col = idx % cols;
      const row = Math.floor(idx / cols) % 2;
      let gx = 1.2 + ((col + 0.5) / cols) * (targetW - 2.4);
      if (Math.abs(gx - portal_anchor.x) < 1.35) {
        gx += gx < portal_anchor.x ? -1.4 : 1.4;
      }
      const gy = row === 0 ? spineY0 : spineY1 - 0.6;
      placedAgents.push({...ag, anchor_x: gx - 0.48, anchor_y: gy - 0.74});
    });
  }

  const stations = expandedStations.length > 0
    ? expandedStations
    : layer.stations.map(st => ({
        ...st,
        anchor_x: st.anchor_x * scaleX,
        anchor_y: st.anchor_y * scaleY,
      }));

  return {
    layer: {
      ...layer,
      bounds_width: targetW,
      bounds_height: targetH,
      portal_anchor,
      rooms,
      stations,
      agents: placedAgents,
    },
    scaleX,
    scaleY,
    expanded: true,
  };
}

export function renderOffice3DFrame(params: {
  ctx: CanvasRenderingContext2D;
  width: number;
  height: number;
  camera: Camera3D;
  layers: Office3DFloorLayer[];
  towerMode: boolean;
  theme?: Office3DTheme;
  labelMode?: AtelierLabelMode;
  layoutScale?: AtelierLayoutScale;
  selectedFloorId: string;
  selectedAgentId: string | null;
  hoveredAgentId: string | null;
  running: boolean;
  routeSteps: Office3DRouteStep[];
  timeSec: number;
  reducedMotion: boolean;
}): {agentHits: AgentHitBox[]; floorLabels: FloorHitLabel[]} {
  const {
    ctx,
    width,
    height,
    camera,
    layers,
    towerMode,
    theme = 'atelier',
    labelMode = 'smart',
    layoutScale = 'auto',
    selectedFloorId,
    selectedAgentId,
    hoveredAgentId,
    running,
    routeSteps,
    timeSec,
    reducedMotion,
  } = params;

  const isAtelier = theme === 'atelier';

  // Studio backdrop
  const bg = ctx.createRadialGradient(
    width * 0.5,
    height * 0.36,
    24,
    width * 0.5,
    height * 0.55,
    Math.max(width, height) * 0.78
  );
  if (isAtelier) {
    bg.addColorStop(0, '#232e40');
    bg.addColorStop(0.58, '#141c29');
    bg.addColorStop(1, '#0c111a');
  } else {
    bg.addColorStop(0, '#13233b');
    bg.addColorStop(0.55, '#0b1424');
    bg.addColorStop(1, '#060a13');
  }
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, width, height);

  if (layers.length === 0) {
    return {agentHits: [], floorLabels: []};
  }

  const floorSpacing = 5.4;
  const rawVisible = towerMode
    ? [...layers].sort((a, b) => a.floor_index - b.floor_index)
    : layers.filter(l => l.floor_id === selectedFloorId).slice(0, 1);
  if (rawVisible.length === 0) rawVisible.push(layers[0]);

  const expandedEntries = rawVisible.map(l =>
    expandAtelierFloorLayer(l, towerMode ? 'compact' : layoutScale)
  );
  const visibleLayers = expandedEntries.map(e => e.layer);
  const scaleByFloor = new Map(
    expandedEntries.map(e => [e.layer.floor_id, {sx: e.scaleX, sy: e.scaleY}])
  );

  const maxW = Math.max(...visibleLayers.map(l => l.bounds_width || 12));
  const maxH = Math.max(...visibleLayers.map(l => l.bounds_height || 8));
  const zOfLayer = (layer: Office3DFloorLayer) => (towerMode ? layer.floor_index * floorSpacing : 0);
  const avgZ = visibleLayers.reduce((acc, l) => acc + zOfLayer(l), 0) / visibleLayers.length;
  const centerWorld: Vec3 = {x: maxW * 0.5, y: maxH * 0.5, z: avgZ + 0.8};
  const fitFactor = maxW > 12 ? 12 / (maxW * 0.82) : 1;
  const effectiveCam: Camera3D = {...camera, zoom: camera.zoom * fitFactor};
  const proj = (v: Vec3) => projectPoint3D(v, effectiveCam, width, height, centerWorld);

  const cmds: DrawCmd[] = [];
  const agentHits: AgentHitBox[] = [];
  const floorLabels: FloorHitLabel[] = [];

  // Determine which two perimeter walls are at the back from current camera angle
  const testNorth = proj({x: maxW * 0.5, y: 0, z: avgZ}).depth;
  const testSouth = proj({x: maxW * 0.5, y: maxH, z: avgZ}).depth;
  const testWest = proj({x: 0, y: maxH * 0.5, z: avgZ}).depth;
  const testEast = proj({x: maxW, y: maxH * 0.5, z: avgZ}).depth;
  const backYIsNorth = testNorth <= testSouth;
  const backXIsWest = testWest <= testEast;

  // Base floor shadow / architectural grid
  const baseZ = zOfLayer(visibleLayers[0]) - 0.42;
  cmds.push({
    depth: -999,
    draw: c => {
      c.save();
      if (isAtelier) {
        // Soft architectural drop shadow under the isometric building slab
        const s0 = proj({x: -0.25, y: -0.25, z: baseZ});
        const s1 = proj({x: maxW + 0.3, y: -0.25, z: baseZ});
        const s2 = proj({x: maxW + 0.3, y: maxH + 0.3, z: baseZ});
        const s3 = proj({x: -0.25, y: maxH + 0.3, z: baseZ});
        c.filter = 'blur(12px)';
        drawQuad(c, [s0, s1, s2, s3], 'rgba(3, 7, 14, 0.56)');
        c.filter = 'none';
      } else {
        c.strokeStyle = 'rgba(56, 189, 248, 0.08)';
        c.lineWidth = 1;
        for (let gx = -2; gx <= maxW + 2; gx += 2) {
          const p0 = proj({x: gx, y: -2, z: baseZ});
          const p1 = proj({x: gx, y: maxH + 2, z: baseZ});
          c.beginPath();
          c.moveTo(p0.sx, p0.sy);
          c.lineTo(p1.sx, p1.sy);
          c.stroke();
        }
        for (let gy = -2; gy <= maxH + 2; gy += 2) {
          const p0 = proj({x: -2, y: gy, z: baseZ});
          const p1 = proj({x: maxW + 2, y: gy, z: baseZ});
          c.beginPath();
          c.moveTo(p0.sx, p0.sy);
          c.lineTo(p1.sx, p1.sy);
          c.stroke();
        }
      }
      c.restore();
    },
  });

  // Render each visible 3D floor layer
  const focusIndex = visibleLayers.find(l => l.floor_id === selectedFloorId)?.floor_index;
  for (const layer of visibleLayers) {
    const layerStart = cmds.length;
    const ghost = towerMode && isAtelier && focusIndex !== undefined && layer.floor_index > focusIndex;
    const fz = zOfLayer(layer);
    const isSelFloor = layer.floor_id === selectedFloorId;
    const isPlanned = layer.lifecycle !== 'ACTIVE';
    const slabAlpha = towerMode && !isSelFloor ? 0.8 : 0.98;
    const bw = layer.bounds_width;
    const bh = layer.bounds_height;
    const corridorY0 = bh * (3.04 / 8);
    const corridorY1 = bh * (4.96 / 8);
    const floorScale = scaleByFloor.get(layer.floor_id) ?? {sx: 1, sy: 1};

    // 1. 3D Architectural Floor Slab
    enqueueBox3D(
      cmds,
      proj,
      0,
      0,
      fz - 0.34,
      bw,
      bh,
      0.34,
      isAtelier
        ? {
            top: isPlanned ? `rgba(148,162,176,${slabAlpha})` : `rgba(195,199,204,${slabAlpha})`,
            sideA: `rgba(82,97,116,${slabAlpha})`,
            sideB: `rgba(57,73,92,${slabAlpha})`,
            stroke: isSelFloor && towerMode ? '#b6a6ff' : 'rgba(37,44,57,0.35)',
          }
        : {
            top: isPlanned ? `rgba(22,30,46,${slabAlpha})` : `rgba(21,34,54,${slabAlpha})`,
            sideA: `rgba(12,21,36,${slabAlpha})`,
            sideB: `rgba(16,27,45,${slabAlpha})`,
            stroke: isSelFloor ? 'rgba(45,212,191,0.55)' : 'rgba(56,189,248,0.22)',
          },
      -2.5
    );

    // Subtle stone tile grid + main corridor spine (scales with expanded Atelier floorplate)
    cmds.push({
      depth: proj({x: bw * 0.5, y: bh * 0.5, z: fz}).depth - 2.0,
      draw: c => {
        if (isAtelier) {
          // Corridor architectural concrete strip
          const cp0 = proj({x: 0.14, y: corridorY0, z: fz + 0.015});
          const cp1 = proj({x: bw - 0.14, y: corridorY0, z: fz + 0.015});
          const cp2 = proj({x: bw - 0.14, y: corridorY1, z: fz + 0.015});
          const cp3 = proj({x: 0.14, y: corridorY1, z: fz + 0.015});
          drawQuad(c, [cp0, cp1, cp2, cp3], isPlanned ? '#8f9daa' : '#bcc4cc', 'rgba(101,117,132,0.25)', 0.8);
          c.strokeStyle = 'rgba(101, 117, 132, 0.22)';
          c.lineWidth = 0.7;
          const gridStep = bw > 16 ? 2 : 1;
          for (let gx = gridStep; gx < bw; gx += gridStep) {
            const a = proj({x: gx, y: 0.14, z: fz + 0.018});
            const b = proj({x: gx, y: bh - 0.14, z: fz + 0.018});
            c.beginPath();
            c.moveTo(a.sx, a.sy);
            c.lineTo(b.sx, b.sy);
            c.stroke();
          }
        } else {
          const p0 = proj({x: 0.15, y: corridorY0, z: fz + 0.015});
          const p1 = proj({x: bw - 0.15, y: corridorY0, z: fz + 0.015});
          const p2 = proj({x: bw - 0.15, y: corridorY1, z: fz + 0.015});
          const p3 = proj({x: 0.15, y: corridorY1, z: fz + 0.015});
          drawQuad(c, [p0, p1, p2, p3], 'rgba(30, 50, 78, 0.55)', 'rgba(56, 189, 248, 0.22)', 1);
        }
      },
    });

    // 2. Atelier Cutaway Exterior Back Walls with Panoramic Cyan Sky Windows!
    const wallH = towerMode ? 0.92 : 1.52;
    if (isAtelier) {
      const wy = backYIsNorth ? 0 : bh - 0.18;
      const wx = backXIsWest ? 0 : bw - 0.18;

      // Back wall along X
      enqueueBox3D(cmds, proj, 0, wy, fz, bw, 0.18, wallH, {
        top: '#e1e4e8',
        sideA: '#738192',
        sideB: '#566778',
        stroke: 'rgba(37,44,57,0.25)',
      }, -1.9);

      // Back wall along Y
      enqueueBox3D(cmds, proj, wx, 0, fz, 0.18, bh, wallH, {
        top: '#e1e4e8',
        sideA: '#738192',
        sideB: '#566778',
        stroke: 'rgba(37,44,57,0.25)',
      }, -1.9);

      // Panoramic cyan sky windows along back X wall
      const winYFace = backYIsNorth ? 0.19 : bh - 0.19;
      for (let i = 0.4; i < bw - 1.2; i += 1.42) {
        const p0 = proj({x: i, y: winYFace, z: fz + 0.34});
        const p1 = proj({x: i + 1.14, y: winYFace, z: fz + 0.34});
        const p2 = proj({x: i + 1.14, y: winYFace, z: fz + wallH - 0.18});
        const p3 = proj({x: i, y: winYFace, z: fz + wallH - 0.18});
        cmds.push({
          depth: (p0.depth + p2.depth) * 0.5 - 1.75,
          draw: c => {
            drawQuad(c, [p0, p1, p2, p3], '#89bdcf', '#e0ecf2', 1.3);
            // Subtle sky sheen stripe
            const g0 = proj({x: i + 0.12, y: winYFace, z: fz + wallH - 0.25});
            const g1 = proj({x: i + 0.55, y: winYFace, z: fz + wallH - 0.25});
            const g2 = proj({x: i + 0.35, y: winYFace, z: fz + 0.42});
            const g3 = proj({x: i + 0.08, y: winYFace, z: fz + 0.42});
            drawQuad(c, [g0, g1, g2, g3], 'rgba(224,244,252,0.22)');
          },
        });
      }

      // Panoramic cyan sky windows along back Y wall
      const winXFace = backXIsWest ? 0.19 : bw - 0.19;
      for (let j = 0.45; j < bh - 1.2; j += 1.45) {
        const p0 = proj({x: winXFace, y: j, z: fz + 0.34});
        const p1 = proj({x: winXFace, y: j + 1.16, z: fz + 0.34});
        const p2 = proj({x: winXFace, y: j + 1.16, z: fz + wallH - 0.18});
        const p3 = proj({x: winXFace, y: j, z: fz + wallH - 0.18});
        cmds.push({
          depth: (p0.depth + p2.depth) * 0.5 - 1.75,
          draw: c => {
            drawQuad(c, [p0, p1, p2, p3], '#89bdcf', '#e0ecf2', 1.3);
          },
        });
      }
    }

    // 3. Rooms: Floor Finish (Oak Parquet / Architectural Stone) + Rugs + Frosted Glass Partitions + Executive Decor
    for (const rm of layer.rooms) {
      const accent = (isAtelier ? DEPT_COLORS : CYBER_DEPT_COLORS)[rm.department_slug] ?? '#64748b';
      const passive = rm.lifecycle === 'RESERVED' || rm.lifecycle === 'PLANNED' || rm.lifecycle === 'DRAFT';
      const pal = getAtelierFloorPalette(rm);

      // Room floor zone finish
      cmds.push({
        depth: proj({x: rm.x + rm.w * 0.5, y: rm.y + rm.h * 0.5, z: fz}).depth - 1.55,
        draw: c => {
          const pad = 0.12;
          const pts = [
            proj({x: rm.x + pad, y: rm.y + pad, z: fz + 0.025}),
            proj({x: rm.x + rm.w - pad, y: rm.y + pad, z: fz + 0.025}),
            proj({x: rm.x + rm.w - pad, y: rm.y + rm.h - pad, z: fz + 0.025}),
            proj({x: rm.x + pad, y: rm.y + rm.h - pad, z: fz + 0.025}),
          ];
          if (isAtelier) {
            drawQuad(c, pts, pal.fill, passive ? 'rgba(226,232,240,0.45)' : 'rgba(90,104,120,0.35)', 1);
            // Warm oak parquet plank lines in executive/orchestrator zone
            if (pal.plank) {
              c.strokeStyle = 'rgba(121, 108, 89, 0.34)';
              c.lineWidth = 0.85;
              for (let px = rm.x + 0.35; px < rm.x + rm.w - 0.18; px += 0.28) {
                const a = proj({x: px, y: rm.y + pad, z: fz + 0.03});
                const b = proj({x: px, y: rm.y + rm.h - pad, z: fz + 0.03});
                c.beginPath();
                c.moveTo(a.sx, a.sy);
                c.lineTo(b.sx, b.sy);
                c.stroke();
              }
            }
            // Woven architectural area rug
            if (pal.rug && !passive) {
              const rx0 = rm.x + 0.42;
              const ry0 = rm.y + 0.48;
              const rx1 = rm.x + rm.w - 0.42;
              const ry1 = rm.y + rm.h - 0.48;
              const rPts = [
                proj({x: rx0, y: ry0, z: fz + 0.035}),
                proj({x: rx1, y: ry0, z: fz + 0.035}),
                proj({x: rx1, y: ry1, z: fz + 0.035}),
                proj({x: rx0, y: ry1, z: fz + 0.035}),
              ];
              drawQuad(c, rPts, pal.rug, 'rgba(183,163,255,0.34)', 0.9);
            }
          } else {
            drawQuad(
              c,
              pts,
              hexToRgba(accent, passive ? 0.07 : 0.14),
              hexToRgba(accent, passive ? 0.35 : 0.72),
              1.4
            );
          }
        },
      });

      // Frosted glass interior partition along corridor border (Atelier) OR translucent cyber wall
      if (isAtelier) {
        const glassY = rm.y === 0 ? rm.y + rm.h - 0.09 : rm.y + 0.03;
        enqueueGlassPartition(cmds, proj, rm.x + 0.18, glassY, Math.max(0.8, rm.w - 1.3), 0.07, fz, towerMode ? 0.48 : 0.72);
        // Divider between side-by-side rooms
        if (rm.x > 0.2) {
          enqueueGlassPartition(cmds, proj, rm.x - 0.04, rm.y + 0.2, 0.07, rm.h - 0.55, fz, towerMode ? 0.48 : 0.72);
        }
      } else {
        const cWallH = towerMode ? 0.65 : 1.05;
        const wy = rm.y === 0 ? rm.y + 0.04 : rm.y + rm.h - 0.12;
        enqueueBox3D(cmds, proj, rm.x + 0.06, wy, fz, rm.w - 0.12, 0.09, cWallH, {
          top: hexToRgba(accent, 0.8),
          sideA: hexToRgba(accent, 0.22),
          sideB: 'rgba(148,184,218,0.16)',
          stroke: hexToRgba(accent, 0.5),
        }, -0.4);
      }

      // Room Signature Furniture (Atelier Executive Details)
      if (!passive && isAtelier) {
        if (rm.room_type === 'BRIEFING') {
          // Executive Oak Conference Table + Presentation Console + Strategy Wall Board
          enqueueBox3D(
            cmds,
            proj,
            rm.x + 0.78,
            rm.y + 0.92,
            fz + 0.32,
            rm.w - 1.56,
            rm.h - 1.78,
            0.12,
            {top: '#cfb393', sideA: '#96765a', sideB: '#755b48', stroke: 'rgba(37,44,57,0.3)'},
            0.05
          );
          enqueueBox3D(
            cmds,
            proj,
            rm.x + rm.w * 0.5 - 0.55,
            rm.y + rm.h * 0.5 - 0.24,
            fz + 0.44,
            1.1,
            0.48,
            0.05,
            {top: '#e8e1d6', sideA: '#9a9085', sideB: '#7c7469'},
            0.09
          );
          enqueueStrategyBoard(cmds, proj, rm.x + 0.75, rm.y + 0.24, Math.min(2.1, rm.w - 1.5), fz);
          enqueuePlant3D(cmds, proj, rm.x + rm.w - 0.35, rm.y + 0.4, fz);
        } else if (pal.isExecutive) {
          // Executive credenza + lounge sofa + coffee table + corner plant
          enqueueBox3D(cmds, proj, rm.x + 0.35, rm.y + 0.26, fz, 1.35, 0.34, 0.48, {
            top: '#b19c82',
            sideA: '#76624f',
            sideB: '#544a41',
            stroke: 'rgba(37,44,57,0.28)',
          });
          enqueueSofa3D(cmds, proj, rm.x + 0.36, rm.y + rm.h - 1.18, 1.15, fz);
          enqueueBox3D(cmds, proj, rm.x + 0.56, rm.y + rm.h - 0.58, fz, 0.72, 0.32, 0.22, {
            top: '#bfa88b',
            sideA: '#89735a',
            sideB: '#6d5b48',
          });
          enqueuePlant3D(cmds, proj, rm.x + rm.w - 0.34, rm.y + rm.h - 0.36, fz);
        } else if (rm.department_slug === 'qa' || rm.department_slug === 'security') {
          enqueueStrategyBoard(cmds, proj, rm.x + 0.65, rm.y + 0.24, Math.min(1.8, rm.w - 1.3), fz);
          enqueueSofa3D(cmds, proj, rm.x + 0.45, rm.y + rm.h - 0.75, 1.05, fz);
          enqueuePlant3D(cmds, proj, rm.x + rm.w - 0.35, rm.y + rm.h - 0.35, fz);
        } else {
          enqueuePlant3D(cmds, proj, rm.x + rm.w - 0.36, rm.y + rm.h - 0.36, fz);
        }
      } else if (!passive && !isAtelier && rm.room_type === 'BRIEFING') {
        enqueueBox3D(cmds, proj, rm.x + 0.9, rm.y + 0.9, fz, rm.w - 1.8, rm.h - 1.8, 0.42, {
          top: '#1e3a5f',
          sideA: '#13253e',
          sideB: '#182f4e',
          stroke: 'rgba(56,189,248,0.5)',
        });
      }

      // Crisp Dark-Navy Architectural Room Nameplate (only in single-floor view so 4-floor tower stays clean)
      if (!towerMode) {
        const isBriefing = rm.room_type === 'BRIEFING';
        const roomAgentCount = layer.agents.filter(a => a.room_id === rm.room_id).length;
        const roomLabel = roomAgentCount > 0 ? `${rm.name} · ${roomAgentCount}` : rm.name;
        const lblPos = proj({
          x: rm.x + rm.w * (isBriefing ? 0.62 : 0.5),
          y: rm.y + (isBriefing ? 0.55 : rm.y === 0 ? rm.h + 0.12 : rm.h + 0.24),
          z: fz + (isAtelier ? (isBriefing ? 0.95 : 0.16) : wallH + 0.28),
        });
        cmds.push({
          depth: lblPos.depth + 0.45,
          draw: c => {
            c.save();
            c.font = '700 10.5px system-ui, -apple-system, sans-serif';
            c.textAlign = 'center';
            const tw = Math.max(96, c.measureText(roomLabel).width + 20);
            c.fillStyle = isAtelier ? 'rgba(23, 33, 50, 0.94)' : 'rgba(9, 15, 26, 0.82)';
            c.strokeStyle = isAtelier ? '#b6a6ff' : hexToRgba(accent, 0.65);
            c.lineWidth = 1.25;
            c.beginPath();
            c.roundRect(lblPos.sx - tw / 2, lblPos.sy - 11, tw, 21, 7);
            c.fill();
            c.stroke();
            c.fillStyle = isAtelier ? '#eeeaff' : '#e6f0f9';
            c.fillText(roomLabel, lblPos.sx, lblPos.sy + 3.5);
            c.restore();
          },
        });
      }
    }

    // 4. Workstations (Warm Oak Atelier Desks + Monitors + Ergonomic Chairs OR Cyber Desks)
    for (const st of layer.stations) {
      if (st.station_type !== 'WORKSTATION') continue;
      const sx = st.anchor_x + 0.1;
      const sy = st.anchor_y + 0.08;
      if (isAtelier) {
        const room = layer.rooms.find(r => r.room_id === st.room_id);
        const isExec = room?.department_slug === 'orchestration' || room?.room_type === 'EXECUTIVE';
        enqueueAtelierDesk(cmds, proj, sx, sy, fz, isExec);
      } else {
        enqueueBox3D(cmds, proj, sx, sy, fz, 0.74, 0.48, 0.38, {
          top: '#243752',
          sideA: '#162438',
          sideB: '#1c2d45',
          stroke: 'rgba(148,163,184,0.35)',
        });
        enqueueBox3D(cmds, proj, sx + 0.16, sy + 0.08, fz + 0.38, 0.42, 0.07, 0.28, {
          top: '#38bdf8',
          sideA: '#0ea5e9',
          sideB: '#0284c7',
          stroke: 'rgba(186,230,253,0.75)',
        });
      }
    }

    // 5. 3D Architectural Glass Elevator Core (OfficeFloorPortal)
    const pax = layer.portal_anchor.x;
    const pay = layer.portal_anchor.y;
    enqueueBox3D(
      cmds,
      proj,
      pax - 0.42,
      pay - 0.36,
      fz,
      0.84,
      0.72,
      towerMode ? floorSpacing : 1.38,
      isAtelier
        ? {
            top: 'rgba(184, 224, 239, 0.32)',
            sideA: 'rgba(137, 189, 207, 0.18)',
            sideB: 'rgba(162, 206, 224, 0.22)',
            stroke: '#b8d6e6',
          }
        : {
            top: 'rgba(56, 189, 248, 0.25)',
            sideA: 'rgba(56, 189, 248, 0.14)',
            sideB: 'rgba(125, 211, 252, 0.18)',
            stroke: 'rgba(125, 211, 252, 0.72)',
          },
      0.22
    );

    // 6. R05 3D Route Beam on this floor
    const floorSteps = routeSteps.filter(s => s.floor_id === layer.floor_id);
    if (floorSteps.length >= 2) {
      cmds.push({
        depth: proj({x: bw * 0.5, y: bh * 0.5, z: fz + 0.3}).depth + 0.85,
        draw: c => {
          c.save();
          c.strokeStyle = isAtelier ? '#7c3aed' : '#38bdf8';
          c.lineWidth = 3.5;
          c.lineCap = 'round';
          c.lineJoin = 'round';
          c.setLineDash([8, 6]);
          c.lineDashOffset = reducedMotion ? 0 : -timeSec * 28;
          c.beginPath();
          floorSteps.forEach((st, idx) => {
            const p = proj({x: (st.x + 0.5) * floorScale.sx, y: (st.y + 0.5) * floorScale.sy, z: fz + 0.24});
            if (idx === 0) c.moveTo(p.sx, p.sy);
            else c.lineTo(p.sx, p.sy);
          });
          c.stroke();
          c.restore();
        },
      });
    }

    // 7. Live Agents — Realistic Articulated Corporate Characters (Atelier) OR Cyber Avatars
    const densityFactor = bw > 20 ? 0.82 : bw > 14 ? 0.9 : 1.0;
    const isDenseFloor = layer.agents.length > 14;
    for (const ag of layer.agents) {
      const ax = ag.anchor_x + 0.48;
      const ay = ag.anchor_y + 0.74;
      const isSelected = ag.agent_instance_id === selectedAgentId;
      const isHovered = ag.agent_instance_id === hoveredAgentId;
      const effState = running ? 'RUNNING' : ag.operational_state;
      const isPriorityState = effState === 'RUNNING' || effState === 'BLOCKED' || effState === 'APPROVAL_PENDING' || effState === 'ERROR';
      const haloColor = stateHaloColor(effState);
      const feet = proj({x: ax, y: ay, z: fz + 0.03});
      const badge = proj({x: ax, y: ay, z: fz + 1.85});
      const bodyScale = Math.max(0.46, Math.min(1.55, (feet.scale / 33) * densityFactor));

      agentHits.push({
        agent_instance_id: ag.agent_instance_id,
        floor_id: layer.floor_id,
        sx: feet.sx,
        sy: feet.sy - 24 * bodyScale,
        radius: 23 * bodyScale,
        depth: feet.depth,
      });

      cmds.push({
        depth: feet.depth + 0.72,
        draw: c => {
          if (isAtelier) {
            drawAtelierCharacter(c, feet, bodyScale, ag, effState, isSelected, isHovered, timeSec, reducedMotion);
          } else {
            // Gece Siber 3D stylized avatar alternative
            const bob = reducedMotion
              ? 0
              : Math.sin(timeSec * (effState === 'RUNNING' ? 5.5 : 2.1) + ax * 1.7 + ay) *
                (effState === 'RUNNING' ? 0.08 : 0.03);
            const waist = proj({x: ax, y: ay, z: fz + 0.42 + bob});
            const shoulder = proj({x: ax, y: ay, z: fz + 0.92 + bob});
            const head = proj({x: ax, y: ay, z: fz + 1.24 + bob});
            c.save();
            const ringR = (isSelected ? 18 : 13.5) * bodyScale;
            c.beginPath();
            c.ellipse(feet.sx, feet.sy, ringR, ringR * 0.52, 0, 0, Math.PI * 2);
            c.fillStyle = 'rgba(0,0,0,0.45)';
            c.fill();
            c.beginPath();
            c.ellipse(feet.sx, feet.sy, ringR * 1.18, ringR * 0.62, 0, 0, Math.PI * 2);
            c.strokeStyle = isSelected || isHovered ? '#ffffff' : haloColor;
            c.lineWidth = isSelected ? 2.6 : 1.9;
            c.stroke();

            const tw = 11 * bodyScale;
            const th = Math.max(10, waist.sy - shoulder.sy);
            c.fillStyle = ag.department_color || '#38bdf8';
            c.beginPath();
            c.roundRect(shoulder.sx - tw * 0.8, shoulder.sy, tw * 1.6, th + 2, 5 * bodyScale);
            c.fill();
            const hr = 8 * bodyScale;
            c.beginPath();
            c.arc(head.sx, head.sy, hr, 0, Math.PI * 2);
            c.fillStyle = '#e2e8f0';
            c.fill();
            c.fillStyle = haloColor;
            c.beginPath();
            c.roundRect(head.sx - hr * 0.6, head.sy - hr * 0.22, hr * 1.2, hr * 0.4, 3);
            c.fill();
            c.restore();
          }

          // Smart Nameplate LOD: prevents 117-pill overlap wall on dense floors while keeping hover/selected/active crystal clear
          const showPill =
            isSelected ||
            isHovered ||
            (labelMode === 'all' && !towerMode) ||
            (labelMode === 'smart' && !towerMode && (!isDenseFloor || isPriorityState || camera.zoom >= 1.65));
          if (showPill) {
            c.save();
            const parts = ag.display_name.split(' ').filter(Boolean);
            const shortName =
              parts.length >= 3 && parts[1] === '&'
                ? `${parts[0]} ${parts[2]}`
                : parts.slice(0, 2).join(' ');
            c.font = `${isSelected ? '700' : '600'} 10px system-ui, -apple-system, sans-serif`;
            c.textAlign = 'center';
            const pw = c.measureText(shortName).width + 22;
            c.fillStyle = isSelected ? 'rgba(23, 33, 50, 0.97)' : 'rgba(17, 25, 40, 0.90)';
            c.strokeStyle = isSelected ? '#e4cbff' : isAtelier ? 'rgba(182, 166, 255, 0.65)' : hexToRgba(ag.department_color, 0.72);
            c.lineWidth = isSelected ? 1.6 : 1;
            c.beginPath();
            c.roundRect(badge.sx - pw / 2, badge.sy - 10, pw, 19, 9);
            c.fill();
            c.stroke();

            c.beginPath();
            c.arc(badge.sx - pw / 2 + 8, badge.sy - 0.5, 3, 0, Math.PI * 2);
            c.fillStyle = haloColor;
            c.fill();

            c.fillStyle = '#f3f6fc';
            c.fillText(shortName, badge.sx + 4, badge.sy + 3);
            c.restore();
          }
        },
      });
    }

    // Fade geometry above the selected floor but keep every floor label legible.
    if (ghost) {
      for (let i = layerStart; i < cmds.length; i++) cmds[i].ghost = true;
    }

    // Floor wing label in 3D Tower mode
    if (towerMode) {
      const ftag = proj({x: -3.2, y: 4.1, z: fz + 0.4});
      const label = `Kat ${layer.floor_index} · ${layer.agents.length} ajan`;
      floorLabels.push({floor_id: layer.floor_id, sx: ftag.sx - 68, sy: ftag.sy - 12, w: 128, h: 24});
      cmds.push({
        depth: 950 + layer.floor_index,
        draw: c => {
          c.save();
          c.font = '700 11px system-ui, -apple-system, sans-serif';
          c.fillStyle = isSelFloor ? '#272447' : 'rgba(19, 27, 42, 0.94)';
          c.strokeStyle = isSelFloor ? '#b6a6ff' : '#40506b';
          c.lineWidth = 1.3;
          c.beginPath();
          c.roundRect(ftag.sx - 68, ftag.sy - 12, 128, 24, 7);
          c.fill();
          c.stroke();
          c.fillStyle = isSelFloor ? '#eeeaff' : '#dbe5f2';
          c.textAlign = 'center';
          c.fillText(label, ftag.sx - 4, ftag.sy + 4);
          c.restore();
        },
      });
    }
  }

  // Animated 3D Glass Elevator Cabin
  if (visibleLayers.length > 0) {
    const pax = visibleLayers[0].portal_anchor.x;
    const pay = visibleLayers[0].portal_anchor.y;
    const maxZ = towerMode ? Math.max(...visibleLayers.map(zOfLayer)) : 0.55;
    const minZ = towerMode ? Math.min(...visibleLayers.map(zOfLayer)) : 0.06;
    const cabinT = reducedMotion ? 0.35 : Math.sin(timeSec * (running ? 1.8 : 0.65)) * 0.5 + 0.5;
    const cabinZ = minZ + cabinT * Math.max(0.4, maxZ - minZ);
    enqueueBox3D(
      cmds,
      proj,
      pax - 0.36,
      pay - 0.28,
      cabinZ,
      0.72,
      0.56,
      0.82,
      isAtelier
        ? {
            top: 'rgba(182, 166, 255, 0.72)',
            sideA: 'rgba(137, 189, 207, 0.45)',
            sideB: 'rgba(176, 214, 228, 0.55)',
            stroke: '#e8f4fa',
          }
        : {
            top: 'rgba(45, 212, 191, 0.78)',
            sideA: 'rgba(14, 165, 233, 0.42)',
            sideB: 'rgba(56, 189, 248, 0.55)',
            stroke: '#e0f2fe',
          },
      0.92
    );
  }

  // Painter's Algorithm sort (far to near)
  cmds.sort((a, b) => a.depth - b.depth);
  for (const cmd of cmds) {
    if (cmd.ghost) {
      ctx.save();
      ctx.globalAlpha *= 0.085;
      cmd.draw(ctx);
      ctx.restore();
    } else {
      cmd.draw(ctx);
    }
  }

  agentHits.sort((a, b) => b.depth - a.depth);
  return {agentHits, floorLabels};
}
