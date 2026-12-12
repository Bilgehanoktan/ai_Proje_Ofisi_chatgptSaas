import {localBackendPort} from '../../../../features/mvp/localBackend';
import {parseSharedReplay,readSharedText} from '../../../../features/data/sharedSnapshot';
import {beforeDeadline,cancelResponse} from '../../../../features/mvp/readBoundedD0Json';
export const dynamic='force-dynamic';
const headers={'Cache-Control':'no-store'};
export async function GET(request:Request){
 try{
  if(request.headers.has('last-event-id'))throw Error('full resync required');
  const deadline=performance.now()+2500,signal=AbortSignal.timeout(2500);
  const expired=()=>signal.aborted||performance.now()>=deadline;
  const r=await beforeDeadline(fetch('http://127.0.0.1:'+localBackendPort()+'/demo/v1/lifecycle/shared-snapshot',{method:'GET',cache:'no-store',redirect:'error',signal,headers:{Accept:'text/event-stream'}}),signal,cancelResponse);
  if(expired()){cancelResponse(r);throw Error('timeout');}
  const body=await readSharedText(r,signal);
  if(expired())throw Error('timeout');
  await beforeDeadline(parseSharedReplay(body),signal);
  if(expired())throw Error('timeout');
  return new Response(body,{headers:{...headers,'Content-Type':'text/event-stream; charset=utf-8'}});
 }catch{return Response.json({mode:'D0_SHARED_SNAPSHOT_HOLD'},{status:503,headers});}
}
