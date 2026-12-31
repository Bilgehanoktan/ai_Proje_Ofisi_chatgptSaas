const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');

function loadDispatchOptions() {
  const ts = require('typescript');
  const source = fs.readFileSync(path.join(ROOT, 'features/ceo-dashboard/dispatchOptions.ts'), 'utf8');
  const {outputText} = ts.transpileModule(source, {
    compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020},
  });
  const api = {};
  new Function('exports', outputText)(api);
  return api;
}

test('dispatch and revision offer only legal parallelism and depth under the active policy', () => {
  const {dispatchOptions} = loadDispatchOptions();
  assert.deepEqual(dispatchOptions({max_parallel: 4, max_stage_tokens: 256}), {
    quotas: [1, 2, 3, 4], depths: [96, 192, 256], defaultQuota: 4, defaultDepth: 192,
  });
  assert.deepEqual(dispatchOptions({max_parallel: 2, max_stage_tokens: 64}), {
    quotas: [1, 2], depths: [64], defaultQuota: 2, defaultDepth: 64,
  });
  const wide = dispatchOptions({max_parallel: 16, max_stage_tokens: 512});
  assert.equal(wide.quotas.at(-1), 8);
  assert.equal(wide.depths.at(-1), 256);
  const blocked = dispatchOptions({max_parallel: 0, max_stage_tokens: 15});
  assert.deepEqual(blocked.quotas, []);
  assert.deepEqual(blocked.depths, []);
  assert.equal(dispatchOptions().defaultQuota, 3);
});

test('dispatch explains FastAPI detail and reason codes without reflecting arbitrary details', () => {
  const {directiveError} = loadDispatchOptions();
  assert.match(directiveError(403, {detail: 'COMPANY_LIMIT'}), /paralel ajan/);
  assert.match(directiveError(403, {reason: 'BUDGET_LIMIT'}), /bütçe/);
  assert.match(directiveError(403, {detail: 'COMPANY_DENIED'}), /yetkinizi/);
  assert.doesNotMatch(directiveError(403, {detail: 'internal details'}), /internal/);
});

test('AgentTaskFlowViewer exists with wave grid, portal handoffs, history bar, revision loop, and H01 IV N/A wording', () => {
  const tsx = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/AgentTaskFlowViewer.tsx'),
    'utf8'
  );
  const css = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/AgentTaskFlowViewer.module.css'),
    'utf8'
  );

  assert.match(tsx, /data-testid="agent-task-flow-viewer"/);
  assert.match(tsx, /data-testid="task-flow-waves-grid"/);
  assert.match(tsx, /data-testid="task-flow-portal-handoffs"/);
  assert.match(tsx, /data-testid="task-flow-revise-box"/);
  assert.match(tsx, /data-testid="task-flow-revise-button"/);
  assert.match(tsx, /H01 Onayı \(IV N\/A\)/);
  assert.doesNotMatch(tsx, /IV Verified:/);
  assert.match(css, /\.wavesGrid/);
  assert.match(css, /\.reviseBox/);
});

test('CeoCommandHeroPanel exposes dynamic_delegation, response depth, parallel quota, directives history, and revision handler', () => {
  const hero = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/CeoCommandHeroPanel.tsx'),
    'utf8'
  );
  assert.match(hero, /value="dynamic_delegation"/);
  assert.match(hero, /data-testid="ceo-depth-select"/);
  assert.match(hero, /dispatchOptions\(summary\?\.dispatch_limits\)/);
  assert.match(hero, /depths\.map/);
  assert.match(hero, /quotas\.map/);
  assert.equal(hero.match(/concurrent_run_quota: concurrentQuota/g).length, 2);
  assert.doesNotMatch(hero, /<option value=\{(0|384|12|16)\}>/);
  assert.match(hero, /data-testid="ceo-quota-select"/);
  assert.match(hero, /\/api\/ceo\/directives\?limit=12/);
  assert.match(hero, /\/revise/);
  assert.match(hero, /<AgentTaskFlowViewer/);
  assert.doesNotMatch(hero, /IV Verified:/);
});

test('CEO API proxy allowlists GET directives and POST directives/:id/revise', () => {
  const route = fs.readFileSync(
    path.join(ROOT, 'app/api/ceo/[...path]/route.ts'),
    'utf8'
  );
  assert.match(route, /\/\^directives\$\//);
  assert.match(route, /\/\^directives\\\/\[a-zA-Z0-9_-\]\+\\\/revise\$\//);
  assert.match(route, /rel\.endsWith\('\/revise'\)/);
});

test('Read-only document attachments and 3D live wave highlight are wired without fetch in AtriumCanvas', () => {
  const hero = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/CeoCommandHeroPanel.tsx'),
    'utf8'
  );
  const viewer = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/AgentTaskFlowViewer.tsx'),
    'utf8'
  );
  const canvas = fs.readFileSync(
    path.join(ROOT, 'features/office/atrium3d/AtriumCanvas.tsx'),
    'utf8'
  );
  const center = fs.readFileSync(
    path.join(ROOT, 'features/office/MultiFloorOfficeCenter.tsx'),
    'utf8'
  );

  assert.match(hero, /data-testid="ceo-attachment-input"/);
  assert.match(viewer, /data-testid="task-flow-attachments"/);
  assert.match(canvas, /data-testid="atrium-live-wave-banner"/);
  assert.match(canvas, /activeWaveHighlight/);
  assert.doesNotMatch(canvas, /\bfetch\s*\(/);
  assert.match(center, /activeWaveHighlight=\{/);
});

test('Finance live budget meter, Decision Box one-click revision, and Reports artifact archive are wired', () => {
  const meter = fs.readFileSync(
    path.join(ROOT, 'features/finance/LiveBudgetMeterPanel.tsx'),
    'utf8'
  );
  const archive = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/ArtifactArchivePanel.tsx'),
    'utf8'
  );
  const decisionBox = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/CeoDecisionBoxPanel.tsx'),
    'utf8'
  );
  const dashboard = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/Dashboard.tsx'),
    'utf8'
  );
  const route = fs.readFileSync(
    path.join(ROOT, 'app/api/ceo/[...path]/route.ts'),
    'utf8'
  );

  assert.match(meter, /data-testid="live-budget-meter-panel"/);
  assert.match(meter, /\/api\/ceo\/operations\/state/);
  assert.match(archive, /data-testid="artifact-archive-panel"/);
  assert.match(archive, /\/api\/ceo\/operations\/artifacts/);
  assert.match(decisionBox, /REQUEST_REVISION/);
  assert.match(decisionBox, /\/revise/);
  assert.match(dashboard, /<LiveBudgetMeterPanel\/>/);
  assert.match(dashboard, /<ArtifactArchivePanel\/>/);
  assert.match(dashboard, /<CommsDraftsPanel\/>/);
  assert.match(dashboard, /<AuthorityGuardPanel\/>/);
  assert.match(route, /\/\^operations\\\/artifacts\$\//);
  assert.match(route, /\/\^operations\\\/comms\\\/drafts\$\//);
});

test('CommsDraftsPanel and AuthorityGuardPanel are present with fail-closed labels', () => {
  const comms = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/CommsDraftsPanel.tsx'),
    'utf8'
  );
  const guard = fs.readFileSync(
    path.join(ROOT, 'features/security/AuthorityGuardPanel.tsx'),
    'utf8'
  );
  assert.match(comms, /data-testid="comms-drafts-panel"/);
  assert.match(comms, /\/api\/ceo\/operations\/comms\/drafts/);
  assert.match(guard, /data-testid="authority-guard-panel"/);
  assert.match(guard, /data-testid="research-egress-domains"/);
});

test('Faz 20 Dry-Run simulator and Agent Performance Scorecard are wired in UI and proxy', () => {
  const hero = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/CeoCommandHeroPanel.tsx'),
    'utf8'
  );
  const scorecard = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/AgentScorecardPanel.tsx'),
    'utf8'
  );
  const dashboard = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/Dashboard.tsx'),
    'utf8'
  );
  const route = fs.readFileSync(
    path.join(ROOT, 'app/api/ceo/[...path]/route.ts'),
    'utf8'
  );

  assert.match(hero, /data-testid="ceo-simulate-button"/);
  assert.match(hero, /data-testid="ceo-simulation-preview"/);
  assert.match(hero, /\/api\/ceo\/directives\/simulate/);
  assert.match(scorecard, /data-testid="agent-scorecard-panel"/);
  assert.match(scorecard, /\/api\/ceo\/operations\/scorecard/);
  assert.match(dashboard, /<AgentScorecardPanel\/>/);
  assert.match(route, /directives\\\/simulate/);
  assert.match(route, /operations\\\/scorecard/);
  assert.match(route, /directives\\\/stream/);
  assert.match(route, /operations\\\/artifacts\\\/export/);
});

test('Faz 20 SSE stream, Critic review box, and MD/CSV/PDF export buttons are wired in AgentTaskFlowViewer', () => {
  const viewer = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/AgentTaskFlowViewer.tsx'),
    'utf8'
  );
  assert.match(viewer, /data-testid="live-wave-stream-bar"/);
  assert.match(viewer, /\/api\/ceo\/directives\/stream\?once=true/);
  assert.match(viewer, /data-testid="task-flow-critic-report"/);
  assert.match(viewer, /data-testid="task-flow-export-bar"/);
  assert.match(viewer, /data-testid="export-md-btn"/);
  assert.match(viewer, /data-testid="export-csv-btn"/);
  assert.match(viewer, /data-testid="export-pdf-btn"/);
  assert.match(viewer, /\/api\/ceo\/operations\/artifacts\/export/);
});

test('Persistent 18-department roster removes one-off hire button and preserves authorized office route button', () => {
  const catalog = fs.readFileSync(
    path.join(ROOT, 'features/ceo-dashboard/AgentCatalog267Panel.tsx'),
    'utf8'
  );
  const office = fs.readFileSync(
    path.join(ROOT, 'features/office/MultiFloorOfficeCenter.tsx'),
    'utf8'
  );
  const atrium = fs.readFileSync(
    path.join(ROOT, 'features/office/atrium3d/AtriumCanvas.tsx'),
    'utf8'
  );
  assert.doesNotMatch(catalog, /data-testid="hire-18-leads-button"/);
  assert.match(catalog, /data-testid="catalog-persistent-roster-pill"/);
  assert.match(office, /data-testid="r05-route-button"/);
  assert.match(office, /aios\.office\.renderMode/);
  assert.match(atrium, /aios\.atrium\.prefs/);
  assert.doesNotMatch(atrium, /\bfetch\s*\(/);
});

test('Audit P0/P1/P2 fixes: auth-gated UI controls, epoch events, filtered project selection, and HQ wave limits', () => {
  const controls = fs.readFileSync(path.join(ROOT, 'features/ceo-dashboard/OperationalControlsPanel.tsx'), 'utf8');
  const worktype = fs.readFileSync(path.join(ROOT, 'features/ceo-dashboard/WorkTypeRunnerPanel.tsx'), 'utf8');
  const suite = fs.readFileSync(path.join(ROOT, 'features/ceo-dashboard/OperationsSuitePanel.tsx'), 'utf8');
  const events = fs.readFileSync(path.join(ROOT, 'features/ceo-dashboard/LiveEventsPanel.tsx'), 'utf8');
  const projects = fs.readFileSync(path.join(ROOT, 'features/ceo-dashboard/LiveProjectsPanel.tsx'), 'utf8');
  const hqDock = fs.readFileSync(path.join(ROOT, 'features/office/hq/HqOperationsDock.tsx'), 'utf8');
  const viewer = fs.readFileSync(path.join(ROOT, 'features/ceo-dashboard/AgentTaskFlowViewer.tsx'), 'utf8');

  // P0-2: controls disabled until authenticated session loads
  assert.match(controls, /const \[authorized, setAuthorized\] = useState\(false\)/);
  assert.match(controls, /disabled=\{!authorized\}/);
  assert.match(worktype, /const \[authorized, setAuthorized\] = useState\(false\)/);
  assert.match(worktype, /disabled=\{!authorized \|\| running/);
  assert.match(suite, /const \[authorized, setAuthorized\] = useState\(false\)/);
  assert.match(suite, /disabled=\{!authorized\}/);

  // P1 Events: reads completed_directives and normalizes numeric epoch timestamps
  assert.match(events, /completed_directives/);
  assert.match(events, /created_at_epoch/);
  assert.match(events, /completed_at_epoch/);
  assert.match(events, /data-testid="live-events-count-pill"/);

  // P2 Projects: fallback reads completed_directives and selectedDirective derives from filteredDirectives
  assert.match(projects, /h\.completed_directives/);
  assert.match(projects, /if \(filteredDirectives\.length === 0\) return null/);

  // P1 HQ Dock: quota bounded by session dispatch_limits and 202 HOLD handled separately
  assert.match(hqDock, /dispatch_limits\?\.max_parallel/);
  assert.match(hqDock, /max=\{maxParallel\}/);
  assert.match(hqDock, /res\.status === 202 \|\| data\?\.outcome === 'HOLD'/);
  assert.match(hqDock, /data-testid="hq-wave-hold-notice"/);

  // P2 Viewer: explicit SSE snapshot timestamp and refresh action
  assert.match(viewer, /Akışı Yenile/);

  // Faz A: AI CEO autonomy policy, auto-plan, and execute proxy allowlist
  const route = fs.readFileSync(path.join(ROOT, 'app/api/ceo/[...path]/route.ts'), 'utf8');
  assert.match(route, /ai-ceo\\\/policy/);
  assert.match(route, /ai-ceo\\\/\(policy\|plan\|execute\)/);
  assert.match(route, /rel === 'ai-ceo\/execute'/);
});
