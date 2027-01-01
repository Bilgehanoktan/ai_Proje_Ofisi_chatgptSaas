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
