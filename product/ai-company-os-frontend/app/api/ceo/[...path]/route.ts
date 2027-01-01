import {companyAuth} from '../../../../features/mvp/companySession';
import {localBackendOrigin} from '../../../../features/mvp/localBackend';

export const dynamic = 'force-dynamic';
const headers = {'Cache-Control': 'no-store'};

const ALLOWED_GET_PATTERNS = [
  /^cmux-status$/,
  /^summary$/,
  /^history$/,
  /^knowledge$/,
  /^services$/,
  /^catalog\/agents$/,
  /^directives$/,
  /^directives\/stream$/,
  /^decisions$/,
  /^operations\/state$/,
  /^operations\/artifacts$/,
  /^operations\/artifacts\/export$/,
  /^operations\/scorecard$/,
  /^operations\/agents$/,
  /^operations\/agents\/[a-zA-Z0-9_-]+\/dossier$/,
  /^operations\/ai-ceo-monitor$/,
  /^operations\/technical-audit$/,
  /^operations\/rag\/documents$/,
  /^operations\/routines$/,
  /^operations\/playbooks$/,
  /^operations\/readiness$/,
  /^ai-ceo\/policy$/,
  /^ai-ceo\/queue$/,
  /^ai-ceo\/(briefing|approval-queue)$/,
  /^factory\/runs$/,
  /^factory\/runs\/[a-zA-Z0-9_-]+$/,
];

const ALLOWED_POST_PATTERNS = [
  /^operations\/(plan|halt|resume)$/,
  /^catalog\/recommend$/,
  /^catalog\/hire-department-leads$/,
  /^catalog\/hire-all$/,
  /^catalog\/agents\/[a-zA-Z0-9_-]+\/hire$/,
  /^directives\/dispatch$/,
  /^directives\/simulate$/,
  /^directives\/[a-zA-Z0-9_-]+\/revise$/,
  /^decisions\/[a-zA-Z0-9_-]+\/resolve$/,
  /^operations\/controls$/,
  /^operations\/proposals\/[a-zA-Z0-9_-]+\/snooze$/,
  /^operations\/comms\/drafts$/,
  /^operations\/rag\/index$/,
  /^operations\/rag\/search$/,
  /^operations\/routines$/,
  /^operations\/routines\/tick$/,
  /^operations\/routines\/[a-zA-Z0-9_-]+\/(pause|run)$/,
  /^operations\/playbooks$/,
  /^operations\/playbooks\/[a-zA-Z0-9_-]+\/run$/,
  /^operations\/sandbox\/eval$/,
  /^operations\/readiness\/(signoff|witness-proof|h01-final)$/,
  /^ai-ceo\/(policy|plan|execute)$/,
  /^ai-ceo\/queue\/(control|dispatch|run)$/,
  /^ai-ceo\/proactive\/trigger$/,
  /^factory\/runs$/,
  /^factory\/runs\/[a-zA-Z0-9_-]+\/(apply|rollback|reject)$/,
];

function joinSafePath(segments: string[] | undefined): string | null {
  if (!Array.isArray(segments) || segments.length === 0 || segments.length > 5) return null;
  for (const seg of segments) {
    if (!/^[a-zA-Z0-9_-]{1,80}$/.test(seg)) return null;
  }
  return segments.join('/');
}

export async function GET(request: Request, context: {params: Promise<{path: string[]}>}) {
  const {path} = await context.params;
  const rel = joinSafePath(path);
  if (!rel || !ALLOWED_GET_PATTERNS.some(re => re.test(rel))) {
    return Response.json({outcome: 'REJECTED', reason: 'CEO_ROUTE_NOT_ALLOWED'}, {status: 404, headers});
  }
  try {
    const url = new URL(request.url);
    const qs = url.search ? url.search : '';
    const isSse = rel === 'directives/stream';
    const res = await fetch(`${localBackendOrigin()}/api/v1/ceo/${rel}${qs}`, {
      method: 'GET',
      headers: {...companyAuth(request), Accept: isSse ? 'text/event-stream' : 'application/json'},
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(rel === 'ai-ceo/queue' ? 150000 : 30000),
    });
    const text = await res.text();
    return new Response(text, {
      status: res.status,
      headers: {...headers, 'Content-Type': isSse ? 'text/event-stream; charset=utf-8' : 'application/json'},
    });
  } catch {
    return Response.json({outcome: 'HOLD', reason: 'CEO_BACKEND_UNREACHABLE'}, {status: 503, headers});
  }
}

export async function POST(request: Request, context: {params: Promise<{path: string[]}>}) {
  const {path} = await context.params;
  const rel = joinSafePath(path);
  if (!rel || !ALLOWED_POST_PATTERNS.some(re => re.test(rel))) {
    return Response.json({outcome: 'REJECTED', reason: 'CEO_ROUTE_NOT_ALLOWED'}, {status: 404, headers});
  }
  try {
    const raw = await request.text();
    const timeoutMs =
      rel === 'directives/dispatch' || rel.startsWith('ai-ceo/queue/') || rel === 'ai-ceo/execute' || rel.endsWith('/revise') || rel === 'factory/runs'
        ? 480000
        : rel === 'catalog/hire-all' || rel.startsWith('factory/runs/')
          ? 30000
          : 10000;
    const res = await fetch(`${localBackendOrigin()}/api/v1/ceo/${rel}`, {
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
    return Response.json({outcome: 'HOLD', reason: 'CEO_BACKEND_UNREACHABLE'}, {status: 503, headers});
  }
}
