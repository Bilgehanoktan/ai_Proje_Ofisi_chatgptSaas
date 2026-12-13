import {localBackendPort} from '../../../../features/mvp/localBackend';
import {beforeDeadline,cancelResponse} from '../../../../features/mvp/readBoundedD0Json';

export const dynamic = 'force-dynamic';
const NO_STORE = {'Cache-Control': 'no-store'};
const ALLOWED_DOMAINS = new Set(['memory', 'projects', 'organization', 'agents', 'finance']);

export async function GET(
  request: Request,
  context: {params: Promise<{domain: string}>},
) {
  try {
    const {domain} = await context.params;
    if (!ALLOWED_DOMAINS.has(domain)) {
      return Response.json({outcome: 'REJECTED', reason: 'INVALID_STUDIO_DOMAIN'}, {status: 422, headers: NO_STORE});
    }
    const url = new URL(request.url);
    if (url.searchParams.has('now_epoch')) {
      return Response.json({outcome: 'REJECTED', reason: 'CLIENT_CLOCK_FORBIDDEN'}, {status: 422, headers: NO_STORE});
    }
    const cred = request.headers.get('x-session-credential') ?? '';
    if (!cred) {
      return Response.json({outcome: 'DENIED', reason: 'T02_AUTHZ_DENIED'}, {status: 403, headers: NO_STORE});
    }
    const qs = new URLSearchParams();
    for (const key of [
      'tenant_id',
      'company_id',
      'environment_id',
      'project_id',
      'expected_issuer_ref',
      'workitem_id',
      'expected_plan_revision',
      'expected_provenance_digest',
      'expected_membership_revision',
    ]) {
      const val = url.searchParams.get(key);
      if (val !== null && val !== '') qs.set(key, val);
    }
    const signal = AbortSignal.timeout(2500);
    const target = `http://127.0.0.1:${localBackendPort()}/api/v1/studios/${domain}?${qs.toString()}`;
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
    return Response.json({outcome: 'HOLD', reason: 'LIVE_STUDIO_PROXY_HOLD'}, {status: 503, headers: NO_STORE});
  }
}
