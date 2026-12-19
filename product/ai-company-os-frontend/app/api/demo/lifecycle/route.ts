import {parseLifecycleProjection} from '../../../../features/mvp/lifecycleProjection';
export const dynamic='force-dynamic';
import {localBackendOrigin} from '../../../../features/mvp/localBackend';
import {readBoundedD0Json} from '../../../../features/mvp/readBoundedD0Json';
const headers={'Cache-Control':'no-store'};
export async function GET(){
 try{
  const endpoint=`${localBackendOrigin()}/demo/v1/lifecycle/sample-projection`;
  const body=await readBoundedD0Json(endpoint,parseLifecycleProjection,8192);
  return Response.json(body,{headers});
 }catch{return Response.json({mode:'D0_LIFECYCLE_PROJECTION_HOLD'},{status:503,headers});}
}
