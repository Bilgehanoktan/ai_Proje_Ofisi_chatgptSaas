const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../features/office/atrium3d');

function load(name, fetch) {
  const source = fs.readFileSync(path.join(root, name + '.ts'), 'utf8');
  const js = ts.transpileModule(source, {compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
  }}).outputText;
  const exports = {};
  vm.runInNewContext(js, {exports, fetch, require: request => load(request, fetch)});
  return exports;
}

const {HQ_ZONES_23, buildUnifiedHqLayer} = load('hqMasterPlan');
const items = HQ_ZONES_23.flatMap(z => Array.from({length: z.roleCapacity}, (_, i) => ({
  catalog_id: 'cat-' + z.id + '-' + i, department_slug: z.catalogCode,
  department_name: z.name, role: 'SPECIALIST', display_name: z.name + ' ' + i,
  admission_status: 'CATALOG_TEMPLATE', live_agent_instance_id: null,
})));
const active = items.slice(0, 8).map((item, i) => {
  item.admission_status = 'ACTIVE_IN_OFFICE';
  item.live_agent_instance_id = 'assigned-' + i;
  return {
    agent_instance_id: item.live_agent_instance_id, display_name: item.display_name,
    department_name: item.department_name, floor_id: 'floor-0', operational_state: 'IDLE',
  };
});

function pages(calls, mutate = data => data) {
  return async (url, options) => {
    assert.equal(options.method, 'GET');
    const params = new URL(url, 'http://localhost').searchParams;
    const page = Number(params.get('page'));
    calls.push(page);
    return {ok: true, json: async () => mutate({
      page, page_size: 100, total_pages: 3, filtered_total: 267, catalog_total: 267,
      items: items.slice((page - 1) * 100, page * 100),
    })};
  };
}

test('HQ uses three catalog pages and does not add the eight assigned agents a second time', async () => {
  const calls = [];
  const {readOfficeCatalog, withOfficeTemplates, isTemplate} = load('hqRoster', pages(calls));
  const {templates: entries, assignedZones} = await readOfficeCatalog(new AbortController().signal);
  assert.deepEqual(calls, [1, 2, 3]);
  assert.equal(entries.length, 259);
  const floor = {floor_id: 'floor-0', agents: active};
  const hq = buildUnifiedHqLayer([floor], false, undefined, assignedZones);
  assert.equal(assignedZones.size, 8);
  const combined = withOfficeTemplates(hq, entries);
  assert.equal(combined.agents.length, 267);
  assert.equal(new Set(combined.agents.map(a => a.agent_instance_id)).size, 267);
  assert.equal(combined.agents.filter(isTemplate).length, 259);
  assert.equal(hq.agents.length, 8);
  assert.equal(floor.agents.length, 8);
  assert.equal(withOfficeTemplates(floor, entries), floor);
  const positions = new Set();
  for (const agent of combined.agents.filter(isTemplate)) {
    const z = HQ_ZONES_23.find(z => z.id === agent.room_id);
    assert.ok(z && z.wing !== 'core');
    assert.ok(agent.anchor_x > z.x && agent.anchor_x < z.x + z.w);
    assert.ok(agent.anchor_y > z.y && agent.anchor_y < z.y + z.h);
    assert.equal(agent.station_id, '');
    assert.equal(agent.operational_state, 'CATALOG_STANDBY');
    positions.add([agent.anchor_x, agent.anchor_y].join(','));
  }
  assert.equal(positions.size, 259);
  for (const z of HQ_ZONES_23) {
    assert.equal(combined.agents.filter(a => a.room_id === z.id).length, z.roleCapacity, z.name);
  }
});

test('Missing floor permissions cannot be filled by active catalog bindings', async () => {
  const {readOfficeCatalog, withOfficeTemplates} = load('hqRoster', pages([]));
  const {templates: entries, assignedZones} = await readOfficeCatalog(new AbortController().signal);
  const combined = withOfficeTemplates(buildUnifiedHqLayer([{agents: active.slice(0, 4)}], false, undefined, assignedZones), entries);
  assert.equal(combined.agents.length, 263);
  assert.ok(!combined.agents.some(a => a.agent_instance_id === 'assigned-7'));
});

test('Partial pages, conflicting identities and rejected reads never produce a partial roster', async () => {
  for (const fetch of [
    async () => ({ok: false}),
    pages([], p => p.page === 3 ? {...p, items: []} : p),
    pages([], p => p.page === 2 ? {...p, items: items.slice(0, 100)} : p),
    pages([], p => ({...p, items: p.items.map(t => ({...t, admission_status: 'CATALOG_TEMPLATE'}))})),
  ]) {
    await assert.rejects(load('hqRoster', fetch).readOfficeCatalog(new AbortController().signal));
  }
});

test('267 live assigned agents distribute cleanly inside all 18 department zones without stacking', () => {
  const allAssigned = [];
  const zoneMap = new Map();
  let idx = 0;
  for (const z of HQ_ZONES_23.filter(z => z.wing !== 'core')) {
    for (let i = 0; i < z.roleCapacity; i += 1) {
      const id = `agent-live-${++idx}`;
      allAssigned.push({
        agent_instance_id: id,
        display_name: `Live ${z.name} ${i + 1}`,
        role: z.catalogCode,
        department_name: z.name,
        floor_id: 'floor-1',
        room_id: 'room-backend',
        station_id: `st-${id}`,
        anchor_x: 1,
        anchor_y: 1,
        operational_state: 'IDLE',
        last_tokens: 0,
      });
      zoneMap.set(id, z.id);
    }
  }
  const hq = buildUnifiedHqLayer([{agents: allAssigned}], false, undefined, zoneMap);
  assert.equal(hq.agents.length, 267);
  const coords = new Set();
  for (const ag of hq.agents) {
    const z = HQ_ZONES_23.find(z => z.id === ag.room_id);
    assert.ok(z && z.wing !== 'core');
    assert.ok(ag.anchor_x > z.x && ag.anchor_x < z.x + z.w);
    assert.ok(ag.anchor_y > z.y && ag.anchor_y < z.y + z.h);
    coords.add(`${ag.room_id}:${ag.anchor_x},${ag.anchor_y}`);
  }
  assert.equal(coords.size, 267);
  const proxySrc = fs.readFileSync(path.join(__dirname, '..', 'app', 'api', 'ceo', '[...path]', 'route.ts'), 'utf8');
  assert.match(proxySrc, /catalog\\\/hire-all/);
});
