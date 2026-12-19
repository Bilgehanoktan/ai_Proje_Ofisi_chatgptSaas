import {localBackendOrigin} from '../../../../features/mvp/localBackend';

export const dynamic = 'force-dynamic';
const headers = {'Cache-Control': 'no-store'};

export async function GET() {
  try {
    const res = await fetch(`${localBackendOrigin()}/api/v1/commercial/status`, {
      method: 'GET',
      headers: {Accept: 'application/json'},
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(5000),
    });
    const text = await res.text();
    return new Response(text, {status: res.status, headers: {...headers, 'Content-Type': 'application/json'}});
  } catch {
    return Response.json({outcome: 'HOLD', reason: 'COMMERCIAL_STATUS_HOLD'}, {status: 503, headers});
  }
}
