// The IAM host issues the cookie. No identity, grant or session is created here.
function isLoopbackHost(host: string | null): boolean {
  if (!host) return false;
  return /^(127\.0\.0\.1|localhost)(:\d{2,5})?$/i.test(host.trim());
}

export function companyAuth(request: Request): Record<string, string> {
  const auth = request.headers.get('authorization');
  const rawCookies = (request.headers.get('cookie') || '').split(';').map(v => v.trim());
  const prodCookies = rawCookies.filter(v => v.startsWith('__Host-aios-session='));
  const localCookies = rawCookies.filter(v => v.startsWith('aios-local-session='));

  if (auth !== null) {
    return !prodCookies.length && /^Bearer [A-Za-z0-9_-]{43}$/.test(auth)
      ? {Authorization: auth}
      : {};
  }

  if (request.headers.get('sec-fetch-site') !== 'same-origin') return {};

  // Production HTTPS __Host- cookie path
  if (prodCookies.length === 1) {
    if (request.method !== 'GET') {
      const origin = request.headers.get('origin');
      if (!origin || new URL(origin).host !== request.headers.get('host') || new URL(origin).protocol !== 'https:') {
        return {};
      }
    }
    const token = prodCookies[0].slice('__Host-aios-session='.length);
    return /^[A-Za-z0-9_-]{43}$/.test(token) ? {Authorization: 'Bearer ' + token} : {};
  }

  // Loopback-only HTTP local H01 CEO session cookie path
  const host = request.headers.get('host');
  if (localCookies.length === 1 && isLoopbackHost(host)) {
    if (request.method !== 'GET') {
      const origin = request.headers.get('origin');
      if (!origin) return {};
      const parsed = new URL(origin);
      if (parsed.host !== host || !['http:', 'https:'].includes(parsed.protocol)) return {};
    }
    const token = localCookies[0].slice('aios-local-session='.length);
    return /^[A-Za-z0-9_-]{43}$/.test(token) ? {Authorization: 'Bearer ' + token} : {};
  }

  return {};
}
