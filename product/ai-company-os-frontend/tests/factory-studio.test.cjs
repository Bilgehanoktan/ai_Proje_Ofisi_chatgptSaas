const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const React = require('react');
const {renderToStaticMarkup: render} = require('react-dom/server');

const uiPath = path.join(__dirname, '../features/ceo-dashboard/FactoryStudioPanel.tsx');
const source = fs.readFileSync(uiPath, 'utf8');
const api = {};
const js = ts.transpileModule(source, {
  compilerOptions: {target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX},
}).outputText;
new Function('exports', 'require', js)(api, id => require(id));

test('FactoryDeliveryCard renders metrics, preview link, diff, security, and H01 apply controls', () => {
  const html = render(
    React.createElement(api.FactoryDeliveryCard, {
      run: {
        run_id: 'fac-demo-1',
        goal: '<script>xss</script>Strateji Oyunu',
        project_mode: 'NEW_PROJECT_FACTORY',
        worktype_id: 'GAME_DEV',
        status: 'PENDING_H01',
        preview_url: '/api/ceo/factory/preview/fac-demo-1/index.html',
        departments_count: 4,
        agents_count: 8,
        files: ['index.html', 'game.js', 'tests/game.test.cjs'],
        unified_diff: '--- a/x\n+++ b/x',
        verification_report: {passed: true, passed_checks: 4, total_checks: 4},
        security_report: {verdict: 'PASS', findings: []},
        rollback_plan: {strategy: 'ATOMIC_FILE_BACKUP_AND_RESTORE', apply_target_dir: 'generated_projects/demo', schema_impact: 'NONE'},
        external_publish_requested: true,
      },
      busy: false,
      rationale: 'Onay',
      onRationaleChange() {},
      onAction() {},
    }),
  );
  assert.match(html, /AI CEO Proje Teslimi/);
  assert.match(html, /4 \/ 4/);
  assert.match(html, /Security: <strong>PASS<\/strong>/);
  assert.match(html, /ONAY BEKLİYOR/);
  assert.match(html, /\/api\/ceo\/factory\/preview\/fac-demo-1\/index\.html/);
  assert.match(html, /Onayla ve Uygula/);
  assert.match(html, /&lt;script&gt;xss&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>xss/);
});

test('CEO proxy route allowlists factory runs and preview endpoints', () => {
  const routeSrc = fs.readFileSync(path.join(__dirname, '../app/api/ceo/[...path]/route.ts'), 'utf8');
  assert.match(routeSrc, /factory\\\/runs/);
  assert.match(routeSrc, /\(apply\|rollback\|reject\)/);
});
