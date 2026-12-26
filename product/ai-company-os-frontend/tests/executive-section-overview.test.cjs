const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const overviewSrc = fs.readFileSync(
  path.join(root, 'features', 'ceo-dashboard', 'ExecutiveSectionOverview.tsx'),
  'utf8'
);
const dashboardSrc = fs.readFileSync(
  path.join(root, 'features', 'ceo-dashboard', 'Dashboard.tsx'),
  'utf8'
);

test('ExecutiveSectionOverview covers all 8 secondary executive views with zero fetch()', () => {
  assert.equal(/\bfetch\s*\(/.test(overviewSrc), false);
  for (const viewName of [
    'Beceriler',
    'WorkType',
    'Hedefler',
    'Güvenlik',
    'SaaS ve Finans',
    'Raporlar',
    'Tercihler',
    'Olaylar',
  ]) {
    assert.equal(overviewSrc.includes(viewName), true, `Missing executive spec: ${viewName}`);
  }
  assert.equal(overviewSrc.includes('H01'), true);
});

test('Dashboard renders ExecutiveSectionOverview and isolates D0 technical panels inside legacy-drawer', () => {
  assert.equal(dashboardSrc.includes("import ExecutiveSectionOverview, {hasExecutiveOverview} from './ExecutiveSectionOverview'"), true);
  assert.equal(dashboardSrc.includes('<ExecutiveSectionOverview view={currentView} onNavigate={navigate}/>'), true);
  assert.equal(dashboardSrc.includes('Teknik D0 Katalog, Projeksiyon &amp; Geliştirme Hatları'), true);
});
