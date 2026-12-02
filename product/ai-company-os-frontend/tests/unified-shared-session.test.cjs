'use strict';
const {test,before}=require('node:test'),assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs');
const root=process.env.U2_BUILD,selector=process.env.U2_FIXTURE_SELECTOR;
if(!root||!path.isAbsolute(root)||!selector||!path.isAbsolute(selector))throw Error('run the isolated U2 fixture harness');
const {GET}=require(path.join(root,'app/api/demo/shared-snapshot/route.js'));
const {parseSharedReplay}=require(path.join(root,'features/data/sharedSnapshot.js'));
const {createSharedReplaySession,SHARED_READ_TIMEOUT_MS,SHARED_DISPLAY_TTL_MS}=require(path.join(root,'features/data/sharedReplaySession.js'));
const {reviewStudioEvidence}=require(path.join(root,'features/mvp/studioContext.js'));
const plan=require('../fixtures/core.plan.projection.json');
const proxy=()=>GET(new Request('http://localhost/api/demo/shared-snapshot'));
const choose=v=>fs.writeFileSync(selector,String(v));
const wire=[];
function response(text){return new Response(text,{headers:{'Content-Type':'text/event-stream'}});}
function fixture(request=async()=>response(wire[4])){let hidden=false;const changes=[],timers=[];const s=createSharedReplaySession({request,onChange:x=>changes.push(x),isHidden:()=>hidden,schedule:(cb,ms)=>{const t={cb,ms,cancelled:false};timers.push(t);return ()=>{t.cancelled=true;};}});return {s,changes,timers,hide:()=>{hidden=true;},fire:ms=>{const t=timers.find(x=>(ms===SHARED_READ_TIMEOUT_MS?x.ms<=ms:x.ms===ms)&&!x.cancelled);assert.ok(t);t.cb();}};}
before(async()=>{for(let i=1;i<=4;i++){choose(i);const r=await proxy();assert.equal(r.status,200);wire[i]=await r.text();}});
for(const i of [1,2,3,4])test('HTTP route and shared session prefix '+i,async()=>{choose(i);const {s}=fixture(proxy);await s.read();const state=s.snapshot();assert.equal(state.phase,'historical');assert.equal(state.data.snapshot_seq,i);assert.equal(state.data.prefix.timeline.length,i);assert.equal(state.data.prefix.geometry_join,'HOLD');assert.equal(state.data.world_id,null);assert.equal(state.data.project_id,null);assert.equal(state.data.prefix.dispatch_allowed,false);const a=reviewStudioEvidence(plan,{kind:'role',id:'research'},state.data),b=reviewStudioEvidence(plan,{kind:'task',id:'research'},state.data);assert.equal(a.reason,'PLAN_REVISION_MISMATCH');assert.equal(a.observation.digest,state.data.digest);assert.deepEqual(a.observation,b.observation);assert.equal(a.assignment,null);assert.equal(b.joinAllowed,false);s.reset();assert.equal(s.snapshot().data,null);});
test('actual backend rejects invalid fixture and proxy rejects resume',async()=>{choose(9);assert.equal((await proxy()).status,503);const {s}=fixture(proxy);await s.read();assert.equal(s.snapshot().phase,'hold');choose(1);const r=await GET(new Request('http://localhost/api/demo/shared-snapshot',{headers:{'Last-Event-ID':'1'}}));assert.equal(r.status,503);assert.equal(r.headers.get('cache-control'),'no-store');});
test('tampered digest, scope, missing frame, invalid content type HOLD',async()=>{for(const bad of [()=>response(wire[4].replace('"world_id":null','"world_id":"demo-world"')),()=>response(wire[4].replace(/"digest":"[a-f0-9]{64}"/,'"digest":"'+ '0'.repeat(64)+'"')),()=>response(wire[4].split('event: complete')[0]),()=>new Response(wire[4])]){const {s}=fixture(async()=>bad());await s.read();assert.equal(s.snapshot().phase,'hold');assert.equal(s.snapshot().data,null);}});
test('reset cancels pending generation and late response cannot restore history',async()=>{let release,signal;const {s}=fixture(sig=>{signal=sig;return new Promise(r=>{release=r;});});const pending=s.read();s.reset();assert.equal(signal.aborted,true);release(response(wire[4]));await pending;assert.equal(s.snapshot().phase,'idle');});
test('new read wins against old response and stale timeout',async()=>{const requests=[];const {s,timers}=fixture(sig=>new Promise(r=>requests.push({r,sig})));const a=s.read();const stale=timers[0];const b=s.read();assert.ok(requests[0].sig.aborted);requests[1].r(response(wire[2]));await b;requests[0].r(response(wire[4]));await a;stale.cb();assert.equal(s.snapshot().data.snapshot_seq,2);s.cancel();});
test('display TTL clears data for every consumer',async()=>{const {s,fire}=fixture();await s.read();assert.equal(s.snapshot().phase,'historical');fire(SHARED_DISPLAY_TTL_MS);assert.deepEqual(s.snapshot(),{phase:'hold',data:null});assert.equal(reviewStudioEvidence(plan,{kind:'task',id:'research'},s.snapshot().data).observation,null);});
test('timeout aborts and denies late body',async()=>{let release,signal;const {s,fire}=fixture(sig=>{signal=sig;return new Promise(r=>release=r);});const p=s.read();fire(SHARED_READ_TIMEOUT_MS);assert.ok(signal.aborted);release(response(wire[4]));await p;assert.equal(s.snapshot().phase,'hold');});
test('hidden start denies request, hidden completion invalidates',async()=>{let calls=0;const x=fixture(async()=>{calls++;return response(wire[4]);});x.hide();await x.s.read();assert.equal(calls,0);assert.equal(x.s.snapshot().phase,'hold');let release;const y=fixture(()=>new Promise(r=>release=r));const pending=y.s.read();y.hide();release(response(wire[4]));await pending;assert.equal(y.s.snapshot().phase,'hold');});
test('explicit invalidation clears display and cancel prevents unmounted publication',async()=>{const a=fixture();await a.s.read();a.s.invalidate();assert.equal(a.s.snapshot().data,null);let release;const b=fixture(()=>new Promise(r=>release=r));const p=b.s.read();b.s.cancel();const n=b.changes.length;release(response(wire[4]));await p;assert.equal(b.changes.length,n);});
test('validated shared state is deeply frozen; no view can mutate history',async()=>{const {s}=fixture();await s.read();const x=s.snapshot();assert.ok(Object.isFrozen(x)&&Object.isFrozen(x.data)&&Object.isFrozen(x.data.prefix.timeline)&&Object.isFrozen(x.data.prefix.timeline[0]));assert.throws(()=>{x.data.prefix.timeline[0].state='FAILED';},TypeError);assert.equal((await parseSharedReplay(wire[4])).digest,x.data.digest);s.reset();});
test('even exact historical plan identity cannot establish current placement',async()=>{const {s}=fixture();await s.read();const p=s.snapshot().data.prefix,matching={scope:{tenant_id:p.tenant,environment_id:p.environment,company_id:p.company},revision:p.plan_revision,tasks:[{id:p.task_id,run_id:p.run_id}]};const v=reviewStudioEvidence(matching,{kind:'task',id:p.task_id},s.snapshot().data);assert.equal(v.reason,'HISTORICAL_ONLY');assert.equal(v.placementAllowed,false);assert.equal(v.dispatchAllowed,false);assert.equal(v.assignment,null);s.reset();});

// The synthetic clock advances without firing the injected timer callback.
test('elapsed shared deadline denies late headers before parsing',async t=>{
 let now=0; t.mock.method(performance,'now',()=>now);
 const {s,changes}=fixture(async()=>{now=SHARED_READ_TIMEOUT_MS;return response(wire[4]);});
 await s.read();assert.deepEqual(changes.map(x=>x.phase),['loading','hold']);assert.equal(s.snapshot().data,null);
});
test('elapsed shared deadline denies late verified digest before publication',async t=>{
 let now=0; t.mock.method(performance,'now',()=>now);
 const digest=crypto.subtle.digest.bind(crypto.subtle);
 t.mock.method(crypto.subtle,'digest',async(...args)=>{const result=await digest(...args);now=SHARED_READ_TIMEOUT_MS;return result;});
 const {s,changes}=fixture();await s.read();assert.deepEqual(changes.map(x=>x.phase),['loading','hold']);assert.equal(s.snapshot().data,null);
});
test('shared proxy refuses digest completed after elapsed deadline',async t=>{
 let now=0;t.mock.method(performance,'now',()=>now);t.mock.method(global,'fetch',async()=>response(wire[4]));
 const digest=crypto.subtle.digest.bind(crypto.subtle);
 t.mock.method(crypto.subtle,'digest',async(...args)=>{const result=await digest(...args);now=2500;return result;});
 const r=await proxy();assert.equal(r.status,503);assert.equal(r.headers.get('cache-control'),'no-store');
});
for(const [name,fixtureBody] of [['lifecycle',()=>require(path.join(root,'features/mvp/lifecycleProjection.js')).expectedLifecycle],['lifecycle-prefix',async()=> (await parseSharedReplay(wire[4])).prefix]]){
 const {GET:read}=require(path.join(root,'app/api/demo',name,'route.js'));
 test(name+' uses existing bounded proxy and retains exact historical payload',async t=>{
  const body=await fixtureBody();t.mock.method(global,'fetch',async(url,opts)=>{assert.equal(opts.redirect,'error');assert.equal(opts.cache,'no-store');return Response.json(body);});
  const r=await read();assert.equal(r.status,200);assert.deepEqual(await r.json(),body);
 });
 test(name+' rejects late valid response without timer callback',async t=>{
  const body=await fixtureBody();let now=0;t.mock.method(performance,'now',()=>now);t.mock.method(global,'fetch',async()=>{now=2500;return Response.json(body);});
  assert.equal((await read()).status,503);
 });
 test(name+' rejects malformed JSON media without parsing',async t=>{
  const body=await fixtureBody();t.mock.method(global,'fetch',async()=>new Response(JSON.stringify(body),{headers:{'content-type':'application/json-evil'}}));
  assert.equal((await read()).status,503);
 });
}

// Generation ownership and elapsed transport deadline (CL-06).
test('loading publication that hides the document denies transport',async()=>{
 let hidden=false,calls=0;
 const s=createSharedReplaySession({request:async()=>{calls++;return response(wire[4]);},isHidden:()=>hidden,onChange:x=>{if(x.phase==='loading')hidden=true;}});
 await s.read();assert.equal(calls,0);assert.deepEqual(s.snapshot(),{phase:'hold',data:null});
});
test('loading publication consumes part of the absolute read deadline',async t=>{
 let now=0,delay;t.mock.method(performance,'now',()=>now);
 const s=createSharedReplaySession({request:async()=>{throw Error('fixture');},isHidden:()=>false,onChange:x=>{if(x.phase==='loading')now=1500;},schedule:(_,ms)=>{delay=ms;return ()=>{};}});
 await s.read();assert.equal(delay,SHARED_READ_TIMEOUT_MS-1500);assert.equal(s.snapshot().phase,'hold');
});
test('abort listener replacement owns its new generation and timeout',async()=>{
 let s,latest,calls=0;const timers=[];
 s=createSharedReplaySession({isHidden:()=>false,onChange:()=>{},schedule:(cb,ms)=>{const timer={cb,ms,cancelled:false};timers.push(timer);return ()=>{timer.cancelled=true;};},request:signal=>{
  calls++;if(calls===1)signal.addEventListener('abort',()=>{latest=s.read();},{once:true});
  return new Promise(()=>{});
 }});
 const old=s.read();s.reset();await old;
 try{assert.equal(s.snapshot().phase,'loading');assert.equal(timers.length,2);assert.equal(timers[0].cancelled,true);assert.equal(timers[1].cancelled,false);}
 finally{s.cancel();}
 await latest;
});
