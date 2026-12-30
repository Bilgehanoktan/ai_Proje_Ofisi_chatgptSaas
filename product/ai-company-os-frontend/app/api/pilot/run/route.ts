import {localBackendOrigin} from '../../../../features/mvp/localBackend';

export const dynamic = 'force-dynamic';
const headers = {'Cache-Control': 'no-store'};

export async function POST(request: Request) {
  try {
    const raw = await request.text();
    const res = await fetch(`${localBackendOrigin()}/api/v1/pilot/run`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json', Accept: 'application/json'},
      body: raw,
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(300000),
    });
    const text = await res.text();
    return new Response(text, {
      status: res.status,
      headers: {...headers, 'Content-Type': 'application/json'},
    });
  } catch {
    return Response.json({outcome: 'HOLD', reason: 'PILOT_BACKEND_UNREACHABLE'}, {status: 503, headers});
  }
}
