const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');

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
  assert.match(hero, /value=\{384\}/);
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

test('Persistent 18-department roster removes one-off hire button and dev office buttons', () => {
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
  assert.doesNotMatch(office, /data-testid="r05-route-button"/);
  assert.match(office, /aios\.office\.renderMode/);
  assert.match(atrium, /aios\.atrium\.prefs/);
  assert.doesNotMatch(atrium, /\bfetch\s*\(/);
});
