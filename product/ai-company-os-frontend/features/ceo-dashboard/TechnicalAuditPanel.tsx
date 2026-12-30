"use client";
import {useCallback, useEffect, useMemo, useState} from 'react';
import DigitalPersonnelDrawer, {
  type PersonnelDossierRecord,
} from './DigitalPersonnelDrawer';

export type TechnicalAuditTabId = 'traces' | 'models' | 'tools' | 'authority' | 'errors';

export const TECHNICAL_AUDIT_TABS: ReadonlyArray<{id: TechnicalAuditTabId; label: string}> = [
  {id: 'traces', label: 'Trace Zaman Çizelgesi (OTel)'},
  {id: 'models', label: 'Model Çağrıları'},
  {id: 'tools', label: 'Araç Kullanımı'},
  {id: 'authority', label: 'Yetki İzleri'},
  {id: 'errors', label: 'Hata Kayıtları'},
];

export type OtelSpanRecord = {
  trace_id: string;
  span_id: string;
  parent_span_id: string;
  workitem_id: string;
  operation_name: string;
  directive_title: string;
  wave: number;
  agent_instance_id: string;
  display_name: string;
  department_id: string;
  department_name: string;
  model_name: string;
  provider: string;
  is_real_local_model: boolean;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  latency_ms: number;
  status_code: 'OK' | 'ERROR' | 'UNSET';
  tools_invoked: string[];
  authority_scope: string;
  ai_ceo_managed: boolean;
};

export type ModelCallSummary = {
  model_name: string;
  provider: string;
  is_real_local_model: boolean;
  call_count: number;
  total_input_tokens: number;
  total_output_tokens: number;
  avg_latency_ms: number;
  error_count: number;
};

export type ToolUsageSummary = {
  tool_name: string;
  invocation_count: number;
  authorized_agent_count: number;
  denied_count: number;
};

export type AuthorityTrailRecord = {
  trail_id: string;
  category: string;
  subject: string;
  decision: string;
  detail: string;
  enforced_fail_closed: boolean;
};

export type AuditErrorRecord = {
  error_id: string;
  code: string;
  severity: string;
  agent_instance_id: string;
  display_name: string;
  department_id: string;
  department_name: string;
  message: string;
  recoverable_via_policy: boolean;
  ai_ceo_managed: boolean;
};

export type TechnicalAuditPayload = {
  source?: string;
  otel_schema?: string;
  summary: {
    total_spans: number;
    total_model_calls: number;
    total_tokens: number;
    avg_latency_ms: number;
    error_count: number;
    authority_events: number;
    independent_oversight_agents: number;
  };
  traces: OtelSpanRecord[];
  model_calls: ModelCallSummary[];
  tool_usage: ToolUsageSummary[];
  authority_trails: AuthorityTrailRecord[];
  error_logs: AuditErrorRecord[];
};

export function filterAuditSpans(
  spans: ReadonlyArray<OtelSpanRecord>,
  opts: {statusFilter?: 'ALL' | 'OK' | 'ERROR'; modelFilter?: string; query?: string},
): OtelSpanRecord[] {
  const st = opts.statusFilter || 'ALL';
  const md = (opts.modelFilter || 'ALL').trim().toLowerCase();
  const q = (opts.query || '').trim().toLowerCase();

  return spans.filter(s => {
    if (st !== 'ALL' && s.status_code !== st) return false;
    if (md !== 'all' && !s.model_name.toLowerCase().includes(md)) return false;
    if (q) {
      const hay = `${s.trace_id} ${s.agent_instance_id} ${s.display_name} ${s.model_name} ${s.directive_title} ${s.tools_invoked.join(' ')}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

export default function TechnicalAuditPanel({
  readOnly = false,
}: {
  readOnly?: boolean;
}) {
  const [payload, setPayload] = useState<TechnicalAuditPayload | null>(null);
  const [activeTab, setActiveTab] = useState<TechnicalAuditTabId>('traces');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'OK' | 'ERROR'>('ALL');
  const [modelFilter, setModelFilter] = useState<string>('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [authRequired, setAuthRequired] = useState(false);
  const [selectedAgent, setSelectedAgent] = useState<PersonnelDossierRecord | null>(null);

  const loadAudit = useCallback(async () => {
    if (readOnly) return;
    try {
      const res = await fetch('/api/ceo/operations/technical-audit', {
        method: 'GET',
        cache: 'no-store',
      });
      if (res.status === 401) {
        setAuthRequired(true);
        setPayload(null);
        return;
      }
      setAuthRequired(false);
      if (res.ok) {
        const data = (await res.json()) as TechnicalAuditPayload;
        setPayload(data);
      }
    } catch {
      // Fail-closed: keep empty/previous state without synthetic fabrication
    }
  }, [readOnly]);

  useEffect(() => {
    void loadAudit();
    const onAuth = () => void loadAudit();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadAudit]);

  const spans = payload?.traces ?? [];
  const models = useMemo(() => {
    const set = new Set<string>();
    for (const s of spans) {
      if (s.model_name) set.add(s.model_name);
    }
    return Array.from(set).sort();
  }, [spans]);

  const filteredSpans = useMemo(
    () => filterAuditSpans(spans, {statusFilter, modelFilter, query: searchQuery}),
    [spans, statusFilter, modelFilter, searchQuery],
  );

  const maxLatency = useMemo(
    () => Math.max(100, ...filteredSpans.map(s => s.latency_ms || 0)),
    [filteredSpans],
  );

  const summary = payload?.summary ?? {
    total_spans: 0,
    total_model_calls: 0,
    total_tokens: 0,
    avg_latency_ms: 0,
    error_count: 0,
    authority_events: 0,
    independent_oversight_agents: 0,
  };

  return (
    <section
      className="panel"
      aria-label="Teknik Denetim Merkezi"
      data-testid="technical-audit-panel"
    >
      <div className="bar">
        <div>
          <div className="eyebrow">TECHNICAL CONTROL CENTER · OPENTELEMETRY TRACE &amp; DENETİM</div>
          <h2>Teknik Denetim: Model Çağrıları, Araçlar, Yetki İzleri &amp; Hata Kayıtları</h2>
          <p className="sub">
            Her ajanın hangi modeli, aracı, yetki kapsamını ve veriyi kullanarak hangi sonucu ürettiğini uçtan uca izleyin.
          </p>
        </div>
        {!readOnly && (
          <button type="button" onClick={() => void loadAudit()}>
            Yenile
          </button>
        )}
      </div>

      {/* KPI Strip */}
      <div
        data-testid="ta-kpi-strip"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
          gap: '0.45rem',
          marginTop: '0.7rem',
        }}
      >
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>OTel Span</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800}}>{summary.total_spans}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Model Çağrısı</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800, color: '#38bdf8'}}>{summary.total_model_calls}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Toplam Token</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800}}>{summary.total_tokens.toLocaleString('tr-TR')}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Ort. Gecikme</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800}}>{summary.avg_latency_ms} ms</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Yetki / SoD İzi</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800, color: '#10b981'}}>{summary.authority_events}</div>
        </div>
        <div className="item" style={{padding: '0.5rem 0.65rem'}}>
          <small>Hata / Engel</small>
          <div style={{fontSize: '1.1rem', fontWeight: 800, color: summary.error_count > 0 ? '#ef4444' : '#94a3b8'}}>
            {summary.error_count}
          </div>
        </div>
      </div>

      {authRequired && (
        <div className="empty" style={{marginTop: '0.65rem'}}>
          Teknik denetim izlerini görüntülemek için sağ üstten H01 CEO Girişi yapın.
        </div>
      )}

      {/* 5 Technical Audit Tabs */}
      <div className="chips" style={{gap: '0.35rem', marginTop: '0.75rem', flexWrap: 'wrap'}}>
        {TECHNICAL_AUDIT_TABS.map(tab => (
          <button
            key={tab.id}
            type="button"
            aria-pressed={activeTab === tab.id}
            data-testid={`ta-tab-${tab.id}`}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {activeTab === 'traces' && (
        <div style={{marginTop: '0.75rem', display: 'grid', gap: '0.55rem'}} data-testid="ta-span-list">
          <div style={{display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center'}}>
            {(['ALL', 'OK', 'ERROR'] as const).map(st => (
              <button
                key={st}
                type="button"
                aria-pressed={statusFilter === st}
                onClick={() => setStatusFilter(st)}
                style={{fontSize: '0.75rem', padding: '0.22rem 0.55rem'}}
              >
                {st === 'ALL' ? 'Tüm Spanler' : st}
              </button>
            ))}
            <select
              aria-label="Model filtresi"
              value={modelFilter}
              onChange={e => setModelFilter(e.target.value)}
              style={{fontSize: '0.78rem', padding: '0.24rem 0.45rem'}}
            >
              <option value="ALL">Tüm Modeller</option>
              {models.map(m => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
            <input
              type="search"
              aria-label="Trace veya ajan ara"
              placeholder="Trace ID, ajan, araç veya model ara..."
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              style={{fontSize: '0.78rem', padding: '0.26rem 0.55rem', minWidth: '200px'}}
            />
          </div>

          {filteredSpans.length === 0 ? (
            <div className="empty">
              Henüz kaydedilmiş OpenTelemetry span yok. Çoklu ajan direktifi çalıştırıldığında trace zaman çizelgesi burada dolar.
            </div>
          ) : (
            <div style={{display: 'grid', gap: '0.45rem'}}>
              {filteredSpans.map(sp => {
                const barPct = Math.max(8, Math.min(100, Math.round((sp.latency_ms / maxLatency) * 100)));
                const barColor = sp.status_code === 'ERROR' ? '#ef4444' : '#38bdf8';
                return (
                  <article key={sp.span_id} className="item" style={{borderLeft: `4px solid ${barColor}`}}>
                    <div className="bar">
                      <div>
                        <strong>{sp.display_name}</strong>{' '}
                        <small style={{opacity: 0.78}}>({sp.agent_instance_id}) · W{sp.wave} · {sp.operation_name}</small>
                      </div>
                      <div className="chips" style={{gap: '0.3rem'}}>
                        <span className="pill">{sp.model_name}</span>
                        <span className="pill">{sp.latency_ms} ms</span>
                        <button
                          type="button"
                          onClick={() =>
                            setSelectedAgent({
                              agent_instance_id: sp.agent_instance_id,
                              display_name: sp.display_name,
                              role: sp.operation_name,
                              department_id: sp.department_id,
                              department_name: sp.department_name,
                              operational_state: sp.status_code === 'ERROR' ? 'ERROR' : 'IDLE',
                              active_model: sp.model_name,
                              provider: sp.provider,
                              allowed_skills: sp.tools_invoked,
                              total_tokens: sp.total_tokens,
                              avg_latency_ms: sp.latency_ms,
                              is_real_local_model: sp.is_real_local_model,
                              ai_ceo_managed: sp.ai_ceo_managed,
                            })
                          }
                          style={{fontSize: '0.72rem', padding: '0.16rem 0.45rem'}}
                        >
                          Personel Dosyası
                        </button>
                      </div>
                    </div>
                    <div style={{marginTop: '0.35rem', height: '6px', borderRadius: '999px', background: 'rgba(148,163,184,0.2)', overflow: 'hidden'}}>
                      <div style={{width: `${barPct}%`, height: '100%', background: barColor}} />
                    </div>
                    <small style={{display: 'block', marginTop: '0.3rem', opacity: 0.8}}>
                      Trace: <code>{sp.trace_id.slice(0, 12)}</code> · Span: <code>{sp.span_id.slice(0, 8)}</code> · Token: {sp.input_tokens} in / {sp.output_tokens} out · Yetki: {sp.authority_scope}
                      {sp.tools_invoked.length > 0 ? ` · Araçlar: ${sp.tools_invoked.join(', ')}` : ''}
                    </small>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      )}

      {activeTab === 'models' && (
        <div style={{marginTop: '0.75rem'}} data-testid="ta-models-view">
          {(payload?.model_calls ?? []).length === 0 ? (
            <div className="empty">Henüz ölçülmüş model çağrısı yok.</div>
          ) : (
            <div className="sectiongrid">
              {(payload?.model_calls ?? []).map(m => (
                <article key={`${m.provider}:${m.model_name}`} className="item">
                  <div className="bar">
                    <strong>{m.model_name}</strong>
                    <span className="pill">{m.is_real_local_model ? 'Yerel Ollama · $0' : m.provider}</span>
                  </div>
                  <small>
                    {m.call_count} çağrı · {m.total_input_tokens.toLocaleString('tr-TR')} giriş / {m.total_output_tokens.toLocaleString('tr-TR')} çıkış token · ort. {m.avg_latency_ms} ms · hata: {m.error_count}
                  </small>
                </article>
              ))}
            </div>
          )}
        </div>
      )}

      {activeTab === 'tools' && (
        <div style={{marginTop: '0.75rem'}} data-testid="ta-tools-view">
          {(payload?.tool_usage ?? []).length === 0 ? (
            <div className="empty">Kayıtlı araç/beceri telemetrisi bulunamadı.</div>
          ) : (
            <div className="sectiongrid">
              {(payload?.tool_usage ?? []).map(t => (
                <article key={t.tool_name} className="item">
                  <div className="bar">
                    <strong><code>{t.tool_name}</code></strong>
                    <span className="pill">{t.invocation_count} kullanım</span>
                  </div>
                  <small>
                    Yetkili ajan: {t.authorized_agent_count} · Reddedilen çağrı: {t.denied_count}
                  </small>
                </article>
              ))}
            </div>
          )}
        </div>
      )}

      {activeTab === 'authority' && (
        <div style={{marginTop: '0.75rem', display: 'grid', gap: '0.45rem'}} data-testid="ta-authority-view">
          {(payload?.authority_trails ?? []).map(tr => (
            <article key={tr.trail_id} className="item" style={{borderLeft: '4px solid #10b981'}}>
              <div className="bar">
                <strong>{tr.subject}</strong>
                <span className="pill">{tr.category} · {tr.decision}</span>
              </div>
              <small style={{display: 'block', marginTop: '0.25rem', opacity: 0.85}}>{tr.detail}</small>
            </article>
          ))}
        </div>
      )}

      {activeTab === 'errors' && (
        <div style={{marginTop: '0.75rem', display: 'grid', gap: '0.45rem'}} data-testid="ta-errors-view">
          {(payload?.error_logs ?? []).length === 0 ? (
            <div className="empty">Aktif hata, engelli aşama veya süresi dolmuş lease kaydı yok.</div>
          ) : (
            (payload?.error_logs ?? []).map(err => (
              <article key={err.error_id} className="item" style={{borderLeft: '4px solid #ef4444'}}>
                <div className="bar">
                  <strong>{err.code} · {err.display_name}</strong>
                  <span className="pill">{err.severity}</span>
                </div>
                <p style={{fontSize: '0.8rem', margin: '0.3rem 0'}}>{err.message}</p>
                <small style={{opacity: 0.8}}>
                  {err.department_name} ({err.agent_instance_id}) · Policy Retry: {err.recoverable_via_policy ? 'Uygun' : 'Bağımsız Denetim (Security/IV)'}
                </small>
              </article>
            ))
          )}
        </div>
      )}

      <DigitalPersonnelDrawer
        agent={selectedAgent}
        open={Boolean(selectedAgent)}
        readOnly={readOnly}
        onClose={() => setSelectedAgent(null)}
      />
    </section>
  );
}
