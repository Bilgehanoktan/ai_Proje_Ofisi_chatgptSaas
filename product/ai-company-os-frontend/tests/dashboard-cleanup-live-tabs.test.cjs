const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');

function read(relPath) {
  return fs.readFileSync(path.join(ROOT, relPath), 'utf8');
}

test('Faz 1: Dashboard gates legacy D0 studios behind showDebug and promotes OperationsSuitePanel', () => {
  const src = read('features/ceo-dashboard/Dashboard.tsx');

  assert.match(src, /\{showDebug&&<FinanceStudio\/>\}/);
  assert.match(src, /\{!officeOnly&&showDebug&&\['Güvenlik','Raporlar'\]\.includes\(currentView\)&&<SecurityStudio/);
  assert.match(
    src,
    /currentView==='Beceriler'&&<><OperationsSuitePanel initialTab="playbooks"\/>\{showDebug&&<CapabilityReadback\/>\}<\/>/,
  );
  assert.match(src, /workSection==='audit'&&<><ArtifactArchivePanel\/><AgentScorecardPanel\/>\{showDebug&&<details/);
  assert.doesNotMatch(src, /Canlı PG\/Witness Doğrulaması Bekliyor/);
});

test('Faz 1: ExecutiveSectionOverview removes stale PG pending labels', () => {
  const src = read('features/ceo-dashboard/ExecutiveSectionOverview.tsx');
  assert.doesNotMatch(src, /Canlı PG Bekliyor/);
  assert.doesNotMatch(src, /PG Testi Bekliyor/);
});

test('Faz 2: Dashboard mounts live panels for WorkType, Hedefler, and Olaylar', () => {
  const src = read('features/ceo-dashboard/Dashboard.tsx');
  assert.match(src, /currentView==='WorkType'&&<WorkTypeRunnerPanel/);
  assert.match(src, /currentView==='Hedefler'&&<CompanyGoalsPanel/);
  assert.match(src, /currentView==='Olaylar'&&<LiveEventsPanel/);
});

test('Faz 2: WorkTypeRunnerPanel, CompanyGoalsPanel, and LiveEventsPanel enforce live endpoints and fail-closed guards', () => {
  const workType = read('features/ceo-dashboard/WorkTypeRunnerPanel.tsx');
  const goals = read('features/ceo-dashboard/CompanyGoalsPanel.tsx');
  const events = read('features/ceo-dashboard/LiveEventsPanel.tsx');

  assert.match(workType, /\/api\/ceo\/directives\/dispatch/);
  assert.match(workType, /\/api\/ceo\/operations\/playbooks/);
  assert.match(workType, /dry_run:\s*true,\s*auto_execute:\s*false/);
  assert.match(workType, /Dış Gönderim: Kapalı/);

  assert.match(goals, /\/api\/ceo\/summary/);
  assert.match(goals, /\/api\/ceo\/operations\/scorecard/);
  assert.match(goals, /\/api\/ceo\/operations\/readiness/);
  assert.match(goals, /Gerçekleşen Fatura Geliri:\s*<strong>—<\/strong>/);

  assert.match(events, /\/api\/office\/events\?since_seq=0/);
  assert.match(events, /\/api\/office\/multi-agent\/runs/);
  assert.match(events, /\/api\/ceo\/history/);
});
