/** U2 shared historical session: one in-memory reader, no runtime authority. */
import {parseSharedReplay,readSharedText,type SharedSnapshot} from './sharedSnapshot';
import {beforeDeadline,cancelResponse} from '../mvp/readBoundedD0Json';
export const SHARED_READ_TIMEOUT_MS=4000;
export const SHARED_DISPLAY_TTL_MS=30000;
export type SharedSessionState=Readonly<{phase:'idle'|'loading'|'hold';data:null}>|Readonly<{phase:'historical';data:SharedSnapshot}>;
type Cancel=()=>void;
export type SharedSessionOptions=Readonly<{request:(signal:AbortSignal)=>Promise<Response>;onChange:(state:SharedSessionState)=>void;isHidden:()=>boolean;schedule?:(callback:()=>void,ms:number)=>Cancel}>;
const idle=():SharedSessionState=>Object.freeze({phase:'idle',data:null});
function freeze<T>(value:T):T{if(value&&typeof value==='object'&&!Object.isFrozen(value)){for(const item of Object.values(value))freeze(item);Object.freeze(value);}return value;}
export function createSharedReplaySession(options:SharedSessionOptions){
 const {request,onChange,isHidden}=options;
 const schedule=options.schedule??((callback,ms)=>{const timer=setTimeout(callback,ms);return ()=>clearTimeout(timer);});
 let state=idle(),generation=0,active:AbortController|null=null,readTimer:Cancel|null=null,expiry:Cancel|null=null;
 const snapshot=()=>state;
 const publish=(next:SharedSessionState)=>{state=Object.freeze(next);onChange(state);};
 // Detach the old generation before cancellation callbacks (including synchronous abort listeners).
 function retire(){
  const id=++generation,controller=active,read=readTimer,display=expiry;
  active=null;readTimer=null;expiry=null;
  read?.();display?.();controller?.abort();
  return id;
 }
 function cancel(){retire();}
 function reset(){const id=retire();if(id===generation)publish(idle());}
 function invalidate(){const id=retire();if(id===generation)publish({phase:'hold',data:null});}
 async function read(){
  const id=retire();if(id!==generation)return;
  if(isHidden()){invalidate();return;}
  const controller=new AbortController(),deadline=performance.now()+SHARED_READ_TIMEOUT_MS;active=controller;
  const expired=()=>performance.now()>=deadline;
  publish({phase:'loading',data:null});
  if(id!==generation||controller.signal.aborted)return;
  if(isHidden()||expired()){invalidate();return;}
  try{
   const timer=schedule(()=>{if(id===generation)invalidate();},Math.max(0,deadline-performance.now()));
   if(id!==generation){timer();return;}
   readTimer=timer;
   if(isHidden()||expired()){invalidate();return;}
   const response=await beforeDeadline(request(controller.signal),controller.signal,cancelResponse);
   if(id!==generation||controller.signal.aborted){cancelResponse(response);return;}
   if(expired()){cancelResponse(response);invalidate();return;}
   const text=await readSharedText(response,controller.signal);
   if(id!==generation||controller.signal.aborted)return;
   if(expired()){invalidate();return;}
   const data=freeze(await beforeDeadline(parseSharedReplay(text),controller.signal));
   if(id!==generation||controller.signal.aborted)return;
   if(isHidden()||expired()){invalidate();return;}
   const timerToClear=readTimer;readTimer=null;active=null;timerToClear?.();
   if(id!==generation)return;
   const display=schedule(()=>{if(id===generation)invalidate();},SHARED_DISPLAY_TTL_MS);
   if(id!==generation){display();return;}
   expiry=display;
   if(isHidden()||expired()){invalidate();return;}
   publish({phase:'historical',data});
  }catch{if(id===generation)invalidate();}
 }
 return Object.freeze({snapshot,read,reset,invalidate,cancel});
}
