import {localBackendOrigin} from '../../../../features/mvp/localBackend';

export const dynamic = 'force-dynamic';

export async function GET() {
  try {
    const res = await fetch(`${localBackendOrigin()}/api/v1/pilot/events/stream`, {
      method: 'GET',
      headers: {Accept: 'text/event-stream'},
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(10000),
    });
    const text = await res.text();
    return new Response(text, {
      status: res.status,
      headers: {
        'Content-Type': 'text/event-stream',
        'Cache-Control': 'no-cache',
      },
    });
  } catch {
    return new Response('event: hold\ndata: {"reason":"PILOT_SSE_HOLD"}\n\n', {
      status: 503,
      headers: {'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache'},
    });
  }
}
