const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const advisorSrc = fs.readFileSync(
  path.join(root, 'features', 'ceo-dashboard', 'ProactiveAdvisorPanel.tsx'),
  'utf8'
);
const controlsSrc = fs.readFileSync(
  path.join(root, 'features', 'ceo-dashboard', 'OperationalControlsPanel.tsx'),
  'utf8'
);
const dashboardSrc = fs.readFileSync(
  path.join(root, 'features', 'ceo-dashboard', 'Dashboard.tsx'),
  'utf8'
);
const proxySrc = fs.readFileSync(
  path.join(root, 'app', 'api', 'ceo', '[...path]', 'route.ts'),
  'utf8'
);

test('ProactiveAdvisorPanel syncs with /api/ceo/operations/state, keeps H01 gate and live budget meter', () => {
  assert.equal(advisorSrc.includes('/api/ceo/operations/state'), true);
  assert.equal(advisorSrc.includes('proactive-advisor-panel'), true);
  assert.equal(advisorSrc.includes('live-budget-meter-bar'), true);
  assert.equal(advisorSrc.includes('OTOMATİK UYGULAMA KAPALI · H01'), true);
});

test('OperationalControlsPanel syncs with /api/ceo/operations/controls, validates domains and preserves H01 outbound lock', () => {
  assert.equal(controlsSrc.includes('/api/ceo/operations/controls'), true);
  assert.equal(controlsSrc.includes('operational-controls-panel'), true);
  assert.equal(controlsSrc.includes('validateAllowlistDomain'), true);
  assert.equal(controlsSrc.includes('SSRF koruması'), true);
  assert.equal(controlsSrc.includes('DOĞRUDAN GÖNDERİM KAPALI · H01 ZORUNLU'), true);
  assert.equal(controlsSrc.includes('telegram'), true);
  assert.equal(controlsSrc.includes('slack'), true);
  assert.equal(controlsSrc.includes('mobile_push'), true);
});

test('CEO proxy allowlists operations routes and Dashboard renders both panels', () => {
  assert.equal(proxySrc.includes('operations\\/state'), true);
  assert.equal(proxySrc.includes('operations\\/controls'), true);
  assert.equal(dashboardSrc.includes('<ProactiveAdvisorPanel'), true);
  assert.equal(dashboardSrc.includes("currentView==='Tercihler'&&<OperationalControlsPanel/>"), true);
});
