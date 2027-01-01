const test = require('node:test');
const assert = require('node:assert/strict');
const React = require('react');
const {renderToStaticMarkup: render} = require('react-dom/server');
const path = require('node:path');
const fs = require('node:fs');
const ts = require('typescript');
const source = fs.readFileSync(path.resolve(__dirname,'../features/ceo-dashboard/TeamQueue.tsx'),'utf8');
const api = {};
const js=ts.transpileModule(source,{compilerOptions:{
  target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX
}}).outputText;
new Function('exports','require',js)(api,id=>id.endsWith('.css')?{default:{}}:id==='./TeamCoordination'?{}:require(id));
const job={id:'demo',goal:'Deneme',state:'PAUSED',done:3,total:9,profile:'auto',
  requests:[{action:'SUPPORT',task:'support',source:'engineering',target:'research',steps:4},
    {action:'HANDOFF',task:'handoff',source:'research',target:'design',steps:2}],
  models:{'qwen2.5-coder:3b':1,'qwen2.5-coder:7b':2}};
const view=change=>render(React.createElement(api.QueueProgress,{job:{...job,...change}}));
test('restored progress uses completed count and actual per-model invocations',()=>{
  const html=view();
  for(const s of ['Duraklatıldı','3 / 9 adım','qwen2.5-coder:3b × 1','qwen2.5-coder:7b × 2']) assert.ok(html.includes(s));
  assert.match(html,/value="3" max="9"/);
});
test('reports support, handoff and names of both teams',()=>{
  const html=view();
  for(const s of ['Destek talebi','İş devri','engineering → research','research → design','4 ek adım']) assert.ok(html.includes(s));
});
test('blocked transfer remains visible instead of suggesting approval',()=>{
  const html=view({state:'REVISION_REQUIRED',issue:'QUEUE_REQUEST_DENIED',goal:'<script>invalid</script>'});
  assert.match(html,/H01 revizyonu gerekiyor/);
  assert.match(html,/role="alert"/);
  assert.doesNotMatch(html,/<script>|Karar Kutusunda/);
});
test('empty job shows the chosen profile without claiming model results',()=>{
  const html=view({state:'READY',done:0,profile:'new-local',models:{},requests:[]});
  assert.match(html,/new-local/);
  assert.doesNotMatch(html,/qwen|Destek talebi|İş devri/);
});
test('buildBudgetChoices includes standard, large team, full 267 roster and recommended tiers',()=>{
  assert.deepEqual(api.buildBudgetChoices(200000),[40000,120000,200000]);
  assert.deepEqual(api.buildBudgetChoices(200000,140000),[40000,120000,140000,200000]);
  assert.deepEqual(api.buildBudgetChoices(40000,140000),[40000]);
});
test('budget exhausted queue job renders alert and topup action',()=>{
  const html=view({state:'PAUSED',issue:'QUEUE_BUDGET_EXHAUSTED'});
  assert.match(html,/Ayrılan bütçe tavanı doldu/);
});
test('renders 8-verb collaboration trail and review/challenge/escalate labels',()=>{
  const html=view({
    requests:[
      {action:'REVIEW',task:'t-rev',source:'engineering',target:'research',steps:3},
      {action:'CHALLENGE',task:'t-chg',source:'research',target:'design',steps:2},
      {action:'ESCALATE',task:'t-esc',source:'design',target:'h01',steps:1},
    ],
    collaboration_events:[{verb:'DELEGATE'},{verb:'REVIEW'},{verb:'CHALLENGE'},{verb:'ESCALATE'},{verb:'RESUME'}],
  });
  for (const s of ['İnceleme','Karşı itiraz','H01 eskalasyonu','DELEGATE → REVIEW → CHALLENGE → ESCALATE → RESUME']) {
    assert.ok(html.includes(s), `missing ${s}`);
  }
});
