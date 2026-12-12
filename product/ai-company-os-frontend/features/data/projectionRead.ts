/** Browser-only D0 read transport. No authority, persistence, retry or live adapter. */
import {organizationCap} from '../organization/organizationProjection';
import {beforeDeadline,cancelResponse,isD0JsonMediaType} from '../mvp/readBoundedD0Json';
export const endpointCaps = Object.freeze({mvp:16384,admission:4096,outbox:4096,'office-workbench':4096,'task-budget':8192,lifecycle:8192,'lifecycle-prefix':8192,plan:16384,organization:organizationCap} as const);
export type ProjectionKey=keyof typeof endpointCaps;
export const PROJECTION_DISPLAY_TTL_MS=30000; // UI retention only; never source freshness or authority.
export type ReadState<T>={phase:'idle'|'loading';data:null}|{phase:'historical';data:T}|{phase:'hold';data:null;reason:'TIMEOUT'|'READBACK_HOLD'|'STALE'};
export type Parser<T>=(raw:unknown)=>T|null;
export async function readProjection<T>(key:ProjectionKey,parse:Parser<T>,signal:AbortSignal,transport:typeof fetch=fetch):Promise<T>{
 if(!Object.hasOwn(endpointCaps,key)||signal.aborted)throw Error('D0_READBACK_HOLD');
 const response=await beforeDeadline(transport('/api/demo/'+key,{method:'GET',cache:'no-store',redirect:'error',credentials:'same-origin',headers:{Accept:'application/json'},signal}),signal,cancelResponse);
 if(signal.aborted||!response.ok||response.redirected||!isD0JsonMediaType(response.headers.get('content-type'))||!response.body){cancelResponse(response);throw Error('D0_READBACK_HOLD');}
 const reader=response.body.getReader(),decoder=new TextDecoder('utf-8',{fatal:true});let size=0,text='';
 try{for(;;){const {done,value}=await beforeDeadline(reader.read(),signal);if(signal.aborted)throw Error('D0_READBACK_HOLD');if(done)break;size+=value.byteLength;if(size>endpointCaps[key])throw Error('D0_READBACK_HOLD');text+=decoder.decode(value,{stream:true});}text+=decoder.decode();}
 finally{void reader.cancel().catch(()=>{});reader.releaseLock();}
 const result=parse(JSON.parse(text));if(result===null||signal.aborted)throw Error('D0_READBACK_HOLD');return result;
}
/** One reader per mounted consumer; independent snapshots are never joined implicitly. */
export function createProjectionReader<T>(key:ProjectionKey,parse:Parser<T>,publish:(s:ReadState<T>)=>void,transport:typeof fetch=fetch,timeoutMs=4000,displayTtlMs=PROJECTION_DISPLAY_TTL_MS){
 let generation=0,active:AbortController|null=null,timer:ReturnType<typeof setTimeout>|undefined,expiry:ReturnType<typeof setTimeout>|undefined;
 // A caller may shorten UI retention for tests, never extend beyond the 30s boundary.
 const retention=Number.isFinite(displayTtlMs)?Math.min(PROJECTION_DISPLAY_TTL_MS,Math.max(1,displayTtlMs)):PROJECTION_DISPLAY_TTL_MS;
 // Detach old state before abort listeners can synchronously start a replacement.
 function retire(){
  const id=++generation,controller=active,readTimer=timer,displayTimer=expiry;
  active=null;timer=undefined;expiry=undefined;
  if(readTimer!==undefined)clearTimeout(readTimer);
  if(displayTimer!==undefined)clearTimeout(displayTimer);
  controller?.abort();
  return id;
 }
 function cancel(){retire();}
 function invalidate(){const id=retire();if(id===generation)publish({phase:'hold',data:null,reason:'STALE'});}
 // Match the existing shared replay visibility boundary even before a visibilitychange event.
 const isHidden=()=>typeof document!=='undefined'&&document.hidden;
 async function read(){
  const id=retire();if(id!==generation)return;
  if(isHidden()){invalidate();return;}
  const c=new AbortController(),deadline=performance.now()+timeoutMs;
  const timedOut=()=>performance.now()>=deadline;
  const timeout=()=>{if(id!==generation)return;const retired=retire();if(retired===generation)publish({phase:'hold',data:null,reason:'TIMEOUT'});};
  active=c;publish({phase:'loading',data:null});
  // Publication may synchronously replace the reader or consume its deadline.
  // Only the still-current generation may own timers or start transport.
  if(id!==generation||c.signal.aborted)return;
  if(isHidden()){invalidate();return;}
  if(timedOut()){timeout();return;}
  timer=setTimeout(timeout,Math.max(0,deadline-performance.now()));
  try{const data=await readProjection(key,parse,c.signal,transport);if(id===generation&&!c.signal.aborted){
   if(isHidden()){invalidate();return;}
   // A queued timer can lag behind the promise continuation or synchronous parser.
   if(timedOut()){timeout();return;}
   if(timer!==undefined)clearTimeout(timer);timer=undefined;active=null;
   // Install expiry before publication so synchronous cancel/reset clears it.
   expiry=setTimeout(()=>{if(id===generation)invalidate();},retention);
   publish({phase:'historical',data});
  }}
  catch{if(id===generation&&!c.signal.aborted){if(timedOut())timeout();else publish({phase:'hold',data:null,reason:'READBACK_HOLD'});}}
  finally{if(id===generation){if(timer!==undefined)clearTimeout(timer);timer=undefined;active=null;}}
 }
 return {read,cancel,invalidate};
}
export function readStatus<T>(state:ReadState<T>,labels:{idle:string;loading:string;historical:string;hold:string}):string{
 if(state.phase==='hold'){if(state.reason==='TIMEOUT')return 'Okuma zaman aşımı · HOLD';if(state.reason==='STALE')return 'Tarihsel görüntüleme süresi doldu · HOLD';}
 return labels[state.phase];
}
