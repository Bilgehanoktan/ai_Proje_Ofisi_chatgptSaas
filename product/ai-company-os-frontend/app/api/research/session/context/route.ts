import {localBackendPort} from '../../../../../features/mvp/localBackend';
import {beforeDeadline,cancelResponse} from '../../../../../features/mvp/readBoundedD0Json';

export const dynamic = 'force-dynamic';
const NO_STORE = {'Cache-Control': 'no-store'};

export async function GET(request: Request) {
  try {
    const url = new URL(request.url);
    if (url.searchParams.has('now_epoch')) {
      return Response.json({outcome: 'REJECTED', reason: 'CLIENT_CLOCK_FORBIDDEN'}, {status: 422, headers: NO_STORE});
    }
    const cred = request.headers.get('x-session-credential') ?? '';
    if (!cred) {
      return Response.json({outcome: 'DENIED', reason: 'T02_AUTHZ_DENIED'}, {status: 403, headers: NO_STORE});
    }
    const signal = AbortSignal.timeout(2500);
    const target = `http://127.0.0.1:${localBackendPort()}/api/v1/research/session/context`;
    const res = await beforeDeadline(
      fetch(target, {
        method: 'GET',
        cache: 'no-store',
        redirect: 'error',
        signal,
        headers: {'X-Session-Credential': cred, Accept: 'application/json'},
      }),
      signal,
      cancelResponse,
    );
    const text = await res.text();
    return new Response(text, {
      status: res.status,
      headers: {...NO_STORE, 'Content-Type': 'application/json; charset=utf-8'},
    });
  } catch {
    return Response.json({outcome: 'HOLD', reason: 'RESEARCH_SESSION_CONTEXT_PROXY_HOLD'}, {status: 503, headers: NO_STORE});
  }
}
