const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

const ROOT = path.resolve(__dirname, '..');
const ENGINE_PATH = path.join(ROOT, 'features', 'office', 'office3dEngine.ts');
const DRAWER_PATH = path.join(ROOT, 'features', 'ceo-dashboard', 'DigitalPersonnelDrawer.tsx');
const AOC_PATH = path.join(ROOT, 'features', 'ceo-dashboard', 'AgentOperationsCenter.tsx');
const OFFICE_PATH = path.join(ROOT, 'features', 'office', 'MultiFloorOfficeCenter.tsx');
const DASHBOARD_PATH = path.join(ROOT, 'features', 'ceo-dashboard', 'Dashboard.tsx');

function loadTsModule(filePath, extraRequires = {}) {
  const source = fs.readFileSync(filePath, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      jsx: ts.JsxEmit.React,
    },
  });
  const mod = {exports: {}};
  const customRequire = (spec) => {
    if (extraRequires[spec]) return extraRequires[spec];
    if (spec === 'react') {
      return {
        useState: (v) => [v, () => {}],
        useEffect: () => {},
        useMemo: (fn) => fn(),
        useCallback: (fn) => fn,
        createElement: () => null,
      };
    }
    return require(spec);
  };
  const sandbox = {
    module: mod,
    exports: mod.exports,
    require: customRequire,
    React: {createElement: () => null},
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
  vm.runInNewContext(transpiled.outputText, sandbox, {filename: path.basename(filePath) + '.js'});
  return mod.exports;
}

const engineExports = loadTsModule(ENGINE_PATH);
const drawerExports = loadTsModule(DRAWER_PATH, {
  '../office/office3dEngine': engineExports,
});
const aocExports = loadTsModule(AOC_PATH, {
  '../office/office3dEngine': engineExports,
  './DigitalPersonnelDrawer': drawerExports,
});

test('DigitalPersonnelDrawer exports all 8 required personnel dossier tabs and enforces Security/IV independence', () => {
  const {DOSSIER_TABS, isIndependentOversightDepartment} = drawerExports;
  assert.equal(DOSSIER_TABS.length, 8);
  assert.deepEqual(
    Array.from(DOSSIER_TABS, (t) => t.id),
    ['tasks', 'authority', 'memory', 'models', 'performance', 'errors', 'relations', 'cost'],
  );

  assert.equal(isIndependentOversightDepartment('security', 'Güvenlik (SOC)'), true);
  assert.equal(isIndependentOversightDepartment('iv', 'Bağımsız Doğrulama (IV)'), true);
  assert.equal(isIndependentOversightDepartment('independent_verification', 'IV Gate'), true);
  assert.equal(isIndependentOversightDepartment('engineering', 'Çekirdek Müh.'), false);
  assert.equal(isIndependentOversightDepartment('finance', 'Finans & Bütçe'), false);
});

test('summarizeCanonicalRoster computes 9-state totals, expired lease -> OFFLINE, and Security/IV counts', () => {
  const {summarizeCanonicalRoster} = aocExports;
  const sample = [
    {operational_state: 'RUNNING', department_id: 'engineering', department_name: 'Mühendislik'},
    {operational_state: 'WORKING', department_id: 'research', department_name: 'Araştırma'},
    {operational_state: 'IDLE', department_id: 'finance', department_name: 'Finans'},
    {operational_state: 'WAITING', department_id: 'operations', department_name: 'Operasyon'},
    {operational_state: 'VERIFYING', department_id: 'qa', department_name: 'Kalite'},
    {operational_state: 'HANDOFF', department_id: 'data', department_name: 'Veri'},
    {operational_state: 'MEETING', department_id: 'ceo', department_name: 'Yönetim'},
    {operational_state: 'APPROVAL_PENDING', department_id: 'security', department_name: 'Güvenlik'},
    {operational_state: 'ERROR', department_id: 'iv', department_name: 'Bağımsız Doğrulama (IV)'},
    {operational_state: 'RUNNING', lease_status: 'EXPIRED', department_id: 'sales', department_name: 'Satış'},
  ];

  const summary = summarizeCanonicalRoster(sample, 267);
  assert.equal(summary.targetRoster, 267);
  assert.equal(summary.total, 10);
  assert.equal(summary.running, 2);
  assert.equal(summary.idle, 1);
  assert.equal(summary.waiting, 1);
  assert.equal(summary.verifying, 1);
  assert.equal(summary.handoff, 1);
  assert.equal(summary.meeting, 1);
  assert.equal(summary.blocked, 2);
  assert.equal(summary.offline, 1);
  assert.equal(summary.independentCount, 2);
});

test('filterOperationalAgents filters by canonical state, INTERVENTION, department, and search query', () => {
  const {filterOperationalAgents} = aocExports;
  const agents = [
    {agent_instance_id: 'A-014', display_name: 'Araştırma Uzmanı', role: 'Research', department_id: 'research', department_name: 'Araştırma', operational_state: 'RUNNING', active_model: 'ollama/qwen'},
    {agent_instance_id: 'A-091', display_name: 'Kalite Uzmanı', role: 'QA', department_id: 'qa', department_name: 'Kalite', operational_state: 'VERIFYING'},
    {agent_instance_id: 'A-143', display_name: 'Yazılım Uzmanı', role: 'Eng', department_id: 'engineering', department_name: 'Teknoloji', operational_state: 'APPROVAL_PENDING'},
    {agent_instance_id: 'A-201', display_name: 'SOC Analisti', role: 'Security', department_id: 'security', department_name: 'Güvenlik', operational_state: 'ERROR'},
  ];

  assert.equal(filterOperationalAgents(agents, {stateFilter: 'RUNNING'}).length, 1);
  assert.equal(filterOperationalAgents(agents, {stateFilter: 'INTERVENTION'}).length, 2);
  assert.equal(filterOperationalAgents(agents, {deptFilter: 'Kalite'}).length, 1);
  assert.equal(filterOperationalAgents(agents, {query: 'qwen'}).length, 1);
  assert.equal(filterOperationalAgents(agents, {query: 'A-201'}).length, 1);
});

test('MultiFloorOfficeCenter and Dashboard wire DigitalPersonnelDrawer and AgentOperationsCenter', () => {
  const officeSrc = fs.readFileSync(OFFICE_PATH, 'utf8');
  const dashboardSrc = fs.readFileSync(DASHBOARD_PATH, 'utf8');

  assert.match(officeSrc, /import DigitalPersonnelDrawer from '\.\.\/ceo-dashboard\/DigitalPersonnelDrawer'/);
  assert.match(officeSrc, /data-testid="open-agent-dossier-btn"/);
  assert.match(officeSrc, /<DigitalPersonnelDrawer/);

  assert.match(dashboardSrc, /import AgentOperationsCenter from '\.\/AgentOperationsCenter'/);
  assert.match(dashboardSrc, /<AgentOperationsCenter key=\{`aoc-ops-\$\{ceoRefresh\}`\}\/>/);
  assert.match(dashboardSrc, /<AgentOperationsCenter key=\{`aoc-staff-\$\{ceoRefresh\}`\}\/>/);

  const aocSrc = fs.readFileSync(AOC_PATH, 'utf8');
  assert.match(aocSrc, /\/api\/ceo\/operations\/ai-ceo-monitor/);
  assert.match(aocSrc, /data-testid="aoc-view-monitor-btn"/);
  assert.match(aocSrc, /data-testid="aoc-monitor-view"/);
  assert.match(aocSrc, /new EventSource\('\/api\/office\/stream'\)/);
  assert.match(aocSrc, /data-testid="aoc-sse-status"/);
  assert.match(officeSrc, /new EventSource\('\/api\/office\/stream'\)/);
  assert.match(officeSrc, /canonical_state:/);
});

test('applyOfficeSseEvent updates 9 canonical states, lease expiration -> OFFLINE, and heartbeat live', () => {
  const {applyOfficeSseEvent} = aocExports;
  const base = [
    {
      agent_instance_id: 'A-014',
      display_name: 'Araştırma Uzmanı',
      role: 'Research',
      department_id: 'research',
      department_name: 'Araştırma',
      operational_state: 'IDLE',
      canonical_state: 'IDLE',
      lease_status: 'ACTIVE',
    },
    {
      agent_instance_id: 'A-201',
      display_name: 'SOC Analisti',
      role: 'Security',
      department_id: 'security',
      department_name: 'Güvenlik',
      operational_state: 'RUNNING',
      canonical_state: 'RUNNING',
      lease_status: 'ACTIVE',
    },
  ];

  const afterWorking = applyOfficeSseEvent(
    base,
    {
      seq: 12,
      agents: [
        {
          agent_instance_id: 'A-014',
          operational_state: 'WORKING',
          active_model: 'ollama/qwen3:8b',
          last_heartbeat_at: '2026-12-30T14:00:00Z',
        },
        {
          agent_instance_id: 'A-201',
          operational_state: 'RUNNING',
          lease_status: 'EXPIRED',
        },
        {
          agent_instance_id: 'UNKNOWN-NO-META',
          operational_state: 'RUNNING',
        },
      ],
    },
    '2026-12-30T14:00:00Z',
  );

  assert.equal(afterWorking.length, 2);
  const a014 = afterWorking.find((a) => a.agent_instance_id === 'A-014');
  const a201 = afterWorking.find((a) => a.agent_instance_id === 'A-201');
  assert.equal(a014.canonical_state, 'RUNNING');
  assert.equal(a014.active_model, 'ollama/qwen3:8b');
  assert.equal(a014.last_heartbeat_at, '2026-12-30T14:00:00Z');
  assert.equal(a201.canonical_state, 'OFFLINE');
  assert.equal(a201.lease_status, 'EXPIRED');

  const afterDone = applyOfficeSseEvent(afterWorking, {
    placements: [
      {agent_instance_id: 'A-014', status: 'COMPLETED'},
      {agent_instance_id: 'A-201', status: 'FAILED', lease_status: 'ACTIVE'},
    ],
  });
  assert.equal(afterDone.find((a) => a.agent_instance_id === 'A-014').canonical_state, 'IDLE');
  assert.equal(afterDone.find((a) => a.agent_instance_id === 'A-201').canonical_state, 'ERROR');

  const untouched = applyOfficeSseEvent(afterDone, {seq: 13});
  assert.equal(untouched, afterDone);
});
