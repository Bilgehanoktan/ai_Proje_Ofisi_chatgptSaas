/** ORG-07C: server-only proxy seam. A real session owner is NOT supplied here. */
import {organizationCap,parseOrganization} from './organizationProjection';
import {localBackendHost} from '../mvp/localBackend';
import {beforeDeadline,cancelResponse,isD0JsonMediaType} from '../mvp/readBoundedD0Json';
export type CredentialProvider=(request:Request,signal:AbortSignal)=>Promise<string|null>;
const headers={'Cache-Control':'no-store','Pragma':'no-cache','Vary':'Cookie, Authorization'};
const hold=()=>Response.json({mode:'D0_ORGANIZATION_READ_HOLD'},{status:503,headers});
export async function readOrganizationProxy(request:Request,port:number,credential?:CredentialProvider,transport:typeof fetch=fetch):Promise<Response>{
 try{
  if(request.method!=='GET'||new URL(request.url).search||request.body!==null||request.headers.has('authorization')||request.signal.aborted||!credential||!Number.isInteger(port)||port<1024||port>49151)return hold();
  const deadline=performance.now()+2500;
  const signal=AbortSignal.any([request.signal,AbortSignal.timeout(2500)]);
  const expired=()=>signal.aborted||performance.now()>=deadline;
  const token=await beforeDeadline(Promise.resolve().then(()=>{if(expired())throw Error('deadline');return credential(request,signal);}),signal);
  if(typeof token!=='string'||token.length>4096||!/^[A-Za-z0-9._~+/-]{1,4096}={0,2}$/.test(token)||expired())return hold();
  const r=await beforeDeadline(transport(`http://${localBackendHost()}:${port}/demo/v1/organization/studio-preview`,{method:'GET',cache:'no-store',redirect:'error',signal,headers:{Accept:'application/json',Authorization:'Bearer '+token}}),signal,cancelResponse);
  if(expired()||!r.ok||r.redirected||!isD0JsonMediaType(r.headers.get('content-type'))||!r.body){cancelResponse(r);return hold();}
  const stream=r.body.getReader(),decoder=new TextDecoder('utf-8',{fatal:true});let size=0,text='';
  try{for(;;){const {done,value}=await beforeDeadline(stream.read(),signal);if(expired())throw Error('aborted');if(done)break;size+=value.byteLength;if(size>organizationCap)throw Error('cap');text+=decoder.decode(value,{stream:true});}text+=decoder.decode();}
  finally{void stream.cancel().catch(()=>{});stream.releaseLock();}
  if(expired())return hold();
  const parsed=parseOrganization(JSON.parse(text));if(!parsed||expired())return hold();
  return Response.json(parsed,{headers});
 }catch{return hold();}
}
