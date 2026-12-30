"use client";
import {useCallback, useEffect, useMemo, useState} from 'react';

type DirectiveItem = {
  directive_id?: string;
  directive?: string;
  priority?: string;
  status?: string;
  blueprint?: string;
  mode?: string;
  total_tokens?: number;
  estimated_cost_usd?: number;
  created_at?: string;
  updated_at?: string;
  created_at_epoch?: number;
  updated_at_epoch?: number;
  executive_summary?: string;
  final_report?: string;
  stages?: {stage_id?: string; agent_name?: string; role?: string; status?: string}[];
};

type WaveRunItem = {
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
};

type PlaybookItem = {
  playbook_id: string;
  title: string;
  department_slug: string;
  description: string;
  steps?: {step_id: string; title: string; kind: string}[];
  auto_execute: boolean;
  h01_approval_required: boolean;
};

type StatusFilter = 'ALL' | 'STRATEGIC' | 'OPERATIONAL' | 'URGENT';

function formatDate(epochVal?: number, isoVal?: string): string {
  if (typeof epochVal === 'number' && Number.isFinite(epochVal) && epochVal > 0) {
    const ms = epochVal < 1e12 ? epochVal * 1000 : epochVal;
    return new Date(ms).toLocaleString('tr-TR', {
      day: '2-digit',
      month: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  }
  if (!isoVal) return '—';
  const ts = Date.parse(isoVal);
  if (Number.isNaN(ts)) return isoVal;
  return new Date(ts).toLocaleString('tr-TR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export default function LiveProjectsPanel({
  onOpenWorkflow,
  onNavigate,
}: {
  onOpenWorkflow?: () => void;
  onNavigate?: (view: string) => void;
}) {
  const [directives, setDirectives] = useState<DirectiveItem[]>([]);
  const [runs, setRuns] = useState<WaveRunItem[]>([]);
  const [playbooks, setPlaybooks] = useState<PlaybookItem[]>([]);
  const [halted, setHalted] = useState<boolean | null>(null);
  const [totalTokens, setTotalTokens] = useState<number>(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<StatusFilter>('ALL');
  const [loading, setLoading] = useState(false);
  const [authNotice, setAuthNotice] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setAuthNotice(null);
    try {
      const [dirRes, histRes, runsRes, pbRes] = await Promise.all([
        fetch('/api/ceo/directives?limit=24', {method: 'GET', cache: 'no-store'}),
        fetch('/api/ceo/history', {method: 'GET', cache: 'no-store'}),
        fetch('/api/office/multi-agent/runs', {method: 'GET', cache: 'no-store'}),
        fetch('/api/ceo/operations/playbooks', {method: 'GET', cache: 'no-store'}),
      ]);

      if (dirRes.status === 401 || histRes.status === 401) {
        setAuthNotice('Canlı proje ve direktif panosunu görmek için üst çubuktan H01 CEO oturumu açın.');
        setDirectives([]);
        setRuns([]);
        setPlaybooks([]);
        setHalted(null);
        setTotalTokens(0);
        setSelectedId(null);
        return;
      }

      const mergedDirectives: DirectiveItem[] = [];
      const seenIds = new Set<string>();

      if (dirRes.status === 200) {
        const d = (await dirRes.json()) as {directives?: DirectiveItem[]; items?: DirectiveItem[]};
        const list = Array.isArray(d.directives) ? d.directives : Array.isArray(d.items) ? d.items : [];
        for (const item of list) {
          const id = item.directive_id ?? `dir-${mergedDirectives.length}`;
          if (!seenIds.has(id)) {
            seenIds.add(id);
            mergedDirectives.push({...item, directive_id: id});
          }
        }
      }

      if (histRes.status === 200) {
        const h = (await histRes.json()) as {
          completed_directives?: DirectiveItem[];
          directives?: DirectiveItem[];
          items?: DirectiveItem[];
          operations_halted?: boolean;
          usage?: {tokens?: number; completed?: number};
        };
        if (typeof h.operations_halted === 'boolean') setHalted(h.operations_halted);
        if (typeof h.usage?.tokens === 'number') setTotalTokens(h.usage.tokens);
        const list = Array.isArray(h.completed_directives)
          ? h.completed_directives
          : Array.isArray(h.directives)
            ? h.directives
            : Array.isArray(h.items)
              ? h.items
              : [];
        for (const item of list) {
          const id = item.directive_id ?? `hist-${mergedDirectives.length}`;
          if (!seenIds.has(id)) {
            seenIds.add(id);
            mergedDirectives.push({...item, directive_id: id});
          }
        }
      }

      if (runsRes.status === 200) {
        const r = (await runsRes.json()) as {runs?: WaveRunItem[]};
        setRuns(Array.isArray(r.runs) ? r.runs : []);
      }

      if (pbRes.status === 200) {
        const p = (await pbRes.json()) as {playbooks?: PlaybookItem[]};
        setPlaybooks(Array.isArray(p.playbooks) ? p.playbooks : []);
      } else {
        setPlaybooks([]);
      }

      setDirectives(mergedDirectives);
      setSelectedId(prev =>
        prev && mergedDirectives.some(item => item.directive_id === prev)
          ? prev
          : (mergedDirectives[0]?.directive_id ?? null),
      );
    } catch {
      setAuthNotice('Canlı proje verilerine ulaşılamadı; backend servisini kontrol edin.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadProjects();
    const onAuth = () => void loadProjects();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadProjects]);

  const filteredDirectives = useMemo(() => {
    const q = query.trim().toLowerCase();
    return directives.filter(item => {
      if (filter !== 'ALL' && (item.priority ?? '').toUpperCase() !== filter) return false;
      if (!q) return true;
      return (
        (item.directive ?? '').toLowerCase().includes(q) ||
        (item.directive_id ?? '').toLowerCase().includes(q) ||
        (item.status ?? '').toLowerCase().includes(q)
      );
    });
  }, [directives, query, filter]);

  const selectedDirective = useMemo(() => {
    if (filteredDirectives.length === 0) return null;
    return filteredDirectives.find(item => item.directive_id === selectedId) ?? filteredDirectives[0] ?? null;
  }, [filteredDirectives, selectedId]);

  return (
    <section className="panel" aria-label="Canlı Proje ve Direktif Panosu" data-testid="live-projects-panel">
      <div className="bar">
        <div>
          <div className="eyebrow">CANLI PROJE VE DİREKTİF PANOSU</div>
          <h2>Aktif Direktifler, Dalga Koşuları ve Playbook Planları</h2>
          <p className="sub">
            Gerçek CEO direktifleri, çoklu ajan dalga yürütmeleri ve Workflow Stüdyosundan kaydedilen H01 onaylı playbook şablonları burada izlenir.
          </p>
        </div>
        <div className="chips">
          <span className="pill">
            {halted === true ? 'Durduruldu (HOLD)' : halted === false ? 'Operasyon Aktif' : 'Durum Bekleniyor'}
          </span>
          <span className="pill">{directives.length} Direktif</span>
          <span className="pill">{runs.length} Dalga Koşusu</span>
          <span className="pill">{playbooks.length} Playbook</span>
          <button type="button" className="btn-accent" onClick={() => void loadProjects()} disabled={loading}>
            {loading ? 'Yenileniyor…' : 'Yenile'}
          </button>
        </div>
      </div>

      <div className="chips" style={{marginTop: '0.75rem'}}>
        <input
          type="search"
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="Direktif, kimlik veya durum ara..."
          aria-label="Direktif ara"
          style={{minWidth: '220px', padding: '0.45rem 0.65rem', borderRadius: '8px'}}
        />
        {(['ALL', 'STRATEGIC', 'OPERATIONAL', 'URGENT'] as StatusFilter[]).map(pri => (
          <button
            key={pri}
            type="button"
            className={filter === pri ? 'btn-accent' : undefined}
            onClick={() => setFilter(pri)}
          >
            {pri === 'ALL' ? 'Tümü' : pri}
          </button>
        ))}
        <small style={{marginLeft: 'auto'}}>Toplam kullanım: {totalTokens.toLocaleString('tr-TR')} token · $0 yerel</small>
      </div>

      {authNotice && (
        <div className="empty" style={{marginTop: '0.75rem'}}>
          {authNotice}
        </div>
      )}

      {!authNotice && filteredDirectives.length === 0 ? (
        <div className="empty" style={{marginTop: '0.75rem'}}>
          Henüz eşleşen canlı direktif yok. Komuta Merkezi veya WorkType sekmesinden yeni bir görev başlattığınızda proje kartları burada otomatik oluşur.
        </div>
      ) : (
        <div className="sectiongrid" style={{marginTop: '0.8rem'}} data-testid="live-projects-directives">
          {filteredDirectives.slice(0, 18).map(item => {
            const active = item.directive_id === selectedDirective?.directive_id;
            return (
              <article className="item" key={item.directive_id}>
                <div className="bar">
                  <h3 style={{margin: 0}}>{item.priority ?? 'OPERATIONAL'}</h3>
                  <span className="pill">{item.status ?? 'RECORDED'}</span>
                </div>
                <p style={{marginTop: '0.35rem'}}>{item.directive ?? item.directive_id}</p>
                <small>
                  {item.directive_id} · {formatDate(item.updated_at_epoch ?? item.created_at_epoch, item.updated_at ?? item.created_at)}
                  {typeof item.total_tokens === 'number' ? ` · ${item.total_tokens} token` : ''}
                </small>
                <div className="chips" style={{marginTop: '0.5rem'}}>
                  <button
                    type="button"
                    className={active ? 'btn-accent' : undefined}
                    onClick={() => setSelectedId(item.directive_id ?? null)}
                  >
                    {active ? 'Seçili Kayıt' : 'Detayı Gör'}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {selectedDirective && (
        <div className="item" style={{marginTop: '0.85rem'}} data-testid="live-projects-detail">
          <div className="bar">
            <h3 style={{margin: 0}}>Seçili Direktif · {selectedDirective.directive_id}</h3>
            <span className="pill">{selectedDirective.status ?? 'RECORDED'}</span>
          </div>
          <p style={{marginTop: '0.35rem'}}>{selectedDirective.directive}</p>
          {selectedDirective.executive_summary && (
            <p style={{marginTop: '0.35rem'}}>
              <strong>Özet:</strong> {selectedDirective.executive_summary}
            </p>
          )}
          <small>
            Blueprint: {selectedDirective.blueprint ?? 'dynamic_delegation'} · Mod: {selectedDirective.mode ?? 'ollama'} ·{' '}
            {Array.isArray(selectedDirective.stages) ? `${selectedDirective.stages.length} aşama` : 'Aşama özeti hazır'}
          </small>
        </div>
      )}

      {runs.length > 0 && (
        <div style={{marginTop: '1rem'}}>
          <div className="bar">
            <h3 style={{margin: 0}}>Son Çoklu Ajan Dalga Koşuları ({runs.length})</h3>
            <small>Kaynak: /api/office/multi-agent/runs</small>
          </div>
          <div className="sectiongrid" style={{marginTop: '0.55rem'}}>
            {runs.slice(-6).reverse().map((run, idx) => (
              <article className="item" key={run.workitem_id ?? run.run_id ?? run.workflow_id ?? idx}>
                <div className="bar">
                  <h3 style={{margin: 0}}>{run.workitem_id ?? run.run_id ?? 'Dalga Koşusu'}</h3>
                  <span className="pill">{run.status ?? 'COMPLETED'}</span>
                </div>
                <p style={{marginTop: '0.3rem'}}>{run.user_request ?? run.directive ?? run.goal ?? 'Paralel ajan yürütmesi'}</p>
                <small>
                  {typeof run.total_tokens === 'number' ? `${run.total_tokens} token` : '0 token'} ·{' '}
                  {formatDate(run.completed_at_epoch ?? run.started_at_epoch ?? run.created_at_epoch, run.created_at ?? run.started_at)}
                </small>
              </article>
            ))}
          </div>
        </div>
      )}

      <div className="chips" style={{marginTop: '0.9rem'}}>
        {onOpenWorkflow && (
          <button type="button" className="btn-accent" onClick={onOpenWorkflow}>
            Workflow &amp; Playbook Stüdyosunu Aç →
          </button>
        )}
        {onNavigate && (
          <>
            <button type="button" onClick={() => onNavigate('Karar Kutusu')}>
              Karar Kutusuna Git →
            </button>
            <button type="button" onClick={() => onNavigate('Olaylar')}>
              Canlı Olay Akışı →
            </button>
          </>
        )}
      </div>
    </section>
  );
}
