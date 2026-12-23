"use client";
import {useCallback, useEffect, useId, useState} from 'react';
import FormattedReport from './FormattedReport';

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
  directive_record: {
    directive_id: string;
    directive: string;
    priority: string;
    workitem_id: string;
    decision_id: string;
    floors_touched: string[];
    cross_floor_handoff_count: number;
    wave_count: number;
    total_tokens: number;
    all_real_local_model: boolean;
    any_mock_used: boolean;
    qa_verdict: {verdict: string; iv_verified: boolean; human_approval_required: boolean};
    final_report: string;
  };
};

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
  const [blueprint, setBlueprint] = useState<'dynamic' | 'multi_floor_company' | 'core_4'>('dynamic');
  const [mode, setMode] = useState<'ollama' | 'mock'>('ollama');
  const [modelName, setModelName] = useState('qwen2.5-coder:3b');
  const [recommended, setRecommended] = useState<RecommendedSpecialist[]>([]);
  const [dispatching, setDispatching] = useState(false);
  const [lastDispatch, setLastDispatch] = useState<DirectiveDispatchResult['directive_record'] | null>(null);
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

  useEffect(() => {
    void loadSummary();
    void loadRecommendations(directive);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleDispatch() {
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
          model_name: mode === 'ollama' ? modelName : 'mock-v1',
          concurrent_run_quota: 3,
          max_output_tokens_per_stage: 96,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 && data.directive_record) {
        const rec = data.directive_record as DirectiveDispatchResult['directive_record'];
        setLastDispatch(rec);
        await loadSummary();
        onDataChanged?.();
      } else {
        if (res.status === 202 && data.outcome === 'HOLD') {
          setLastDispatch(null);
          setErrorMsg('Görev kaydedildi. Yürütme yetkisi bekleniyor.');
          onDataChanged?.();
        } else setErrorMsg(String(data.reason ?? `HTTP ${res.status}`));
      }
    } catch {
      setErrorMsg('CEO_BACKEND_UNREACHABLE');
    } finally {
      setDispatching(false);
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
          <small>{summary?.departments_total ?? 18} departman · DEC-28B G5 ölçeği</small>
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
            onChange={e => setBlueprint(e.target.value as 'dynamic' | 'multi_floor_company' | 'core_4')}
          >
            <option value="dynamic">Dinamik uzman ekibi</option>
              <option value="multi_floor_company">Çok Katlı Şirket (6 Ajan · 3 Kat)</option>
            <option value="core_4">Çekirdek Kat (4 Ajan · Kat 0)</option>
          </select>
          <select
            aria-label="Model motoru"
            data-testid="ceo-mode-select"
            value={mode}
            onChange={e => setMode(e.target.value as 'ollama' | 'mock')}
          >
            <option value="ollama">Yerel Ollama (Gerçek AI)</option>
            <option value="mock">Deneme (örnek yanıt)</option>
          </select>
          {mode === 'ollama' && (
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
            disabled={needsLogin || dispatching || !directive.trim()}
            onClick={() => void handleDispatch()}
          >
            {dispatching ? 'Görev başlatılıyor…' : 'Görevi başlat'}
          </button>
          <button type="button" disabled={needsLogin || !directive.trim()} onClick={() => void loadRecommendations(directive)}>
            Uzmanları Eşleştir
          </button>
        </div>

        {errorMsg && (
          <div className="notice" style={{borderLeft: '3px solid #ef4444'}} data-testid="ceo-directive-error">
            Görev başlatılamadı. <strong>{errorMsg}</strong>
          </div>
        )}

        {lastDispatch && (
          <div className="ceo-dispatch-result" data-testid="company-directive-result">
            <div className="bar">
              <strong>
                Direktif tamamlandı ({lastDispatch.workitem_id}) · {lastDispatch.wave_count} dalga ·{' '}
                {lastDispatch.floors_touched.length} kat · {lastDispatch.cross_floor_handoff_count} portal geçişi
              </strong>
              <span className="pill">
                QA: {lastDispatch.qa_verdict.verdict} · {lastDispatch.total_tokens} token · Karar Kutusu açıldı
              </span>
            </div>
            <FormattedReport text={lastDispatch.final_report} />
            <small>
              Karar ID: {lastDispatch.decision_id} · Gerçek Yerel AI: {String(lastDispatch.all_real_local_model)} · IV
              Verified: {String(lastDispatch.qa_verdict.iv_verified)} · Harcama: $0.00
            </small>
          </div>
        )}
      </div>
    </section>
  );
}
