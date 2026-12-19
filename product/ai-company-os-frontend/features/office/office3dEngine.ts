/** Real-time 3D Perspective Projection & Painter's-Algorithm Multi-Floor AI Office Engine.
 *
 * Zero external dependencies — deterministic, high-DPI HTML5 Canvas 3D renderer supporting:
 *   - Full 360° azimuth orbit (yaw), elevation tilt (pitch), smooth perspective zoom.
 *   - Single Active Floor 3D architectural studio AND Multi-Floor 3D Tower Cutaway view.
 *   - Extruded 3D floor slabs, translucent glass room walls, department neon trim,
 *     3D workstations with glowing monitors, briefing tables, and a 3D Glass Elevator Shaft (OfficeFloorPortal).
 *   - Articulated 3D Agent Avatars with status halos, animated working/idle motion,
 *     R05 3D cross-floor route beams, and exact screen-space click hit-testing.
 */

export type Vec3 = {x: number; y: number; z: number};
export type Projected2D = {sx: number; sy: number; depth: number; scale: number};

export type Camera3D = {
  yaw: number;    // radians around Z axis
  pitch: number;  // radians elevation (0.3 .. 1.38)
  zoom: number;   // 0.65 .. 2.2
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
  if (state === 'RUNNING') return '#f59e0b';
  if (state === 'COMPLETED') return '#10b981';
  if (state === 'BLOCKED') return '#ef4444';
  return '#38bdf8';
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

  const cameraDist = 26;
  const persp = cameraDist / Math.max(4, cameraDist - camZ * 0.45);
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
  colors: {top: string; sideA: string; sideB: string; stroke?: string},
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
        drawQuad(ctx, f.pts, f.fill, colors.stroke, 0.85);
      }
    },
  });
}

export function renderOffice3DFrame(params: {
  ctx: CanvasRenderingContext2D;
  width: number;
  height: number;
  camera: Camera3D;
  layers: Office3DFloorLayer[];
  towerMode: boolean;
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
    selectedFloorId,
    selectedAgentId,
    hoveredAgentId,
    running,
    routeSteps,
    timeSec,
    reducedMotion,
  } = params;

  // Deep atmospheric space-slate radial studio backdrop
  const bg = ctx.createRadialGradient(width * 0.5, height * 0.35, 30, width * 0.5, height * 0.55, Math.max(width, height) * 0.78);
  bg.addColorStop(0, '#13233b');
  bg.addColorStop(0.55, '#0b1424');
  bg.addColorStop(1, '#060a13');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, width, height);

  if (layers.length === 0) {
    return {agentHits: [], floorLabels: []};
  }

  const floorSpacing = 4.6;
  const visibleLayers = towerMode
    ? [...layers].sort((a, b) => a.floor_index - b.floor_index)
    : layers.filter(l => l.floor_id === selectedFloorId).slice(0, 1);
  if (visibleLayers.length === 0) visibleLayers.push(layers[0]);

  const zOfLayer = (layer: Office3DFloorLayer) =>
    towerMode ? layer.floor_index * floorSpacing : 0;

  const avgZ = visibleLayers.reduce((acc, l) => acc + zOfLayer(l), 0) / visibleLayers.length;
  const centerWorld: Vec3 = {x: 6, y: 4, z: avgZ + 0.8};
  const proj = (v: Vec3) => projectPoint3D(v, camera, width, height, centerWorld);

  const cmds: DrawCmd[] = [];
  const agentHits: AgentHitBox[] = [];
  const floorLabels: FloorHitLabel[] = [];

  // Subtle architectural base grid under lowest floor
  const baseZ = zOfLayer(visibleLayers[0]) - 0.35;
  cmds.push({
    depth: -999,
    draw: c => {
      c.save();
      c.strokeStyle = 'rgba(56, 189, 248, 0.08)';
      c.lineWidth = 1;
      for (let gx = -2; gx <= 14; gx += 2) {
        const p0 = proj({x: gx, y: -2, z: baseZ});
        const p1 = proj({x: gx, y: 10, z: baseZ});
        c.beginPath();
        c.moveTo(p0.sx, p0.sy);
        c.lineTo(p1.sx, p1.sy);
        c.stroke();
      }
      for (let gy = -2; gy <= 10; gy += 2) {
        const p0 = proj({x: -2, y: gy, z: baseZ});
        const p1 = proj({x: 14, y: gy, z: baseZ});
        c.beginPath();
        c.moveTo(p0.sx, p0.sy);
        c.lineTo(p1.sx, p1.sy);
        c.stroke();
      }
      c.restore();
    },
  });

  // Render each visible 3D floor layer
  for (const layer of visibleLayers) {
    const fz = zOfLayer(layer);
    const isSelFloor = layer.floor_id === selectedFloorId;
    const isPlanned = layer.lifecycle !== 'ACTIVE';
    const slabAlpha = towerMode && !isSelFloor ? 0.72 : 0.96;

    // 1. 3D Floor Slab (12 x 8 x 0.28)
    enqueueBox3D(
      cmds,
      proj,
      0,
      0,
      fz - 0.28,
      layer.bounds_width,
      layer.bounds_height,
      0.28,
      {
        top: isPlanned ? `rgba(22,30,46,${slabAlpha})` : `rgba(21,34,54,${slabAlpha})`,
        sideA: `rgba(12,21,36,${slabAlpha})`,
        sideB: `rgba(16,27,45,${slabAlpha})`,
        stroke: isSelFloor ? 'rgba(45,212,191,0.55)' : 'rgba(56,189,248,0.22)',
      },
      -2.2
    );

    // 2. Main corridor glowing deck strip (y=3..5)
    cmds.push({
      depth: proj({x: 6, y: 4, z: fz}).depth - 1.8,
      draw: c => {
        const p0 = proj({x: 0.15, y: 3.05, z: fz + 0.015});
        const p1 = proj({x: layer.bounds_width - 0.15, y: 3.05, z: fz + 0.015});
        const p2 = proj({x: layer.bounds_width - 0.15, y: 4.95, z: fz + 0.015});
        const p3 = proj({x: 0.15, y: 4.95, z: fz + 0.015});
        drawQuad(c, [p0, p1, p2, p3], 'rgba(30, 50, 78, 0.55)', 'rgba(56, 189, 248, 0.22)', 1);
      },
    });

    // 3. Rooms: 3D tinted floor pads + low translucent glass architectural walls + room title
    for (const rm of layer.rooms) {
      const accent = DEPT_COLORS[rm.department_slug] ?? '#64748b';
      const passive = rm.lifecycle === 'RESERVED' || rm.lifecycle === 'PLANNED' || rm.lifecycle === 'DRAFT';

      // Room floor inlay
      cmds.push({
        depth: proj({x: rm.x + rm.w * 0.5, y: rm.y + rm.h * 0.5, z: fz}).depth - 1.5,
        draw: c => {
          const pad = 0.08;
          const pts = [
            proj({x: rm.x + pad, y: rm.y + pad, z: fz + 0.02}),
            proj({x: rm.x + rm.w - pad, y: rm.y + pad, z: fz + 0.02}),
            proj({x: rm.x + rm.w - pad, y: rm.y + rm.h - pad, z: fz + 0.02}),
            proj({x: rm.x + pad, y: rm.y + rm.h - pad, z: fz + 0.02}),
          ];
          drawQuad(
            c,
            pts,
            hexToRgba(accent, passive ? 0.07 : 0.14),
            hexToRgba(accent, passive ? 0.35 : 0.72),
            1.4
          );
        },
      });

      // Extruded translucent 3D glass back walls (along outer perimeter of room)
      const wallH = towerMode ? 0.65 : 1.05;
      const wallThickness = 0.09;
      if (rm.y === 0) {
        enqueueBox3D(
          cmds,
          proj,
          rm.x + 0.06,
          rm.y + 0.04,
          fz,
          rm.w - 0.12,
          wallThickness,
          wallH,
          {
            top: hexToRgba(accent, 0.8),
            sideA: hexToRgba(accent, 0.22),
            sideB: 'rgba(148,184,218,0.16)',
            stroke: hexToRgba(accent, 0.5),
          },
          -0.4
        );
      } else if (rm.y >= 5) {
        enqueueBox3D(
          cmds,
          proj,
          rm.x + 0.06,
          rm.y + rm.h - 0.12,
          fz,
          rm.w - 0.12,
          wallThickness,
          wallH,
          {
            top: hexToRgba(accent, 0.8),
            sideA: hexToRgba(accent, 0.22),
            sideB: 'rgba(148,184,218,0.16)',
            stroke: hexToRgba(accent, 0.5),
          },
          -0.4
        );
      }

      // 3D Executive Briefing Table in BRIEFING rooms
      if (rm.room_type === 'BRIEFING') {
        enqueueBox3D(
          cmds,
          proj,
          rm.x + 0.9,
          rm.y + 0.9,
          fz,
          rm.w - 1.8,
          rm.h - 1.8,
          0.42,
          {
            top: '#1e3a5f',
            sideA: '#13253e',
            sideB: '#182f4e',
            stroke: 'rgba(56,189,248,0.5)',
          }
        );
      }

      // Room floating architectural nameplate (only in single-floor or selected floor for clarity)
      if (!towerMode || isSelFloor) {
        const lblPos = proj({x: rm.x + rm.w * 0.5, y: rm.y + (rm.y === 0 ? -0.22 : rm.h + 0.25), z: fz + wallH + 0.32});
        cmds.push({
          depth: lblPos.depth + 0.4,
          draw: c => {
            c.save();
            c.font = '600 10.5px system-ui, -apple-system, sans-serif';
            c.textAlign = 'center';
            const tw = c.measureText(rm.name).width + 14;
            c.fillStyle = 'rgba(9, 15, 26, 0.78)';
            c.strokeStyle = hexToRgba(accent, 0.65);
            c.lineWidth = 1;
            c.beginPath();
            c.roundRect(lblPos.sx - tw / 2, lblPos.sy - 10, tw, 18, 5);
            c.fill();
            c.stroke();
            c.fillStyle = '#e6f0f9';
            c.fillText(rm.name, lblPos.sx, lblPos.sy + 3);
            c.restore();
          },
        });
      }
    }

    // 4. 3D Workstations (Desk + Glowing Dual Monitor)
    for (const st of layer.stations) {
      if (st.station_type !== 'WORKSTATION') continue;
      const sx = st.anchor_x + 0.12;
      const sy = st.anchor_y + 0.12;
      // Desk body
      enqueueBox3D(
        cmds,
        proj,
        sx,
        sy,
        fz,
        0.74,
        0.48,
        0.38,
        {
          top: '#243752',
          sideA: '#162438',
          sideB: '#1c2d45',
          stroke: 'rgba(148,163,184,0.35)',
        }
      );
      // Glowing monitor on desk
      enqueueBox3D(
        cmds,
        proj,
        sx + 0.16,
        sy + 0.08,
        fz + 0.38,
        0.42,
        0.07,
        0.28,
        {
          top: '#38bdf8',
          sideA: '#0ea5e9',
          sideB: '#0284c7',
          stroke: 'rgba(186,230,253,0.75)',
        }
      );
    }

    // 5. 3D Glass Elevator Portal Pad on each floor (OfficeFloorPortal at portal_anchor)
    const pax = layer.portal_anchor.x;
    const pay = layer.portal_anchor.y;
    enqueueBox3D(
      cmds,
      proj,
      pax - 0.55,
      pay - 0.45,
      fz,
      1.1,
      0.9,
      towerMode ? floorSpacing : 1.7,
      {
        top: 'rgba(56, 189, 248, 0.25)',
        sideA: 'rgba(56, 189, 248, 0.14)',
        sideB: 'rgba(125, 211, 252, 0.18)',
        stroke: 'rgba(125, 211, 252, 0.72)',
      },
      0.2
    );

    // 6. R05 3D Route Beam on this floor
    const floorSteps = routeSteps.filter(s => s.floor_id === layer.floor_id);
    if (floorSteps.length >= 2) {
      cmds.push({
        depth: proj({x: 6, y: 4, z: fz + 0.3}).depth + 0.8,
        draw: c => {
          c.save();
          c.strokeStyle = '#38bdf8';
          c.lineWidth = 3.5;
          c.lineCap = 'round';
          c.lineJoin = 'round';
          c.setLineDash([8, 6]);
          c.lineDashOffset = reducedMotion ? 0 : -timeSec * 28;
          c.beginPath();
          floorSteps.forEach((st, idx) => {
            const p = proj({x: st.x + 0.5, y: st.y + 0.5, z: fz + 0.24});
            if (idx === 0) c.moveTo(p.sx, p.sy);
            else c.lineTo(p.sx, p.sy);
          });
          c.stroke();
          c.restore();
        },
      });
    }

    // 7. 3D Articulated Agent Avatars!
    for (const ag of layer.agents) {
      const ax = ag.anchor_x + 0.5;
      const ay = ag.anchor_y + 0.72;
      const isSelected = ag.agent_instance_id === selectedAgentId;
      const isHovered = ag.agent_instance_id === hoveredAgentId;
      const effState = running ? 'RUNNING' : ag.operational_state;
      const haloColor = stateHaloColor(effState);
      const bob = reducedMotion ? 0 : Math.sin(timeSec * (effState === 'RUNNING' ? 5.5 : 2.1) + ax * 1.7 + ay) * (effState === 'RUNNING' ? 0.08 : 0.03);

      const feet = proj({x: ax, y: ay, z: fz + 0.02});
      const waist = proj({x: ax, y: ay, z: fz + 0.42 + bob});
      const shoulder = proj({x: ax, y: ay, z: fz + 0.92 + bob});
      const head = proj({x: ax, y: ay, z: fz + 1.24 + bob});
      const badge = proj({x: ax, y: ay, z: fz + 1.78 + bob});

      const bodyScale = Math.max(0.55, Math.min(1.6, feet.scale / 34));
      agentHits.push({
        agent_instance_id: ag.agent_instance_id,
        floor_id: layer.floor_id,
        sx: shoulder.sx,
        sy: (feet.sy + head.sy) * 0.5,
        radius: 22 * bodyScale,
        depth: feet.depth,
      });

      cmds.push({
        depth: feet.depth + 0.65,
        draw: c => {
          c.save();
          // Ground contact shadow + pulsing status ring
          const ringR = (isSelected ? 18 : 13.5) * bodyScale;
          c.beginPath();
          c.ellipse(feet.sx, feet.sy, ringR, ringR * 0.52, 0, 0, Math.PI * 2);
          c.fillStyle = 'rgba(0, 0, 0, 0.45)';
          c.fill();

          // Glowing 3D status halo ring
          const pulse = reducedMotion || effState !== 'RUNNING' ? 1 : 1 + Math.sin(timeSec * 6) * 0.16;
          c.beginPath();
          c.ellipse(feet.sx, feet.sy, ringR * 1.18 * pulse, ringR * 0.62 * pulse, 0, 0, Math.PI * 2);
          c.strokeStyle = isSelected || isHovered ? '#ffffff' : haloColor;
          c.lineWidth = isSelected ? 2.8 : 2;
          c.stroke();

          // Legs (3D shaded cylinders)
          c.strokeStyle = '#1e293b';
          c.lineWidth = 4.2 * bodyScale;
          c.lineCap = 'round';
          c.beginPath();
          c.moveTo(feet.sx - 3.6 * bodyScale, feet.sy - 1);
          c.lineTo(waist.sx - 3.2 * bodyScale, waist.sy);
          c.moveTo(feet.sx + 3.6 * bodyScale, feet.sy - 1);
          c.lineTo(waist.sx + 3.2 * bodyScale, waist.sy);
          c.stroke();

          // 3D Torso (department-colored executive jacket)
          const tw = 11.5 * bodyScale;
          const th = Math.max(10, waist.sy - shoulder.sy);
          const torsoGrad = c.createLinearGradient(shoulder.sx - tw, shoulder.sy, shoulder.sx + tw, waist.sy);
          torsoGrad.addColorStop(0, shadeHex(ag.department_color, 1.18));
          torsoGrad.addColorStop(0.55, ag.department_color);
          torsoGrad.addColorStop(1, shadeHex(ag.department_color, 0.62));
          c.fillStyle = torsoGrad;
          c.strokeStyle = 'rgba(255,255,255,0.28)';
          c.lineWidth = 1;
          c.beginPath();
          c.roundRect(shoulder.sx - tw * 0.82, shoulder.sy, tw * 1.64, th + 2, 5 * bodyScale);
          c.fill();
          c.stroke();

          // 3D Head sphere with specular lighting + glowing AI visor
          const hr = 8.4 * bodyScale;
          const headGrad = c.createRadialGradient(head.sx - hr * 0.3, head.sy - hr * 0.35, 1, head.sx, head.sy, hr);
          headGrad.addColorStop(0, '#f8fafc');
          headGrad.addColorStop(0.55, '#cbd5e1');
          headGrad.addColorStop(1, '#64748b');
          c.beginPath();
          c.arc(head.sx, head.sy, hr, 0, Math.PI * 2);
          c.fillStyle = headGrad;
          c.fill();
          c.strokeStyle = 'rgba(15,23,42,0.7)';
          c.lineWidth = 1;
          c.stroke();

          // Glowing visor
          c.fillStyle = haloColor;
          c.beginPath();
          c.roundRect(head.sx - hr * 0.62, head.sy - hr * 0.22, hr * 1.24, hr * 0.42, 3);
          c.fill();

          // Floating crisp nameplate pill (single-floor, selected floor, or selected/hovered agent)
          if (!towerMode || isSelFloor || isSelected || isHovered) {
            const shortName = ag.display_name.split(' ').slice(0, 2).join(' ');
            c.font = `${isSelected ? '700' : '600'} 10.5px system-ui, -apple-system, sans-serif`;
            c.textAlign = 'center';
            const pw = c.measureText(shortName).width + 22;
            c.fillStyle = isSelected ? 'rgba(13, 38, 56, 0.96)' : 'rgba(9, 15, 26, 0.86)';
            c.strokeStyle = isSelected ? '#2dd4bf' : hexToRgba(ag.department_color, 0.72);
            c.lineWidth = isSelected ? 1.6 : 1;
            c.beginPath();
            c.roundRect(badge.sx - pw / 2, badge.sy - 10, pw, 19, 9);
            c.fill();
            c.stroke();

            // Status dot inside pill
            c.beginPath();
            c.arc(badge.sx - pw / 2 + 8, badge.sy - 0.5, 3.2, 0, Math.PI * 2);
            c.fillStyle = haloColor;
            c.fill();

            c.fillStyle = '#f1f5f9';
            c.fillText(shortName, badge.sx + 4, badge.sy + 3);
          }
          c.restore();
        },
      });
    }

    // Floor wing label in 3D Tower mode (always crisp on left margin, foreground depth)
    if (towerMode) {
      const ftag = proj({x: -1.9, y: 4, z: fz + 0.35});
      const label = `Kat ${layer.floor_index} · ${layer.agents.length} ajan`;
      floorLabels.push({floor_id: layer.floor_id, sx: ftag.sx - 68, sy: ftag.sy - 11, w: 122, h: 22});
      cmds.push({
        depth: 950 + layer.floor_index,
        draw: c => {
          c.save();
          c.font = '700 11px system-ui, -apple-system, sans-serif';
          c.fillStyle = isSelFloor ? '#134e4a' : 'rgba(15, 23, 42, 0.94)';
          c.strokeStyle = isSelFloor ? '#2dd4bf' : '#3b5274';
          c.lineWidth = 1.25;
          c.beginPath();
          c.roundRect(ftag.sx - 68, ftag.sy - 11, 122, 22, 6);
          c.fill();
          c.stroke();
          c.fillStyle = isSelFloor ? '#ccfbf1' : '#e2e8f0';
          c.textAlign = 'center';
          c.fillText(label, ftag.sx - 7, ftag.sy + 4);
          c.restore();
        },
      });
    }
  }

  // Animated 3D Glass Elevator Cabin traveling between floors!
  if (visibleLayers.length > 0) {
    const pax = visibleLayers[0].portal_anchor.x;
    const pay = visibleLayers[0].portal_anchor.y;
    const maxZ = towerMode ? Math.max(...visibleLayers.map(zOfLayer)) : 0.6;
    const minZ = towerMode ? Math.min(...visibleLayers.map(zOfLayer)) : 0.05;
    const cabinT = reducedMotion ? 0.35 : (Math.sin(timeSec * (running ? 1.8 : 0.65)) * 0.5 + 0.5);
    const cabinZ = minZ + cabinT * Math.max(0.4, maxZ - minZ);
    enqueueBox3D(
      cmds,
      proj,
      pax - 0.38,
      pay - 0.3,
      cabinZ,
      0.76,
      0.6,
      0.85,
      {
        top: 'rgba(45, 212, 191, 0.78)',
        sideA: 'rgba(14, 165, 233, 0.42)',
        sideB: 'rgba(56, 189, 248, 0.55)',
        stroke: '#e0f2fe',
      },
      0.9
    );
  }

  // Painter's Algorithm sort (far to near)
  cmds.sort((a, b) => a.depth - b.depth);
  for (const cmd of cmds) {
    cmd.draw(ctx);
  }

  // Sort hitboxes near-to-far for accurate foreground clicking
  agentHits.sort((a, b) => b.depth - a.depth);
  return {agentHits, floorLabels};
}
