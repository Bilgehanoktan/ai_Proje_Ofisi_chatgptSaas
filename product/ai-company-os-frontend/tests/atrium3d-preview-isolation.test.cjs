const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {spawnSync} = require('node:child_process');

const root = path.resolve(__dirname, '..');

function compileAtriumModules() {
  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'atrium3d-faz1-'));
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
      'features/office/atrium3d/previewMode.ts',
      'features/office/atrium3d/syntheticFixture.ts',
      'features/office/atrium3d/resourceManager.ts',
    ],
    {cwd: root, encoding: 'utf8'}
  );
  if (res.status !== 0) {
    fs.rmSync(outDir, {recursive: true, force: true});
    throw new Error(`tsc failed:\n${res.stdout}\n${res.stderr}`);
  }
  return outDir;
}

const outDir = compileAtriumModules();
process.on('exit', () => {
  try {
    fs.rmSync(outDir, {recursive: true, force: true});
  } catch {
    // ignore temp cleanup errors
  }
});

const previewMode = require(path.join(outDir, 'previewMode.js'));
const syntheticFixture = require(path.join(outDir, 'syntheticFixture.js'));
const resourceManager = require(path.join(outDir, 'resourceManager.js'));

test('parseOfficePreviewMode recognizes atrium3d and atelier only', () => {
  assert.equal(previewMode.parseOfficePreviewMode('atrium3d'), 'atrium3d');
  assert.equal(previewMode.parseOfficePreviewMode(' ATRIUM3D '), 'atrium3d');
  assert.equal(previewMode.parseOfficePreviewMode(['atelier']), 'atelier');
  assert.equal(previewMode.parseOfficePreviewMode('unknown'), null);
  assert.equal(previewMode.parseOfficePreviewMode(undefined), null);
  assert.equal(previewMode.isSyntheticAtriumPreview('atrium3d'), true);
  assert.equal(previewMode.isSyntheticAtriumPreview('atelier'), false);
  assert.equal(previewMode.OFFICE_PREVIEW_POLICIES.atrium3d.allowLiveApi, false);
  assert.equal(previewMode.OFFICE_PREVIEW_POLICIES.atrium3d.allowMutations, false);
  assert.equal(previewMode.OFFICE_PREVIEW_POLICIES.atrium3d.syntheticData, true);
});

test('baseline_8 synthetic fixture matches 4 floors, 19 rooms, 8 IDLE agents, 0 in passive rooms', () => {
  const ds = syntheticFixture.createSyntheticAtriumDataset('baseline_8');
  assert.equal(ds.is_synthetic, true);
  assert.equal(ds.data_source, 'SYNTHETIC_PREVIEW');
  assert.equal(Object.isFrozen(ds), true);
  assert.equal(ds.overview.floor_count, 4);
  const allRooms = Object.values(ds.snapshots).flatMap(s => s.rooms);
  assert.equal(allRooms.length, 19);
  assert.equal(allRooms.filter(r => r.lifecycle === 'ACTIVE').length, 15);
  assert.equal(allRooms.filter(r => r.lifecycle === 'RESERVED').length, 1);
  assert.equal(allRooms.filter(r => r.lifecycle === 'PLANNED').length, 3);

  const passiveRoomIds = new Set(allRooms.filter(r => r.lifecycle !== 'ACTIVE').map(r => r.room_id));
  const allAgents = Object.values(ds.snapshots).flatMap(s => s.agents);
  assert.equal(allAgents.length, 8);
  assert.equal(allAgents.every(a => a.operational_state === 'IDLE'), true);
  assert.equal(allAgents.some(a => passiveRoomIds.has(a.room_id)), false);
});

test('scale_267 synthetic fixture assigns 267 unique agent_instance_ids with 0 in passive rooms', () => {
  const ds = syntheticFixture.createSyntheticAtriumDataset('scale_267');
  const allRooms = Object.values(ds.snapshots).flatMap(s => s.rooms);
  const passiveRoomIds = new Set(allRooms.filter(r => r.lifecycle !== 'ACTIVE').map(r => r.room_id));
  const allAgents = Object.values(ds.snapshots).flatMap(s => s.agents);
  assert.equal(allAgents.length, 267);
  assert.equal(new Set(allAgents.map(a => a.agent_instance_id)).size, 267);
  assert.equal(allAgents.some(a => passiveRoomIds.has(a.room_id)), false);
});

test('AtriumResourceManager disposes registered resources cleanly', () => {
  const mgr = new resourceManager.AtriumResourceManager();
  let cleaned = 0;
  mgr.registerDisposable(() => {
    cleaned += 1;
  });
  mgr.registerDisposable(() => {
    cleaned += 1;
  });
  assert.equal(mgr.getStats().activeDisposables, 2);
  mgr.disposeAll();
  assert.equal(cleaned, 2);
  assert.equal(mgr.getStats().disposed, true);
  assert.equal(mgr.getStats().activeDisposables, 0);
});

test('source guards enforce zero live API in preview=atrium3d and preserve Atelier 3D & 2D controls', () => {
  const mf = fs.readFileSync(path.join(root, 'features/office/MultiFloorOfficeCenter.tsx'), 'utf8');
  const dash = fs.readFileSync(path.join(root, 'features/ceo-dashboard/Dashboard.tsx'), 'utf8');
  const page = fs.readFileSync(path.join(root, 'app/office/page.tsx'), 'utf8');

  assert.match(page, /parseOfficePreviewMode/);
  assert.match(dash, /isAtriumPreview/);
  assert.match(mf, /data-testid="toggle-3d-office-btn"/);
  assert.match(mf, /data-testid="toggle-atrium-3d-office-btn"/);
  assert.match(mf, /data-testid="toggle-2d-office-btn"/);
  assert.match(mf, /data-testid="atrium-synthetic-banner"/);
  assert.match(mf, /onWebGLFallback/);
  assert.match(mf, /if \(isSyntheticPreview\) return;/);
});
