const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

const ROOT = path.resolve(__dirname, '..');

function loadTsModule(relPath) {
  const fullPath = path.join(ROOT, relPath);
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
  const sandbox = {
    module: mod,
    exports: mod.exports,
    require,
    console,
    Math,
    Number,
    Map,
    Set,
    Array,
    Object,
  };
  vm.runInNewContext(transpiled.outputText, sandbox, {filename: fullPath});
  return mod.exports;
}

test('AgentRegistry resolves 267 hybrid agents with zero ag-50 -> ag-0 collision', () => {
  const {AgentRegistry} = loadTsModule('features/office/atrium3d/agentRegistry.ts');
  const registry = new AgentRegistry();

  // First 50 agents as detailed meshes
  for (let i = 0; i < 50; i += 1) {
    registry.registerDetailedMesh(`detailed-ag-${i}`, {
      agentInstanceId: `ag-${i}`,
      floorId: 'floor-1',
      roomId: 'room-1',
      stationId: `st-${i}`,
      displayName: `Agent ${i}`,
      role: 'Operator',
      departmentName: 'Engineering',
      operationalState: 'RUNNING',
    });
  }

  // Remaining 217 agents as InstancedMesh batch starting at local instanceId 0
  for (let i = 50; i < 267; i += 1) {
    const localInstanceId = i - 50;
    registry.registerInstancedSlot('batch-body', localInstanceId, {
      agentInstanceId: `ag-${i}`,
      floorId: 'floor-1',
      roomId: 'room-2',
      stationId: `st-${i}`,
      displayName: `Agent ${i}`,
      role: 'Operator',
      departmentName: 'Product',
      operationalState: 'HANDOFF',
    });
  }

  const counts = registry.getCounts();
  assert.equal(counts.total, 267);
  assert.equal(counts.detailed, 50);
  assert.equal(counts.instanced, 217);

  // Clicking instanced local index 0 MUST return ag-50, never ag-0
  const hitInstanced0 = registry.resolveRaycasterHit({
    object: {userData: {atriumInstancedBatchKey: 'batch-body'}},
    instanceId: 0,
  });
  assert.equal(hitInstanced0?.agentInstanceId, 'ag-50');
  assert.equal(hitInstanced0?.mode, 'instanced');

  // Clicking instanced last index 216 MUST return ag-266
  const hitInstancedLast = registry.resolveRaycasterHit({
    object: {userData: {atriumInstancedBatchKey: 'batch-body'}},
    instanceId: 216,
  });
  assert.equal(hitInstancedLast?.agentInstanceId, 'ag-266');

  // Clicking detailed child mesh inside group ag-0 MUST resolve ag-0
  const hitDetailed0 = registry.resolveRaycasterHit({
    object: {
      parent: {userData: {atriumAgentMeshKey: 'detailed-ag-0'}},
    },
  });
  assert.equal(hitDetailed0?.agentInstanceId, 'ag-0');
  assert.equal(hitDetailed0?.mode, 'detailed');
});

test('navigationGraph excludes passive rooms and avoids all 4 atrium planter obstacles', () => {
  const {
    buildFloorNavigationGraph,
    findPathBetweenRooms,
    segmentIntersectsCircle,
    segmentIntersectsRoomInterior,
  } = loadTsModule('features/office/atrium3d/navigationGraph.ts');

  const layer = {
    floor_id: 'floor-1',
    floor_index: 1,
    name: 'Kat 1',
    lifecycle: 'ACTIVE',
    bounds_width: 14,
    bounds_height: 10,
    portal_anchor: {x: 7, y: 1.2},
    rooms: [
      {room_id: 'r-eng', floor_id: 'floor-1', name: 'Engineering', room_type: 'WORK', department_slug: 'eng', x: 0.6, y: 0.6, w: 3.0, h: 2.4, lifecycle: 'ACTIVE'},
      {room_id: 'r-fin', floor_id: 'floor-1', name: 'Finance', room_type: 'WORK', department_slug: 'fin', x: 10.4, y: 6.8, w: 3.0, h: 2.4, lifecycle: 'ACTIVE'},
      {room_id: 'r-res', floor_id: 'floor-1', name: 'Reserved Vault', room_type: 'WORK', department_slug: 'res', x: 10.4, y: 0.6, w: 3.0, h: 2.4, lifecycle: 'RESERVED'},
      {room_id: 'r-pln', floor_id: 'floor-1', name: 'Planned Lab', room_type: 'WORK', department_slug: 'pln', x: 0.6, y: 6.8, w: 3.0, h: 2.4, lifecycle: 'PLANNED'},
    ],
    stations: [],
    agents: [],
  };

  const graph = buildFloorNavigationGraph(layer);
  assert.equal(graph.obstacles.length, 4);
  assert.ok(graph.passiveRoomIds.has('r-res'));
  assert.ok(graph.passiveRoomIds.has('r-pln'));
  assert.equal(graph.roomDoorwayNodeId.has('r-res'), false);
  assert.equal(graph.roomDoorwayNodeId.has('r-pln'), false);

  const pathNodes = findPathBetweenRooms(graph, 'r-eng', 'r-fin');
  assert.ok(pathNodes.length >= 2, 'Expected valid A* path between active rooms');

  // Verify no segment in the path clips any planter or passive room interior
  const passiveRooms = layer.rooms.filter(r => r.lifecycle !== 'ACTIVE');
  for (let i = 0; i < pathNodes.length - 1; i += 1) {
    const a = pathNodes[i];
    const b = pathNodes[i + 1];
    for (const obs of graph.obstacles) {
      assert.equal(
        segmentIntersectsCircle(a, b, obs.cx, obs.cy, obs.radius),
        false,
        `Path segment ${i} clipped planter ${obs.id}`
      );
    }
    for (const pr of passiveRooms) {
      assert.equal(
        segmentIntersectsRoomInterior(a, b, pr, 0.06),
        false,
        `Path segment ${i} entered passive room ${pr.room_id}`
      );
    }
  }

  // Routing to passive room must return empty path
  const passivePath = findPathBetweenRooms(graph, 'r-eng', 'r-res');
  assert.equal(passivePath.length, 0);
});

test('computeRoomSlotCoordinates allocates 40 distinct non-overlapping slots within room bounds', () => {
  const {computeRoomSlotCoordinates} = loadTsModule('features/office/atrium3d/navigationGraph.ts');
  const room = {room_id: 'r-big', x: 2, y: 3, w: 4, h: 3};
  const slots = computeRoomSlotCoordinates(room, 40, []);
  assert.equal(slots.length, 40);

  const seen = new Set();
  for (const pt of slots) {
    assert.ok(pt.x > room.x && pt.x < room.x + room.w);
    assert.ok(pt.y > room.y && pt.y < room.y + room.h);
    const key = `${pt.x},${pt.y}`;
    assert.equal(seen.has(key), false, `Duplicate slot coordinate detected: ${key}`);
    seen.add(key);
  }
});

test('Faz 2 sceneBuilder & AtriumCanvas enforce polygonOffset, Three.js cleanup, WebGL fallback, and zero live API', () => {
  const sceneBuilderSrc = fs.readFileSync(
    path.join(ROOT, 'features/office/atrium3d/sceneBuilder.ts'),
    'utf8'
  );
  const canvasSrc = fs.readFileSync(
    path.join(ROOT, 'features/office/atrium3d/AtriumCanvas.tsx'),
    'utf8'
  );

  assert.match(sceneBuilderSrc, /polygonOffset:\s*true/);
  assert.match(sceneBuilderSrc, /new THREE\.InstancedMesh/);
  assert.match(sceneBuilderSrc, /registerInstancedSlot/);
  assert.match(sceneBuilderSrc, /isPassiveRoomLifecycle/);

  assert.match(canvasSrc, /new THREE\.WebGLRenderer/);
  assert.match(canvasSrc, /webglcontextlost/);
  assert.match(canvasSrc, /onWebGLFallback\('WEBGL_CONTEXT_LOST'\)/);
  assert.match(canvasSrc, /renderer\.dispose\(\)/);
  assert.match(canvasSrc, /resolveRaycasterHit/);
  assert.equal(/\bfetch\s*\(/.test(canvasSrc), false, 'AtriumCanvas must never call fetch()');
});

test('Atrium 3D click-to-walk A* dispatch, passive room guard, and floating agent inspection wiring', () => {
  const sceneBuilderSrc = fs.readFileSync(
    path.join(ROOT, 'features/office/atrium3d/sceneBuilder.ts'),
    'utf8'
  );
  const canvasSrc = fs.readFileSync(
    path.join(ROOT, 'features/office/atrium3d/AtriumCanvas.tsx'),
    'utf8'
  );

  assert.match(sceneBuilderSrc, /dispatchAgentToRoom/);
  assert.match(sceneBuilderSrc, /PASSIVE_ROOM_BLOCKED/);
  assert.match(sceneBuilderSrc, /getAgentWorldPosition/);
  assert.match(sceneBuilderSrc, /routeLineGeo\.dispose\(\)/);

  assert.match(canvasSrc, /atrium-astar-route-status/);
  assert.match(canvasSrc, /atrium-agent-motion-btn/);
  assert.match(canvasSrc, /atrium-3d-agent-card/);
  assert.match(canvasSrc, /atrium-3d-agent-badges/);
  assert.match(canvasSrc, /atrium-flyto-agent-btn/);
  assert.match(canvasSrc, /flyToGoalRef/);
  assert.match(canvasSrc, /projectedLabelsRef/);
  assert.match(sceneBuilderSrc, /rackBodyGeo/);
  assert.match(sceneBuilderSrc, /holoDiscGeo/);
  assert.match(sceneBuilderSrc, /sofaSeatGeo/);
  assert.match(sceneBuilderSrc, /layer-hierarchy/);
  assert.match(canvasSrc, /atrium-layer-hierarchy-btn/);

  const officeCenterSrc = fs.readFileSync(
    path.join(ROOT, 'features/office/MultiFloorOfficeCenter.tsx'),
    'utf8'
  );
  assert.match(officeCenterSrc, /svg-agent-status-/);
  assert.match(officeCenterSrc, /dynamic_delegation/);
});
