const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

const ROOT = path.resolve(__dirname, '..');
const PANEL_PATH = path.join(ROOT, 'features', 'ceo-dashboard', 'TechnicalAuditPanel.tsx');
const DASHBOARD_PATH = path.join(ROOT, 'features', 'ceo-dashboard', 'Dashboard.tsx');
const PROXY_PATH = path.join(ROOT, 'app', 'api', 'ceo', '[...path]', 'route.ts');

function loadAuditPanel() {
  const source = fs.readFileSync(PANEL_PATH, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      jsx: ts.JsxEmit.React,
    },
  });
  const mod = {exports: {}};
  const customRequire = (spec) => {
    if (spec === 'react') {
      return {
        useState: (v) => [v, () => {}],
        useEffect: () => {},
        useMemo: (fn) => fn(),
        useCallback: (fn) => fn,
        createElement: () => null,
      };
    }
    if (spec === './DigitalPersonnelDrawer') {
      return {default: () => null};
    }
    return require(spec);
  };
  const sandbox = {
    module: mod,
    exports: mod.exports,
    require: customRequire,
    React: {createElement: () => null},
    Math,
    Map,
    Set,
    Array,
    Object,
    Number,
    String,
    Boolean,
    console,
  };
  vm.runInNewContext(transpiled.outputText, sandbox, {filename: 'TechnicalAuditPanel.js'});
  return mod.exports;
}

test('TechnicalAuditPanel exposes all 5 technical audit tabs and filters OTel spans accurately', () => {
  const {TECHNICAL_AUDIT_TABS, filterAuditSpans} = loadAuditPanel();
  assert.deepEqual(
    Array.from(TECHNICAL_AUDIT_TABS, (t) => t.id),
    ['traces', 'models', 'tools', 'authority', 'errors'],
  );

  const sampleSpans = [
    {
      trace_id: 'tr-001',
      span_id: 'sp-001',
      parent_span_id: 'root-1',
      workitem_id: 'wi-1',
      operation_name: 'agent.stage.research',
      directive_title: 'Rakip analizi',
      wave: 1,
      agent_instance_id: 'A-014',
      display_name: 'Araştırma Uzmanı',
      department_id: 'research',
      department_name: 'Araştırma',
      model_name: 'qwen2.5-coder:7b',
      provider: 'ollama',
      is_real_local_model: true,
      input_tokens: 400,
      output_tokens: 600,
      total_tokens: 1000,
      latency_ms: 820,
      status_code: 'OK',
      tools_invoked: ['web_search', 'rag_query'],
      authority_scope: 'AI_CEO_BOUNDED_H01',
      ai_ceo_managed: true,
    },
    {
      trace_id: 'tr-002',
      span_id: 'sp-002',
      parent_span_id: 'root-2',
      workitem_id: 'wi-2',
      operation_name: 'agent.stage.security',
      directive_title: 'Yetki denetimi',
      wave: 2,
      agent_instance_id: 'A-201',
      display_name: 'SOC Analisti',
      department_id: 'security',
      department_name: 'Güvenlik',
      model_name: 'llama3.1:8b',
      provider: 'ollama',
      is_real_local_model: true,
      input_tokens: 250,
      output_tokens: 150,
      total_tokens: 400,
      latency_ms: 410,
      status_code: 'ERROR',
      tools_invoked: ['policy_audit'],
      authority_scope: 'SECURITY_IV_INDEPENDENT',
      ai_ceo_managed: false,
    },
  ];

  assert.equal(filterAuditSpans(sampleSpans, {statusFilter: 'OK'}).length, 1);
  assert.equal(filterAuditSpans(sampleSpans, {statusFilter: 'ERROR'}).length, 1);
  assert.equal(filterAuditSpans(sampleSpans, {modelFilter: 'qwen'}).length, 1);
  assert.equal(filterAuditSpans(sampleSpans, {query: 'policy_audit'}).length, 1);
  assert.equal(filterAuditSpans(sampleSpans, {query: 'tr-001'}).length, 1);
});

test('Dashboard and CEO API proxy wire TechnicalAuditPanel and /operations/technical-audit', () => {
  const dashSrc = fs.readFileSync(DASHBOARD_PATH, 'utf8');
  const proxySrc = fs.readFileSync(PROXY_PATH, 'utf8');

  assert.match(dashSrc, /import TechnicalAuditPanel from '\.\/TechnicalAuditPanel'/);
  assert.match(dashSrc, /<TechnicalAuditPanel key=\{`ta-ev-\$\{ceoRefresh\}`\}\/>/);
  assert.match(dashSrc, /<TechnicalAuditPanel key=\{`ta-work-\$\{ceoRefresh\}`\}\/>/);
  assert.match(dashSrc, /<TechnicalAuditPanel key=\{`ta-sec-\$\{ceoRefresh\}`\}\/>/);
  assert.match(proxySrc, /\/\^operations\\\/technical-audit\$\//);
});
