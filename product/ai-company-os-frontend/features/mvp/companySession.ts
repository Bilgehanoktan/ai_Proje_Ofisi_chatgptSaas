// The IAM host issues the cookie. No identity, grant or session is created here.
export function companyAuth(request: Request): Record<string, string> {
  const auth = request.headers.get('authorization');
  const cookies = (request.headers.get('cookie') || '').split(';')
    .map(v => v.trim()).filter(v => v.startsWith('__Host-aios-session='));
  if (auth !== null) {
    return !cookies.length && /^Bearer [A-Za-z0-9_-]{43}$/.test(auth)
      ? {Authorization: auth} : {};
  }
  if (cookies.length !== 1 || request.headers.get('sec-fetch-site') !== 'same-origin') return {};
  if (request.method !== 'GET') {
    const origin = request.headers.get('origin');
    if (!origin || new URL(origin).host !== request.headers.get('host') ||
        new URL(origin).protocol !== 'https:') return {};
  }
  const token = cookies[0].slice('__Host-aios-session='.length);
  return /^[A-Za-z0-9_-]{43}$/.test(token) ? {Authorization: 'Bearer ' + token} : {};
}
