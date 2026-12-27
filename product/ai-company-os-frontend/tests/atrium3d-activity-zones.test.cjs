const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');

const ROOT = path.resolve(__dirname, '..');

function loadTsModule(relPath) {
  const fullPath = path.join(ROOT, relPath);
  const src = fs.readFileSync(fullPath, 'utf8');
  const transpiled = ts.transpileModule(src, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
    fileName: fullPath,
  });
  const mod = {exports: {}};
  const fn = new Function('require', 'module', 'exports', transpiled.outputText);
  fn(require, mod, mod.exports);
  return mod.exports;
}

test('HQ_ACTIVITY_PAVILIONS defines all 7 living/activity pavilions inside 26x18 bounds', () => {
  const az = loadTsModule('features/office/atrium3d/activityZones.ts');
  assert.equal(az.HQ_ACTIVITY_PAVILIONS.length, 7);
  for (const pav of az.HQ_ACTIVITY_PAVILIONS) {
    assert.ok(pav.x >= 0 && pav.x + pav.w <= 26, `Pavilion ${pav.id} X out of 26 bounds`);
    assert.ok(pav.y >= 0 && pav.y + pav.h <= 18, `Pavilion ${pav.id} Y out of 18 bounds`);
    assert.ok(pav.capacity >= 8, `Pavilion ${pav.id} capacity too low`);
  }
});

test('resolveAgentActivityZone routes each operational state deterministically (RES-01)', () => {
  const az = loadTsModule('features/office/atrium3d/activityZones.ts');
  assert.equal(az.resolveAgentActivityZone({operational_state: 'IDLE'}), 'cafe_lounge');
  assert.equal(az.resolveAgentActivityZone({operational_state: 'COMPLETED'}), 'rag_library');
  assert.equal(az.resolveAgentActivityZone({operational_state: 'APPROVAL_PENDING'}), 'ceo_approval_gate');
  assert.equal(az.resolveAgentActivityZone({operational_state: 'HANDOFF'}), 'war_room');
  assert.equal(az.resolveAgentActivityZone({operational_state: 'ERROR'}), 'diagnostics_bay');
  assert.equal(az.resolveAgentActivityZone({operational_state: 'RUNNING', no_progress: true}), 'diagnostics_bay');
  assert.equal(az.resolveAgentActivityZone({operational_state: 'RUNNING', role: 'engineer'}), 'department_desk');
  assert.equal(
    az.resolveAgentActivityZone({operational_state: 'RUNNING', role: 'playbook_sandbox_runner'}),
    'sandbox_lab'
  );
});

test('assignAgentsToActivityZones overflows cafe_lounge into rag_library and standby_pods at 267 scale', () => {
  const az = loadTsModule('features/office/atrium3d/activityZones.ts');
  const idleAgents = Array.from({length: 50}, (_, i) => ({
    agent_instance_id: `idle-${i}`,
    operational_state: 'IDLE',
  }));
  const summary = az.summarizeActivityZones(idleAgents);
  assert.equal(summary.total, 50);
  assert.equal(summary.cafe_lounge, 16);
  assert.equal(summary.rag_library, 16);
  assert.equal(summary.standby_pods, 18);
});
