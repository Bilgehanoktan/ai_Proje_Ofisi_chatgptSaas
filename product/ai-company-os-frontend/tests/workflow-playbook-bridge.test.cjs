const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

function loadBridge() {
  const filePath = path.join(__dirname, '..', 'features', 'workflow', 'workflowPlaybookBridge.ts');
  const src = fs.readFileSync(filePath, 'utf8');
  const out = ts.transpileModule(src, {
    compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
  }).outputText;
  const mod = {exports: {}};
  vm.runInNewContext(out, {exports: mod.exports, module: mod});
  return mod.exports;
}

test('buildPlaybookPayloadFromDraft maps DAG waves to PlaybookRegistry schema with H01 approval gate', () => {
  const {buildPlaybookPayloadFromDraft} = loadBridge();
  const payload = buildPlaybookPayloadFromDraft({
    title: 'Haftalık Yayın & Kalite Akışı',
    departmentSlug: 'engineering',
    tasks: [
      {id: 'plan', label: 'Talebi ayrıştır', role: 'orchestrator'},
      {id: 'res', label: 'Kaynak incelemesi', role: 'research'},
      {id: 'qa', label: 'Kalite denetimi', role: 'qa'},
      {id: 'rel', label: 'Yayın kapısı', role: 'human-authority'},
    ],
    waves: [['plan'], ['res'], ['qa'], ['rel']],
    baseEdges: [{from: 'plan', to: 'res'}, {from: 'res', to: 'qa'}],
    draftEdges: [{from: 'qa', to: 'rel'}],
  });
  assert.match(payload.playbook_id, /^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$/);
  assert.equal(payload.department_slug, 'engineering');
  assert.equal(payload.steps.length, 4);
  assert.equal(payload.steps[1].kind, 'rag_lookup');
  assert.equal(payload.steps[3].kind, 'h01_approval_gate');
  assert.deepEqual(Array.from(payload.steps[3].config.depends_on), ['qa']);
  const allowedKinds = new Set(['rag_lookup', 'python_calc', 'draft_memo', 'h01_approval_gate']);
  for (const s of payload.steps) {
    assert.match(s.step_id, /^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$/);
    assert.ok(allowedKinds.has(s.kind));
  }
});

test('buildPlaybookPayloadFromDraft appends h01_approval_gate when omitted and caps at 20 steps', () => {
  const {buildPlaybookPayloadFromDraft} = loadBridge();
  const tasks = Array.from({length: 25}, (_, i) => ({id: `t${i + 1}`, label: `Görev ${i + 1}`, role: 'engineer'}));
  const payload = buildPlaybookPayloadFromDraft({
    title: 'Büyük Akış',
    departmentSlug: 'operations',
    tasks,
    waves: [tasks.map(t => t.id)],
    baseEdges: [],
    draftEdges: [],
  });
  assert.equal(payload.steps.length, 20);
  assert.equal(payload.steps[19].kind, 'h01_approval_gate');
});
