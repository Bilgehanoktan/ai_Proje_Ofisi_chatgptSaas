const test=require('node:test'),assert=require('node:assert/strict');
const {buildResearchRequestDraft:build}=require(process.argv[2]);
const plan=require('../fixtures/core.plan.projection.json');
const observed=()=>({phase:'historical',data:structuredClone(plan)});
test('exact four field backend body and opaque header; HOLD only',()=>{
 const s=observed();assert.deepEqual(build(s,s,'demo-project','D0:abc-1'),{body:{worktype:'RESEARCH',project_ref:'demo-project',plan_ref:plan.plan_id,expected_plan_revision:plan.revision},headers:{'Idempotency-Key':'D0:abc-1'},decision:'HOLD'});
});
test('same revision new observation must be selected again',()=>assert.equal(build(observed(),observed(),'demo-project','key'),null));
test('idle loading stale and hold cannot build a draft',()=>{for(const phase of ['idle','loading','hold','stale']){const s={phase,data:plan};assert.equal(build(s,s,'demo-project','key'),null)}});
test('modified plan revision or authority fails closed',()=>{for(const patch of [{revision:'sha256:wrong'},{dispatch_allowed:true},{plan_id:'other'}]){const s={phase:'historical',data:{...plan,...patch}};assert.equal(build(s,s,'demo-project','key'),null)}});
test('project namespace and exact ascii limits',()=>{const s=observed();for(const p of ['real-project',' demo-project','demo-a\n','demo-a.b','demo-ç','demo-'+ 'a'.repeat(124)])assert.equal(build(s,s,p,'key'),null);assert.ok(build(s,s,'demo-'+ 'a'.repeat(123),'key'))});
test('opaque key exact ascii and length limits',()=>{const s=observed();for(const k of ['',' key','key\n','_key','k/1','kç','k'.repeat(129)])assert.equal(build(s,s,'demo-project',k),null);assert.ok(build(s,s,'demo-project','k'.repeat(128)))});
test('no request identifier, scope, owner or admission fields',()=>{const s=observed(),d=build(s,s,'demo-project','key');assert.equal(Object.keys(d.body).length,4);assert.equal(d.request_id,undefined);assert.equal(d.body.tenant_id,undefined);assert.equal(d.body.workowner_ref,undefined);assert.equal(d.committed,undefined)});
