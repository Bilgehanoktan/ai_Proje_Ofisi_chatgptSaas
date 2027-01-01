import {companyAuth} from '../../../../../../../features/mvp/companySession';
import {localBackendOrigin} from '../../../../../../../features/mvp/localBackend';

export const dynamic = 'force-dynamic';
const noStore = {'Cache-Control': 'no-store'};

export async function GET(
  request: Request,
  context: {params: Promise<{runId: string; file: string[]}>},
) {
  const {runId, file} = await context.params;
  if (!/^[a-zA-Z0-9_-]{4,80}$/.test(runId) || !Array.isArray(file) || file.length === 0 || file.length > 6) {
    return Response.json({outcome: 'REJECTED', reason: 'PREVIEW_PATH_FORBIDDEN'}, {status: 403, headers: noStore});
  }
  for (const seg of file) {
    if (!/^[a-zA-Z0-9._-]{1,80}$/.test(seg) || seg === '.' || seg === '..') {
      return Response.json({outcome: 'REJECTED', reason: 'PREVIEW_PATH_FORBIDDEN'}, {status: 403, headers: noStore});
    }
  }
  try {
    const res = await fetch(
      `${localBackendOrigin()}/api/v1/ceo/factory/runs/${encodeURIComponent(runId)}/preview/${file.map(encodeURIComponent).join('/')}`,
      {
        method: 'GET',
        headers: companyAuth(request),
        cache: 'no-store',
        redirect: 'error',
        signal: AbortSignal.timeout(15000),
      },
    );
    const body = await res.arrayBuffer();
    const headers = new Headers(noStore);
    const ct = res.headers.get('content-type');
    const csp = res.headers.get('content-security-policy');
    const xcto = res.headers.get('x-content-type-options');
    if (ct) headers.set('Content-Type', ct);
    if (csp) headers.set('Content-Security-Policy', csp);
    if (xcto) headers.set('X-Content-Type-Options', xcto);
    return new Response(body, {status: res.status, headers});
  } catch {
    return Response.json({outcome: 'HOLD', reason: 'CEO_BACKEND_UNREACHABLE'}, {status: 503, headers: noStore});
  }
}
