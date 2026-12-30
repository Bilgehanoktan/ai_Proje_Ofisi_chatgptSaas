"use client";
import {useCallback, useEffect, useState} from 'react';

type CommsDraftItem = {
  draft_id: string;
  kind: 'email_reply' | 'calendar_invite';
  subject: string;
  body_preview: string;
  recipient_label: string;
  status: string;
  send_allowed: boolean;
  created_at_epoch: number;
};

export default function CommsDraftsPanel() {
  const [drafts, setDrafts] = useState<CommsDraftItem[]>([]);
  const [kind, setKind] = useState<'email_reply' | 'calendar_invite'>('email_reply');
  const [recipient, setRecipient] = useState('');
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [authorized, setAuthorized] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const loadDrafts = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/operations/state', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        setAuthorized(true);
        const data = (await res.json()) as {comms_drafts?: {items?: CommsDraftItem[]}};
        if (Array.isArray(data.comms_drafts?.items)) {
          setDrafts(data.comms_drafts.items);
        }
      } else {
        setAuthorized(false);
        setDrafts([]);
      }
    } catch {
      setAuthorized(false);
      setDrafts([]);
    }
  }, []);

  useEffect(() => {
    void loadDrafts();
    const onAuth = () => void loadDrafts();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadDrafts]);

  async function handleCreateDraft() {
    if (!recipient.trim() || !subject.trim() || !body.trim()) return;
    setSaving(true);
    setNotice(null);
    try {
      const res = await fetch('/api/ceo/operations/comms/drafts', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          kind,
          recipient_label: recipient.trim(),
          subject: subject.trim(),
          body: body.trim(),
        }),
      });
      if (res.status === 201) {
        setRecipient('');
        setSubject('');
        setBody('');
        setNotice('Taslak kaydedildi · dış gönderim H01 onayı olmadan kapalıdır.');
        await loadDrafts();
      } else {
        const err = (await res.json()) as {reason?: string};
        setNotice(`Taslak reddedildi: ${err.reason ?? res.status}`);
      }
    } catch {
      setNotice('Backend bağlantısı kurulamadı.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="panel" aria-label="E-posta ve Takvim Taslakları" data-testid="comms-drafts-panel">
      <div className="bar">
        <div>
          <div className="eyebrow">SALT-OKUNUR İLETİŞİM KÖPRÜSÜ · H01 ONAYLI TASLAKLAR</div>
          <h2>E-posta &amp; Takvim Taslak Kutusu</h2>
          <p className="sub">
            Ajanlar yalnızca yanıt veya toplantı taslağı hazırlar. Dış gönderim ve davet çıkışı sistem gereği kapalıdır (`send_allowed=false`).
          </p>
        </div>
        <span className="pill" data-testid="comms-drafts-lock-pill">
          Gönderim Kapalı · H01 Onayı Gerekli ({drafts.length})
        </span>
      </div>

      {notice && (
        <div className="notice" style={{marginTop: '0.55rem'}}>
          {notice}
        </div>
      )}

      <div className="chips" style={{marginTop: '0.7rem', alignItems: 'center'}}>
        <select
          aria-label="Taslak türü"
          value={kind}
          onChange={e => setKind(e.target.value as 'email_reply' | 'calendar_invite')}
        >
          <option value="email_reply">E-posta Yanıt Taslağı</option>
          <option value="calendar_invite">Takvim Toplantı Taslağı</option>
        </select>
        <input
          type="text"
          className="ceo-input"
          placeholder={kind === 'email_reply' ? 'Alıcı etiketi...' : 'Katılımcılar...'}
          value={recipient}
          onChange={e => setRecipient(e.target.value)}
        />
        <input
          type="text"
          className="ceo-input"
          placeholder="Konu / Toplantı başlığı..."
          value={subject}
          onChange={e => setSubject(e.target.value)}
        />
        <input
          type="text"
          className="ceo-input"
          placeholder="Kısa taslak metni veya gündem..."
          value={body}
          onChange={e => setBody(e.target.value)}
        />
        <button
          type="button"
          className="btn-accent"
          data-testid="comms-draft-create-btn"
          disabled={!authorized || saving || !recipient.trim() || !subject.trim() || !body.trim()}
          onClick={() => void handleCreateDraft()}
        >
          {saving ? 'Kaydediliyor...' : 'Taslak Hazırla'}
        </button>
      </div>

      <div className="sectiongrid" style={{marginTop: '0.75rem'}} data-testid="comms-drafts-list">
        {drafts.map(d => (
          <article key={d.draft_id} className="item">
            <div className="bar">
              <h3 style={{margin: 0}}>
                {d.kind === 'email_reply' ? '✉️' : '📅'} {d.subject}
              </h3>
              <span className="pill">H01 Bekliyor</span>
            </div>
            <small>
              Alıcı / Katılımcı: <strong>{d.recipient_label}</strong> · Gönderim: Kapalı
            </small>
            <p style={{fontSize: '0.82rem', marginTop: '0.4rem'}}>{d.body_preview}</p>
          </article>
        ))}
        {drafts.length === 0 && <div className="empty">Bekleyen iletişim taslağı bulunmuyor.</div>}
      </div>
    </section>
  );
}
