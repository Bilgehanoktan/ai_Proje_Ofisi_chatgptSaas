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

const VALID_SHA = 'sha256:' + 'a'.repeat(64);

test('Faz 5 agentActionClient fails closed in synthetic preview and enforces H01/operator + SHA-256 digest', () => {
  const {validateAgentActionInput} = loadTsModule('features/office/atrium3d/agentActionClient.ts');

  // 1. Preview mode must NEVER pass validation
  const inPreview = validateAgentActionInput({
    agentInstanceId: 'ag-1',
    action: 'approve',
    actorPrincipalId: 'human-h01-approver',
    evidenceDigest: VALID_SHA,
    reason: 'Preview block test',
    expectedLayoutRevision: 'rev-1',
    isSyntheticPreview: true,
  });
  assert.equal(inPreview.valid, false);
  assert.equal(inPreview.reason, 'SYNTHETIC_PREVIEW_MUTATION_FORBIDDEN');

  // 2. Agent principal denied
  const botTry = validateAgentActionInput({
    agentInstanceId: 'ag-1',
    action: 'approve',
    actorPrincipalId: 'agent-orchestrator',
    evidenceDigest: VALID_SHA,
    reason: 'Bot self-approve',
    expectedLayoutRevision: 'rev-1',
    isSyntheticPreview: false,
  });
  assert.equal(botTry.valid, false);
  assert.equal(botTry.reason, 'HUMAN_PRINCIPAL_REQUIRED_DENY');

  // 3. Operator cannot approve H01 decision
  const opApprove = validateAgentActionInput({
    agentInstanceId: 'ag-1',
    action: 'approve',
    actorPrincipalId: 'human-operator-1',
    evidenceDigest: VALID_SHA,
    reason: 'Operator trying approve',
    expectedLayoutRevision: 'rev-1',
    isSyntheticPreview: false,
  });
  assert.equal(opApprove.valid, false);
  assert.equal(opApprove.reason, 'H01_APPROVER_ROLE_REQUIRED_DENY');

  // 4. Operator CAN retry with valid SHA-256 and reason
  const opRetry = validateAgentActionInput({
    agentInstanceId: 'ag-1',
    action: 'retry',
    actorPrincipalId: 'human-operator-1',
    evidenceDigest: VALID_SHA,
    reason: 'Operator retry after fix',
    expectedLayoutRevision: 'rev-1',
    isSyntheticPreview: false,
  });
  assert.equal(opRetry.valid, true);

  // 5. Malformed SHA-256 digest rejected
  const badSha = validateAgentActionInput({
    agentInstanceId: 'ag-1',
    action: 'approve',
    actorPrincipalId: 'human-h01-approver',
    evidenceDigest: 'md5:1234',
    reason: 'Malformed digest',
    expectedLayoutRevision: 'rev-1',
    isSyntheticPreview: false,
  });
  assert.equal(badSha.valid, false);
  assert.equal(badSha.reason, 'VALID_SHA256_EVIDENCE_DIGEST_REQUIRED');
});

test('Faz 5 officeDataAdapter enables mutations ONLY on LIVE_SNAPSHOT + FRESH', () => {
  const {adaptOfficeSnapshotsToAtrium} = loadTsModule('features/office/atrium3d/officeDataAdapter.ts');
  const freshLive = adaptOfficeSnapshotsToAtrium({
    layers: [],
    isSyntheticPreview: false,
    connectivity: 'FRESH',
    activeRevision: 'rev-5',
    lastAppliedSeq: 12,
  });
  assert.equal(freshLive.mutationCapabilities.canApprove, true);
  assert.equal(freshLive.mutationCapabilities.reason, 'POLICY_GATED_LIVE_ENABLED');
});

test('Faz 5 proxy allowlist permits approve/reject/retry routes', () => {
  const routeSrc = fs.readFileSync(
    path.join(ROOT, 'app/api/office/[...path]/route.ts'),
    'utf8'
  );
  assert.match(routeSrc, /agents\\\/\[a-zA-Z0-9_-\]\+\\\/\(approve\|reject\|retry\)/);
});

test('Faz 5 3D floating card actions are callback-only, LIVE+FRESH gated, and zero-fetch in AtriumCanvas', () => {
  const canvasSrc = fs.readFileSync(
    path.join(ROOT, 'features/office/atrium3d/AtriumCanvas.tsx'),
    'utf8'
  );
  const officeCenterSrc = fs.readFileSync(
    path.join(ROOT, 'features/office/MultiFloorOfficeCenter.tsx'),
    'utf8'
  );

  assert.equal(/\bfetch\s*\(/.test(canvasSrc), false, 'AtriumCanvas must keep zero fetch() calls');
  assert.match(canvasSrc, /atrium-3d-card-faz5-actions/);
  assert.match(canvasSrc, /atrium-3d-card-approve-btn/);
  assert.match(canvasSrc, /atrium-3d-card-reject-btn/);
  assert.match(canvasSrc, /atrium-3d-card-retry-btn/);
  assert.match(canvasSrc, /atrium-3d-card-readonly-badge/);
  assert.match(canvasSrc, /effectiveSource === 'LIVE_SNAPSHOT'/);
  assert.match(canvasSrc, /freshness === 'FRESH'/);
  assert.match(canvasSrc, /mutationCapabilities\?\.canApprove === true/);
  assert.match(officeCenterSrc, /mutationCapabilities=\{atriumSceneModel\.mutationCapabilities\}/);
  assert.match(officeCenterSrc, /onAuthorizedAgentAction=\{/);
});
