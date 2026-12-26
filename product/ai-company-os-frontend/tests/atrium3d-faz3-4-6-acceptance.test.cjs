const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

const ROOT = path.resolve(__dirname, '..');

function loadTsModule(relPath, cache = new Map()) {
  const fullPath = path.resolve(ROOT, relPath);
  if (cache.has(fullPath)) return cache.get(fullPath);

  const source = fs.readFileSync(fullPath, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
    },
    fileName: fullPath,
  });

  const mod = {exports: {}};
  cache.set(fullPath, mod.exports);

  const localRequire = specifier => {
    if (specifier.startsWith('.')) {
      const candidate = path.resolve(path.dirname(fullPath), `${specifier}.ts`);
      if (fs.existsSync(candidate)) {
        return loadTsModule(path.relative(ROOT, candidate), cache);
      }
    }
    return require(specifier);
  };

  const sandbox = {
    module: mod,
    exports: mod.exports,
    require: localRequire,
    console,
    Math,
    Number,
    Map,
    Set,
    Array,
    Object,
  };
  vm.runInNewContext(transpiled.outputText, sandbox, {filename: fullPath});
  cache.set(fullPath, mod.exports);
  return mod.exports;
}

test('Faz 3 layoutSchema computes 4-floor / 19-room / 8-IDLE baseline and 267-agent capacity with 0 passive violations', () => {
  const {createSyntheticAtriumDataset} = loadTsModule('features/office/atrium3d/syntheticFixture.ts');
  const {computeBuildingCapacityReport} = loadTsModule('features/office/atrium3d/layoutSchema.ts');

  const toLayers = dataset =>
    Object.values(dataset.snapshots).map(s => ({
      floor_id: s.floor.floor_id,
      floor_index: s.floor.floor_index,
      name: s.floor.name,
      lifecycle: s.floor.lifecycle,
      bounds_width: s.floor.bounds_width,
      bounds_height: s.floor.bounds_height,
      portal_anchor: s.floor.portal_anchor ?? {x: 6, y: 4},
      rooms: s.rooms,
      stations: s.stations,
      agents: s.agents,
    }));

  const baselineReport = computeBuildingCapacityReport(toLayers(createSyntheticAtriumDataset('baseline_8')));
  assert.equal(baselineReport.totalFloors, 4);
  assert.equal(baselineReport.totalRooms, 19);
  assert.equal(baselineReport.activeRooms, 15);
  assert.equal(baselineReport.passiveRooms, 4);
  assert.equal(baselineReport.totalAgents, 8);
  assert.equal(baselineReport.passiveRoomAgentViolations, 0);

  const scaleReport = computeBuildingCapacityReport(toLayers(createSyntheticAtriumDataset('scale_267')));
  assert.equal(scaleReport.totalAgents, 267);
  assert.equal(scaleReport.passiveRoomAgentViolations, 0);
  assert.ok(scaleReport.departments.length >= 4);
});

test('Faz 4 officeDataAdapter preserves IDLE, strips passive-room agents, and keeps Faz 5 mutations locked', () => {
  const {adaptOfficeSnapshotsToAtrium} = loadTsModule('features/office/atrium3d/officeDataAdapter.ts');

  const layers = [
    {
      floor_id: 'floor-0',
      floor_index: 0,
      name: 'Kat 0',
      lifecycle: 'ACTIVE',
      bounds_width: 12,
      bounds_height: 8,
      portal_anchor: {x: 6, y: 4},
      rooms: [
        {room_id: 'r-active', floor_id: 'floor-0', name: 'Core', room_type: 'WORK', department_slug: 'eng', x: 1, y: 1, w: 3, h: 2, lifecycle: 'ACTIVE'},
        {room_id: 'r-planned', floor_id: 'floor-0', name: 'Future', room_type: 'WORK', department_slug: 'lab', x: 7, y: 1, w: 3, h: 2, lifecycle: 'PLANNED'},
      ],
      stations: [{station_id: 'st-1', floor_id: 'floor-0', room_id: 'r-active', anchor_x: 2, anchor_y: 2, station_type: 'WORKSTATION'}],
      agents: [
        {agent_instance_id: 'ag-idle', display_name: 'Idle Agent', role: 'Ops', department_name: 'Eng', department_color: '#38bdf8', floor_id: 'floor-0', room_id: 'r-active', station_id: 'st-1', anchor_x: 2, anchor_y: 2, operational_state: 'IDLE', last_tokens: 0},
        {agent_instance_id: 'ag-bad-passive', display_name: 'Ghost', role: 'Ops', department_name: 'Lab', department_color: '#f59e0b', floor_id: 'floor-0', room_id: 'r-planned', station_id: 'st-x', anchor_x: 8, anchor_y: 2, operational_state: 'RUNNING', last_tokens: 10},
      ],
    },
  ];

  const liveModel = adaptOfficeSnapshotsToAtrium({
    layers,
    isSyntheticPreview: false,
    connectivity: 'STALE',
    activeRevision: 'rev-42',
    lastAppliedSeq: 99,
  });

  assert.equal(liveModel.dataSource, 'LIVE_SNAPSHOT');
  assert.equal(liveModel.freshness, 'STALE');
  assert.equal(liveModel.activeRevision, 'rev-42');
  assert.equal(liveModel.lastAppliedSeq, 99);
  assert.equal(liveModel.strippedPassiveAgents, 1);
  assert.equal(liveModel.layers[0].agents.length, 1);
  assert.equal(liveModel.layers[0].agents[0].operational_state, 'IDLE');
  assert.equal(liveModel.mutationCapabilities.canApprove, false);
  assert.equal(liveModel.mutationCapabilities.reason, 'STALE_SNAPSHOT_MUTATIONS_LOCKED');

  const previewModel = adaptOfficeSnapshotsToAtrium({
    layers,
    isSyntheticPreview: true,
    connectivity: 'STALE',
  });
  assert.equal(previewModel.dataSource, 'SYNTHETIC_PREVIEW');
  assert.equal(previewModel.freshness, 'FRESH');
  assert.equal(previewModel.mutationCapabilities.reason, 'SYNTHETIC_PREVIEW_READONLY');
});

test('Faz 6 AtriumPerformanceMonitor validates 50+ FPS target and detects monotonic GPU memory leaks', () => {
  const {AtriumPerformanceMonitor} = loadTsModule('features/office/atrium3d/performanceMonitor.ts');
  const mon = new AtriumPerformanceMonitor();

  mon.recordSample({fps: 58, drawCalls: 14, geometries: 22, textures: 6, agentCount: 267, timestampMs: 500});
  mon.recordSample({fps: 60, drawCalls: 14, geometries: 22, textures: 6, agentCount: 267, timestampMs: 1000});
  mon.markViewSwitch(22, 6);
  mon.markViewSwitch(22, 6);
  mon.markViewSwitch(22, 6);

  const healthy = mon.getReport();
  assert.equal(healthy.meetsFpsTarget, true);
  assert.equal(healthy.geometryLeakDetected, false);
  assert.equal(healthy.textureLeakDetected, false);

  // Simulate monotonic leak across repeated view switches
  const leaky = new AtriumPerformanceMonitor();
  leaky.recordSample({fps: 42, drawCalls: 30, geometries: 20, textures: 5, agentCount: 267, timestampMs: 500});
  leaky.markViewSwitch(20, 5);
  leaky.markViewSwitch(28, 7);
  leaky.markViewSwitch(36, 9);
  const bad = leaky.getReport();
  assert.equal(bad.meetsFpsTarget, false);
  assert.equal(bad.geometryLeakDetected, true);
  assert.equal(bad.textureLeakDetected, true);
});

test('Faz 3 & 4 wiring checks: tower_cutaway, elevator shaft, and MultiFloorOfficeCenter adapter', () => {
  const sceneSrc = fs.readFileSync(path.join(ROOT, 'features/office/atrium3d/sceneBuilder.ts'), 'utf8');
  const centerSrc = fs.readFileSync(path.join(ROOT, 'features/office/MultiFloorOfficeCenter.tsx'), 'utf8');

  assert.match(sceneSrc, /tower_cutaway/);
  assert.match(sceneSrc, /FLOOR_VERTICAL_STRIDE/);
  assert.match(sceneSrc, /elevatorCabin/);
  assert.match(centerSrc, /adaptOfficeSnapshotsToAtrium/);
  assert.match(centerSrc, /capacityReport=\{atriumSceneModel\.capacityReport\}/);
});
