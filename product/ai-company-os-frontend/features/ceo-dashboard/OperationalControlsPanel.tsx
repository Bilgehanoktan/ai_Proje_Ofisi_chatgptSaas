"use client";
import {useEffect, useId, useState} from 'react';
import styles from './OperationalControlsPanel.module.css';

const DOMAIN_RE = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/;
const BLOCKED_HOSTS = new Set(['localhost', '127.0.0.1', '0.0.0.0']);

export function validateAllowlistDomain(raw: string): {ok: true; domain: string} | {ok: false; reason: string} {
  const cleaned = raw.trim().toLowerCase().replace(/\.$/, '');
  if (!cleaned) return {ok: false, reason: 'Alan adı boş olamaz.'};
  if (cleaned.includes('://') || cleaned.includes('/') || cleaned.includes('*') || cleaned.includes(' ')) {
    return {ok: false, reason: 'Yalnızca çıplak alan adı girin (ör. tuik.gov.tr); protokol veya * kullanmayın.'};
  }
  if (BLOCKED_HOSTS.has(cleaned) || cleaned.startsWith('192.168.') || cleaned.startsWith('10.') || cleaned.startsWith('169.254.')) {
    return {ok: false, reason: 'Yerel veya iç ağ adresleri SSRF koruması nedeniyle engellidir.'};
  }
  if (!DOMAIN_RE.test(cleaned)) {
    return {ok: false, reason: 'Geçerli bir alan adı biçimi girin (ör. tcmb.gov.tr).'};
  }
  return {ok: true, domain: cleaned};
}

export default function OperationalControlsPanel() {
  const domainInputId = useId();
  const channelId = useId();
  const cooldownId = useId();

  const [egressDraftEnabled, setEgressDraftEnabled] = useState(false);
  const [domains, setDomains] = useState<string[]>(['tuik.gov.tr', 'tcmb.gov.tr', 'resmigazete.gov.tr']);
  const [domainInput, setDomainInput] = useState('');
  const [domainError, setDomainError] = useState<string | null>(null);

  const [channel, setChannel] = useState<'local_log' | 'telegram' | 'slack' | 'mobile_push'>('local_log');
  const [cooldownMin, setCooldownMin] = useState('5');
  const [liveNotifyDraft, setLiveNotifyDraft] = useState(false);
  const [events, setEvents] = useState({
    approvalPending: true,
    agentError: true,
    budgetWarn: true,
    securityHold: true,
  });
  const [authorized, setAuthorized] = useState(false);
  const [syncNotice, setSyncNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function loadControls() {
      try {
        const res = await fetch('/api/ceo/operations/state', {method: 'GET', cache: 'no-store'});
        if (!active) return;
        if (res.status === 401 || res.status === 403) {
          setAuthorized(false);
          setSyncNotice('Tercihleri görüntülemek ve değiştirmek için üst çubuktan H01 CEO oturumu açın.');
          return;
        }
        if (res.status !== 200) {
          setAuthorized(false);
          return;
        }
        const data = (await res.json()) as {
          controls?: {
            egress_draft_enabled?: boolean;
            allowed_domains?: string[];
            alert_channel?: 'local_log' | 'telegram' | 'slack' | 'mobile_push';
            cooldown_minutes?: number;
            live_notify_draft?: boolean;
            events?: typeof events;
          };
        };
        const c = data.controls;
        setAuthorized(true);
        setSyncNotice(null);
        if (!c) return;
        if (typeof c.egress_draft_enabled === 'boolean') setEgressDraftEnabled(c.egress_draft_enabled);
        if (Array.isArray(c.allowed_domains)) setDomains(c.allowed_domains);
        if (c.alert_channel) setChannel(c.alert_channel);
        if (typeof c.cooldown_minutes === 'number') setCooldownMin(String(c.cooldown_minutes));
        if (typeof c.live_notify_draft === 'boolean') setLiveNotifyDraft(c.live_notify_draft);
        if (c.events) setEvents(c.events);
      } catch {
        if (active) setAuthorized(false);
      }
    }
    void loadControls();
    const onAuth = () => void loadControls();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => {
      active = false;
      window.removeEventListener('aicos:auth-changed', onAuth);
    };
  }, []);

  async function persistControls(next: {
    egress_draft_enabled?: boolean;
    allowed_domains?: string[];
    alert_channel?: string;
    cooldown_minutes?: number;
    live_notify_draft?: boolean;
    events?: typeof events;
  }) {
    if (!authorized) {
      setSyncNotice('Değişiklik yapmak için H01 CEO oturumu gerekli.');
      return;
    }
    try {
      const res = await fetch('/api/ceo/operations/controls', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify(next),
      });
      if (res.status === 200) {
        setSyncNotice('Taslak ayarlar canlı şirket oturumuyla eşitlendi.');
      } else if (res.status === 401 || res.status === 403) {
        setAuthorized(false);
        setSyncNotice('Yetki gerekli: H01 CEO oturumu açılmadan ayar değiştirilemez.');
      } else {
        setSyncNotice('Ayarlar kaydedilemedi (backend doğrulaması reddedildi).');
      }
    } catch {
      setSyncNotice('Backend erişilemiyor; değişiklik kaydedilmedi.');
    }
  }

  function addDomain() {
    const check = validateAllowlistDomain(domainInput);
    if (!check.ok) {
      setDomainError(check.reason);
      return;
    }
    if (domains.includes(check.domain)) {
      setDomainError('Bu alan adı listede zaten var.');
      return;
    }
    const nextDomains = [...domains, check.domain];
    setDomains(nextDomains);
    setDomainInput('');
    setDomainError(null);
    void persistControls({allowed_domains: nextDomains});
  }

  function removeDomain(target: string) {
    const nextDomains = domains.filter(d => d !== target);
    setDomains(nextDomains);
    void persistControls({allowed_domains: nextDomains});
  }

  return (
    <section
      className={styles.wrapper}
      aria-label="Operasyonel izin ve bildirim ayarları"
      data-testid="operational-controls-panel"
    >
      <article className={styles.card}>
        <div className={styles.cardHead}>
          <div>
            <div className="eyebrow">PAZAR ARAŞTIRMASI KAPISI</div>
            <h3 className={styles.cardTitle}>Salt-Okunur Web İzin Listesi</h3>
          </div>
          <button
            type="button"
            disabled={!authorized}
            aria-pressed={egressDraftEnabled}
            onClick={() => {
              const nextVal = !egressDraftEnabled;
              setEgressDraftEnabled(nextVal);
              void persistControls({egress_draft_enabled: nextVal});
            }}
            data-testid="egress-draft-toggle"
          >
            {egressDraftEnabled ? 'Taslak: Açık (GET)' : 'Kapalı · Güvenli'}
          </button>
        </div>

        <p className={styles.desc}>
          Yalnızca <strong>research</strong> departmanı HTTPS + GET ile aşağıdaki güvenilir kaynakları okuyabilir; gelen veriler QA + H01 onayına düşer.
        </p>

        <div className={styles.inputRow}>
          <label className="skip-link" htmlFor={domainInputId}>İzinli alan adı ekle</label>
          <input
            id={domainInputId}
            type="text"
            disabled={!authorized}
            value={domainInput}
            onChange={e => setDomainInput(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter') {
                e.preventDefault();
                addDomain();
              }
            }}
            placeholder="ör. statista.com"
          />
          <button type="button" disabled={!authorized} onClick={addDomain}>Ekle</button>
        </div>

        {domainError && <div className={styles.error} role="alert">{domainError}</div>}

        <div className={styles.tagList}>
          {domains.map(d => (
            <span className={styles.tag} key={d}>
              {d}
              <button type="button" disabled={!authorized} aria-label={`${d} kaldır`} onClick={() => removeDomain(d)}>×</button>
            </span>
          ))}
        </div>

        <div className={styles.metaRow}>
          <span>Kota: 10 istek / görev</span>
          <span>Boyut tavanı: 256 KB</span>
          <span>SSRF &amp; iç ağ koruması: Aktif</span>
        </div>
      </article>

      <article className={styles.card}>
        <div className={styles.cardHead}>
          <div>
            <div className="eyebrow">H01 MÜDAHALE VE UYARI</div>
            <h3 className={styles.cardTitle}>Bildirim ve Eskalasyon Kanalları</h3>
          </div>
          <button
            type="button"
            disabled={!authorized}
            aria-pressed={liveNotifyDraft}
            onClick={() => {
              const nextVal = !liveNotifyDraft;
              setLiveNotifyDraft(nextVal);
              void persistControls({live_notify_draft: nextVal});
            }}
            data-testid="notify-draft-toggle"
          >
            {liveNotifyDraft ? 'Taslak: Canlı Aktif' : 'Yalnızca Yerel Kayıt'}
          </button>
        </div>

        <p className={styles.desc}>
          Bilgisayar başında olmadığınızda kritik olaylar tekilleştirilmiş (cooldown) bildirimle seçili kanala yönlendirilir.
        </p>

        <div className={styles.inputRow}>
          <label className="skip-link" htmlFor={channelId}>Bildirim kanalı</label>
          <select
            id={channelId}
            disabled={!authorized}
            className={styles.select}
            value={channel}
            onChange={e => {
              const nextChan = e.target.value as typeof channel;
              setChannel(nextChan);
              void persistControls({alert_channel: nextChan});
            }}
          >
            <option value="local_log">Yerel Kayıt (Varsayılan)</option>
            <option value="telegram">Telegram (H01 Bot)</option>
            <option value="slack">Slack (CEO Kanalı)</option>
            <option value="mobile_push">Mobil Bildirim</option>
          </select>

          <label className="skip-link" htmlFor={cooldownId}>Tekilleştirme süresi</label>
          <select
            id={cooldownId}
            disabled={!authorized}
            className={styles.select}
            value={cooldownMin}
            onChange={e => {
              setCooldownMin(e.target.value);
              void persistControls({cooldown_minutes: Number(e.target.value)});
            }}
          >
            <option value="5">Cooldown: 5 dk</option>
            <option value="15">Cooldown: 15 dk</option>
            <option value="30">Cooldown: 30 dk</option>
          </select>
        </div>

        <div className={styles.checkGrid}>
          <label className={styles.checkItem}>
            <input
              type="checkbox"
              disabled={!authorized}
              checked={events.approvalPending}
              onChange={e => {
                const nextEv = {...events, approvalPending: e.target.checked};
                setEvents(nextEv);
                void persistControls({events: nextEv});
              }}
            />
            Onay Bekleyen İşler
          </label>
          <label className={styles.checkItem}>
            <input
              type="checkbox"
              disabled={!authorized}
              checked={events.agentError}
              onChange={e => {
                const nextEv = {...events, agentError: e.target.checked};
                setEvents(nextEv);
                void persistControls({events: nextEv});
              }}
            />
            Ajan Hataları
          </label>
          <label className={styles.checkItem}>
            <input
              type="checkbox"
              disabled={!authorized}
              checked={events.budgetWarn}
              onChange={e => {
                const nextEv = {...events, budgetWarn: e.target.checked};
                setEvents(nextEv);
                void persistControls({events: nextEv});
              }}
            />
            Bütçe %80 Uyarısı
          </label>
          <label className={styles.checkItem}>
            <input
              type="checkbox"
              disabled={!authorized}
              checked={events.securityHold}
              onChange={e => {
                const nextEv = {...events, securityHold: e.target.checked};
                setEvents(nextEv);
                void persistControls({events: nextEv});
              }}
            />
            Güvenlik Durdurması
          </label>
        </div>
      </article>

      <article className={`${styles.card} ${styles.cardWide}`}>
        <div className={styles.cardHead}>
          <div>
            <div className="eyebrow">BELGE OKUMA &amp; İLETİŞİM SINIRLARI</div>
            <h3 className={styles.cardTitle}>Salt-Okunur Belge Girişi ve E-posta / Takvim Taslak Kilidi</h3>
          </div>
          <span className="pill">DOĞRUDAN GÖNDERİM KAPALI · H01 ZORUNLU</span>
        </div>

        <div className={styles.metaRow}>
          <span>İzinli dosya türleri: .pdf · .xlsx · .docx · .csv · .md · .txt (maks. 10 MB)</span>
          <span>Symlink &amp; klasör kaçış koruması: Aktif</span>
          <span>E-posta &amp; Takvim: Yalnızca taslak üretir (send_allowed = False)</span>
        </div>

        <div className={styles.lockBanner}>
          {syncNotice ??
            'Bu ekrandaki tercihler /api/ceo/operations/controls ile eşitlenir; canlı dış bağlantılar (web izin listesi, Telegram/Slack token, OAuth) PC başında H01 onayıyla etkinleştirilir.'}
        </div>
      </article>
    </section>
  );
}
