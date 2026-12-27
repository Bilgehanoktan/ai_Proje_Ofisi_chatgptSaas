export type AtriumAgentOperationalState =
  | 'IDLE'
  | 'RUNNING'
  | 'HANDOFF'
  | 'MEETING'
  | 'APPROVAL_PENDING'
  | 'ERROR';

export type SyntheticScenarioId = 'baseline_8' | 'scale_267';

export type SyntheticFloorSummary = {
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

export type SyntheticDepartment = {
  department_id: string;
  slug: string;
  name: string;
  color_token: string;
  lifecycle: string;
};

export type SyntheticPortalInfo = {
  portal_id: string;
  from_floor_id: string;
  to_floor_id: string;
  portal_type: string;
  lifecycle: string;
  layout_revision: string;
};

export type SyntheticWorldOverview = {
  world_id: string;
  building_id: string;
  building_name: string;
  active_revision: string;
  asset_bundle_version: string;
  last_applied_seq: number;
  floor_count: number;
  active_floor_count: number;
  visible_agent_count: number;
  departments: SyntheticDepartment[];
  floors: SyntheticFloorSummary[];
  portals: SyntheticPortalInfo[];
  server_time: number;
  is_synthetic: true;
  data_source: 'SYNTHETIC_PREVIEW';
};

export type SyntheticFloorRoom = {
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

export type SyntheticFloorStation = {
  station_id: string;
  floor_id: string;
  room_id: string;
  anchor_x: number;
  anchor_y: number;
  station_type: string;
  capacity: number;
};

export type SyntheticFloorAgent = {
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
  operational_state: AtriumAgentOperationalState;
  last_workitem_id: string | null;
  last_tokens: number;
  last_latency_ms: number;
  is_real_local_model: boolean | null;
  allowed_skills: string[];
  capabilities: string[];
};

export type SyntheticFloorSnapshot = {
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
  rooms: SyntheticFloorRoom[];
  stations: SyntheticFloorStation[];
  portals: SyntheticPortalInfo[];
  agents: SyntheticFloorAgent[];
  is_synthetic: true;
  data_source: 'SYNTHETIC_PREVIEW';
};

export type SyntheticAtriumDataset = {
  readonly scenario: SyntheticScenarioId;
  readonly is_synthetic: true;
  readonly data_source: 'SYNTHETIC_PREVIEW';
  readonly overview: SyntheticWorldOverview;
  readonly snapshots: Readonly<Record<string, SyntheticFloorSnapshot>>;
};

const DEPARTMENTS: SyntheticDepartment[] = [
  {department_id: 'dept-orchestration', slug: 'orchestration', name: 'CEO & Orchestrator', color_token: '#38bdf8', lifecycle: 'ACTIVE'},
  {department_id: 'dept-research', slug: 'research', name: 'Research', color_token: '#a855f7', lifecycle: 'ACTIVE'},
  {department_id: 'dept-engineering', slug: 'engineering', name: 'Engineering', color_token: '#06b6d4', lifecycle: 'ACTIVE'},
  {department_id: 'dept-qa', slug: 'qa', name: 'Testing & QA', color_token: '#10b981', lifecycle: 'ACTIVE'},
  {department_id: 'dept-product', slug: 'reporting', name: 'Product & Reporting', color_token: '#3b82f6', lifecycle: 'ACTIVE'},
  {department_id: 'dept-analytics', slug: 'analytics', name: 'Data & Analytics', color_token: '#ec4899', lifecycle: 'ACTIVE'},
  {department_id: 'dept-finance', slug: 'finance', name: 'Finance', color_token: '#eab308', lifecycle: 'ACTIVE'},
  {department_id: 'dept-sales', slug: 'sales', name: 'Sales & Growth', color_token: '#f97316', lifecycle: 'ACTIVE'},
  {department_id: 'dept-support', slug: 'support', name: 'Customer Support', color_token: '#14b8a6', lifecycle: 'ACTIVE'},
  {department_id: 'dept-security', slug: 'security', name: 'Security & Policy', color_token: '#ef4444', lifecycle: 'ACTIVE'},
  {department_id: 'dept-specialized', slug: 'specialized', name: 'Specialized Labs', color_token: '#8b5cf6', lifecycle: 'ACTIVE'},
];

const PORTALS: SyntheticPortalInfo[] = [
  {portal_id: 'portal-core-0-1', from_floor_id: 'floor-0', to_floor_id: 'floor-1', portal_type: 'ATRIUM_ELEVATOR', lifecycle: 'ACTIVE', layout_revision: 'syn-rev-1'},
  {portal_id: 'portal-core-1-2', from_floor_id: 'floor-1', to_floor_id: 'floor-2', portal_type: 'ATRIUM_ELEVATOR', lifecycle: 'ACTIVE', layout_revision: 'syn-rev-1'},
  {portal_id: 'portal-core-2-3', from_floor_id: 'floor-2', to_floor_id: 'floor-3', portal_type: 'ATRIUM_ELEVATOR', lifecycle: 'PLANNED', layout_revision: 'syn-rev-1'},
];

type FloorBlueprint = {
  floor_id: string;
  floor_index: number;
  name: string;
  lifecycle: 'ACTIVE' | 'PLANNED';
  rooms: SyntheticFloorRoom[];
};

// 4 floors, 19 rooms total: 15 ACTIVE, 1 RESERVED, 3 PLANNED (matches verified Atelier sample metrics)
const FLOOR_BLUEPRINTS: FloorBlueprint[] = [
  {
    floor_id: 'floor-0',
    floor_index: 0,
    name: 'Kat 0 · Merkezi Atrium & Çekirdek',
    lifecycle: 'ACTIVE',
    rooms: [
      {room_id: 'room-ceo-hub', floor_id: 'floor-0', name: 'CEO & Orchestrator Köprüsü', room_type: 'CONTROL_HUB', department_slug: 'orchestration', x: 4, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
      {room_id: 'room-research', floor_id: 'floor-0', name: 'Research Cam Stüdyo', room_type: 'DEPARTMENT', department_slug: 'research', x: 0, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
      {room_id: 'room-engineering', floor_id: 'floor-0', name: 'Engineering Laboratuvarı', room_type: 'DEPARTMENT', department_slug: 'engineering', x: 8, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
      {room_id: 'room-qa', floor_id: 'floor-0', name: 'Testing & QA Odası', room_type: 'DEPARTMENT', department_slug: 'qa', x: 0, y: 5, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
      {room_id: 'room-briefing-0', floor_id: 'floor-0', name: 'Ortak Proje & Kurul Odası', room_type: 'BRIEFING', department_slug: 'reporting', x: 4, y: 5, w: 4, h: 3, capacity: 6, lifecycle: 'ACTIVE'},
      {room_id: 'room-security', floor_id: 'floor-0', name: 'Security & Policy Odası', room_type: 'DEPARTMENT', department_slug: 'security', x: 8, y: 5, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
    ],
  },
  {
    floor_id: 'floor-1',
    floor_index: 1,
    name: 'Kat 1 · Ürün & Büyüme Kanadı',
    lifecycle: 'ACTIVE',
    rooms: [
      {room_id: 'room-product', floor_id: 'floor-1', name: 'Product & Design', room_type: 'DEPARTMENT', department_slug: 'reporting', x: 0, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
      {room_id: 'room-analytics', floor_id: 'floor-1', name: 'Data & Analytics', room_type: 'DEPARTMENT', department_slug: 'analytics', x: 4, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
      {room_id: 'room-sales', floor_id: 'floor-1', name: 'Sales & Growth', room_type: 'DEPARTMENT', department_slug: 'sales', x: 8, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
      {room_id: 'room-support', floor_id: 'floor-1', name: 'Customer Support', room_type: 'DEPARTMENT', department_slug: 'support', x: 0, y: 5, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
      {room_id: 'room-briefing-1', floor_id: 'floor-1', name: 'Lansman & Müşteri Odası', room_type: 'BRIEFING', department_slug: 'sales', x: 4, y: 5, w: 4, h: 3, capacity: 6, lifecycle: 'ACTIVE'},
      {room_id: 'room-reserved-1', floor_id: 'floor-1', name: 'Rezerve Genişleme Alanı', room_type: 'DEPARTMENT', department_slug: 'specialized', x: 8, y: 5, w: 4, h: 3, capacity: 4, lifecycle: 'RESERVED'},
    ],
  },
  {
    floor_id: 'floor-2',
    floor_index: 2,
    name: 'Kat 2 · Finans, Uyum & Uzmanlık',
    lifecycle: 'ACTIVE',
    rooms: [
      {room_id: 'room-finance', floor_id: 'floor-2', name: 'Finance & Hazine', room_type: 'DEPARTMENT', department_slug: 'finance', x: 0, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
      {room_id: 'room-specialized', floor_id: 'floor-2', name: 'Specialized AI Labs', room_type: 'DEPARTMENT', department_slug: 'specialized', x: 4, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
      {room_id: 'room-exec-brief', floor_id: 'floor-2', name: 'Yönetici Brifing Salonu', room_type: 'BRIEFING', department_slug: 'orchestration', x: 8, y: 0, w: 4, h: 3, capacity: 6, lifecycle: 'ACTIVE'},
      {room_id: 'room-compliance', floor_id: 'floor-2', name: 'Denetim & Uyum Odası', room_type: 'DEPARTMENT', department_slug: 'security', x: 0, y: 5, w: 6, h: 3, capacity: 4, lifecycle: 'ACTIVE'},
    ],
  },
  {
    floor_id: 'floor-3',
    floor_index: 3,
    name: 'Kat 3 · Planlanan Genişleme Katı',
    lifecycle: 'PLANNED',
    rooms: [
      {room_id: 'room-planned-a', floor_id: 'floor-3', name: 'Planlanan Ar-Ge Modülü A', room_type: 'DEPARTMENT', department_slug: 'research', x: 0, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'PLANNED'},
      {room_id: 'room-planned-b', floor_id: 'floor-3', name: 'Planlanan Ar-Ge Modülü B', room_type: 'DEPARTMENT', department_slug: 'engineering', x: 4, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'PLANNED'},
      {room_id: 'room-planned-c', floor_id: 'floor-3', name: 'Planlanan Simülasyon Odası', room_type: 'BRIEFING', department_slug: 'specialized', x: 8, y: 0, w: 4, h: 3, capacity: 4, lifecycle: 'PLANNED'},
    ],
  },
];

function buildStationsForRooms(rooms: SyntheticFloorRoom[]): SyntheticFloorStation[] {
  const stations: SyntheticFloorStation[] = [];
  for (const rm of rooms) {
    if (rm.lifecycle !== 'ACTIVE') continue;
    const cols = Math.max(1, Math.min(2, rm.w - 1));
    const rows = Math.max(1, Math.min(2, rm.h - 1));
    let idx = 0;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        idx += 1;
        stations.push({
          station_id: `st-${rm.room_id}-${idx}`,
          floor_id: rm.floor_id,
          room_id: rm.room_id,
          anchor_x: rm.x + 0.75 + c * 1.65,
          anchor_y: rm.y + 0.9 + r * 1.15,
          station_type: rm.room_type === 'BRIEFING' ? 'MEETING_SEAT' : 'WORKSTATION',
          capacity: 1,
        });
      }
    }
  }
  return stations;
}

const BASELINE_AGENT_SPECS: Array<{
  id: string;
  name: string;
  role: string;
  deptSlug: string;
  floorId: string;
  roomId: string;
}> = [
  {id: 'syn-ag-001', name: 'Atrium Orchestrator', role: 'orchestrator', deptSlug: 'orchestration', floorId: 'floor-0', roomId: 'room-ceo-hub'},
  {id: 'syn-ag-002', name: 'Baş Araştırmacı', role: 'researcher', deptSlug: 'research', floorId: 'floor-0', roomId: 'room-research'},
  {id: 'syn-ag-003', name: 'Sistem Mühendisi', role: 'engineer', deptSlug: 'engineering', floorId: 'floor-0', roomId: 'room-engineering'},
  {id: 'syn-ag-004', name: 'QA Doğrulayıcı', role: 'qa', deptSlug: 'qa', floorId: 'floor-0', roomId: 'room-qa'},
  {id: 'syn-ag-005', name: 'Ürün Stratejisti', role: 'product', deptSlug: 'reporting', floorId: 'floor-1', roomId: 'room-product'},
  {id: 'syn-ag-006', name: 'Veri Analisti', role: 'analyst', deptSlug: 'analytics', floorId: 'floor-1', roomId: 'room-analytics'},
  {id: 'syn-ag-007', name: 'Finans Kontrolörü', role: 'finance', deptSlug: 'finance', floorId: 'floor-2', roomId: 'room-finance'},
  {id: 'syn-ag-008', name: 'Güvenlik Denetçisi', role: 'security', deptSlug: 'security', floorId: 'floor-2', roomId: 'room-compliance'},
];

const SCALE_STATES: AtriumAgentOperationalState[] = [
  'IDLE',
  'RUNNING',
  'HANDOFF',
  'MEETING',
  'APPROVAL_PENDING',
  'ERROR',
];

function deptBySlug(slug: string): SyntheticDepartment {
  return DEPARTMENTS.find(d => d.slug === slug) ?? DEPARTMENTS[0];
}

function deepFreeze<T>(obj: T): T {
  if (obj && typeof obj === 'object' && !Object.isFrozen(obj)) {
    Object.freeze(obj);
    for (const val of Object.values(obj as Record<string, unknown>)) {
      deepFreeze(val);
    }
  }
  return obj;
}

export function createSyntheticAtriumDataset(scenario: SyntheticScenarioId = 'baseline_8'): SyntheticAtriumDataset {
  const stationsByFloor: Record<string, SyntheticFloorStation[]> = {};
  const agentsByFloor: Record<string, SyntheticFloorAgent[]> = {
    'floor-0': [],
    'floor-1': [],
    'floor-2': [],
    'floor-3': [],
  };

  for (const bp of FLOOR_BLUEPRINTS) {
    stationsByFloor[bp.floor_id] = buildStationsForRooms(bp.rooms);
  }

  if (scenario === 'baseline_8') {
    for (const spec of BASELINE_AGENT_SPECS) {
      const dept = deptBySlug(spec.deptSlug);
      const st = stationsByFloor[spec.floorId].find(s => s.room_id === spec.roomId);
      if (!st) continue;
      agentsByFloor[spec.floorId].push({
        agent_instance_id: spec.id,
        display_name: spec.name,
        role: spec.role,
        department_id: dept.department_id,
        department_name: dept.name,
        department_color: dept.color_token,
        floor_id: spec.floorId,
        room_id: spec.roomId,
        station_id: st.station_id,
        anchor_x: st.anchor_x,
        anchor_y: st.anchor_y,
        operational_state: 'IDLE',
        last_workitem_id: null,
        last_tokens: 0,
        last_latency_ms: 0,
        is_real_local_model: null,
        allowed_skills: ['read_only_preview'],
        capabilities: ['synthetic_fixture'],
      });
    }
  } else {
    // 267 synthetic agents strictly placed ONLY inside ACTIVE rooms across ACTIVE floors (0 in RESERVED/PLANNED)
    const activeRooms = FLOOR_BLUEPRINTS.filter(f => f.lifecycle === 'ACTIVE').flatMap(f =>
      f.rooms.filter(r => r.lifecycle === 'ACTIVE')
    );
    for (let i = 0; i < 267; i++) {
      const rm = activeRooms[i % activeRooms.length];
      const dept = deptBySlug(rm.department_slug);
      const roomStations = stationsByFloor[rm.floor_id].filter(s => s.room_id === rm.room_id);
      const st = roomStations[i % Math.max(1, roomStations.length)];
      const slot = Math.floor(i / activeRooms.length);
      const col = slot % 4;
      const row = Math.floor(slot / 4);
      // Deterministic grid offset inside room bounds (never overlaps passive rooms)
      const anchorX = Math.min(rm.x + rm.w - 0.35, rm.x + 0.45 + col * 0.85);
      const anchorY = Math.min(rm.y + rm.h - 0.35, rm.y + 0.65 + (row % 3) * 0.68);
      const state: AtriumAgentOperationalState =
        i < 134
          ? 'IDLE'
          : i < 182
            ? 'RUNNING'
            : i < 246
              ? 'HANDOFF'
              : i < 262
                ? 'MEETING'
                : i < 265
                  ? 'APPROVAL_PENDING'
                  : 'ERROR';
      const idStr = String(i + 1).padStart(3, '0');
      agentsByFloor[rm.floor_id].push({
        agent_instance_id: `syn-ag-${idStr}`,
        display_name: `${dept.name} #${idStr}`,
        role: rm.department_slug,
        department_id: dept.department_id,
        department_name: dept.name,
        department_color: dept.color_token,
        floor_id: rm.floor_id,
        room_id: rm.room_id,
        station_id: st ? st.station_id : `st-${rm.room_id}-overflow`,
        anchor_x: Number(anchorX.toFixed(2)),
        anchor_y: Number(anchorY.toFixed(2)),
        operational_state: state,
        last_workitem_id: state === 'IDLE' ? null : `syn-wi-${idStr}`,
        last_tokens: state === 'IDLE' ? 0 : 120 + (i % 7) * 42,
        last_latency_ms: state === 'IDLE' ? 0 : 180 + (i % 5) * 65,
        is_real_local_model: false,
        allowed_skills: ['read_only_preview', SCALE_STATES[i % SCALE_STATES.length].toLowerCase()],
        capabilities: ['synthetic_scale_267'],
      });
    }
  }

  const snapshots: Record<string, SyntheticFloorSnapshot> = {};
  const floorSummaries: SyntheticFloorSummary[] = [];
  let totalAgents = 0;

  for (const bp of FLOOR_BLUEPRINTS) {
    const floorAgents = agentsByFloor[bp.floor_id];
    totalAgents += floorAgents.length;
    const floorPortals = PORTALS.filter(p => p.from_floor_id === bp.floor_id || p.to_floor_id === bp.floor_id);
    snapshots[bp.floor_id] = {
      world_id: 'world-synthetic-atrium',
      building_id: 'hq-atrium-preview',
      floor: {
        floor_id: bp.floor_id,
        floor_index: bp.floor_index,
        name: bp.name,
        template_id: 'atrium-central-v1',
        lifecycle: bp.lifecycle,
        layout_revision: 'syn-rev-1',
        bounds_width: 12,
        bounds_height: 8,
        portal_anchor: {x: 6, y: 4},
      },
      layout_revision: 'syn-rev-1',
      snapshot_revision: `syn-snap-${scenario}-${bp.floor_id}`,
      last_applied_seq: 0,
      freshness: 'SYNTHETIC_PREVIEW',
      rooms: bp.rooms,
      stations: stationsByFloor[bp.floor_id],
      portals: floorPortals,
      agents: floorAgents,
      is_synthetic: true,
      data_source: 'SYNTHETIC_PREVIEW',
    };

    floorSummaries.push({
      floor_id: bp.floor_id,
      building_id: 'hq-atrium-preview',
      floor_index: bp.floor_index,
      name: bp.name,
      template_id: 'atrium-central-v1',
      lifecycle: bp.lifecycle,
      layout_revision: 'syn-rev-1',
      visibility_scope: 'SYNTHETIC_PREVIEW',
      room_count: bp.rooms.length,
      department_slugs: Array.from(new Set(bp.rooms.map(r => r.department_slug))),
      visible_agent_count: floorAgents.length,
      running_agent_count: floorAgents.filter(a => a.operational_state === 'RUNNING').length,
      completed_agent_count: 0,
    });
  }

  const overview: SyntheticWorldOverview = {
    world_id: 'world-synthetic-atrium',
    building_id: 'hq-atrium-preview',
    building_name: 'AI Company OS · Merkezi Atrium (Sentetik Önizleme)',
    active_revision: 'syn-rev-1',
    asset_bundle_version: 'atrium3d-faz1-preview',
    last_applied_seq: 0,
    floor_count: FLOOR_BLUEPRINTS.length,
    active_floor_count: FLOOR_BLUEPRINTS.filter(f => f.lifecycle === 'ACTIVE').length,
    visible_agent_count: totalAgents,
    departments: DEPARTMENTS,
    floors: floorSummaries,
    portals: PORTALS,
    server_time: 0,
    is_synthetic: true,
    data_source: 'SYNTHETIC_PREVIEW',
  };

  return deepFreeze({
    scenario,
    is_synthetic: true as const,
    data_source: 'SYNTHETIC_PREVIEW' as const,
    overview,
    snapshots,
  });
}
