'use client';
import {useCallback, useEffect, useState} from 'react';

type AuthState = {
  configured: boolean;
  authenticated: boolean;
  principal_id: string | null;
};

export default function CeoSessionBar({onAuthChanged}: {onAuthChanged: () => void}) {
  const [state, setState] = useState<AuthState | null>(null);
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const loadStatus = useCallback(async () => {
    try {
      const res = await fetch('/api/auth/status', {method: 'GET', cache: 'no-store'});
      if (res.ok) {
        const data = (await res.json()) as AuthState;
        setState(data);
      }
    } catch {
      // keep silent when local auth is not enabled
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    if (!state) return;
    if (!state.configured) {
      if (password.length < 8) {
        setError('Parola en az 8 karakter olmalıdır.');
        return;
      }
      if (password !== confirm) {
        setError('Parolalar eşleşmiyor.');
        return;
      }
    }
    setBusy(true);
    try {
      const action = state.configured ? 'login' : 'setup';
      const res = await fetch(`/api/auth/${action}`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        cache: 'no-store',
        body: JSON.stringify({password}),
      });
      const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
      if (res.ok && data.authenticated) {
        setState({
          configured: true,
          authenticated: true,
          principal_id: String(data.principal_id ?? 'human-ceo-h01'),
        });
        setPassword('');
        setConfirm('');
        setOpen(false);
        if (typeof window !== 'undefined') window.dispatchEvent(new Event('aicos:auth-changed'));
        onAuthChanged();
      } else if (res.status === 401) {
        setError('Parola hatalı.');
      } else if (res.status === 409) {
        await loadStatus();
        setError('Kurulum zaten yapılmış; lütfen giriş yapın.');
      } else {
        setError(String(data.detail ?? data.reason ?? `Hata (${res.status})`));
      }
    } catch {
      setError('Oturum sunucusuna ulaşılamadı.');
    } finally {
      setBusy(false);
    }
  }

  async function handleLogout() {
    setBusy(true);
    try {
      await fetch('/api/auth/logout', {method: 'POST', cache: 'no-store'});
      setState(prev => ({configured: prev?.configured ?? true, authenticated: false, principal_id: null}));
      if (typeof window !== 'undefined') window.dispatchEvent(new Event('aicos:auth-changed'));
      onAuthChanged();
    } finally {
      setBusy(false);
    }
  }

  if (!state) return null;

  return (
    <div style={{position: 'relative', display: 'inline-flex', alignItems: 'center', gap: '8px'}} data-testid="ceo-session-bar">
      {state.authenticated ? (
        <>
          <span
            className="pill"
            data-testid="ceo-session-active-pill"
            style={{
              background: 'rgba(16,185,129,0.14)',
              borderColor: 'rgba(16,185,129,0.45)',
              color: '#6ee7b7',
              fontWeight: 650,
            }}
          >
            ● H01 CEO Aktif
          </span>
          <button type="button" disabled={busy} onClick={() => void handleLogout()} data-testid="ceo-logout-btn">
            Çıkış
          </button>
        </>
      ) : (
        <button
          type="button"
          className="btn-accent"
          data-testid="ceo-login-toggle-btn"
          onClick={() => {
            setError('');
            setOpen(v => !v);
          }}
        >
          {state.configured ? 'H01 CEO Girişi' : 'H01 CEO Oturumu Kur'}
        </button>
      )}

      {open && !state.authenticated && (
        <form
          onSubmit={e => void handleSubmit(e)}
          data-testid="ceo-login-popover"
          style={{
            position: 'absolute',
            top: 'calc(100% + 8px)',
            right: 0,
            zIndex: 50,
            width: 'min(340px, 90vw)',
            padding: '16px',
            borderRadius: '14px',
            background: 'var(--panel, #131e2e)',
            border: '1px solid rgba(139,124,246,0.45)',
            boxShadow: '0 16px 40px rgba(0,0,0,0.48)',
            display: 'grid',
            gap: '10px',
          }}
        >
          <strong style={{fontSize: '0.95rem'}}>
            {state.configured ? 'H01 İnsan CEO Girişi' : 'İlk Kurulum: H01 CEO Parolası Belirle'}
          </strong>
          <small style={{opacity: 0.85, lineHeight: 1.45}}>
            {state.configured
              ? 'Ekip (267 uzman), Kararlar, Görev Geçmişi ve Canlı Şirket Ofisini yönetmek için yerel CEO oturumu açın.'
              : 'Yerel PostgreSQL T02 IAM oturumu için en az 8 karakterli bir CEO parolası belirleyin. Parola yalnızca tuzlanmış hash olarak saklanır.'}
          </small>
          <input
            type="password"
            aria-label="H01 CEO parolası"
            data-testid="ceo-password-input"
            placeholder="H01 CEO parolası (en az 8 karakter)"
            value={password}
            onChange={e => setPassword(e.target.value)}
            autoComplete={state.configured ? 'current-password' : 'new-password'}
            className="ceo-input"
            disabled={busy}
            required
          />
          {!state.configured && (
            <input
              type="password"
              aria-label="Parolayı doğrula"
              data-testid="ceo-password-confirm"
              placeholder="Parolayı tekrar yazın"
              value={confirm}
              onChange={e => setConfirm(e.target.value)}
              autoComplete="new-password"
              className="ceo-input"
              disabled={busy}
              required
            />
          )}
          {error && (
            <div role="alert" style={{color: '#fca5a5', fontSize: '0.82rem'}}>
              {error}
            </div>
          )}
          <div style={{display: 'flex', gap: '8px', justifyContent: 'flex-end'}}>
            <button type="button" disabled={busy} onClick={() => setOpen(false)}>
              Vazgeç
            </button>
            <button type="submit" className="btn-accent" disabled={busy} data-testid="ceo-login-submit-btn">
              {busy ? 'Doğrulanıyor…' : state.configured ? 'Oturumu Aç' : 'Kur ve Oturumu Aç'}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
