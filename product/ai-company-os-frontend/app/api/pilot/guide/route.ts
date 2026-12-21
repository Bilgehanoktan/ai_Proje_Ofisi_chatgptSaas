import {localBackendOrigin} from '../../../../features/mvp/localBackend';

export async function POST(request: Request) {
  const origin=request.headers.get('origin');
  if (!origin || !['http://127.0.0.1:3000','http://localhost:3000'].includes(origin)
      || new URL(origin).host!==request.headers.get('host')
      || !request.headers.get('content-type')?.startsWith('application/json')) {
    return Response.json({}, {status:403});
  }
  try {
    const body=await request.text();
    if (body.length>8000) return Response.json({}, {status:413});
    const response=await fetch(localBackendOrigin()+'/api/v1/pilot/guide',{
      method:'POST',body,headers:{'Content-Type':'application/json'},cache:'no-store',
      redirect:'error',signal:AbortSignal.timeout(200000)
    });
    return new Response(await response.text(),{status:response.status,
      headers:{'Content-Type':'application/json','Cache-Control':'no-store'}});
  } catch {
    return Response.json({}, {status:503});
  }
}
