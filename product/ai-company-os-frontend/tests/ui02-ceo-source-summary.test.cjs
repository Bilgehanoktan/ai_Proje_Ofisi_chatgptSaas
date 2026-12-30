'use strict';
const assert=require('node:assert/strict'),test=require('node:test'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),ts=require('typescript');
const dir=path.join(__dirname,'..');
const jsx=(type,props)=>({type,props});
function load(rel,stubs){const file=path.join(dir,rel),s=fs.readFileSync(file,'utf8'),c=ts.transpileModule(s,{fileName:file,compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true},reportDiagnostics:true});assert.equal(c.diagnostics.filter(x=>x.category===ts.DiagnosticCategory.Error).length,0);const mod={exports:{}};vm.runInNewContext(c.outputText,{exports:mod.exports,module:mod,require:p=>{assert.ok(Object.hasOwn(stubs,p),'Unexpected import '+p);return stubs[p]}});return mod.exports;}
const flat=(x,out=[])=>{if(Array.isArray(x))for(const e of x)flat(e,out);else if(x&&typeof x==='object'){out.push(x);flat(x.props?.children,out)}return out};
const nodes=(x,t)=>flat(x).filter(n=>n.type===t),words=x=>Array.isArray(x)?x.map(words).join(' '):x&&typeof x==='object'?words(x.props?.children):typeof x==='string'||typeof x==='number'?String(x):'';
const Metrics=load('design-system/MetricCards.tsx',{'react/jsx-runtime':{jsx,jsxs:jsx}});
const sampleMetrics=[{metric_id:'active_runs',label:'Doğrulanmış aktif işler',value:72},{metric_id:'revenue',label:'Gelir',value:240000},{metric_id:'pending_decisions',label:'Gerçek karar talepleri',value:null}];
test('static KPI values never become verified live numbers',()=>{const before=JSON.stringify(sampleMetrics),x=Metrics.default({metrics:sampleMetrics});assert.equal(nodes(x,'article').length,3);assert.deepEqual(nodes(x,'div').filter(n=>n.props?.className==='value eds-value').map(words),['—','—','—']);assert.doesNotMatch(words(x),/240000|72/);assert.match(words(x),/STATIC_ONLY · HOLD/);assert.equal(JSON.stringify(sampleMetrics),before)});
test('original public metric formatter stays numeric-only and defensive',()=>{assert.equal(Metrics.formatMetric(5),'5');assert.equal(Metrics.formatMetric(NaN),'—');assert.equal(Metrics.formatMetric('99'),'—')});
const actions=[];let shared,planRead,orgRead,security;
const s=(phase,data=null)=>({phase,data});
const useSharedSnapshot=()=>({state:shared,read:()=>actions.push('snapshot-read'),reset:()=>actions.push('snapshot-reset'),planRead,organizationRead:orgRead});
const orgParser=load('features/organization/organizationProjection.ts',{});
const projectionRead=load('features/data/projectionRead.ts',{'../organization/organizationProjection':orgParser,'../mvp/readBoundedD0Json':load('features/mvp/readBoundedD0Json.ts',{})});
const mod=load('features/data/SharedSnapshotPanel.tsx',{'react/jsx-runtime':{jsx,jsxs:jsx},'./SharedSnapshotProvider':{useSharedSnapshot},'next/link':'a','./projectionRead':projectionRead,'../mvp/historicalJoin':load('features/mvp/historicalJoin.ts',{}),'../security/securityModel':{readSecurityView:()=>security}});
const render=(office=false,audit=false)=>mod.default({office,audit});
const plan={scope:{tenant_id:'synthetic-tenant',environment_id:'A0_SAMPLE_ONLY'},revision:'sha256:'+'a'.repeat(64),tasks:[{id:'plan',state:'HOLD',run_id:null},{id:'qa',state:'HOLD',run_id:null}],waves:[['plan'],['qa']]};
const org={positions:[{id:'p1',occupied:true},{id:'p2',occupied:false}],units:[{id:'d1'}]};
function state(share=s('idle'),p=s('idle'),o=s('idle'),sec={ok:true,trust:[{id:'iv',status:'INCONCLUSIVE'},{id:'release',status:'HOLD'}]}){shared=share;planRead={state:p,data:p.data,read:()=>actions.push('plan-read'),reset:()=>actions.push('plan-reset')};orgRead={state:o,data:o.data,read:()=>actions.push('org-read'),reset:()=>actions.push('org-reset')};security=sec;}
function panel(x,name){return nodes(x,'article').find(n=>n.props['aria-label']===name)}
function button(x,name){return nodes(x,'button').find(n=>words(n)===name)}
test('CEO summary renders 4 independent source categories with fail-closed unknowns',()=>{state();const x=render();assert.equal(nodes(x,'section').filter(n=>n.props['aria-label']==='CEO kaynak ve kontrol özeti').length,1);assert.match(words(x),/Proje \/ görev planı.*Gerçek görev yok/);assert.match(words(x),/AI çalışanlar \/ organizasyon.*Aktif ajan bilinmiyor/);assert.match(words(x),/IV:\s*INCONCLUSIVE\s*· Yayın:\s*HOLD/);assert.match(words(x),/Gerçek konum ve aktif workflow —/);assert.ok(nodes(x,'a').some(n=>n.props.href==='/office'))});
test('plan becomes historical template, not completion or active run',()=>{state(s('idle'),s('historical',plan),s('idle'));const x=render();const a=panel(x,'CEO proje planı');assert.match(words(a),/2 referans görev · 2 dalga/);assert.match(words(a),/gerçek tamamlanma bilinmiyor/);assert.doesNotMatch(words(x),/2 canlı|%100/);});
test('ORG positions are historical, not live workforce or verified grant',()=>{state(s('idle'),s('idle'),s('historical',org));let x=render();assert.match(words(panel(x,'CEO organizasyon kaydı')),/2 tarihsel pozisyon/);assert.match(words(x),/gerçek çalışan veya IAM grant değildir/)});
test('timeout/HOLD erases stale plan and ORG data even when stale data object exists',()=>{state(s('hold'),s('hold',plan),s('hold',org));const x=render();assert.doesNotMatch(words(x),/2 referans görev|2 tarihsel pozisyon/);assert.match(words(x),/Gerçek görev yok/);assert.match(words(x),/Aktif ajan bilinmiyor/)});
test('separate read buttons invoke only their own existing read/reset callbacks',()=>{actions.length=0;state();const x=render();button(x,'Plan kaydını oku').props.onClick();button(x,'ORG kaydını oku').props.onClick();button(x,'Snapshot yeniden oku').props.onClick();assert.deepEqual(actions,['plan-read','org-read','snapshot-read']);state(s('historical',{snapshot_seq:1,prefix:{tenant:'t',company:'c',environment:'d',policy_epoch:1,witness_epoch:1,task_id:'task',run_id:'run',state:'HOLD',sample_outstanding_minor:10,currency:'TRY',plan_revision:'x',agent_instance_id:'a'}}),s('historical',plan),s('historical',org));const y=render();button(y,'Planı temizle').props.onClick();button(y,'ORG temizle').props.onClick();button(y,'Ortak geçmişi temizle').props.onClick();assert.deepEqual(actions.slice(3),['plan-reset','org-reset','snapshot-reset'])});
test('loading disables independent read buttons and refuses stale evidence',()=>{state(s('loading'),s('loading',plan),s('loading',org));const x=render();assert.equal(button(x,'Plan kaydını oku').props.disabled,true);assert.equal(button(x,'ORG kaydını oku').props.disabled,true);assert.equal(button(x,'Snapshot yeniden oku').props.disabled,true);assert.doesNotMatch(words(x),/2 referans görev|2 tarihsel pozisyon/)});
test('Office original presentation remains separate from CEO readback and retains shared status',()=>{state();const x=render(true);assert.equal(nodes(x,'section').filter(n=>n.props['aria-label']==='CEO kaynak ve kontrol özeti').length,0);assert.match(words(x),/Aynı uygulama oturumu/);assert.match(words(x),/Canlı SSE/);assert.equal(nodes(x,'a').length,0)});
test('security parser HOLD fails closed and does not show signed acceptance',()=>{state(s('idle'),s('idle'),s('idle'),{ok:false,reason:'SECURITY_SCOPE_HOLD'});const x=render();assert.match(words(x),/IV:\s*HOLD\s*· Yayın:\s*HOLD/);assert.match(words(x),/bağımsız güvenlik kabulü HOLD/);assert.doesNotMatch(words(x),/APPROVED|PASS_ACCEPT/)});
test('no money, dispatch, grant, or real position inferred when unverified',()=>{state();const x=render();assert.match(words(x),/işlem başlatmaz, dispatch veya harcama izni üretmez/);assert.match(words(x),/aynı tenant\/anda olduğuna dair kanıt olmadan eşleştirilmez/)});

// Historical identity comparison is the real product helper, not an authorization stub.
const fixedPlan=require('../fixtures/core.plan.projection.json');
const runtimePrefix={tenant:'synthetic-tenant',company:'synthetic-company',environment:'A0_SAMPLE_ONLY',plan_revision:'sha256:c75ec1070786538f38bdccdcf6a75de62a9e02e9bcb7e4a4bb9df5f7e96638a0',task_id:'a',run_id:'demo-a',freshness:'HISTORICAL_SAMPLE',state:'VERIFYING',policy_epoch:2,witness_epoch:3,sample_outstanding_minor:20,currency:'USD',agent_instance_id:'demo-agent'};
const runtime=(prefix=runtimePrefix)=>s('historical',{snapshot_seq:4,prefix,project_id:null,world_id:null});
function joinText(x){return words(nodes(x,'p').find(n=>n.props['aria-label']==='Plan Runtime bağlama durumu'));}
test('actual pinned plan and historical Runtime revision mismatch is explicit in CEO and Office',()=>{state(runtime(),s('historical',fixedPlan));for(const office of [false,true]){const x=render(office);assert.match(joinText(x),/PLAN_REVISION_MISMATCH\s+· JOIN_HOLD/);assert.doesNotMatch(joinText(x),/JOIN_ALLOWED/);}});
test('expired plan or Runtime evidence removes the comparison reason immediately',()=>{state(runtime(),s('hold',fixedPlan));assert.match(joinText(render()),/SOURCE_UNAVAILABLE\s+· JOIN_HOLD/);state(s('hold',runtime().data),s('historical',fixedPlan));assert.match(joinText(render(true)),/SOURCE_UNAVAILABLE\s+· JOIN_HOLD/);});
test('matching plan task run and scope remain historical only, no live join',()=>{const exact={...fixedPlan,scope:{tenant_id:runtimePrefix.tenant,company_id:runtimePrefix.company,environment_id:runtimePrefix.environment},revision:runtimePrefix.plan_revision,tasks:[{id:runtimePrefix.task_id,run_id:runtimePrefix.run_id}]};state(runtime(),s('historical',exact));assert.match(joinText(render()),/HISTORICAL_ONLY\s+· JOIN_HOLD/);});
test('mismatched tenant cannot be presented as a matched Runtime plan',()=>{state(runtime({...runtimePrefix,tenant:'synthetic-other'}),s('historical',fixedPlan));assert.match(joinText(render()),/SCOPE_MISMATCH\s+· JOIN_HOLD/);});

// Rev51: the audit surface consumes the exact same provider observation as CEO and Office.
const auditTimeline=[{version:1,kind:'D0_RUN_ADMISSION',state:'ADMITTED'},{version:2,kind:'D0_RUN_TRANSITION',state:'RUNNING'},{version:3,kind:'D0_LEASE_RENEWAL',state:'RUNNING'},{version:4,kind:'D0_RUN_TRANSITION',state:'VERIFYING'}];
const auditDigest='d'.repeat(64);
const auditSnapshot={...runtime().data,digest:auditDigest,prefix:{...runtimePrefix,timeline:auditTimeline}};
function auditEvidence(x){return nodes(x,'section').find(n=>n.props['aria-label']==='Ortak tarihsel görev kanıtı');}
test('audit consumes the same provider digest and displays only observed history, not QA success',()=>{
 state(s('historical',auditSnapshot),s('historical',fixedPlan));
 const ceo=render(),office=render(true),audit=render(false,true);
 for(const x of [ceo,office,audit])assert.match(words(x),new RegExp(auditDigest));
 assert.ok(auditEvidence(audit));assert.deepEqual(nodes(auditEvidence(audit),'li').map(n=>n.props.value),[1,2,3,4]);
 assert.match(words(auditEvidence(audit)),/QA sonucu doğrulanmadı/);assert.match(words(auditEvidence(audit)),/Bağımsız IV: HOLD/);
 assert.doesNotMatch(words(auditEvidence(audit)),/SUCCEEDED|QA PASS|Yayın: PASS/);
 assert.equal(nodes(audit,'section').filter(n=>n.props['aria-label']==='CEO kaynak ve kontrol özeti').length,0);
});
test('audit never retains a stale timeline or digest and uses existing shared callbacks',()=>{
 actions.length=0;state(s('historical',auditSnapshot));let x=render(false,true);
 button(x,'Ortak geçmişi temizle').props.onClick();assert.deepEqual(actions,['snapshot-reset']);
 for(const phase of ['idle','loading','hold']){state(s(phase,auditSnapshot));x=render(false,true);assert.ok(auditEvidence(x));assert.equal(nodes(auditEvidence(x),'li').length,0);assert.doesNotMatch(words(x),new RegExp(auditDigest));assert.match(words(auditEvidence(x)),/Tarihsel görev kaydı yok/);}
 state();button(render(false,true),'Snapshot yeniden oku').props.onClick();assert.deepEqual(actions,['snapshot-reset','snapshot-read']);
});
test('existing CEO evidence and work audit mount live archive/scorecard and debug-gated shared panel without creating another provider',()=>{
 const dashboard=fs.readFileSync(path.join(dir,'features/ceo-dashboard/Dashboard.tsx'),'utf8');
 assert.match(dashboard,/ceoSection==='evidence'&&\(showDebug\?<><SharedSnapshotPanel audit\/>[\s\S]*?:<><ArtifactArchivePanel\/><AgentScorecardPanel\/><\/>\)/);
 assert.match(dashboard,/workSection==='audit'&&<><ArtifactArchivePanel\/><AgentScorecardPanel\/>\{showDebug&&[\s\S]*?<SharedSnapshotPanel audit\/>/);
 assert.doesNotMatch(dashboard,/<SharedSnapshotProvider/);
});
