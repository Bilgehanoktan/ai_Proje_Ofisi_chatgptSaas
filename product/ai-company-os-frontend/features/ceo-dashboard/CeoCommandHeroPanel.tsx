"use client";
import {useCallback, useEffect, useId, useState} from 'react';
import AgentTaskFlowViewer, {type DirectiveFlowRecord} from './AgentTaskFlowViewer';

import {dispatchOptions, directiveError, type DispatchLimits} from './dispatchOptions';

type DeptSummary = {
  department_id: string;
  slug: string;
  name_tr: string;
  name_en: string;
  color_token: string;
  catalog_count: number;
  active_in_office_count: number;
};

type CeoSummary = {
  dispatch_limits?: DispatchLimits;
  ceo_role: string;
  operating_mode: string;
  catalog_agents_total: number;
  departments_total: number;
  active_office_agents: number;
  active_floors: number;
  total_floors: number;
  active_layout_revision: string;
  pending_decisions_count: number;
  resolved_decisions_count: number;
  completed_directives_count: number;
  total_workflow_runs: number;
  total_tokens_used: number;
  estimated_cost_usd: number;
  departments: DeptSummary[];
};

type RecommendedSpecialist = {
  catalog_id: string;
  display_name: string;
  role: string;
  department_name: string;
  color_token: string;
  tier: string;
  admission_status: string;
};

type DirectiveDispatchResult = {
  directive_record: DirectiveFlowRecord;
};

type PendingAttachment = {
  filename: string;
  byte_size: number;
  content_excerpt: string;
};

const TEXT_READABLE_EXTS = new Set(['.txt', '.md', '.csv']);

const CEO_DIRECTIVE_TEMPLATES: readonly {
  id: string;
  label: string;
  priority: 'STRATEGIC' | 'OPERATIONAL' | 'URGENT';
  directive: string;
}[] = [
  {
    id: 'market-research',
    label: 'Pazar & Rakip Analizi',
    priority: 'STRATEGIC',
    directive:
      'Hedef sektördeki ilk 5 rakibi fiyatlandırma, ürün kapsamı ve müşteri şikayetleri açısından kıyaslayıp stratejik fırsat özeti çıkar.',
  },
  {
    id: 'weekly-risk-qa',
    label: 'Haftalık Risk & QA Özeti',
    priority: 'URGENT',
    directive:
      'Aktif görevlerdeki gecikme, güvenlik açığı ve QA onay darboğazlarını tarayıp H01 için öncelikli aksiyon listesi hazırla.',
  },
  {
    id: 'product-launch',
    label: 'Yeni Ürün Lansman Planı',
    priority: 'STRATEGIC',
    directive:
      'Yeni kurumsal SaaS sürümü için mühendislik, tasarım, pazarlama ve satış ekiplerinin 4 haftalık lansman planını çıkar.',
  },
  {
    id: 'budget-optimization',
    label: 'Bütçe & Maliyet Optimizasyonu',
    priority: 'OPERATIONAL',
    directive:
      'Departman bazlı token, araç ve operasyon giderlerini analiz edip tasarruf ve bütçe tavanı önerisi sun.',
  },
];

export default function CeoCommandHeroPanel({
  onOpenCatalog,
  onOpenDecisions,
  onDataChanged,
}: {
  onOpenCatalog?: () => void;
  onOpenDecisions?: () => void;
  onDataChanged?: () => void;
}) {
  const uid = useId();
  const [summary, setSummary] = useState<CeoSummary | null>(null);
  const [directive, setDirective] = useState('');
  const [needsLogin,setNeedsLogin] = useState(false);
  const [priority, setPriority] = useState<'STRATEGIC' | 'OPERATIONAL' | 'URGENT'>('STRATEGIC');
  const [blueprint, setBlueprint] = useState<'multi_floor_company' | 'dynamic_delegation' | 'dynamic' | 'core_4'>('dynamic_delegation');
  const [mode, setMode] = useState<'ollama' | 'cmux_auto' | 'cmux_codex' | 'cmux_agy' | 'mock'>('ollama');
  const [modelName, setModelName] = useState('qwen2.5-coder:3b');

  function resolvedModelForMode(m: typeof mode): string {
    if (m === 'ollama') return modelName;
    if (m === 'cmux_auto') return `cmux:auto+${modelName}`;
    if (m === 'cmux_codex') return 'cmux:codex';
    if (m === 'cmux_agy') return 'cmux:agy';
    return 'mock-v1';
  }
  const [depth, setDepth] = useState<number>();
  const [quota, setQuota] = useState<number>();
  const {quotas, depths, defaultQuota, defaultDepth} = dispatchOptions(summary?.dispatch_limits);
  const concurrentQuota = quota !== undefined && quotas.includes(quota) ? quota : defaultQuota;
  const maxTokensPerStage = depth !== undefined && depths.includes(depth) ? depth : defaultDepth;
  const noCapacity = !quotas.length || !depths.length;
  const [onHold, setOnHold] = useState(false);
  const [recommended, setRecommended] = useState<RecommendedSpecialist[]>([]);
  const [attachments, setAttachments] = useState<PendingAttachment[]>([]);
  const [dispatching, setDispatching] = useState(false);
  const [simulating, setSimulating] = useState(false);
  const [simResult, setSimResult] = useState<{
    estimated_agents: number;
    estimated_waves: number;
    estimated_floors: number;
    estimated_tokens: number;
    estimated_latency_sec: number;
    local_cost_usd: number;
    estimated_hybrid_cloud_usd: number;
  } | null>(null);
  const [revising, setRevising] = useState(false);
  const [directiveHistory, setDirectiveHistory] = useState<DirectiveFlowRecord[]>([]);
  const [lastDispatch, setLastDispatch] = useState<DirectiveFlowRecord | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/summary', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        setNeedsLogin(false);
        setSummary((await res.json()) as CeoSummary);
      } else if (res.status===401 || res.status===403) {
        setNeedsLogin(true);
        setSummary(null);
      }
    } catch {
      // keep prior summary cleanly
    }
  }, []);

  const loadRecommendations = useCallback(async (text: string) => {
    if (!text.trim()) return;
    try {
      const res = await fetch('/api/ceo/catalog/recommend', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({directive: text, limit: 6}),
      });
      if (res.status === 200) {
        const data = (await res.json()) as {recommended_agents?: RecommendedSpecialist[]};
        if (Array.isArray(data.recommended_agents)) setRecommended(data.recommended_agents);
      }
    } catch {
      // non-blocking recommendation preview
    }
  }, []);

  const loadDirectives = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/directives?limit=12', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as {items?: DirectiveFlowRecord[]};
        if (Array.isArray(data.items) && data.items.length > 0) {
          setDirectiveHistory(data.items);
          setLastDispatch(prev => prev ?? data.items![0]);
        }
      }
    } catch {
      // keep prior history cleanly
    }
  }, []);

  useEffect(() => {
    void loadSummary();
    void loadDirectives();
    void loadRecommendations(directive);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleDispatch() {
    if (noCapacity) return;
    setOnHold(false);
    setDispatching(true);
    setErrorMsg(null);
    try {
      const res = await fetch('/api/ceo/directives/dispatch', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          directive,
          priority,
          blueprint,
          mode,
          model_name: resolvedModelForMode(mode),
          concurrent_run_quota: concurrentQuota,
          max_output_tokens_per_stage: maxTokensPerStage,
          attachments: attachments.length > 0 ? attachments : undefined,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 && data.directive_record) {
        const rec = data.directive_record as DirectiveDispatchResult['directive_record'];
        setLastDispatch(rec);
        setDirectiveHistory(prev => [rec, ...prev.filter(item => item.directive_id !== rec.directive_id)].slice(0, 12));
        await loadSummary();
        onDataChanged?.();
      } else {
        if (res.status === 202 && data.outcome === 'HOLD') {
          setLastDispatch(null);
          setOnHold(true);
          void loadSummary();
        } else {
          setErrorMsg(directiveError(res.status, data));
          if (res.status === 403) void loadSummary();
        }
      }
    } catch {
      setErrorMsg('Görev hizmetine ulaşılamadı.');
    } finally {
      setDispatching(false);
    }
  }

  async function handleSimulate() {
    if (!directive.trim()) return;
    setOnHold(false);
    setSimulating(true);
    setErrorMsg(null);
    try {
      const res = await fetch('/api/ceo/directives/simulate', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          directive,
          blueprint,
          mode,
          max_output_tokens_per_stage: maxTokensPerStage,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 && typeof data.estimated_tokens === 'number') {
        setSimResult({
          estimated_agents: Number(data.estimated_agents ?? 0),
          estimated_waves: Number(data.estimated_waves ?? 0),
          estimated_floors: Number(data.estimated_floors ?? 0),
          estimated_tokens: Number(data.estimated_tokens ?? 0),
          estimated_latency_sec: Number(data.estimated_latency_sec ?? 0),
          local_cost_usd: Number(data.local_cost_usd ?? 0),
          estimated_hybrid_cloud_usd: Number(data.estimated_hybrid_cloud_usd ?? 0),
        });
      } else {
        setErrorMsg('Ön simülasyon yapılamadı. ' + directiveError(res.status, data));
      }
    } catch {
      setErrorMsg('Ön simülasyon hizmetine ulaşılamadı.');
    } finally {
      setSimulating(false);
    }
  }

  async function handleRevise(directiveId: string, revisionNote: string) {
    if (noCapacity) return;
    setOnHold(false);
    setRevising(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/ceo/directives/${encodeURIComponent(directiveId)}/revise`, {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          revision_note: revisionNote,
          blueprint,
          mode,
          model_name: resolvedModelForMode(mode),
          concurrent_run_quota: concurrentQuota,
          max_output_tokens_per_stage: maxTokensPerStage,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 && data.directive_record) {
        const rec = data.directive_record as DirectiveDispatchResult['directive_record'];
        setLastDispatch(rec);
        setDirectiveHistory(prev => [rec, ...prev.filter(item => item.directive_id !== rec.directive_id)].slice(0, 12));
        await loadSummary();
        onDataChanged?.();
      } else {
        setErrorMsg('Revizyon başlatılamadı. ' + directiveError(res.status, data));
      }
    } catch {
      setErrorMsg('Revizyon hizmetine ulaşılamadı.');
    } finally {
      setRevising(false);
    }
  }

  return (
    <section className="ceo-hero" aria-label="CEO Stratejik Komuta Merkezi" data-testid="ceo-command-hero">
      <div className="ceo-hero-head">
        <div>
          <h2 className="ceo-hero-title">Şirket görevi</h2>
          <p className="ceo-hero-sub">
            Hedefinizi yazın, ekibinizi seçin ve sonucu inceleyin.
          </p>
        </div>
        <div className="ceo-hero-actions">
          {onOpenCatalog && (
            <button type="button" className="btn-accent" data-testid="hero-open-catalog-btn" onClick={onOpenCatalog}>
              Ekipten uzman seç
            </button>
          )}
          {onOpenDecisions && (
            <button type="button" data-testid="hero-open-decisions-btn" onClick={onOpenDecisions}>
              Karar Kutusu ({summary?.pending_decisions_count ?? 0})
            </button>
          )}
        </div>
      </div>

      {needsLogin && <p role="status" className="notice">Görev göndermek için yetkili şirket oturumu gerekiyor. <a href="/office?preview=atelier">Örnek ofisi gez →</a></p>}
      {summary && <details><summary>Şirket göstergeleri</summary>
      <div className="ceo-kpi-grid" data-testid="ceo-live-kpis">
        <article className="ceo-kpi-card">
          <span className="ceo-kpi-label">Katalog Uzman Kadrosu</span>
          <strong className="ceo-kpi-value" data-testid="kpi-catalog-total">
            {summary?.catalog_agents_total ?? 267}
          </strong>
          <small>{summary?.departments_total ?? 18} departman · uzman havuzu</small>
        </article>
        <article className="ceo-kpi-card">
          <span className="ceo-kpi-label">Ofiste Aktif Ajan</span>
          <strong className="ceo-kpi-value" data-testid="kpi-active-agents">
            {summary?.active_office_agents ?? 8}
          </strong>
          <small>
            {summary?.active_floors ?? 3}/{summary?.total_floors ?? 4} kat aktif · rev {summary?.active_layout_revision ?? 'rev-1'}
          </small>
        </article>
        <article className="ceo-kpi-card ceo-kpi-amber">
          <span className="ceo-kpi-label">Bekleyen CEO Kararı</span>
          <strong className="ceo-kpi-value" data-testid="kpi-pending-decisions">
            {summary?.pending_decisions_count ?? 0}
          </strong>
          <small>{summary?.resolved_decisions_count ?? 0} çözümlendi · sessiz imza kapalı</small>
        </article>
        <article className="ceo-kpi-card ceo-kpi-teal">
          <span className="ceo-kpi-label">Yerel AI Maliyeti</span>
          <strong className="ceo-kpi-value">$0.00</strong>
          <small>
            {summary?.total_tokens_used ?? 0} token · {summary?.completed_directives_count ?? 0} direktif · harcama kapalı
          </small>
        </article>
      </div>

      </details>}
      <div className="ceo-directive-box">
        <div className="bar" style={{marginBottom: '0.55rem'}}>
          <label htmlFor={`${uid}-dir`} style={{fontWeight: 650, fontSize: '0.92rem'}}>
            Yeni görev
          </label>
          <span className="ceo-badge-soft">Yerel model</span>
        </div>
        <div className="chips" style={{marginBottom: '0.55rem'}} data-testid="ceo-directive-templates">
          {CEO_DIRECTIVE_TEMPLATES.map(tpl => (
            <button
              key={tpl.id}
              type="button"
              onClick={() => {
                setDirective(tpl.directive);
                setPriority(tpl.priority);
                void loadRecommendations(tpl.directive);
              }}
            >
              ⚡ {tpl.label}
            </button>
          ))}
        </div>
        <textarea
          id={`${uid}-dir`}
          data-testid="company-directive-input"
          rows={2}
          value={directive}
          onChange={e => setDirective(e.target.value)}
          onBlur={() => void loadRecommendations(directive)}
          className="ceo-textarea"
          placeholder="Örn. Yeni ürün için bir haftalık satış planı hazırla."
        />

        <div className="chips" style={{marginTop: '0.5rem', alignItems: 'center'}} data-testid="ceo-attachment-bar">
          <label style={{fontSize: '0.8rem', cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: '0.35rem'}}>
            <span>📎 Salt-Okunur Belge Ekle (en fazla 3 · .pdf/.xlsx/.docx/.csv/.md/.txt)</span>
            <input
              type="file"
              multiple
              accept=".pdf,.xlsx,.docx,.csv,.md,.txt"
              data-testid="ceo-attachment-input"
              style={{display: 'none'}}
              onChange={async e => {
                const files = Array.from(e.target.files ?? []).slice(0, 3);
                const next: PendingAttachment[] = [];
                for (const file of files) {
                  const dotIdx = file.name.lastIndexOf('.');
                  const ext = dotIdx >= 0 ? file.name.slice(dotIdx).toLowerCase() : '';
                  let excerpt = '';
                  if (TEXT_READABLE_EXTS.has(ext)) {
                    try {
                      excerpt = (await file.text()).slice(0, 4000);
                    } catch {
                      excerpt = '';
                    }
                  }
                  next.push({filename: file.name, byte_size: file.size, content_excerpt: excerpt});
                }
                setAttachments(prev => [...prev, ...next].slice(0, 3));
                e.target.value = '';
              }}
            />
          </label>
          {attachments.map(att => (
            <span key={att.filename} className="pill">
              📄 {att.filename} ({Math.max(1, Math.round(att.byte_size / 1024))} KB){' '}
              <button
                type="button"
                aria-label={`${att.filename} ekini kaldır`}
                style={{marginLeft: '0.3rem', border: 'none', background: 'transparent', cursor: 'pointer', padding: 0}}
                onClick={() => setAttachments(prev => prev.filter(x => x.filename !== att.filename))}
              >
                ×
              </button>
            </span>
          ))}
        </div>

        {recommended.length > 0 && (
          <div className="ceo-rec-strip" data-testid="ceo-recommended-specialists">
            <span className="ceo-rec-label">267 katalogdan önerilen uzmanlar:</span>
            {recommended.map(r => (
              <span key={r.catalog_id} className="ceo-rec-chip">
                <span className="ceo-dot" style={{background: r.color_token}} />
                {r.display_name} <small>({r.department_name})</small>
              </span>
            ))}
          </div>
        )}

        <div className="chips" style={{marginTop: '0.7rem', alignItems: 'center'}}>
          <details><summary>Öncelik, ekip ve model</summary><div className="chips"><select
            aria-label="Direktif önceliği"
            data-testid="ceo-priority-select"
            value={priority}
            onChange={e => setPriority(e.target.value as 'STRATEGIC' | 'OPERATIONAL' | 'URGENT')}
          >
            <option value="STRATEGIC">Stratejik öncelik</option>
            <option value="OPERATIONAL">Operasyonel öncelik</option>
            <option value="URGENT">Acil öncelik</option>
          </select>
          <select
            aria-label="Yürütme şablonu"
            data-testid="ceo-blueprint-select"
            value={blueprint}
            onChange={e => setBlueprint(e.target.value as 'multi_floor_company' | 'dynamic_delegation' | 'dynamic' | 'core_4')}
          >
            <option value="dynamic_delegation">Otonom Ekip (Ajanlar Kendisi Seçsin)</option>
            <option value="dynamic">Dinamik uzman ekibi</option>
            <option value="multi_floor_company">Çok Katlı Şirket (6 Ajan · 3 Kat)</option>
            <option value="core_4">Çekirdek Kat (4 Ajan · Kat 0)</option>
          </select>
          <select
            aria-label="Yanıt derinliği"
            data-testid="ceo-depth-select"
            value={maxTokensPerStage}
            onChange={e => setDepth(Number(e.target.value))}
          >
            {depths.map(n => (
              <option key={n} value={n}>
                {n <= 96 ? 'Kısa Özet' : n <= 192 ? 'Dengeli' : 'Detaylı'} ({n} token/aşama)
              </option>
            ))}
          </select>
          <select
            aria-label="Paralel dalga kotası"
            data-testid="ceo-quota-select"
            value={concurrentQuota}
            onChange={e => setQuota(Number(e.target.value))}
          >
            {quotas.map(n => (
              <option key={n} value={n}>{n} paralel ajan{n === defaultQuota ? ' (varsayılan)' : ''}</option>
            ))}
          </select>
          <select
            aria-label="Model motoru"
            data-testid="ceo-mode-select"
            value={mode}
            onChange={e => setMode(e.target.value as 'ollama' | 'cmux_auto' | 'cmux_codex' | 'cmux_agy' | 'mock')}
          >
            <option value="ollama">Yerel Ollama (Gerçek AI · Ücretsiz)</option>
            <option value="cmux_auto">CMUX Otomatik Hibrit (Ollama + Codex + Antigravity)</option>
            <option value="cmux_codex">CMUX · Codex</option>
            <option value="cmux_agy">CMUX · Antigravity</option>
            <option value="mock">Deneme (örnek yanıt)</option>
          </select>
          {(mode === 'ollama' || mode === 'cmux_auto') && (
            <select
              aria-label="Yerel model"
              value={modelName}
              onChange={e => setModelName(e.target.value)}
            >
              <option value="qwen2.5-coder:3b">qwen2.5-coder:3b</option>
              <option value="qwen2.5-coder:7b">qwen2.5-coder:7b</option>
            </select>
          )}
          </div></details><button
            type="button"
            className="btn-accent"
            data-testid="company-dispatch-button"
            disabled={needsLogin || noCapacity || dispatching || !directive.trim()}
            onClick={() => void handleDispatch()}
          >
            {dispatching ? 'Görev başlatılıyor…' : 'Görevi başlat'}
          </button>
          <button
            type="button"
            data-testid="ceo-simulate-button"
            disabled={needsLogin || noCapacity || simulating || !directive.trim()}
            onClick={() => void handleSimulate()}
          >
            {simulating ? 'Hesaplanıyor...' : 'Ön Simülasyon (Dry-Run)'}
          </button>
          <button type="button" disabled={needsLogin || !directive.trim()} onClick={() => void loadRecommendations(directive)}>
            Uzmanları Eşleştir
          </button>
        </div>

        {simResult && (
          <div
            className="notice"
            style={{borderLeft: '3px solid #38bdf8', marginTop: '0.55rem'}}
            data-testid="ceo-simulation-preview"
          >
            <strong>Ön Simülasyon (Dry-Run):</strong> {simResult.estimated_agents} ajan · {simResult.estimated_waves} dalga ·{' '}
            {simResult.estimated_floors} kat · ~{simResult.estimated_tokens.toLocaleString('tr-TR')} token ·{' '}
            ~{simResult.estimated_latency_sec} sn · Yerel: ${simResult.local_cost_usd.toFixed(2)} (Hibrit bulut tahmini: ${simResult.estimated_hybrid_cloud_usd.toFixed(4)} — harcama kapalı)
          </div>
        )}

      {noCapacity && <p role="alert">Oturum kotası görev yürütmek için yetersiz.</p>}
      {onHold && (
        <div className="notice" role="status" data-testid="ceo-directive-hold">
          Görev kaydedildi. Yürütme yetkisi bekleniyor.
        </div>
      )}
      {errorMsg && (
        <div className="notice" role="alert" style={{borderLeft: '3px solid #ef4444'}} data-testid="ceo-directive-error">
          <strong>{errorMsg}</strong>
        </div>
      )}

        {lastDispatch && (
          <div className="ceo-dispatch-result" data-testid="ceo-directive-result">
            <AgentTaskFlowViewer
              activeRecord={lastDispatch}
              history={directiveHistory}
              revising={revising}
              onSelectRecord={rec => setLastDispatch(rec)}
              onRevise={handleRevise}
            />
          </div>
        )}
      </div>
    </section>
  );
}
