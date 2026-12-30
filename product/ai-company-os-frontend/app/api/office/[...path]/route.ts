import {companyAuth} from '../../../../features/mvp/companySession';
import {localBackendOrigin} from '../../../../features/mvp/localBackend';

export const dynamic = 'force-dynamic';
const headers = {'Cache-Control': 'no-store'};

const ALLOWED_GET_PATTERNS = [
  /^projection$/,
  /^world\/overview$/,
  /^floors\/[a-zA-Z0-9_-]+\/snapshot$/,
  /^stream$/,
  /^themes$/,
  /^events$/,
  /^search$/,
  /^multi-agent\/runs$/,
];

const ALLOWED_POST_PATTERNS = [
  /^floors$/,
  /^floors\/[a-zA-Z0-9_-]+\/transition$/,
  /^departments$/,
  /^agents$/,
  /^agents\/[a-zA-Z0-9_-]+\/(approve|reject|retry)$/,
  /^placements\/move$/,
  /^route$/,
  /^multi-agent\/execute$/,
  /^themes\/validate$/,
];

function joinSafePath(segments: string[] | undefined): string | null {
  if (!Array.isArray(segments) || segments.length === 0 || segments.length > 5) return null;
  for (const seg of segments) {
    if (!/^[a-zA-Z0-9_-]{1,64}$/.test(seg)) return null;
  }
  return segments.join('/');
}

export async function GET(request: Request, context: {params: Promise<{path: string[]}>}) {
  const {path} = await context.params;
  const rel = joinSafePath(path);
  if (!rel || !ALLOWED_GET_PATTERNS.some(re => re.test(rel))) {
    return Response.json({outcome: 'REJECTED', reason: 'OFFICE_ROUTE_NOT_ALLOWED'}, {status: 404, headers});
  }
  try {
    const url = new URL(request.url);
    const qs = url.search ? url.search : '';
    const isSse = rel === 'stream';
    const res = await fetch(`${localBackendOrigin()}/api/v1/office/${rel}${qs}`, {
      method: 'GET',
      headers: {...companyAuth(request), Accept: isSse ? 'text/event-stream' : 'application/json'},
      cache: 'no-store',
      redirect: 'error',
      signal: isSse ? request.signal : AbortSignal.timeout(10000),
    });
    if (isSse) {
      return new Response(res.body, {
        status: res.status,
        headers: {
          'Content-Type': 'text/event-stream; charset=utf-8',
          'Cache-Control': 'no-cache, no-transform',
          Connection: 'keep-alive',
          'X-Accel-Buffering': 'no',
        },
      });
    }
    const text = await res.text();
    return new Response(text, {
      status: res.status,
      headers: {...headers, 'Content-Type': 'application/json'},
    });
  } catch {
    return Response.json({outcome: 'HOLD', reason: 'OFFICE_BACKEND_UNREACHABLE'}, {status: 503, headers});
  }
}

export async function POST(request: Request, context: {params: Promise<{path: string[]}>}) {
  const {path} = await context.params;
  const rel = joinSafePath(path);
  if (!rel || !ALLOWED_POST_PATTERNS.some(re => re.test(rel))) {
    return Response.json({outcome: 'REJECTED', reason: 'OFFICE_ROUTE_NOT_ALLOWED'}, {status: 404, headers});
  }
  try {
    const raw = await request.text();
    const timeoutMs = rel === 'multi-agent/execute' ? 360000 : 10000;
    const res = await fetch(`${localBackendOrigin()}/api/v1/office/${rel}`, {
      method: 'POST',
      headers: {...companyAuth(request), 'Content-Type': 'application/json', Accept: 'application/json'},
      body: raw,
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(timeoutMs),
    });
    const text = await res.text();
    return new Response(text, {
      status: res.status,
      headers: {...headers, 'Content-Type': 'application/json'},
    });
  } catch {
    return Response.json({outcome: 'HOLD', reason: 'OFFICE_BACKEND_UNREACHABLE'}, {status: 503, headers});
  }
}
