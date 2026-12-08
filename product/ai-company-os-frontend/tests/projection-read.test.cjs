const test=require('node:test'),assert=require('node:assert/strict');
const {readProjection,createProjectionReader,readStatus}=require(process.argv[2]);
const parse=x=>x&&x.mode==='D0'&&x.allowed===false?x:null;
const good=()=>Response.json({mode:'D0',allowed:false});
const signal=()=>new AbortController().signal;
test('fixed GET, no cache or redirect, exact parser',async()=>{const x=await readProjection('mvp',parse,signal(),async(url,init)=>{assert.equal(url,'/api/demo/mvp');assert.equal(init.method,'GET');assert.equal(init.cache,'no-store');assert.equal(init.redirect,'error');assert.equal(init.credentials,'same-origin');return good()});assert.equal(x.allowed,false)});
test('unknown endpoint never calls transport',async()=>{await assert.rejects(readProjection('../other',parse,signal(),()=>{assert.fail('transport called')}))});
for(const [label,make] of [['HTTP error',()=>new Response('{}',{status:503})],['wrong media',()=>new Response('{}')],['invalid JSON',()=>new Response('{',{headers:{'content-type':'application/json'}})],['authority spoof',()=>Response.json({mode:'D0',allowed:true})],['oversize',()=>new Response('x'.repeat(4097),{headers:{'content-type':'application/json'}})],['invalid UTF8',()=>new Response(Uint8Array.of(255),{headers:{'content-type':'application/json'}})]])test(label,async()=>assert.rejects(readProjection('admission',parse,signal(),async()=>make())));
test('success then failure clears old data',async()=>{const states=[];let n=0;const r=createProjectionReader('mvp',parse,s=>states.push(s),async()=>n++?new Response('',{status:503}):good());await r.read();assert.equal(states.at(-1).phase,'historical');await r.read();assert.deepEqual(states.at(-1),{phase:'hold',data:null,reason:'READBACK_HOLD'});assert.equal(states.at(-2).data,null)});
test('superseded response cannot replace newer data',async()=>{const states=[];let resolve;let n=0;const r=createProjectionReader('mvp',parse,s=>states.push(s),async()=>n++?good():new Promise(res=>resolve=res));const first=r.read();await r.read();resolve(Response.json({mode:'D0',allowed:false,old:true}));await first;assert.equal(states.at(-1).phase,'historical');assert.equal(states.at(-1).data.old,undefined)});
test('cancel suppresses post-unmount response',async()=>{const states=[];let resolve;const r=createProjectionReader('mvp',parse,s=>states.push(s),async()=>new Promise(res=>resolve=res));const pending=r.read();r.cancel();resolve(good());await pending;assert.equal(states.length,1)});
test('deadline clears data even if transport ignores abort',async()=>{const states=[];let resolve;let held;const hold=new Promise(res=>held=res);const r=createProjectionReader('mvp',parse,s=>{states.push(s);if(s.phase==='hold')held()},async()=>new Promise(res=>resolve=res),10);const pending=r.read();await hold;assert.deepEqual(states.at(-1),{phase:'hold',data:null,reason:'TIMEOUT'});resolve(good());await pending;assert.equal(states.length,2);assert.match(readStatus(states.at(-1),{idle:'',loading:'',historical:'',hold:''}),/HOLD/)});
// The browser and the existing local-only proxy must use the same UTF-8 JSON boundary.
const {readBoundedD0Json}=require(require('node:path').resolve(require('node:path').dirname(process.argv[2]),'../mvp/readBoundedD0Json.js'));
const mimeResponse=mime=>new Response(JSON.stringify({mode:'D0',allowed:false}),{headers:{'content-type':mime}});
test('browser and proxy accept the same explicit JSON media types',async()=>{
 const originalFetch=global.fetch;
 try{for(const mime of ['application/json','Application/JSON; Charset=UTF-8','application/json; charset="utf-8"']){
  global.fetch=async()=>mimeResponse(mime);
  assert.equal((await readProjection('plan',parse,signal(),global.fetch)).allowed,false);
  assert.equal((await readBoundedD0Json('http://127.0.0.1:8000/demo/v1/plan',parse,4096)).allowed,false);
 }}finally{global.fetch=originalFetch;}
});
test('browser and proxy reject malformed or unsupported JSON parameters before parsing',async()=>{
 const originalFetch=global.fetch;
 try{for(const mime of ['application/json; charset=iso-8859-1','application/json; charset=utf-8; charset=utf-8','application/json; profile=x','application/json;','application/json, application/json']){
  global.fetch=async()=>mimeResponse(mime);
  const never=()=>assert.fail('invalid media type reached parser: '+mime);
  await assert.rejects(readBoundedD0Json('http://127.0.0.1:8000/demo/v1/plan',never,4096),/response/);
  await assert.rejects(readProjection('plan',never,signal(),global.fetch),/D0_READBACK_HOLD/);
 }}finally{global.fetch=originalFetch;}
});
test('invalid media on refresh clears previous historical projection',async()=>{
 let n=0;const states=[],r=createProjectionReader('plan',parse,s=>states.push(s),async()=>n++?mimeResponse('application/json; charset=latin1'):good());
 try{await r.read();assert.equal(states.at(-1).phase,'historical');await r.read();assert.deepEqual(states.at(-1),{phase:'hold',data:null,reason:'READBACK_HOLD'});}finally{r.cancel();}
});
// Timer callbacks can be delayed by synchronous browser work. Never publish a
// response after the elapsed read deadline, even if abort has not fired yet.
const blockPastDeadline=()=>{const until=performance.now()+30;while(performance.now()<until){};};
test('elapsed deadline rejects valid data before delayed timer callback',async()=>{
 const states=[],r=createProjectionReader('plan',x=>{blockPastDeadline();return parse(x)},s=>states.push(s),async()=>good(),10);
 try{await r.read();assert.deepEqual(states,[{phase:'loading',data:null},{phase:'hold',data:null,reason:'TIMEOUT'}]);}finally{r.cancel();}
});
test('elapsed deadline takes precedence over late parser failure',async()=>{
 const states=[],r=createProjectionReader('plan',()=>{blockPastDeadline();throw Error('invalid')},s=>states.push(s),async()=>good(),10);
 try{await r.read();assert.deepEqual(states,[{phase:'loading',data:null},{phase:'hold',data:null,reason:'TIMEOUT'}]);}finally{r.cancel();}
});

// A delayed timer cannot make an expired JSON proxy response valid.
test('proxy elapsed deadline rejects late headers before parsing',async t=>{
 let now=0,parsed=0; t.mock.method(performance,'now',()=>now);
 t.mock.method(global,'fetch',async()=>{now=2500;return good()});
 await assert.rejects(readBoundedD0Json('http://127.0.0.1:8000/demo/v1/plan',x=>{parsed++;return parse(x)},4096),/deadline/);
 assert.equal(parsed,0);
});
test('proxy elapsed deadline rejects a valid but late parser result',async t=>{
 let now=0; t.mock.method(performance,'now',()=>now); t.mock.method(global,'fetch',async()=>good());
 await assert.rejects(readBoundedD0Json('http://127.0.0.1:8000/demo/v1/plan',x=>{now=2500;return parse(x)},4096),/contract_or_deadline/);
});

// A consumer may synchronously replace/cancel its read while receiving a state.
test('reentrant loading refresh keeps only the newest display timer',async t=>{
 const pending=new Map();let next=0;
 t.mock.method(global,'setTimeout',(fn,ms)=>{const id=++next;pending.set(id,{fn,ms});return id;});
 t.mock.method(global,'clearTimeout',id=>pending.delete(id));
 const states=[];let nested,calls=0;
 const r=createProjectionReader('plan',parse,s=>{states.push(s);if(s.phase==='loading'&&states.length===1)nested=r.read();},async()=>{calls++;return good()},4000,30000);
 try{await r.read();await nested;assert.equal(calls,1);assert.equal(states.at(-1).phase,'historical');assert.deepEqual([...pending.values()].map(x=>x.ms),[30000]);}finally{r.cancel();}
});
test('cancel during historical publication does not leave an orphan display timer',async t=>{
 const pending=new Map();let next=0;
 t.mock.method(global,'setTimeout',(fn,ms)=>{const id=++next;pending.set(id,{fn,ms});return id;});
 t.mock.method(global,'clearTimeout',id=>pending.delete(id));
 const r=createProjectionReader('plan',parse,s=>{if(s.phase==='historical')r.cancel();},async()=>good());
 try{await r.read();assert.equal(pending.size,0);}finally{r.cancel();}
});
test('elapsed deadline during loading publication prevents transport start',async t=>{
 let now=0,calls=0;const states=[];t.mock.method(performance,'now',()=>now);
 const r=createProjectionReader('plan',parse,s=>{states.push(s);if(s.phase==='loading')now=4000;},async()=>{calls++;return good()});
 try{await r.read();assert.equal(calls,0);assert.deepEqual(states.map(x=>x.phase),['loading','hold']);assert.equal(states.at(-1).reason,'TIMEOUT');}finally{r.cancel();}
});

// Abort listeners execute synchronously and can start a replacement generation.
test('superseding read does not start a second transport after reentrant abort',async()=>{
 const states=[];let calls=0,nested,resolveOld;const r=createProjectionReader('plan',parse,s=>states.push(s),async(_url,{signal})=>{
  const call=++calls;if(call===1){signal.addEventListener('abort',()=>{nested=r.read();},{once:true});return new Promise(res=>resolveOld=res);}
  return Response.json({mode:'D0',allowed:false,call});
 });
 try{const first=r.read();await r.read();await nested;resolveOld(good());await first;assert.equal(calls,2);assert.equal(states.at(-1).data.call,2);assert.equal(states.filter(s=>s.phase==='historical').length,1);}finally{r.cancel();}
});
test('cancel retains ownership of a reentrant replacement until the next cancel',async()=>{
 const states=[];let calls=0,nested,resolveOld,resolveNew,newSignal;const r=createProjectionReader('plan',parse,s=>states.push(s),async(_url,{signal})=>{
  if(++calls===1){signal.addEventListener('abort',()=>{nested=r.read();},{once:true});return new Promise(res=>resolveOld=res);}
  newSignal=signal;return new Promise(res=>resolveNew=res);
 });
 try{const first=r.read();r.cancel();r.cancel();const aborted=newSignal.aborted;resolveNew(good());resolveOld(good());await Promise.all([first,nested]);assert.equal(aborted,true);assert.equal(states.filter(s=>s.phase==='historical').length,0);}finally{r.cancel();}
});
test('stale invalidation cannot publish HOLD over reentrant replacement',async()=>{
 const states=[];let calls=0,nested,resolveOld,resolveNew;const r=createProjectionReader('plan',parse,s=>states.push(s),async(_url,{signal})=>{
  if(++calls===1){signal.addEventListener('abort',()=>{nested=r.read();},{once:true});return new Promise(res=>resolveOld=res);}
  return new Promise(res=>resolveNew=res);
 });
 try{const first=r.read();r.invalidate();const intermediate=states.at(-1);resolveNew(good());resolveOld(good());await Promise.all([first,nested]);assert.equal(intermediate.phase,'loading');assert.equal(states.at(-1).phase,'historical');}finally{r.cancel();}
});
test('timeout cannot overwrite a replacement started by its abort listener',async t=>{
 const pending=new Map();let next=0;
 t.mock.method(global,'setTimeout',(fn,ms)=>{const id=++next;pending.set(id,{fn,ms});return id;});
 t.mock.method(global,'clearTimeout',id=>pending.delete(id));
 const states=[];let calls=0,nested,resolveOld,resolveNew;
 const r=createProjectionReader('plan',parse,s=>states.push(s),async(_url,{signal})=>{
  if(++calls===1){signal.addEventListener('abort',()=>{nested=r.read();},{once:true});return new Promise(res=>resolveOld=res);}
  return new Promise(res=>resolveNew=res);
 });
 try{const first=r.read();const firstTimer=[...pending.values()][0];firstTimer.fn();const intermediate=states.at(-1);resolveNew(good());resolveOld(good());await Promise.all([first,nested]);assert.equal(intermediate.phase,'loading');assert.equal(states.at(-1).phase,'historical');assert.equal(pending.size,1);}finally{r.cancel();}
});
