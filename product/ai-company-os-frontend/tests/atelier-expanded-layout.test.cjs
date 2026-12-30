const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

const ROOT = path.resolve(__dirname, '..');
const ENGINE_PATH = path.join(ROOT, 'features', 'office', 'office3dEngine.ts');
const ROTUNDA_PATH = path.join(ROOT, 'features', 'office', 'office3dRotunda.ts');
const VIEWPORT_PATH = path.join(ROOT, 'features', 'office', 'Office3DViewport.tsx');

function loadEngineModule() {
  const source = fs.readFileSync(ENGINE_PATH, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
    },
  });
  const mod = {exports: {}};
  const sandbox = {
    module: mod,
    exports: mod.exports,
    require,
    Math,
    Map,
    Set,
    Array,
    Object,
    Number,
    String,
    Boolean,
    console,
  };
  vm.runInNewContext(transpiled.outputText, sandbox, {filename: 'office3dEngine.js'});
  return mod.exports;
}

function loadRotundaModule(engineExports) {
  const source = fs.readFileSync(ROTUNDA_PATH, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
    },
  });
  const mod = {exports: {}};
  const customRequire = (specifier) => {
    if (specifier === './office3dEngine') return engineExports;
    return require(specifier);
  };
  const sandbox = {
    module: mod,
    exports: mod.exports,
    require: customRequire,
    Math,
    Map,
    Set,
    Array,
    Object,
    Number,
    String,
    Boolean,
    console,
  };
  vm.runInNewContext(transpiled.outputText, sandbox, {filename: 'office3dRotunda.js'});
  return mod.exports;
}

function makeFloorLayer(agentCount, roomCount = 4, floorIndex = 1) {
  const rooms = [];
  const cols = roomCount > 4 ? 3 : 2;
  const rows = Math.ceil(roomCount / cols);
  const rw = 12 / cols;
  const rh = 8 / rows;
  const deptCodes = ['engineering', 'ai_research', 'platform', 'data', 'product', 'qa', 'finance', 'sales', 'marketing', 'operations', 'security', 'legal'];
  for (let i = 0; i < roomCount; i += 1) {
    const col = i % cols;
    const row = Math.floor(i / cols);
    const deptCode = deptCodes[(floorIndex * 3 + i) % deptCodes.length];
    rooms.push({
      room_id: `floor_${floorIndex}_room_${i}`,
      name: `Departman ${floorIndex}-${i + 1}`,
      department_code: deptCode,
      x: col * rw,
      y: row * rh,
      w: rw,
      h: rh,
    });
  }
  const agents = [];
  const states = ['RUNNING', 'WAITING', 'HANDOFF', 'MEETING', 'VERIFYING', 'APPROVAL_PENDING', 'ERROR', 'OFFLINE', 'IDLE'];
  for (let i = 0; i < agentCount; i += 1) {
    const room = rooms[i % roomCount];
    agents.push({
      agent_instance_id: `f${floorIndex}_agent_${i}`,
      display_name: `Ajan ${floorIndex}-${i + 1}`,
      role_name: `Rol ${i + 1}`,
      department_code: room.department_code,
      floor_id: `floor_${floorIndex}`,
      room_id: room.room_id,
      anchor_x: room.x + 1,
      anchor_y: room.y + 1,
      visual_state: states[i % states.length],
    });
  }
  return {
    floor_id: `floor_${floorIndex}`,
    floor_index: floorIndex,
    name: `Kat ${floorIndex} · Hub`,
    lifecycle: 'ACTIVE',
    bounds_width: 12,
    bounds_height: 8,
    portal_anchor: {x: 6, y: 4},
    rooms,
    stations: [],
    agents,
  };
}

test('expandAtelierFloorLayer scales floorplate by agent count in auto, expanded, and compact modes', () => {
  const {expandAtelierFloorLayer} = loadEngineModule();
  assert.equal(typeof expandAtelierFloorLayer, 'function');

  const small = expandAtelierFloorLayer(makeFloorLayer(8), 'auto');
  assert.equal(small.expanded, false);
  assert.equal(small.layer.bounds_width, 12);
  assert.equal(small.layer.bounds_height, 8);

  const medium = expandAtelierFloorLayer(makeFloorLayer(40), 'auto');
  assert.equal(medium.expanded, true);
  assert.equal(medium.layer.bounds_width, 20);
  assert.equal(medium.layer.bounds_height, 14);

  const dense = expandAtelierFloorLayer(makeFloorLayer(117), 'auto');
  assert.equal(dense.expanded, true);
  assert.equal(dense.layer.bounds_width, 26);
  assert.equal(dense.layer.bounds_height, 18);

  const forcedExpanded = expandAtelierFloorLayer(makeFloorLayer(6), 'expanded');
  assert.equal(forcedExpanded.expanded, true);
  assert.equal(forcedExpanded.layer.bounds_width, 26);
  assert.equal(forcedExpanded.layer.bounds_height, 18);

  const forcedCompact = expandAtelierFloorLayer(makeFloorLayer(117), 'compact');
  assert.equal(forcedCompact.expanded, false);
  assert.equal(forcedCompact.layer.bounds_width, 12);
  assert.equal(forcedCompact.layer.bounds_height, 8);
});

test('expandAtelierFloorLayer distributes 117 agents inside rooms without coordinate stacking and synthesizes workstations', () => {
  const {expandAtelierFloorLayer} = loadEngineModule();
  const {layer: expanded} = expandAtelierFloorLayer(makeFloorLayer(117, 6), 'auto');

  assert.equal(expanded.agents.length, 117);
  const uniqueCoords = new Set(expanded.agents.map((a) => `${a.anchor_x.toFixed(3)},${a.anchor_y.toFixed(3)}`));
  assert.equal(uniqueCoords.size, 117, 'Every agent should have a distinct grid coordinate');

  for (const agent of expanded.agents) {
    assert.ok(agent.anchor_x >= -1 && agent.anchor_x <= expanded.bounds_width, `agent anchor_x out of bounds: ${agent.anchor_x}`);
    assert.ok(agent.anchor_y >= -1 && agent.anchor_y <= expanded.bounds_height, `agent anchor_y out of bounds: ${agent.anchor_y}`);
  }
  assert.ok(expanded.stations.length > 0 && expanded.stations.length <= 38);
});

test('normalizeCanonicalAgentState maps all 9 canonical states and expired leases accurately', () => {
  const {normalizeCanonicalAgentState} = loadEngineModule();
  assert.equal(typeof normalizeCanonicalAgentState, 'function');

  assert.equal(normalizeCanonicalAgentState('RUNNING'), 'RUNNING');
  assert.equal(normalizeCanonicalAgentState('WORKING'), 'RUNNING');
  assert.equal(normalizeCanonicalAgentState('WAITING'), 'WAITING');
  assert.equal(normalizeCanonicalAgentState('HANDOFF'), 'HANDOFF');
  assert.equal(normalizeCanonicalAgentState('MEETING'), 'MEETING');
  assert.equal(normalizeCanonicalAgentState('VERIFYING'), 'VERIFYING');
  assert.equal(normalizeCanonicalAgentState('QA_REVIEW'), 'VERIFYING');
  assert.equal(normalizeCanonicalAgentState('APPROVAL_PENDING'), 'APPROVAL_PENDING');
  assert.equal(normalizeCanonicalAgentState('ERROR'), 'ERROR');
  assert.equal(normalizeCanonicalAgentState('BLOCKED'), 'ERROR');
  assert.equal(normalizeCanonicalAgentState('OFFLINE'), 'OFFLINE');
  assert.equal(normalizeCanonicalAgentState('IDLE'), 'IDLE');
  assert.equal(normalizeCanonicalAgentState('CATALOG_STANDBY'), 'IDLE');
  assert.equal(normalizeCanonicalAgentState('RUNNING', 'EXPIRED'), 'OFFLINE');
  assert.equal(normalizeCanonicalAgentState('RUNNING', 'LOST'), 'OFFLINE');
});

test('resolveDepartmentInterior maps key department slugs and names to bespoke 3D interiors', () => {
  const engine = loadEngineModule();
  const {resolveDepartmentInterior} = loadRotundaModule(engine);
  assert.equal(typeof resolveDepartmentInterior, 'function');

  assert.equal(resolveDepartmentInterior('engineering', 'Çekirdek Müh.').id, 'p_eng');
  assert.equal(resolveDepartmentInterior('ai_research', 'AI & RAG Lab').id, 'p_ai');
  assert.equal(resolveDepartmentInterior('security', 'Güvenlik (SOC)').id, 'p_sec');
  assert.equal(resolveDepartmentInterior('finance', 'Finans & Bütçe').id, 'p_fin');
  assert.equal(resolveDepartmentInterior('legal', 'Hukuk & Uyum').id, 'p_legal');
  assert.equal(resolveDepartmentInterior('ceo', 'CEO Komuta').id, 'p_ceo');
  assert.equal(resolveDepartmentInterior('hr', 'İnsan & Kültür').id, 'p_hr');
});

test('buildRotundaCampusLayout places 267 agents across 4 floors with valid pod geometry and social lounge relief', () => {
  const engine = loadEngineModule();
  const {buildRotundaCampusLayout} = loadRotundaModule(engine);
  assert.equal(typeof buildRotundaCampusLayout, 'function');

  const layers = [
    makeFloorLayer(40, 4, 0),
    makeFloorLayer(117, 6, 1),
    makeFloorLayer(85, 5, 2),
    makeFloorLayer(25, 2, 3),
  ];
  const {pods, agents} = buildRotundaCampusLayout(layers, true);

  assert.equal(pods.length, 17);
  assert.equal(agents.length, 267);

  for (const pod of pods) {
    assert.ok(Number.isFinite(pod.cx) && Number.isFinite(pod.cy), `invalid pod center for ${pod.room_id}`);
    assert.ok(pod.rx > 0 && pod.ry > 0, `invalid pod radii for ${pod.room_id}`);
    assert.ok(pod.interior && pod.interior.id, `missing interior spec for ${pod.room_id}`);
  }

  const uniqueCoords = new Set(agents.map((a) => `${a.x.toFixed(3)},${a.y.toFixed(3)}`));
  assert.equal(uniqueCoords.size, 267, 'All 267 agents should have distinct Eco-Rotunda coordinates');

  const socialAgents = agents.filter((a) => a.socialZone !== null);
  assert.ok(socialAgents.length > 0, 'Dense pods should spill some agents into social lounges');
});

test('office3dEngine implements Smart Nameplate LOD and live room agent counters', () => {
  const src = fs.readFileSync(ENGINE_PATH, 'utf8');
  assert.match(src, /export type AtelierLabelMode = 'smart' \| 'all' \| 'off';/);
  assert.match(src, /export type AtelierLayoutScale = 'auto' \| 'expanded' \| 'compact';/);
  assert.match(src, /labelMode === 'smart'/);
  assert.match(src, /camera\.zoom >= 1\.65/);
  assert.match(src, /roomAgentCount/);
});

test('Office3DViewport exposes Eco-Rotunda controls alongside preserved Atelier layout and pan controls', () => {
  const src = fs.readFileSync(VIEWPORT_PATH, 'utf8');
  // Preserved legacy controls
  assert.match(src, /data-testid="office-3d-viewport"/);
  assert.match(src, /data-testid="office-3d-single-floor-btn"/);
  assert.match(src, /data-testid="office-3d-tower-btn"/);
  assert.match(src, /data-testid="office-3d-theme-atelier-btn"/);
  assert.match(src, /data-testid="office-3d-theme-cyber-btn"/);
  assert.match(src, /data-testid="office-3d-layout-scale-btn"/);
  assert.match(src, /data-testid="office-3d-label-mode-btn"/);
  assert.match(src, /data-testid="office-3d-orbit-btn"/);
  assert.match(src, /data-testid="office-3d-canvas"/);
  assert.match(src, /clamp\(580px, 74vh, 860px\)/);
  assert.match(src, /panX/);
  assert.match(src, /panY/);
  assert.match(src, /Shift\+Sürükle/);
  // New Eco-Rotunda controls
  assert.match(src, /data-testid="office-3d-view-style-btn"/);
  assert.match(src, /data-testid="office-3d-dome-btn"/);
  assert.match(src, /data-testid="office-3d-huddle-btn"/);
  assert.match(src, /data-testid="office-3d-tour-btn"/);
  assert.match(src, /data-testid="office-3d-density-btn"/);
  assert.match(src, /data-testid="office-3d-time-slider"/);
});
