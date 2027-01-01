"use client";
import {useCallback, useEffect, useState} from 'react';
import Link from 'next/link';
import FactoryStudioPanel from './FactoryStudioPanel';
import TeamQueue from './TeamQueue';
import {CoordinationTrail, RoutingControls, defaultRoute, reasonLabel, type AgentChoice, type CoordinationPlan} from './TeamCoordination';
import AgentTaskFlowViewer, {type DirectiveFlowRecord} from './AgentTaskFlowViewer';

type CapabilityRow = {
  capability_id: string;
  group: 'operational_management' | 'company_management' | 'extended_h01_gated' | 'non_delegable';
  title_tr: string;
  level: 'A1' | 'A2' | 'A3' | 'A4';
  default_enabled: boolean;
  h01_configurable: boolean;
  description_tr: string;
  enabled: boolean;
};

type PolicyResponse = {
  routing_choices?: AgentChoice[];
  selectable_total: number;
  selectable_enabled_count: number;
  capabilities: CapabilityRow[];
  hardware_routing_policy?: {
    host_ram_gb: number;
    gpu_vram_gb: number;
    local_3b_model: string;
    local_7b_model: string;
    max_parallel_when_7b_active: number;
  };
};

type DepartmentFlowRow = {
  department_slug: string;
  department_name: string;
  latest_goal: string;
  stages_total: number;
  stages_completed: number;
  progress_pct: number;
  agents: string[];
  models: string[];
  total_tokens: number;
};

type ProactiveEventRow = {
  event_id: string;
  trigger_id: string;
  title_tr: string;
  action_code: string;
  autonomy_level: string;
  status: string;
  summary_tr: string;
  triggered_at_epoch: number;
  decision_id?: string;
};

type ProactiveTriggerSpecRow = {
  trigger_id: string;
  title_tr: string;
  action_code: string;
  action_summary_tr: string;
  capability_id: string | null;
  default_level: string;
  requires_independent_security: boolean;
};

type QueuePreviewItem = {
  queue_id: string;
  source_type: string;
  item_id: string;
  autonomy_level: string;
  priority: string;
  category: string;
  title: string;
  summary: string;
};

type BriefingResponse = {
  briefing: {
    ai_ceo_title: string;
    ai_ceo_agent_id: string;
    status_badge: string;
    generated_at_epoch: number;
    headline_tr: string;
    bullets_tr: string[];
    kpis: {
      catalog_agents_total: number;
      departments_total: number;
      active_office_agents: number;
      completed_directives_count: number;
      pending_h01_items_count: number;
      enabled_capabilities_count: number;
      selectable_capabilities_total: number;
      total_tokens_used: number;
      local_cost_usd: number;
    };
    department_flows: DepartmentFlowRow[];
    recent_proactive_events: ProactiveEventRow[];
  };
  pending_queue_preview: QueuePreviewItem[];
  proactive_triggers: ProactiveTriggerSpecRow[];
  operations_halted: boolean;
  halt_reason: string | null;
};

type AiCeoPlanPreview = CoordinationPlan & {
  goal: string;
  classification: {
    worktype_id: string;
    worktype_title: string;
    priority: string;
    complexity: string;
    target_departments: string[];
    matched_playbook: {playbook_id?: string; title?: string} | null;
    selected_skills: string[];
  };
  department_delegations: Array<{
    department_slug: string;
    department_name: string;
    lead_title: string;
    assigned_lead_agent_id: string;
    specialist_title: string;
    assigned_specialist_agent_id: string;
  }>;
  stage_model_plan: Array<{
    task_id: string;
    agent_instance_id: string;
    stage_kind: string;
    compute_tier: string;
    preferred_local_model: string;
    rationale_tr: string;
  }>;
  resource_profile: {
    host_ram_gb: number;
    gpu_vram_gb: number;
    recommended_concurrent_quota: number;
    recommended_max_stage_tokens: number;
  };
  resource_estimate?: {
    total_steps: number;
    unique_agents: number;
    departments_count: number;
    steps_3b: number;
    steps_7b: number;
    estimated_tokens_low: number;
    estimated_tokens_high: number;
    recommended_budget_micro_usd: number;
    estimated_duration_sec_low: number;
    estimated_duration_sec_high: number;
    ram_profile_note_tr: string;
  };
  a3_staffing_recommendations: Array<{
    catalog_id: string;
    display_name: string;
    department_name: string;
    tier: string;
  }>;
};

const STRATEGIC_GOAL_EXAMPLES: readonly {id: string; label: string; goal: string}[] = [
  {
    id: 'tr-ai-market',
    label: 'Türkiye AI Otomasyon Pazarı & İş Modeli',
    goal: "Türkiye'deki yapay zekâ otomasyon pazarını araştır ve uygulanabilir bir iş modeli oluştur.",
  },
  {
    id: 'q3-budget-variance',
    label: 'Bütçe Sapma & Maliyet Optimizasyonu',
    goal: 'Departman bazlı bütçe, maliyet ve token verimliliğini analiz edip tasarruf planı çıkar.',
  },
  {
    id: 'arch-rls-audit',
    label: 'Teknik Mimari & Performans Planı',
    goal: 'PostgreSQL RLS ve yerel model geçidi performans darboğazlarını inceleyip teknik iyileştirme planı hazırla.',
  },
  {
    id: 'sla-deadline-risk',
    label: 'Sözleşme & Termin Risk Taraması',
    goal: 'Yaklaşan sözleşme terminlerini, KVKK uyum yükümlülüklerini ve gecikme risklerini analiz et.',
  },
];

const GROUP_LABELS: Record<CapabilityRow['group'], {title: string; subtitle: string}> = {
  operational_management: {
    title: 'Operasyonel yönetim (A1–A2)',
    subtitle: 'Planlama, ekip kurma, görev atama, onaylı rutinler ve iç koordinasyon.',
  },
  company_management: {
    title: 'Şirket yönetimi (A1–A2)',
    subtitle: 'Performans karnesi, iş yükü dengeleme, kadro önerisi ve günlük yönetici brifingi.',
  },
  extended_h01_gated: {
    title: 'Genişletilmiş yetki — A3 (İşlem bazlı H01 onayı)',
    subtitle: 'Kapalı olduğunda AI CEO işlemi kendi yürütmez; hazırlayıp H01 Karar Kutusuna sunar.',
  },
  non_delegable: {
    title: 'Devredilemez otorite — A4 (Kalıcı Kilitli)',
    subtitle: 'H01 ve bağımsız Security / QA otoritesindedir; AI CEO hiçbir koşulda devralamaz.',
  },
};

export default function AiCeoExecutiveCenterPanel({
  refreshSignal = 0,
  guidedGoal,
  onOpenCatalog,
  onOpenDecisions,
  onDataChanged,
}: {
  refreshSignal?: number;
  guidedGoal?: {text: string};
  onOpenCatalog?: () => void;
  onOpenDecisions?: () => void;
  onDataChanged?: () => void;
}) {
  const [goal, setGoal] = useState('');
  const [routing, setRouting] = useState(defaultRoute);
  const missingTarget = (routing.mode === 'department' || routing.mode === 'specialist') && !routing.target;
  function changeGoal(value: string) {
    setGoal(value);
    setPlanPreview(null);
    setFeedback(null);
    setErrorMsg(null);
  }
  useEffect(() => {
    if (!guidedGoal) return;
    setRouting(defaultRoute);
    changeGoal(guidedGoal.text);
    document.getElementById('h01-strategic-goal-input')?.focus();
  }, [guidedGoal]);
  const [needsLogin, setNeedsLogin] = useState(false);
  const [briefingData, setBriefingData] = useState<BriefingResponse | null>(null);
  const [policy, setPolicy] = useState<PolicyResponse | null>(null);
  const [draftToggles, setDraftToggles] = useState<Record<string, boolean>>({});
  const [planPreview, setPlanPreview] = useState<AiCeoPlanPreview | null>(null);
  const [lastExecution, setLastExecution] = useState<DirectiveFlowRecord | null>(null);
  const [planning, setPlanning] = useState(false);
  const [executing, setExecuting] = useState(false);
  const [revising, setRevising] = useState(false);
  const [savingPolicy, setSavingPolicy] = useState(false);
  const [triggerBusy, setTriggerBusy] = useState<string | null>(null);
  const [drawerTab, setDrawerTab] = useState<'closed' | 'policy' | 'proactive'>('closed');
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadExecutiveState = useCallback(async () => {
    try {
      const [bRes, pRes] = await Promise.all([
        fetch('/api/ceo/ai-ceo/briefing', {method: 'GET', cache: 'no-store'}),
        fetch('/api/ceo/ai-ceo/policy', {method: 'GET', cache: 'no-store'}),
      ]);
      if (bRes.status === 401 || bRes.status === 403 || pRes.status === 401 || pRes.status === 403) {
        setNeedsLogin(true);
        setBriefingData(null);
        setPolicy(null);
        return;
      }
      setNeedsLogin(false);
      if (bRes.ok) {
        setBriefingData((await bRes.json()) as BriefingResponse);
      }
      if (pRes.ok) {
        const pol = (await pRes.json()) as PolicyResponse;
        setPolicy(pol);
        const nextMap: Record<string, boolean> = {};
        for (const c of pol.capabilities ?? []) {
          if (c.h01_configurable) nextMap[c.capability_id] = c.enabled;
        }
        setDraftToggles(nextMap);
      }
    } catch {
      // keep existing view fail-closed
    }
  }, []);

  useEffect(() => {
    void loadExecutiveState();
  }, [loadExecutiveState, refreshSignal]);

  useEffect(() => {
    const onAuth = () => void loadExecutiveState();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadExecutiveState]);

  async function handlePlanPreview() {
    if (goal.trim().length < 3) {
      setErrorMsg('Planlama için en az 3 karakterlik bir şirket hedefi yazın.');
      return;
    }
    setPlanning(true);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await fetch('/api/ceo/ai-ceo/plan', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({goal: goal.trim(), routing}),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.ok && data.classification) {
        setPlanPreview(data as unknown as AiCeoPlanPreview);
        setFeedback('AI CEO hedef analizi tamamlandı: WorkType, departman liderleri ve 3B/7B yerel model planı hazır.');
      } else {
        setErrorMsg(reasonLabel(String(data.reason ?? 'Planlama başarısız.')));
      }
    } catch {
      setErrorMsg('AI CEO planlama servisine ulaşılamadı.');
    } finally {
      setPlanning(false);
    }
  }

  async function handleExecuteGoal() {
    if (goal.trim().length < 3) {
      setErrorMsg('Yürütme için en az 3 karakterlik bir şirket hedefi yazın.');
      return;
    }
    setExecuting(true);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await fetch('/api/ceo/ai-ceo/execute', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({goal: goal.trim(), mode: 'auto_local', routing}),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 && data.directive_record) {
        setLastExecution(data.directive_record as DirectiveFlowRecord);
        if (data.ai_ceo_plan) {
          setPlanPreview(data.ai_ceo_plan as AiCeoPlanPreview);
        }
        const a3Count = Array.isArray(data.a3_escalations) ? data.a3_escalations.length : 0;
        setFeedback((data.directive_record as DirectiveFlowRecord).status === 'REVISION_REQUIRED'
          ? 'Ekip uzlaşamadı. Açık konuları Karar Kutusunda inceleyin.'
          : `AI CEO raporu Karar Kutusuna sundu${
            a3Count > 0 ? ` · ${a3Count} adet A3 kadro önerisi H01 onayına eklendi.` : '.'
          }`,
        );
        await loadExecutiveState();
        onDataChanged?.();
      } else if (res.status === 202 && data.outcome === 'HOLD') {
        setFeedback('Görev kaydı HOLD durumunda alındı; yürütme kabulü bekleniyor.');
      } else {
        setErrorMsg(reasonLabel(String(data.reason ?? 'Yürütme reddedildi.')));
      }
    } catch {
      setErrorMsg('AI CEO yürütme servisine ulaşılamadı.');
    } finally {
      setExecuting(false);
    }
  }

  async function handleSavePolicy(resetDefaults = false) {
    setSavingPolicy(true);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await fetch('/api/ceo/ai-ceo/policy', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify(resetDefaults ? {reset_defaults: true} : {toggles: draftToggles}),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.ok) {
        setFeedback(
          resetDefaults
            ? 'AI CEO yetkileri varsayılan 12/16 (A1–A2 açık, A3 H01 onaylı, A4 kilitli) profiline döndürüldü.'
            : `AI CEO yetki matrisi güncellendi (${String(data.selectable_enabled_count ?? 12)}/16 yetki etkin).`,
        );
        await loadExecutiveState();
        onDataChanged?.();
      } else {
        setErrorMsg(String(data.reason ?? `Yetki güncellenemedi (HTTP ${res.status})`));
      }
    } catch {
      setErrorMsg('Yetki politikası servisine ulaşılamadı.');
    } finally {
      setSavingPolicy(false);
    }
  }

  async function handleTriggerProactive(triggerId: string, extraContext?: Record<string, unknown>) {
    setTriggerBusy(triggerId);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await fetch('/api/ceo/ai-ceo/proactive/trigger', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          trigger_id: triggerId,
          context: {
            subject: goal.trim() || 'Canlı şirket operasyonu kontrolü',
            ...extraContext,
          },
        }),
      });
      const data = (await res.json()) as {
        outcome?: string;
        event?: ProactiveEventRow;
        created_decision?: {decision_id: string};
        reason?: string;
      };
      if (res.ok && data.event) {
        setFeedback(
          `${data.event.title_tr}: ${data.event.summary_tr}${
            data.created_decision ? ` (Karar Kutusu: ${data.created_decision.decision_id})` : ''
          }`,
        );
        await loadExecutiveState();
        onDataChanged?.();
      } else {
        setErrorMsg(String(data.reason ?? `Tetikleyici çalıştırılamadı (HTTP ${res.status})`));
      }
    } catch {
      setErrorMsg('Proaktif olay servisine ulaşılamadı.');
    } finally {
      setTriggerBusy(null);
    }
  }

  async function handleReviseExecution(directiveId: string, revisionNote: string) {
    setRevising(true);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await fetch(`/api/ceo/directives/${encodeURIComponent(directiveId)}/revise`, {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          revision_note: revisionNote,
          mode: 'auto_local',
          max_output_tokens_per_stage: 192,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 && data.directive_record) {
        setLastExecution(data.directive_record as DirectiveFlowRecord);
        setFeedback(`AI CEO revizyon turunu tamamladı (${directiveId}).`);
        await loadExecutiveState();
        onDataChanged?.();
      } else {
        setErrorMsg(String(data.reason ?? `Revizyon başlatılamadı (HTTP ${res.status})`));
      }
    } catch {
      setErrorMsg('Revizyon servisine ulaşılamadı.');
    } finally {
      setRevising(false);
    }
  }

  const kpis = briefingData?.briefing.kpis;
  const flows = briefingData?.briefing.department_flows ?? [];
  const pendingPreview = briefingData?.pending_queue_preview ?? [];
  const enabledDraftCount = Object.values(draftToggles).filter(Boolean).length;

  return (
    <section
      className="ceo-hero"
      aria-label="AI CEO Executive Command Center"
      data-testid="ai-ceo-executive-center"
    >
      <div className="ceo-hero-head">
        <div>
          <div className="eyebrow">H01 · STRATEJİK KOMUT · EXECUTIVE COMMAND CENTER</div>
          <h2 className="ceo-hero-title">AI CEO — Operasyon Direktörü</h2>
          <p className="ceo-hero-sub">
            Sen şirketin stratejik hedefini belirle; WorkType, departman liderleri, uzman ajanlar, Playbook ve 16 GB RAM
            uyumlu 3B/7B yerel model yönlendirmesini AI CEO otomatik yönetsin.
          </p>
        </div>
        <div className="ceo-hero-actions">
          <button
            type="button"
            data-testid="ai-ceo-refresh-briefing-btn"
            disabled={needsLogin || triggerBusy === 'daily_morning_routine'}
            onClick={() => void handleTriggerProactive('daily_morning_routine')}
          >
            {triggerBusy === 'daily_morning_routine' ? 'Yenileniyor...' : '☀ Günlük Brifingi Yenile'}
          </button>
          {onOpenDecisions && (
            <button type="button" data-testid="ai-ceo-open-decisions-btn" onClick={onOpenDecisions}>
              Karar Kutusu ({kpis?.pending_h01_items_count ?? 0})
            </button>
          )}
          <Link className="action-link" href="/office" data-testid="ai-ceo-open-office-link">
            Sanal Ofis ↗
          </Link>
        </div>
      </div>

      {needsLogin && (
        <p role="status" className="notice" data-testid="ai-ceo-login-notice">
          AI CEO komuta merkezini canlı kullanmak için sağ üstten <strong>H01 CEO Girişi</strong> yapın.
        </p>
      )}

      {feedback && (
        <div className="notice" style={{borderLeft: '3px solid #10b981'}} data-testid="ai-ceo-feedback">
          {feedback}
        </div>
      )}
      {errorMsg && (
        <div className="notice" style={{borderLeft: '3px solid #ef4444'}} data-testid="ai-ceo-error">
          <strong>{errorMsg}</strong>
        </div>
      )}

      {/* KPI Strip: 267 Catalog / 18 Departments / Active Agents / 12 of 16 Autonomy */}
      <div className="ceo-kpi-grid" data-testid="ai-ceo-kpi-strip">
        <article className="ceo-kpi-card">
          <span className="ceo-kpi-label">Ajan Kataloğu</span>
          <strong className="ceo-kpi-value" data-testid="ai-ceo-kpi-catalog">
            {kpis?.catalog_agents_total ?? 267}
          </strong>
          <small>
            {onOpenCatalog ? (
              <button
                type="button"
                onClick={onOpenCatalog}
                style={{padding: 0, minHeight: 0, border: 'none', background: 'transparent', textDecoration: 'underline'}}
              >
                Kullanılabilir uzman havuzunu aç →
              </button>
            ) : (
              'Kullanılabilir çalışan kataloğu'
            )}
          </small>
        </article>
        <article className="ceo-kpi-card">
          <span className="ceo-kpi-label">Departman</span>
          <strong className="ceo-kpi-value" data-testid="ai-ceo-kpi-departments">
            {kpis?.departments_total ?? 18}
          </strong>
          <small>Security &amp; Bağımsız QA emir zinciri dışı</small>
        </article>
        <article className="ceo-kpi-card ceo-kpi-teal">
          <span className="ceo-kpi-label">Ofiste Aktif Ajan</span>
          <strong className="ceo-kpi-value" data-testid="ai-ceo-kpi-active">
            {kpis ? kpis.active_office_agents : '—'}
          </strong>
          <small>
            {kpis
              ? `${kpis.completed_directives_count} tamamlanan operasyon · $0.00 yerel`
              : 'Canlı oturum bekleniyor'}
          </small>
        </article>
        <article className="ceo-kpi-card ceo-kpi-amber">
          <span className="ceo-kpi-label">AI CEO Yetki Seviyesi</span>
          <strong className="ceo-kpi-value" data-testid="ai-ceo-kpi-autonomy">
            {policy ? `${policy.selectable_enabled_count}/${policy.selectable_total}` : '12/16'}
          </strong>
          <small>A1–A2 otonom · A3 H01 onaylı · 5 A4 kilitli</small>
        </article>
      </div>

      {/* Single Strategic Goal Command Input */}
      <div className="ceo-directive-box" style={{marginBottom: '16px'}}>
        <div className="bar" style={{marginBottom: '8px'}}>
          <label htmlFor="h01-strategic-goal-input" style={{fontWeight: 650, fontSize: '0.95rem'}}>
            Şirketin için yeni bir hedef belirle
          </label>
          <span className="ceo-badge-soft">Otomatik WorkType · 3B/7B Dinamik Yerel Geçit (16 GB RAM)</span>
        </div>

        <div className="chips" style={{marginBottom: '8px'}} data-testid="ai-ceo-goal-examples">
          {STRATEGIC_GOAL_EXAMPLES.map(ex => (
            <button key={ex.id} type="button" disabled={planning || executing} onClick={() => changeGoal(ex.goal)}>
              ⚡ {ex.label}
            </button>
          ))}
        </div>

        <textarea
          id="h01-strategic-goal-input"
          data-testid="ai-ceo-goal-input"
          rows={2}
          value={goal}
          disabled={planning || executing} maxLength={2000} onChange={e => changeGoal(e.target.value)}
          className="ceo-textarea"
          placeholder="Örn: Türkiye'deki yapay zekâ otomasyon pazarını araştır ve uygulanabilir bir iş modeli oluştur."
        />

        <RoutingControls value={routing} choices={policy?.routing_choices ?? []} disabled={planning || executing}
          onChange={value => {setRouting(value); changeGoal(goal);}} />
        <div className="bar" style={{marginTop: '10px'}}>
          <small>
            WorkType, departman, uzman ajan, Playbook ve model seçimi AI CEO tarafından yetki sınırları içinde yapılır.
          </small>
          <div className="chips">
            <button
              type="button"
              data-testid="ai-ceo-plan-btn"
              disabled={needsLogin || planning || executing || missingTarget}
              onClick={() => void handlePlanPreview()}
            >
              {planning ? 'Planlanıyor...' : '🔍 Operasyon Planını Önizle'}
            </button>
            <button
              type="button"
              className="btn-accent"
              data-testid="ai-ceo-execute-btn"
              disabled={needsLogin || planning || executing || missingTarget || !!planPreview?.execution_holds?.length || briefingData?.operations_halted}
              onClick={() => void handleExecuteGoal()}
            >
              {executing ? 'AI CEO Yürütüyor...' : '▶ AI CEO’ya Devret ve Yürüt'}
            </button>
          </div>
        </div>

        {!needsLogin && <TeamQueue goal={goal} routing={routing}
          recommendedBudget={planPreview?.resource_estimate?.recommended_budget_micro_usd}
          disabled={planning || executing || missingTarget || !!briefingData?.operations_halted || !!planPreview?.execution_holds?.length}
          onComplete={rec => {setLastExecution(rec); void loadExecutiveState(); onDataChanged?.();}} />}

        {!needsLogin && <FactoryStudioPanel goal={goal} routing={routing}
          disabled={planning || executing || missingTarget || !!briefingData?.operations_halted || !!planPreview?.execution_holds?.length}
          onFactoryChanged={() => {void loadExecutiveState(); onDataChanged?.();}} />}
        {planPreview && (
          <div
            style={{
              marginTop: '12px',
              padding: '12px 14px',
              borderRadius: '11px',
              background: 'rgba(139,124,246,0.08)',
              border: '1px solid rgba(139,124,246,0.28)',
            }}
            data-testid="ai-ceo-plan-preview"
          >
            <div className="bar">
              <strong>
                Otomatik Sınıflandırma: {planPreview.classification.worktype_title} ({planPreview.classification.priority})
              </strong>
              <span className="pill">
                Paralel Kota: {planPreview.resource_profile.recommended_concurrent_quota} · Tavan:{' '}
                {planPreview.resource_profile.recommended_max_stage_tokens} token/aşama
              </span>
            </div>
            <div style={{fontSize: '12.5px', marginTop: '6px', color: 'var(--muted)'}}>
              Hedef Departmanlar: <strong>{planPreview.classification.target_departments.join(', ')}</strong> · Beceriler:{' '}
              <strong>{planPreview.classification.selected_skills.join(', ')}</strong>
              {planPreview.classification.matched_playbook?.title && (
                <>
                  {' '}
                  · Playbook: <strong>{planPreview.classification.matched_playbook.title}</strong>
                </>
              )}
            </div>
            {planPreview.resource_estimate && (
              <div
                data-testid="ai-ceo-resource-estimate"
                style={{fontSize: '12px', marginTop: '6px', color: '#a5f3fc'}}
              >
                Ön Tahmin: <strong>{planPreview.resource_estimate.total_steps} adım</strong> ·{' '}
                <strong>{planPreview.resource_estimate.unique_agents} ajan</strong> · Tahmini süre:{' '}
                <strong>
                  {planPreview.resource_estimate.estimated_duration_sec_low}–
                  {planPreview.resource_estimate.estimated_duration_sec_high} sn
                </strong>{' '}
                · Önerilen bütçe:{' '}
                <strong>
                  {planPreview.resource_estimate.recommended_budget_micro_usd.toLocaleString('tr-TR')} mikro-USD
                </strong>{' '}
                ({planPreview.resource_estimate.ram_profile_note_tr})
              </div>
            )}
            <div className="chips" style={{marginTop: '8px'}}>
              {planPreview.stage_model_plan.map(st => (
                <span key={st.task_id} className="ceo-rec-chip">
                  <strong>{st.task_id}</strong> → {st.agent_instance_id}{' '}
                  <small>({st.preferred_local_model})</small>
                </span>
              ))}
            </div>
            <CoordinationTrail plan={planPreview} />
            {planPreview.a3_staffing_recommendations.length > 0 && (
              <div style={{marginTop: '8px', fontSize: '12px', color: '#fcd34d'}}>
                ⚠ A3 Kadro Önerisi ({planPreview.a3_staffing_recommendations.length} uzman henüz aktif kadroda değil;
                eksik atamalar için H01 kadro kararı gerekir):{' '}
                {planPreview.a3_staffing_recommendations.map(g => `${g.display_name} (${g.department_name})`).join(', ')}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Live Briefing + Department Operation Flows + H01 Pending Decisions */}
      {briefingData && (
        <div className="exec-secondary-grid" style={{marginTop: '14px'}} data-testid="ai-ceo-live-overview-grid">
          <div className="panel" style={{margin: 0}}>
            <div className="bar">
              <div>
                <div className="eyebrow">CANLI YÖNETİCİ BRİFİNGİ &amp; OPERASYON AKIŞI</div>
                <h3>{briefingData.briefing.headline_tr}</h3>
              </div>
              <span className="ceo-status-tag tag-emerald">{briefingData.briefing.status_badge}</span>
            </div>
            <ul style={{margin: '8px 0 12px', paddingLeft: '18px', fontSize: '12.5px', lineHeight: 1.55}}>
              {briefingData.briefing.bullets_tr.map((b, idx) => (
                <li key={idx}>{b}</li>
              ))}
            </ul>

            <div style={{borderTop: '1px solid var(--ceo-border)', paddingTop: '10px'}}>
              <strong style={{fontSize: '12.5px'}}>Departman Operasyon Akışı (Canlı Veritabanı Kaydı)</strong>
              {flows.length === 0 ? (
                <div className="empty" style={{marginTop: '8px', padding: '12px', fontSize: '12px'}}>
                  Henüz yürütülmüş departman iş akışı bulunmuyor. Yukarıdan hedef belirleyerek ilk çok katmanlı operasyonu
                  başlatabilirsiniz.
                </div>
              ) : (
                <div style={{display: 'grid', gap: '8px', marginTop: '8px'}} data-testid="ai-ceo-department-flows">
                  {flows.map(fl => (
                    <div
                      key={fl.department_slug}
                      style={{
                        padding: '9px 11px',
                        borderRadius: '9px',
                        background: 'rgba(11,15,24,0.45)',
                        border: '1px solid var(--ceo-border)',
                      }}
                    >
                      <div className="bar" style={{fontSize: '12.5px'}}>
                        <span>
                          <strong>{fl.department_name}</strong> · <small>{fl.latest_goal}</small>
                        </span>
                        <strong>%{fl.progress_pct}</strong>
                      </div>
                      <div
                        role="progressbar"
                        aria-valuenow={fl.progress_pct}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        style={{
                          height: '6px',
                          borderRadius: '999px',
                          background: 'rgba(148,163,184,0.18)',
                          overflow: 'hidden',
                          margin: '6px 0',
                        }}
                      >
                        <div
                          style={{
                            width: `${fl.progress_pct}%`,
                            height: '100%',
                            background: 'linear-gradient(90deg,#8b7cf6,#2dd4bf)',
                          }}
                        />
                      </div>
                      <small style={{fontSize: '11px'}}>
                        Ekip: {fl.agents.slice(0, 3).join(', ')} · Model: {fl.models.join(', ')} · {fl.total_tokens} token
                      </small>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="panel" style={{margin: 0}}>
            <div className="bar">
              <div>
                <div className="eyebrow">BİRLEŞİK H01 ONAY KUYRUĞU ÖZETİ</div>
                <h3>H01 karar bekleyen işlemler ({kpis?.pending_h01_items_count ?? 0})</h3>
              </div>
              <span className="ceo-status-tag tag-amber">AI CEO izinli işleri sürdürüyor</span>
            </div>

            {pendingPreview.length === 0 ? (
              <div className="empty" style={{marginTop: '10px', padding: '14px', fontSize: '12.5px'}}>
                H01 onayı bekleyen açık işlem yok. A1 ve A2 operasyonlar belirlenen politikayla yürütülüyor.
              </div>
            ) : (
              <div style={{display: 'grid', gap: '8px', marginTop: '10px'}} data-testid="ai-ceo-pending-preview">
                {pendingPreview.map(item => (
                  <div
                    key={item.queue_id}
                    style={{
                      padding: '10px 12px',
                      borderRadius: '10px',
                      borderLeft: '3px solid #f59e0b',
                      background: 'rgba(11,15,24,0.45)',
                      border: '1px solid var(--ceo-border)',
                    }}
                  >
                    <div className="bar">
                      <strong style={{fontSize: '12.5px'}}>{item.title}</strong>
                      <span className="ceo-status-tag tag-amber">
                        {item.autonomy_level} · {item.source_type}
                      </span>
                    </div>
                    <p style={{fontSize: '12px', margin: '4px 0 0', color: 'var(--muted)'}}>{item.summary}</p>
                  </div>
                ))}
              </div>
            )}

            <div className="chips" style={{marginTop: '12px'}}>
              {onOpenDecisions && (
                <button type="button" className="btn-accent" onClick={onOpenDecisions}>
                  Tüm Birleşik Kuyruğu İncele →
                </button>
              )}
              <button
                type="button"
                aria-pressed={drawerTab === 'policy'}
                data-testid="ai-ceo-toggle-policy-tab"
                onClick={() => setDrawerTab(prev => (prev === 'policy' ? 'closed' : 'policy'))}
              >
                ⚙ AI CEO Yetki Matrisi ({policy ? `${policy.selectable_enabled_count}/16` : '12/16'})
              </button>
              <button
                type="button"
                aria-pressed={drawerTab === 'proactive'}
                data-testid="ai-ceo-toggle-proactive-tab"
                onClick={() => setDrawerTab(prev => (prev === 'proactive' ? 'closed' : 'proactive'))}
              >
                ⚡ Proaktif Tetikleyiciler (11)
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Expandable Tab 1: 12/16 Autonomy Matrix Editor */}
      {drawerTab === 'policy' && policy && (
        <div className="panel" style={{marginTop: '14px'}} data-testid="ai-ceo-policy-editor">
          <div className="bar">
            <div>
              <div className="eyebrow">AŞAMA 3 &amp; BÖLÜM 9 · DÖRT SEVİYELİ OTONOMİ SİSTEMİ</div>
              <h3>AI CEO Yetki ve Otonomi Matrisi ({enabledDraftCount}/16 seçilebilir yetki işaretli)</h3>
              <p className="sub">
                AI CEO kendi yetkisini yükseltemez. Yalnızca H01 seçilebilir A1–A3 yetkilerini değiştirebilir; A4
                devredilemez otoriteler kalıcı olarak kilitlidir.
              </p>
            </div>
            <div className="chips">
              <button
                type="button"
                data-testid="ai-ceo-policy-reset-btn"
                disabled={savingPolicy}
                onClick={() => void handleSavePolicy(true)}
              >
                Varsayılana dön (12/16)
              </button>
              <button
                type="button"
                className="btn-accent"
                data-testid="ai-ceo-policy-save-btn"
                disabled={savingPolicy}
                onClick={() => void handleSavePolicy(false)}
              >
                {savingPolicy ? 'Kaydediliyor...' : 'Seçilen yetkileri kaydet'}
              </button>
            </div>
          </div>

          {(['operational_management', 'company_management', 'extended_h01_gated', 'non_delegable'] as const).map(grp => {
            const rows = policy.capabilities.filter(c => c.group === grp);
            const meta = GROUP_LABELS[grp];
            return (
              <div key={grp} style={{marginTop: '14px'}}>
                <div className="bar" style={{marginBottom: '6px'}}>
                  <strong>{meta.title}</strong>
                  <small>{meta.subtitle}</small>
                </div>
                <div className="sectiongrid" style={{marginTop: 0}}>
                  {rows.map(cap => {
                    const checked = cap.h01_configurable ? Boolean(draftToggles[cap.capability_id]) : false;
                    return (
                      <label
                        key={cap.capability_id}
                        className="item"
                        style={{
                          display: 'flex',
                          alignItems: 'flex-start',
                          gap: '10px',
                          cursor: cap.h01_configurable ? 'pointer' : 'not-allowed',
                          opacity: cap.h01_configurable ? 1 : 0.72,
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={!cap.h01_configurable || savingPolicy}
                          data-testid={`ai-ceo-cap-${cap.capability_id}`}
                          onChange={e =>
                            setDraftToggles(prev => ({...prev, [cap.capability_id]: e.target.checked}))
                          }
                          style={{marginTop: '4px'}}
                        />
                        <div style={{flex: 1}}>
                          <div className="bar">
                            <strong style={{fontSize: '13px'}}>{cap.title_tr}</strong>
                            <span
                              className={`ceo-status-tag ${
                                cap.level === 'A1' || cap.level === 'A2'
                                  ? 'tag-emerald'
                                  : cap.level === 'A3'
                                    ? 'tag-amber'
                                    : 'tag-slate'
                              }`}
                            >
                              {cap.level} {!cap.h01_configurable ? '· KİLİTLİ' : ''}
                            </span>
                          </div>
                          <p style={{fontSize: '12px', margin: '4px 0 0'}}>{cap.description_tr}</p>
                        </div>
                      </label>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Expandable Tab 2: 11 Event-Based Proactive Operations */}
      {drawerTab === 'proactive' && briefingData && (
        <div className="panel" style={{marginTop: '14px'}} data-testid="ai-ceo-proactive-panel">
          <div className="bar">
            <div>
              <div className="eyebrow">AŞAMA 6 · SÜREKLİ LLM ÇALIŞTIRMADAN OLAY BAZLI TETİKLEME</div>
              <h3>Proaktif AI CEO Operasyon Kuralları (11 Tetikleyici)</h3>
              <p className="sub">
                Scheduler ve Event Store sinyalleri deterministik yetki kapısından geçer: A1/A2 izinli aksiyonlar anında
                uygulanır, limit aşımı veya A3 durumları H01 Karar Kutusuna düşer, güvenlik ihlalleri bağımsız
                Security mekanizmasına eskale edilir.
              </p>
            </div>
          </div>

          <div className="sectiongrid">
            {briefingData.proactive_triggers.map(tr => (
              <article key={tr.trigger_id} className="item">
                <div className="bar">
                  <strong style={{fontSize: '13px'}}>{tr.title_tr}</strong>
                  <span
                    className={`ceo-status-tag ${
                      tr.requires_independent_security
                        ? 'tag-amber'
                        : tr.default_level === 'A1' || tr.default_level === 'A2'
                          ? 'tag-emerald'
                          : 'tag-slate'
                    }`}
                  >
                    {tr.requires_independent_security ? 'SECURITY BAĞIMSIZ' : tr.default_level}
                  </span>
                </div>
                <p style={{fontSize: '12px', margin: '6px 0'}}>{tr.action_summary_tr}</p>
                <div className="chips">
                  <button
                    type="button"
                    data-testid={`proactive-run-${tr.trigger_id}`}
                    disabled={triggerBusy !== null}
                    onClick={() => void handleTriggerProactive(tr.trigger_id)}
                  >
                    {triggerBusy === tr.trigger_id ? 'Çalışıyor...' : 'Olayı Simüle Et / Tetikle'}
                  </button>
                  {tr.trigger_id === 'task_failed' && (
                    <button
                      type="button"
                      data-testid="proactive-run-task-failed-escalate"
                      disabled={triggerBusy !== null}
                      onClick={() => void handleTriggerProactive('task_failed', {retry_count: 1})}
                    >
                      Tekrar Sınırı Aşımı → H01 Eskalasyonu
                    </button>
                  )}
                </div>
              </article>
            ))}
          </div>

          {briefingData.briefing.recent_proactive_events.length > 0 && (
            <div style={{marginTop: '14px', borderTop: '1px solid var(--ceo-border)', paddingTop: '12px'}}>
              <strong style={{fontSize: '12.5px'}}>Son Proaktif Olay Kayıtları</strong>
              <div style={{display: 'grid', gap: '6px', marginTop: '8px'}}>
                {briefingData.briefing.recent_proactive_events.map(ev => (
                  <div
                    key={ev.event_id}
                    style={{
                      fontSize: '12px',
                      padding: '8px 10px',
                      borderRadius: '8px',
                      background: 'rgba(11,15,24,0.45)',
                      border: '1px solid var(--ceo-border)',
                    }}
                  >
                    <strong>[{ev.autonomy_level} · {ev.status}]</strong> {ev.title_tr} — {ev.summary_tr}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Executed Goal Live Report & DAG Flow */}
      {lastExecution && (
        <div style={{marginTop: '16px'}}>
          <AgentTaskFlowViewer
            activeRecord={lastExecution}
            history={[lastExecution]}
            revising={revising}
            onSelectRecord={rec => setLastExecution(rec)}
            onRevise={handleReviseExecution}
          />
        </div>
      )}
    </section>
  );
}
