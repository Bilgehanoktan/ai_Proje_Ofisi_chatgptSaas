import {companyAuth} from '../../../../features/mvp/companySession';
import {localBackendOrigin} from '../../../../features/mvp/localBackend';

export const dynamic = 'force-dynamic';

const NO_STORE = {'Cache-Control': 'no-store'};

function isValidLocalOrigin(request: Request): boolean {
  const host = request.headers.get('host') || '';
  if (!/^(127\.0\.0\.1|localhost)(:\d{2,5})?$/i.test(host)) return false;
  if (request.method !== 'GET') {
    const origin = request.headers.get('origin');
    if (!origin) return false;
    try {
      const parsed = new URL(origin);
      if (parsed.host !== host || !['http:', 'https:'].includes(parsed.protocol)) return false;
    } catch {
      return false;
    }
  }
  return true;
}

function buildSessionCookie(token: string, maxAgeSeconds: number, isHttps: boolean): string {
  if (isHttps) {
    return `__Host-aios-session=${token}; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=${maxAgeSeconds}`;
  }
  return `aios-local-session=${token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=${maxAgeSeconds}`;
}

function clearSessionCookie(isHttps: boolean): string {
  if (isHttps) {
    return `__Host-aios-session=; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=0`;
  }
  return `aios-local-session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0`;
}

export async function GET(request: Request, context: {params: Promise<{action: string}>}) {
  const {action} = await context.params;
  if (action !== 'status') {
    return Response.json({reason: 'AUTH_ROUTE_NOT_ALLOWED'}, {status: 404, headers: NO_STORE});
  }
  if (!isValidLocalOrigin(request)) {
    return Response.json({configured: false, authenticated: false, principal_id: null}, {status: 403, headers: NO_STORE});
  }
  try {
    const res = await fetch(`${localBackendOrigin()}/api/v1/auth/status`, {
      method: 'GET',
      headers: {...companyAuth(request), Accept: 'application/json'},
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(5000),
    });
    const text = await res.text();
    return new Response(text, {
      status: res.status,
      headers: {...NO_STORE, 'Content-Type': 'application/json'},
    });
  } catch {
    return Response.json({configured: false, authenticated: false, principal_id: null, reason: 'AUTH_BACKEND_UNREACHABLE'}, {status: 503, headers: NO_STORE});
  }
}

export async function POST(request: Request, context: {params: Promise<{action: string}>}) {
  const {action} = await context.params;
  if (!['setup', 'login', 'logout'].includes(action)) {
    return Response.json({reason: 'AUTH_ROUTE_NOT_ALLOWED'}, {status: 404, headers: NO_STORE});
  }
  if (!isValidLocalOrigin(request)) {
    return Response.json({reason: 'ORIGIN_NOT_ALLOWED'}, {status: 403, headers: NO_STORE});
  }
  const origin = request.headers.get('origin') || '';
  const isHttps = origin.startsWith('https://');

  try {
    const raw = action === 'logout' ? '{}' : await request.text();
    const res = await fetch(`${localBackendOrigin()}/api/v1/auth/${action}`, {
      method: 'POST',
      headers: {...companyAuth(request), 'Content-Type': 'application/json', Accept: 'application/json'},
      body: raw,
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(8000),
    });
    const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
    const respHeaders = new Headers({...NO_STORE, 'Content-Type': 'application/json'});

    if (action === 'logout') {
      respHeaders.set('Set-Cookie', clearSessionCookie(isHttps));
      return new Response(JSON.stringify({authenticated: false, revoked: Boolean(data.revoked)}), {
        status: res.status,
        headers: respHeaders,
      });
    }

    if ((res.status === 200 || res.status === 201) && typeof data.token === 'string') {
      const ttl = typeof data.expires_in_seconds === 'number' ? data.expires_in_seconds : 28800;
      respHeaders.set('Set-Cookie', buildSessionCookie(data.token, ttl, isHttps));
      // Never leak the raw session token to client-side JS; keep it strictly in the HttpOnly cookie.
      const safeBody = {
        configured: Boolean(data.configured),
        authenticated: Boolean(data.authenticated),
        principal_id: data.principal_id ?? null,
      };
      return new Response(JSON.stringify(safeBody), {status: res.status, headers: respHeaders});
    }

    return new Response(JSON.stringify(data), {status: res.status, headers: respHeaders});
  } catch {
    return Response.json({reason: 'AUTH_BACKEND_UNREACHABLE'}, {status: 503, headers: NO_STORE});
  }
}
