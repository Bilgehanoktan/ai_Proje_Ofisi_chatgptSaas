'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const dir=resolve(process.argv[2]);
const {readOrganizationProxy}=require(resolve(dir,'organization/organizationProxy.js'));
const {readOwnerBoundOrganization}=require(resolve(dir,'organization/organizationOwnerBinding.js'));
const request=()=>new Request('http://localhost/api/demo/organization');
const credential=async()=> 'sample-token';
const body={schema:'org.studio.preview.v0-D0',scope:{tenant_id:'synthetic-tenant',company_id:'synthetic-company',environment_id:'A0_SAMPLE_ONLY'},revision:'a'.repeat(64),sequence:1,previous_revision:null,units:[{id:'synthetic-company',kind:'company',parent:null}],positions:[],decision:'HOLD',authoritative:false,identity_owner:'HOLD',geometry_join:'HOLD',runtime_binding:null,dispatch_allowed:false};
const owner=async()=>({credential:'sample-token',scope:body.scope,revision:body.revision});
const json=()=>Response.json(body);
const call=transport=>readOrganizationProxy(request(),8000,credential,transport);
async function settle(p,ms=350){let timer;try{return await Promise.race([p,new Promise(r=>{timer=setTimeout(()=>r('PENDING'),ms);})]);}finally{clearTimeout(timer);}}
async function hold(p){const r=await settle(p);assert.notEqual(r,'PENDING');assert.equal(r.status,503);assert.equal((await r.json()).mode,'D0_ORGANIZATION_READ_HOLD');}
function withAbort(run){const original=AbortSignal.timeout, ac=new AbortController();AbortSignal.timeout=()=>ac.signal;return Promise.resolve().then(()=>run(ac)).finally(()=>{AbortSignal.timeout=original;});}
test('valid owner-bound historical JSON stays HOLD/200 and loopback-only',async()=>{const r=await readOwnerBoundOrganization(request(),8000,owner,async(url,opts)=>{assert.equal(url,'http://127.0.0.1:8000/demo/v1/organization/studio-preview');assert.equal(opts.headers.Authorization,'Bearer sample-token');assert.equal(opts.redirect,'error');return json();});assert.equal(r.status,200);assert.deepEqual(await r.json(),body);assert.equal(r.headers.get('cache-control'),'no-store');});
test('missing owner does not call transport',async()=>{await hold(readOwnerBoundOrganization(request(),8000,undefined,()=>{throw Error('unexpected');}));});
test('cross-tenant projection is rejected by owner binding',async()=>{await hold(readOwnerBoundOrganization(request(),8000,owner,async()=>Response.json({...body,scope:{...body.scope,tenant_id:'synthetic-other'}})));});
test('transport ignoring abort settles as HOLD',()=>withAbort(async ac=>{await hold(call(()=>{queueMicrotask(()=>ac.abort());return new Promise(()=>{});}));}));
test('stalled body read ignoring abort settles as HOLD',()=>withAbort(async ac=>{await hold(call(async()=>new Response(new ReadableStream({pull(){queueMicrotask(()=>ac.abort());}}),{headers:{'content-type':'application/json'}})));}));
test('stalled cancellation after size overflow does not block HOLD',async()=>{await hold(call(async()=>new Response(new ReadableStream({start(c){c.enqueue(new Uint8Array(1048577));},cancel(){return new Promise(()=>{});}}),{headers:{'content-type':'application/json'}})));});
test('malformed MIME parameters fail closed',async()=>{await hold(call(async()=>new Response(JSON.stringify(body),{headers:{'content-type':'application/json; boundary=unexpected'}})));});
test('late valid transport response after abort is not exposed',()=>withAbort(async ac=>{await hold(call(async()=>{ac.abort();return json();}));}));
test('caller abort during owner resolution prevents transport',async()=>{const ac=new AbortController();let sent=false;const p=readOwnerBoundOrganization(new Request('http://localhost/api/demo/organization',{signal:ac.signal}),8000,async()=>{ac.abort();return owner();},async()=>{sent=true;return json();});await hold(p);assert.equal(sent,false);});
test('real 2500 ms timer bounds ignored transport',async()=>{const start=performance.now();const r=await settle(call(()=>new Promise(()=>{})),3550);assert.notEqual(r,'PENDING');assert.equal(r.status,503);const elapsed=performance.now()-start;assert.ok(elapsed>=2300&&elapsed<3550,`elapsed=${elapsed}`);console.log(`ORG_DEADLINE_MS ${elapsed.toFixed(0)}`);});
