const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {spawnSync} = require('node:child_process');

const root = path.resolve(__dirname, '..');

function compileHqMasterPlan() {
  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'atrium3d-hq-'));
  const tscBin = require.resolve('typescript/bin/tsc', {paths: [root]});
  const res = spawnSync(
    process.execPath,
    [
      tscBin,
      '--target',
      'ES2020',
      '--lib',
      'ESNext,DOM',
      '--strict',
      '--module',
      'commonjs',
      '--outDir',
      outDir,
      'features/office/atrium3d/hqMasterPlan.ts',
    ],
    {cwd: root, encoding: 'utf8'}
  );
  if (res.status !== 0) {
    fs.rmSync(outDir, {recursive: true, force: true});
    throw new Error(`tsc failed:\n${res.stdout}\n${res.stderr}`);
  }
  return outDir;
}

const outDir = compileHqMasterPlan();
process.on('exit', () => {
  try {
    fs.rmSync(outDir, {recursive: true, force: true});
  } catch {
    // ignore cleanup errors
  }
});

const hqPath = [
  path.join(outDir, 'hqMasterPlan.js'),
  path.join(outDir, 'atrium3d', 'hqMasterPlan.js'),
  path.join(outDir, 'features', 'office', 'atrium3d', 'hqMasterPlan.js'),
].find(p => fs.existsSync(p));
if (!hqPath) {
  throw new Error(`hqMasterPlan.js not found under ${outDir}`);
}
const hq = require(hqPath);

test('HQ_ZONES_23 defines 23 zones (5 core + 18 departments) totaling 267 catalog roles', () => {
  assert.equal(hq.HQ_ZONES_23.length, 23);
  const byWing = {core: 0, north: 0, west: 0, east: 0, south: 0};
  let totalRoles = 0;
  for (const z of hq.HQ_ZONES_23) {
    byWing[z.wing] += 1;
    totalRoles += z.roleCapacity;
  }
  assert.deepEqual(byWing, {core: 5, north: 5, west: 5, east: 4, south: 4});
  assert.equal(totalRoles, 267);
});

test('resolveHqZoneId fixes all 4 slug mismatches plus QA and CEO aliases', () => {
  assert.equal(hq.resolveHqZoneId('project_management'), 'pm');
  assert.equal(hq.resolveHqZoneId('spatial_computing'), 'spatial');
  assert.equal(hq.resolveHqZoneId('game_development'), 'gamedev');
  assert.equal(hq.resolveHqZoneId('paid_media'), 'paidmedia');
  assert.equal(hq.resolveHqZoneId('qa'), 'testing');
  assert.equal(hq.resolveHqZoneId('testing'), 'testing');
  assert.equal(hq.resolveHqZoneId('orchestration'), 'ceo');
});

test('computeHeatColorBand enforces 0-3 green, 4-8 orange, 9+ red, unknown slate (#35)', () => {
  assert.equal(hq.computeHeatColorBand(0).hex, '#10b981');
  assert.equal(hq.computeHeatColorBand(3).hex, '#10b981');
  assert.equal(hq.computeHeatColorBand(4).hex, '#f59e0b');
  assert.equal(hq.computeHeatColorBand(8).hex, '#f59e0b');
  assert.equal(hq.computeHeatColorBand(9).hex, '#ef4444');
  assert.equal(hq.computeHeatColorBand(null).hex, '#64748b');
  assert.equal(hq.computeHeatColorBand(undefined).hex, '#64748b');
  assert.equal(hq.computeHeatColorBand(Number.NaN).hex, '#64748b');
});

test('isZoneVisibleForWing always preserves core zones and filters other wings', () => {
  assert.equal(hq.isZoneVisibleForWing('ceo', 'north'), true);
  assert.equal(hq.isZoneVisibleForWing('mtg_nw', 'south'), true);
  assert.equal(hq.isZoneVisibleForWing('engineering', 'north'), true);
  assert.equal(hq.isZoneVisibleForWing('engineering', 'south'), false);
  assert.equal(hq.isZoneVisibleForWing('security', 'south'), true);
  assert.equal(hq.isZoneVisibleForWing('security', 'all'), true);
});

test('buildUnifiedHqLayer never fabricates agents in live mode and supports 8/50/267 in preview', () => {
  const liveLayer = hq.buildUnifiedHqLayer(
    [
      {
        floor_id: 'floor-1',
        floor_index: 1,
        name: 'Kat 1',
        lifecycle: 'ACTIVE',
        bounds_width: 12,
        bounds_height: 8,
        portal_anchor: {x: 6, y: 4},
        rooms: [],
        stations: [],
        agents: [
          {
            agent_instance_id: 'live-eng-1',
            display_name: 'Eng Lead',
            role: 'backend_engineer',
            department_name: 'engineering',
            department_color: '#06b6d4',
            floor_id: 'floor-1',
            room_id: 'room-eng',
            station_id: 'st-1',
            anchor_x: 2,
            anchor_y: 2,
            operational_state: 'RUNNING',
          },
          {
            agent_instance_id: 'live-qa-1',
            display_name: 'QA Auditor',
            role: 'qa_verifier',
            department_name: 'qa',
            department_color: '#10b981',
            floor_id: 'floor-1',
            room_id: 'room-qa',
            station_id: 'st-2',
            anchor_x: 4,
            anchor_y: 2,
            operational_state: 'APPROVAL_PENDING',
          },
        ],
      },
    ],
    false,
    267
  );
  assert.equal(liveLayer.rooms.length, 23);
  assert.equal(liveLayer.agents.length, 2);
  assert.equal(liveLayer.agents.find(a => a.agent_instance_id === 'live-eng-1')?.room_id, 'engineering');
  assert.equal(liveLayer.agents.find(a => a.agent_instance_id === 'live-qa-1')?.room_id, 'testing');

  for (const scale of [8, 50, 267]) {
    const previewLayer = hq.buildUnifiedHqLayer([], true, scale);
    assert.equal(previewLayer.rooms.length, 23);
    assert.equal(previewLayer.agents.length, scale);
    assert.equal(new Set(previewLayer.agents.map(a => a.agent_instance_id)).size, scale);
    if (scale >= 19) {
      // Prototype Risk #2: CEO + all 18 department managers must be represented in the first 19 slots
      const first19Rooms = new Set(previewLayer.agents.slice(0, 19).map(a => a.room_id));
      assert.equal(first19Rooms.size, 19);
    }
  }
});

test('HQ_SAMPLE_HANDOFFS_12 is strictly synthetic-only and UI controls + zero-fetch guard hold', () => {
  assert.equal(hq.HQ_SAMPLE_HANDOFFS_12.length, 12);
  assert.equal(hq.HQ_SAMPLE_HANDOFFS_12.every(h => h.isSyntheticSample === true), true);

  const canvasSrc = fs.readFileSync(
    path.join(root, 'features', 'office', 'atrium3d', 'AtriumCanvas.tsx'),
    'utf8'
  );
  const sceneSrc = fs.readFileSync(
    path.join(root, 'features', 'office', 'atrium3d', 'sceneBuilder.ts'),
    'utf8'
  );

  // Zero fetch() in AtriumCanvas.tsx (preview read-only isolation preserved)
  assert.equal(/\bfetch\s*\(/.test(canvasSrc), false);

  // Sample handoffs gated by synthetic preview only
  assert.equal(sceneSrc.includes("viewScope === 'hq_unified' && isSyntheticPreview"), true);

  // Required UI controls & cards present in AtriumCanvas.tsx
  for (const testId of [
    'atrium-scope-hq-btn',
    'atrium-fullscreen-btn',
    'atrium-zoom-company-btn',
    'atrium-zoom-dept-btn',
    'atrium-zoom-desk-btn',
    'atrium-jump-pending-btn',
    'atrium-jump-error-btn',
    'atrium-layer-agents-btn',
    'atrium-wing-filter-bar',
    'atrium-state-counters',
    'atrium-follow-agent-btn',
    'atrium-3d-zone-card',
    'atrium-3d-event-ticker',
  ]) {
    assert.equal(canvasSrc.includes(testId), true, `Missing testid: ${testId}`);
  }

  // HUD anti-overlap guard: event ticker shifts right when an agent card is open
  assert.equal(canvasSrc.includes("left: selectedAgentId ? '280px' : '12px'"), true);
});

test('resolveHqZoneId maps all 18 Turkish department names to their 18 distinct HQ zones (zero fallback to ceo)', () => {
  const cases = [
    ['Mühendislik & Sistem', 'engineering'],
    ['Pazarlama & Büyüme', 'marketing'],
    ['Özel Uzmanlık & Orkestrasyon', 'specialized'],
    ['Ürün Yönetimi', 'product'],
    ['Proje Yönetimi', 'pm'],
    ['Araştırma & Analiz', 'research'],
    ['Kalite, Test & Doğrulama', 'testing'],
    ['Tasarım & Deneyim', 'design'],
    ['Güvenlik & Yönetişim', 'security'],
    ['Satış & Gelir Operasyonları', 'sales'],
    ['Akademik & Bilimsel Araştırma', 'academic'],
    ['Ücretli Medya & Performans', 'paidmedia'],
    ['Müşteri Destek & Başarı', 'support'],
    ['Finans, Bütçe & Faturalama', 'finance'],
    ['Oyun & Etkileşimli Sahne', 'gamedev'],
    ['Sağlık Teknolojileri & Klinik', 'healthcare'],
    ['Mekânsal Bilişim & XR', 'spatial'],
    ['Coğrafi Bilgi Sistemleri (GIS)', 'gis'],
  ];
  const resolved = new Set();
  for (const [trName, expected] of cases) {
    const got = hq.resolveHqZoneId(trName);
    assert.equal(got, expected, `Expected "${trName}" -> "${expected}", got "${got}"`);
    resolved.add(got);
  }
  assert.equal(resolved.size, 18);
});
