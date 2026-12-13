import {parseLifecyclePrefix} from '../../../../features/mvp/lifecyclePrefix';
export const dynamic='force-dynamic';
import {localBackendPort} from '../../../../features/mvp/localBackend';
import {readBoundedD0Json} from '../../../../features/mvp/readBoundedD0Json';
const headers={'Cache-Control':'no-store'};
export async function GET(){
 try{
  const endpoint=`http://127.0.0.1:${localBackendPort()}/demo/v1/lifecycle/prefix-projection`;
  const body=await readBoundedD0Json(endpoint,parseLifecyclePrefix,8192);
  return Response.json(body,{headers});
 }catch{return Response.json({mode:'D0_LIFECYCLE_PREFIX_HOLD'},{status:503,headers});}
}
