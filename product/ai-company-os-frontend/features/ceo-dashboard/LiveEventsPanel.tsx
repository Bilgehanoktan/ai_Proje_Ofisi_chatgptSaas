"use client";
import {useCallback, useEffect, useMemo, useState} from 'react';

type EventCategory = 'ALL' | 'OFFICE' | 'WAVE' | 'DIRECTIVE';

type UnifiedEventItem = {
  id: string;
  category: Exclude<EventCategory, 'ALL'>;
  title: string;
  detail: string;
  status: string;
  epochMs: number;
  seq?: number;
};

type RawOfficeEvent = {
  seq?: number;
  event_id?: string;
  event_type?: string;
  type?: string;
  floor_id?: string;
  agent_instance_id?: string;
  summary?: string;
  message?: string;
  status?: string;
  created_at?: string;
  timestamp?: string;
  created_at_epoch?: number;
  ts_epoch?: number;
  payload?: Record<string, unknown>;
};

type RawWaveRun = {
  run_id?: string;
  workitem_id?: string;
  workflow_id?: string;
  user_request?: string;
  directive?: string;
  goal?: string;
  status?: string;
  total_tokens?: number;
  created_at?: string;
  started_at?: string;
  completed_at_epoch?: number;
  started_at_epoch?: number;
  created_at_epoch?: number;
  qa_verdict?: {verdict?: string};
};

type RawDirective = {
  directive_id?: string;
  directive?: string;
  status?: string;
  priority?: string;
  total_tokens?: number;
  created_at?: string;
  updated_at?: string;
  created_at_epoch?: number;
  updated_at_epoch?: number;
};

const CATEGORY_LABELS: Record<EventCategory, string> = {
  ALL: 'Tümü',
  OFFICE: 'Ofis & Ajan',
  WAVE: 'Dalga Koşusu',
  DIRECTIVE: 'CEO Direktifi',
};

const PAGE_SIZE = 30;

function toEpochMs(epochVal?: number, isoVal?: string): number {
  if (typeof epochVal === 'number' && Number.isFinite(epochVal) && epochVal > 0) {
    return epochVal < 1e12 ? Math.round(epochVal * 1000) : Math.round(epochVal);
  }
  if (isoVal) {
    const parsed = Date.parse(isoVal);
    if (!Number.isNaN(parsed)) return parsed;
  }
  return 0;
}

function formatTime(epochMs: number): string {
  if (!epochMs || !Number.isFinite(epochMs)) return '—';
  return new Date(epochMs).toLocaleString('tr-TR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export default function LiveEventsPanel({onNavigate}: {onNavigate?: (view: string) => void}) {
  const [items, setItems] = useState<UnifiedEventItem[]>([]);
  const [filter, setFilter] = useState<EventCategory>('ALL');
  const [visibleLimit, setVisibleLimit] = useState<number>(PAGE_SIZE);
  const [loading, setLoading] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [halted, setHalted] = useState<boolean | null>(null);
  const [consumedSeq, setConsumedSeq] = useState<number>(0);
  const [authNotice, setAuthNotice] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<string>('');

  const loadEvents = useCallback(async () => {
    setLoading(true);
    setAuthNotice(null);
    try {
      const [officeRes, runsRes, historyRes] = await Promise.all([
        fetch('/api/office/events?since_seq=0', {method: 'GET', cache: 'no-store'}),
        fetch('/api/office/multi-agent/runs', {method: 'GET', cache: 'no-store'}),
        fetch('/api/ceo/history', {method: 'GET', cache: 'no-store'}),
      ]);

      if (officeRes.status === 401 || historyRes.status === 401) {
        setAuthNotice('Canlı şirket olay akışını görmek için üst çubuktan H01 CEO oturumu açın.');
        setItems([]);
        setHalted(null);
        return;
      }

      const unified: UnifiedEventItem[] = [];

      if (officeRes.status === 200) {
        const officeData = (await officeRes.json()) as {
          events?: RawOfficeEvent[];
          items?: RawOfficeEvent[];
          last_seq?: number;
        };
        const rawEvents = Array.isArray(officeData.events)
          ? officeData.events
          : Array.isArray(officeData.items)
            ? officeData.items
            : [];
        for (const ev of rawEvents) {
          const seq = typeof ev.seq === 'number' ? ev.seq : undefined;
          const kind = ev.event_type ?? ev.type ?? 'OFFICE_EVENT';
          const payload = ev.payload && typeof ev.payload === 'object' ? ev.payload : undefined;
          const agentRef = ev.agent_instance_id ?? (typeof payload?.agent_instance_id === 'string' ? payload.agent_instance_id : undefined);
          const floorRef = ev.floor_id ?? (typeof payload?.floor_id === 'string' ? payload.floor_id : undefined);
          const msgRef =
            ev.summary ??
            ev.message ??
            (typeof payload?.reason === 'string' ? payload.reason : undefined) ??
            (typeof payload?.state === 'string' ? payload.state : undefined);
          const parts = [floorRef, agentRef, msgRef].filter(Boolean);
          const epochMs = toEpochMs(ev.created_at_epoch ?? ev.ts_epoch, ev.created_at ?? ev.timestamp);
          unified.push({
            id: `office-${ev.event_id ?? seq ?? unified.length}`,
            category: 'OFFICE',
            title: kind,
            detail: parts.length > 0 ? parts.join(' · ') : 'Ofis durum güncellemesi',
            status: ev.status ?? (typeof payload?.status === 'string' ? payload.status : 'RECORDED'),
            epochMs,
            seq,
          });
        }
        if (typeof officeData.last_seq === 'number') {
          setConsumedSeq(prev => Math.max(prev, officeData.last_seq ?? 0));
        }
      }

      if (runsRes.status === 200) {
        const runsData = (await runsRes.json()) as {runs?: RawWaveRun[]};
        const runs = Array.isArray(runsData.runs) ? runsData.runs : [];
        for (const run of runs) {
          const tokens = typeof run.total_tokens === 'number' ? `${run.total_tokens} token` : '0 token';
          const runRef = run.workitem_id ?? run.run_id ?? run.workflow_id ?? 'run';
          const desc = run.user_request ?? run.directive ?? run.goal ?? 'Paralel ajan yürütmesi';
          const status = run.status ?? (run.qa_verdict?.verdict ? `QA ${run.qa_verdict.verdict}` : 'COMPLETED');
          const epochMs = toEpochMs(
            run.completed_at_epoch ?? run.started_at_epoch ?? run.created_at_epoch,
            run.created_at ?? run.started_at,
          );
          unified.push({
            id: `wave-${runRef}-${unified.length}`,
            category: 'WAVE',
            title: `Çoklu Ajan Dalgası · ${runRef}`,
            detail: `${desc} (${tokens})`,
            status,
            epochMs,
          });
        }
      }

      if (historyRes.status === 200) {
        const histData = (await historyRes.json()) as {
          completed_directives?: RawDirective[];
          directives?: RawDirective[];
          items?: RawDirective[];
          operations_halted?: boolean;
          consumed_seq?: number;
        };
        if (typeof histData.operations_halted === 'boolean') {
          setHalted(histData.operations_halted);
        }
        if (typeof histData.consumed_seq === 'number') {
          setConsumedSeq(prev => Math.max(prev, histData.consumed_seq ?? 0));
        }
        const directives = Array.isArray(histData.completed_directives)
          ? histData.completed_directives
          : Array.isArray(histData.directives)
            ? histData.directives
            : Array.isArray(histData.items)
              ? histData.items
              : [];
        for (const dir of directives) {
          const epochMs = toEpochMs(dir.updated_at_epoch ?? dir.created_at_epoch, dir.updated_at ?? dir.created_at);
          const tokenSuffix = typeof dir.total_tokens === 'number' ? ` (${dir.total_tokens} token)` : '';
          unified.push({
            id: `dir-${dir.directive_id ?? unified.length}`,
            category: 'DIRECTIVE',
            title: `Direktif · ${dir.priority ?? 'OPERATIONAL'}`,
            detail: `${dir.directive ?? dir.directive_id ?? 'CEO direktif kaydı'}${tokenSuffix}`,
            status: dir.status ?? 'COMPLETED',
            epochMs,
          });
        }
      }

      unified.sort((a, b) => {
        if (b.epochMs !== a.epochMs) return b.epochMs - a.epochMs;
        return (b.seq ?? 0) - (a.seq ?? 0);
      });

      setItems(unified);
      setLastUpdated(new Date().toLocaleTimeString('tr-TR'));
    } catch {
      setAuthNotice('Olay akışı servisine ulaşılamadı; backend bağlantısını kontrol edin.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadEvents();
    const onAuth = () => void loadEvents();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadEvents]);

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = window.setInterval(() => {
      void loadEvents();
    }, 15000);
    return () => window.clearInterval(timer);
  }, [autoRefresh, loadEvents]);

  const filtered = useMemo(
    () => (filter === 'ALL' ? items : items.filter(item => item.category === filter)),
    [items, filter],
  );
  const shown = useMemo(() => filtered.slice(0, visibleLimit), [filtered, visibleLimit]);

  return (
    <section className="panel" aria-label="Canlı Şirket Olay Akışı" data-testid="live-events-panel">
      <div className="bar">
        <div>
          <div className="eyebrow">CANLI TELEMETRİ &amp; OLAY GEÇMİŞİ</div>
          <h2>Ofis, Dalga ve Direktif Olay Akışı</h2>
          <p className="sub">
            Gerçek outbox olayları, çoklu ajan dalga koşuları ve H01 direktif kayıtları tek zaman çizgisinde izlenir.
          </p>
        </div>
        <div className="chips">
          <span className="pill">
            {halted === true ? 'Durduruldu (HOLD)' : halted === false ? 'Akış Aktif' : 'Durum Bekleniyor'}
          </span>
          <span className="pill">Seq #{consumedSeq}</span>
          <span className="pill" data-testid="live-events-count-pill">
            Gösterilen {shown.length} / Toplam {filtered.length}
          </span>
          <button type="button" onClick={() => setAutoRefresh(v => !v)}>
            {autoRefresh ? 'Otomatik Yenileme: Açık (15sn)' : 'Otomatik Yenileme: Kapalı'}
          </button>
          <button type="button" className="btn-accent" onClick={() => void loadEvents()} disabled={loading}>
            {loading ? 'Yenileniyor…' : 'Yenile'}
          </button>
        </div>
      </div>

      <div className="chips" style={{marginTop: '0.7rem'}}>
        {(['ALL', 'OFFICE', 'WAVE', 'DIRECTIVE'] as EventCategory[]).map(cat => (
          <button
            key={cat}
            type="button"
            className={filter === cat ? 'btn-accent' : undefined}
            onClick={() => {
              setFilter(cat);
              setVisibleLimit(PAGE_SIZE);
            }}
          >
            {CATEGORY_LABELS[cat]}
          </button>
        ))}
        {lastUpdated && <small style={{marginLeft: 'auto'}}>Son okuma: {lastUpdated}</small>}
      </div>

      {authNotice && (
        <div className="empty" style={{marginTop: '0.75rem'}}>
          {authNotice}
        </div>
      )}

      {!authNotice && filtered.length === 0 ? (
        <div className="empty" style={{marginTop: '0.75rem'}}>
          Bu filtrede henüz kayıtlı canlı olay yok. Komuta Merkezi veya Sanal Ofis üzerinden yeni bir görev çalıştırdığınızda akış otomatik dolar.
        </div>
      ) : (
        <>
          <div className="sectiongrid" style={{marginTop: '0.8rem'}} data-testid="live-events-list">
            {shown.map(item => (
              <article className="item" key={item.id}>
                <div className="bar">
                  <h3 style={{margin: 0}}>{item.title}</h3>
                  <span className="pill">{item.status}</span>
                </div>
                <p style={{marginTop: '0.35rem'}}>{item.detail}</p>
                <small>
                  {CATEGORY_LABELS[item.category]}
                  {item.seq !== undefined ? ` · seq #${item.seq}` : ''} · {formatTime(item.epochMs)}
                </small>
              </article>
            ))}
          </div>
          {shown.length < filtered.length && (
            <div className="chips" style={{marginTop: '0.75rem'}}>
              <button type="button" onClick={() => setVisibleLimit(v => v + PAGE_SIZE)}>
                Daha Fazla Göster ({filtered.length - shown.length} kalan)
              </button>
            </div>
          )}
        </>
      )}

      {onNavigate && (
        <div className="chips" style={{marginTop: '0.85rem'}}>
          <button type="button" onClick={() => onNavigate('Karar Kutusu')}>
            Karar Kutusuna Git →
          </button>
          <button type="button" onClick={() => onNavigate('Raporlar')}>
            Çıktı Arşivini Aç →
          </button>
        </div>
      )}
    </section>
  );
}
