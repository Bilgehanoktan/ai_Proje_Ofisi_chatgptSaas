const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const React = require('react');
const {renderToStaticMarkup: render} = require('react-dom/server');
const ui = path.join(__dirname,'../features/ceo-dashboard');
const source = fs.readFileSync(path.join(ui,'TeamCoordination.tsx'),'utf8');
const api = {};
const js = ts.transpileModule(source, {compilerOptions: {
  target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX
}}).outputText;
new Function('exports', 'require', js)(api, id => id.endsWith('.css') ? {default:{}} : require(id));
const {RoutingControls, CoordinationTrail, defaultRoute} = api;
const choices = ['LEAD','SPECIALIST'].map(tier => ({catalog_id:tier, tier, department_slug:'engineering',
  display_name:'Yetkili '+tier, department_name:'Mühendislik'}));
const props = {choices, value:defaultRoute, disabled:false, onChange() {}};
const plan = {
  classification:{operations:['ARCHITECT_ONLY'], approval_flags:['A3_EXTERNAL_PUBLISH'], independent_reviews:['security']},
  routing:defaultRoute, execution_holds:[],
  coordination:[
    {task_id:'t1', label:'Karşı görüş', verb:'CHALLENGE', actor:'Deniz', department:'Tasarım', depends_on:[]},
    {task_id:'t2', label:'Yanıt', verb:'DISCUSS', actor:'Derya', department:'Ürün', depends_on:['t1']}
  ]
};
test('Four modes and bounded collaboration types render with automatic routing selected', () => {
  const page = render(React.createElement(RoutingControls,props));
  for (const label of ['Otomatik yönetim','CEO yönetiminde proje','Departmana görev ver',
    'Doğrudan uzman görevi','Tartışma ve karar','Sıralı iş devri']) assert.ok(page.includes(label));
  assert.equal(page.match(/value="auto" selected/g).length,2);
  assert.doesNotMatch(page,/Yetkili uzman/);
});
test('Changing mode clears old targets and only eligible specialists appear', () => {
  let next;
  const fieldset = RoutingControls({...props, value:{...defaultRoute,mode:'department',target:'engineering'},
    onChange(v){next=v;}});
  fieldset.props.children[1].props.children[1].props.onChange({target:{value:'specialist'}});
  assert.deepEqual(next,{...defaultRoute,mode:'specialist'});
  const page = render(React.createElement(RoutingControls,{...props, value:next, disabled:true}));
  assert.match(page,/fieldset[^>]*disabled/);
  assert.match(page,/Yetkili SPECIALIST/);
  assert.doesNotMatch(page,/Yetkili LEAD/);
});
test('A plan cannot present completed work or grant permission', () => {
  const html = render(React.createElement(CoordinationTrail,{plan:{...plan,execution_holds:['TEAM_NOT_ADMITTED']}}));
  assert.match(html,/Planlanan görev akışı/);
  assert.match(html,/Yalnızca mimari/);
  assert.match(html,/Dış yayın için ayrıca onay/);
  assert.match(html,/role="alert"/);
  assert.doesNotMatch(html,/<details|Sentetik test/);
  assert.equal(render(React.createElement(CoordinationTrail,{plan:null})), '');
});
test('Execution links each answer to its actual task id and escapes agent text', () => {
  const stages = [{task_id:'t2',display_name:'Uygulayan',is_mock:true,output_text:'<script>demo</script>'}];
  const html = render(React.createElement(CoordinationTrail,{plan,stages}));
  assert.match(html,/Ekip görüşmeleri/);
  assert.match(html,/\[CHALLENGE\]/);
  assert.match(html,/\[DISCUSS\]/);
  assert.match(html,/Girdi · Deniz/);
  assert.match(html,/Sentetik test/);
  assert.match(html,/Çıktı bekleniyor/);
  assert.match(html,/Yanıt<\/b> · Uygulayan/);
  assert.match(html,/&lt;script&gt;demo/);
  assert.doesNotMatch(html,/<script>/);
});
