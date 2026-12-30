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
  assert.match(src, /currentView==='AI Çalışanlar'&&<><AgentCatalog267Panel[^]+?\{showDebug&&<section className="panel"><h2>Çekirdek rol şablonları/);
  assert.doesNotMatch(src, /Canlı PG\/Witness Doğrulaması Bekliyor/);
});

test('Faz 1: ExecutiveSectionOverview removes stale PG pending labels', () => {
  const src = read('features/ceo-dashboard/ExecutiveSectionOverview.tsx');
  assert.doesNotMatch(src, /Canlı PG Bekliyor/);
  assert.doesNotMatch(src, /PG Testi Bekliyor/);
});

test('Faz 2: Dashboard mounts live panels for WorkType, Hedefler, Olaylar, and Projects', () => {
  const src = read('features/ceo-dashboard/Dashboard.tsx');
  assert.match(src, /currentView==='WorkType'&&<WorkTypeRunnerPanel/);
  assert.match(src, /currentView==='Hedefler'&&<CompanyGoalsPanel/);
  assert.match(src, /currentView==='Olaylar'&&<LiveEventsPanel/);
  assert.match(src, /workSection==='projects'&&<><LiveProjectsPanel/);
  assert.match(src, /\{showDebug&&<details className="legacy-drawer"><summary><span>Eski D0 Proje Stüdyosu/);
});

test('Faz 2: WorkTypeRunnerPanel, CompanyGoalsPanel, LiveEventsPanel, and LiveProjectsPanel enforce live endpoints and fail-closed guards', () => {
  const workType = read('features/ceo-dashboard/WorkTypeRunnerPanel.tsx');
  const goals = read('features/ceo-dashboard/CompanyGoalsPanel.tsx');
  const events = read('features/ceo-dashboard/LiveEventsPanel.tsx');
  const projects = read('features/ceo-dashboard/LiveProjectsPanel.tsx');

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

  assert.match(projects, /\/api\/ceo\/directives\?limit=24/);
  assert.match(projects, /\/api\/ceo\/history/);
  assert.match(projects, /\/api\/office\/multi-agent\/runs/);
  assert.match(projects, /\/api\/ceo\/operations\/playbooks/);
});

test('Office layout bounds right sidebar scroll and clarifies 401 login state', () => {
  const office = read('features/office/MultiFloorOfficeCenter.tsx');
  const canvas = read('features/office/atrium3d/AtriumCanvas.tsx');

  assert.match(canvas, /clamp\(580px,\s*74vh,\s*860px\)/);
  assert.match(office, /maxHeight:\s*'clamp\(620px,\s*78vh,\s*920px\)'/);
  assert.match(office, /maxHeight:\s*'clamp\(340px,\s*46vh,\s*520px\)'/);
  assert.match(office, /Canlı ofisi görüntülemek için sağ üstten H01 CEO Girişi yapın/);
});
