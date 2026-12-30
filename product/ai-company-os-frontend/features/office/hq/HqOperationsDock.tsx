'use client';

import {useCallback, useEffect, useMemo, useState} from 'react';
import {
  HQ_ACTIVITY_PAVILIONS,
  resolveAgentActivityZone,
  summarizeActivityZones,
  type ActivityPavilionId,
} from '../atrium3d/activityZones';
import type {Reading} from './company';

type DockTab = 'pavilions' | 'waves';

type WaveRunSummary = {
  run_id?: string;
  blueprint?: string;
  user_request?: string;
  outcome?: string;
  wave_count?: number;
  total_tokens?: number;
  qa_verdict?: {verdict?: string};
  stages?: Array<{agent_instance_id?: string; role?: string; status?: string; department_id?: string}>;
};

export default function HqOperationsDock({
  company,
  reading,
  refreshing,
  onRefreshCompany,
}: {
  company: boolean;
  reading: Reading | null;
  refreshing: boolean;
  onRefreshCompany: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<DockTab>('pavilions');
  const [selectedPavilion, setSelectedPavilion] = useState<ActivityPavilionId | 'all'>('all');

  // Multi-Agent Wave Executor state (live company mode only)
  const [userRequest, setUserRequest] = useState(
    '267 uzman kadrosuyla kısa operasyonel durum ve öncelik özeti üret.'
  );
  const [blueprint, setBlueprint] = useState<'multi_floor_company' | 'core_4' | 'dynamic_delegation'>(
    'multi_floor_company'
  );
  const [mode, setMode] = useState<'ollama' | 'cmux_auto' | 'cmux_codex' | 'cmux_agy' | 'mock'>('ollama');
  const [quota, setQuota] = useState(3);
  const [maxParallel, setMaxParallel] = useState(4);
  const [maxStageTokens, setMaxStageTokens] = useState(192);
  const [executing, setExecuting] = useState(false);
  const [waveError, setWaveError] = useState<string | null>(null);
  const [waveHoldNotice, setWaveHoldNotice] = useState<string | null>(null);
  const [lastRun, setLastRun] = useState<WaveRunSummary | null>(null);
  const [recentRuns, setRecentRuns] = useState<WaveRunSummary[]>([]);

  const activityAgents = useMemo(
    () =>
      (reading?.agents ?? []).map(a => ({
        agent_instance_id: a.id,
        display_name: a.name,
        role: a.roleLabel,
        department_name: a.zoneId,
        operational_state: a.state,
        task_summary: a.task,
      })),
    [reading]
  );

  const pavilionSummary = useMemo(() => summarizeActivityZones(activityAgents), [activityAgents]);

  const filteredAgents = useMemo(() => {
    if (selectedPavilion === 'all') return activityAgents;
    return activityAgents.filter(a => resolveAgentActivityZone(a) === selectedPavilion);
  }, [activityAgents, selectedPavilion]);

  const loadRecentRuns = useCallback(async () => {
    if (!company) return;
    try {
      const [runsRes, sumRes] = await Promise.all([
        fetch('/api/office/multi-agent/runs', {
          cache: 'no-store',
          credentials: 'same-origin',
        }),
        fetch('/api/ceo/summary', {
          cache: 'no-store',
          credentials: 'same-origin',
        }),
      ]);
      if (runsRes.ok) {
        const data = await runsRes.json();
        if (Array.isArray(data?.runs)) {
          setRecentRuns([...data.runs].reverse().slice(0, 6));
        }
      }
      if (sumRes.ok) {
        const sumData = await sumRes.json();
        const limParallel = Number(sumData?.dispatch_limits?.max_parallel);
        const limTokens = Number(sumData?.dispatch_limits?.max_stage_tokens);
        if (Number.isFinite(limParallel) && limParallel >= 1) {
          const clampedMax = Math.min(8, Math.floor(limParallel));
          setMaxParallel(clampedMax);
          setQuota(prev => Math.max(1, Math.min(clampedMax, prev)));
        }
        if (Number.isFinite(limTokens) && limTokens >= 16) {
          setMaxStageTokens(Math.min(256, Math.floor(limTokens)));
        }
      }
    } catch {
      // Keep previous runs on transient network error
    }
  }, [company]);

  useEffect(() => {
    if (open && tab === 'waves' && company) {
      void loadRecentRuns();
    }
  }, [open, tab, company, loadRecentRuns]);

  async function handleExecuteWave() {
    if (!company || executing) return;
    const trimmed = userRequest.trim();
    if (!trimmed) {
      setWaveError('Lütfen bir görev/talimat girin.');
      return;
    }
    setExecuting(true);
    setWaveError(null);
    setWaveHoldNotice(null);
    try {
      const safeQuota = Math.max(1, Math.min(maxParallel, quota));
      const safeTokens = Math.max(16, Math.min(maxStageTokens, 96));
      const res = await fetch('/api/office/multi-agent/execute', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        credentials: 'same-origin',
        body: JSON.stringify({
          user_request: trimmed,
          blueprint,
          mode,
          concurrent_run_quota: safeQuota,
          max_output_tokens_per_stage: safeTokens,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 202 || data?.outcome === 'HOLD') {
        setWaveHoldNotice(
          `Yürütme izni beklemede (HOLD · ${String(data?.workitem_id ?? 'workitem')}): Bu dalga ayrı yürütme onayı bekliyor; tamamlanmış koşu olarak kaydedilmedi.`
        );
        return;
      }
      if (res.status !== 200) {
        setWaveError(`Dalga reddedildi (${res.status}): ${data?.reason ?? data?.detail ?? 'Hata'}`);
        return;
      }
      setLastRun(data);
      onRefreshCompany();
      await loadRecentRuns();
    } catch {
      setWaveError('Dalga yürütücüsüne erişilemedi.');
    } finally {
      setExecuting(false);
    }
  }

  return (
    <aside
      data-testid="hq-operations-dock"
      aria-label="HQ Yaşam Pavyonları ve Dalga Yürütücüsü"
      style={{
        position: 'fixed',
        right: 14,
        bottom: 14,
        zIndex: 30,
        maxWidth: 'min(440px, calc(100vw - 28px))',
        fontFamily: 'system-ui, -apple-system, Segoe UI, sans-serif',
        color: '#e2e8f0',
      }}
    >
      {open && (
        <div
          style={{
            marginBottom: 8,
            background: 'rgba(15, 23, 42, 0.94)',
            backdropFilter: 'blur(12px)',
            border: '1px solid rgba(148, 163, 184, 0.28)',
            borderRadius: 12,
            padding: 12,
            boxShadow: '0 16px 40px rgba(2, 6, 23, 0.55)',
            maxHeight: '72vh',
            overflowY: 'auto',
          }}
        >
          <div style={{display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 10}}>
            <div style={{display: 'flex', gap: 6}}>
              <button
                type="button"
                data-testid="hq-dock-tab-pavilions"
                onClick={() => setTab('pavilions')}
                style={{
                  padding: '5px 10px',
                  borderRadius: 7,
                  border: '1px solid rgba(148, 163, 184, 0.35)',
                  background: tab === 'pavilions' ? '#0284c7' : 'rgba(30, 41, 59, 0.85)',
                  color: '#f8fafc',
                  fontSize: 12,
                  fontWeight: 600,
                  cursor: 'pointer',
                }}
              >
                7 Yaşam Pavyonu ({pavilionSummary.total})
              </button>
              <button
                type="button"
                data-testid="hq-dock-tab-waves"
                onClick={() => setTab('waves')}
                style={{
                  padding: '5px 10px',
                  borderRadius: 7,
                  border: '1px solid rgba(148, 163, 184, 0.35)',
                  background: tab === 'waves' ? '#7c3aed' : 'rgba(30, 41, 59, 0.85)',
                  color: '#f8fafc',
                  fontSize: 12,
                  fontWeight: 600,
                  cursor: 'pointer',
                }}
              >
                Dalga Yürütücüsü
              </button>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Paneli kapat"
              style={{
                padding: '4px 8px',
                borderRadius: 6,
                border: '1px solid rgba(148, 163, 184, 0.3)',
                background: 'transparent',
                color: '#cbd5e1',
                fontSize: 12,
                cursor: 'pointer',
              }}
            >
              ✕
            </button>
          </div>

          {tab === 'pavilions' ? (
            <div data-testid="hq-pavilions-panel" style={{display: 'grid', gap: 8}}>
              <div style={{display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 12, color: '#94a3b8'}}>
                <span>{company ? (reading?.label ?? 'Şirket verisi yükleniyor…') : 'Örnek mod · Canlı pavyon dağılımı için Şirket görünümüne geçin'}</span>
                {company && (
                  <button
                    type="button"
                    disabled={refreshing}
                    onClick={onRefreshCompany}
                    style={{
                      padding: '3px 8px',
                      borderRadius: 6,
                      border: '1px solid rgba(148, 163, 184, 0.35)',
                      background: 'rgba(30, 41, 59, 0.8)',
                      color: '#e2e8f0',
                      fontSize: 11,
                      cursor: 'pointer',
                    }}
                  >
                    {refreshing ? 'Yenileniyor…' : 'Yenile'}
                  </button>
                )}
              </div>

              <div style={{display: 'flex', flexWrap: 'wrap', gap: 6}}>
                <button
                  type="button"
                  onClick={() => setSelectedPavilion('all')}
                  style={{
                    padding: '4px 8px',
                    borderRadius: 999,
                    border: '1px solid rgba(148, 163, 184, 0.35)',
                    background: selectedPavilion === 'all' ? '#334155' : 'transparent',
                    color: '#f8fafc',
                    fontSize: 11,
                    cursor: 'pointer',
                  }}
                >
                  Tümü ({pavilionSummary.total})
                </button>
                {HQ_ACTIVITY_PAVILIONS.map(pav => {
                  const cnt = pavilionSummary[pav.id] ?? 0;
                  const active = selectedPavilion === pav.id;
                  return (
                    <button
                      type="button"
                      key={pav.id}
                      data-testid={`hq-pavilion-chip-${pav.id}`}
                      onClick={() => setSelectedPavilion(pav.id)}
                      title={pav.description}
                      style={{
                        padding: '4px 8px',
                        borderRadius: 999,
                        border: `1px solid ${pav.accentHex}`,
                        background: active ? pav.accentHex : 'rgba(15, 23, 42, 0.7)',
                        color: active ? '#0f172a' : '#f8fafc',
                        fontSize: 11,
                        fontWeight: active ? 700 : 500,
                        cursor: 'pointer',
                      }}
                    >
                      {pav.shortLabel} · {cnt}
                    </button>
                  );
                })}
              </div>

              <div style={{display: 'grid', gap: 4, maxHeight: 220, overflowY: 'auto'}}>
                {!company ? (
                  <a
                    href="/office/hq?view=company"
                    style={{
                      display: 'inline-block',
                      padding: '8px 10px',
                      borderRadius: 8,
                      background: 'rgba(14, 165, 233, 0.16)',
                      border: '1px solid rgba(56, 189, 248, 0.45)',
                      color: '#7dd3fc',
                      fontSize: 12,
                      textDecoration: 'none',
                    }}
                  >
                    Canlı 267 ajan ve pavyon dağılımını aç (/office/hq?view=company) →
                  </a>
                ) : filteredAgents.length === 0 ? (
                  <div style={{fontSize: 12, color: '#94a3b8', padding: '6px 2px'}}>
                    Bu pavyonda şu an ajan bulunmuyor.
                  </div>
                ) : (
                  filteredAgents.slice(0, 40).map(ag => (
                    <div
                      key={ag.agent_instance_id}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 8,
                        padding: '6px 8px',
                        borderRadius: 7,
                        background: 'rgba(30, 41, 59, 0.72)',
                        border: '1px solid rgba(148, 163, 184, 0.18)',
                        fontSize: 12,
                      }}
                    >
                      <div style={{minWidth: 0}}>
                        <div style={{fontWeight: 600, color: '#f8fafc', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}}>
                          {ag.display_name}
                        </div>
                        <div style={{fontSize: 11, color: '#94a3b8'}}>
                          {ag.department_name} · {ag.role}
                        </div>
                      </div>
                      <span
                        style={{
                          fontSize: 10,
                          fontWeight: 700,
                          padding: '2px 6px',
                          borderRadius: 999,
                          background: 'rgba(56, 189, 248, 0.15)',
                          color: '#bae6fd',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {ag.operational_state}
                      </span>
                    </div>
                  ))
                )}
                {company && filteredAgents.length > 40 && (
                  <div style={{fontSize: 11, color: '#94a3b8', textAlign: 'center'}}>
                    +{filteredAgents.length - 40} ajan daha bu pavyonda aktif
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div data-testid="hq-wave-executor-panel" style={{display: 'grid', gap: 8}}>
              {!company ? (
                <div style={{display: 'grid', gap: 8, fontSize: 12}}>
                  <div style={{color: '#cbd5e1'}}>
                    Çoklu Ajan Dalga Yürütücüsü güvenlik gereği örnek modda kapalıdır. Canlı dalga başlatmak için şirket verili HQ görünümüne geçin.
                  </div>
                  <a
                    href="/office/hq?view=company"
                    style={{
                      display: 'inline-block',
                      padding: '8px 10px',
                      borderRadius: 8,
                      background: 'rgba(124, 58, 237, 0.25)',
                      border: '1px solid rgba(167, 139, 250, 0.5)',
                      color: '#ddd6fe',
                      textDecoration: 'none',
                      fontWeight: 600,
                    }}
                  >
                    Şirket Verili HQ&apos;ya Geç (/office/hq?view=company) →
                  </a>
                </div>
              ) : (
                <>
                  <textarea
                    rows={2}
                    aria-label="Çoklu ajan dalga görevi"
                    value={userRequest}
                    onChange={e => setUserRequest(e.target.value)}
                    style={{
                      width: '100%',
                      padding: 8,
                      borderRadius: 8,
                      border: '1px solid rgba(148, 163, 184, 0.35)',
                      background: 'rgba(2, 6, 23, 0.7)',
                      color: '#f8fafc',
                      fontSize: 12,
                      resize: 'vertical',
                    }}
                  />
                  <div style={{display: 'grid', gridTemplateColumns: '1fr 1fr 70px', gap: 6}}>
                    <select
                      aria-label="Dalga planı"
                      value={blueprint}
                      onChange={e => setBlueprint(e.target.value as typeof blueprint)}
                      style={{
                        padding: '5px 6px',
                        borderRadius: 7,
                        border: '1px solid rgba(148, 163, 184, 0.35)',
                        background: 'rgba(30, 41, 59, 0.9)',
                        color: '#f8fafc',
                        fontSize: 11,
                      }}
                    >
                      <option value="multi_floor_company">Çok Katlı Şirket</option>
                      <option value="core_4">Çekirdek 4</option>
                      <option value="dynamic_delegation">Dinamik Delegasyon</option>
                    </select>
                    <select
                      aria-label="Model modu"
                      value={mode}
                      onChange={e => setMode(e.target.value as typeof mode)}
                      style={{
                        padding: '5px 6px',
                        borderRadius: 7,
                        border: '1px solid rgba(148, 163, 184, 0.35)',
                        background: 'rgba(30, 41, 59, 0.9)',
                        color: '#f8fafc',
                        fontSize: 11,
                      }}
                    >
                      <option value="ollama">Yerel Ollama</option>
                      <option value="cmux_auto">CMUX Otomatik (Hibrit)</option>
                      <option value="cmux_codex">CMUX · Codex</option>
                      <option value="cmux_agy">CMUX · Antigravity</option>
                      <option value="mock">Hızlı Mock</option>
                    </select>
                    <input
                      type="number"
                      min={1}
                      max={maxParallel}
                      aria-label={`Eşzamanlı kota (en fazla ${maxParallel})`}
                      value={quota}
                      onChange={e => setQuota(Math.max(1, Math.min(maxParallel, Number(e.target.value) || 1)))}
                      style={{
                        padding: '5px 6px',
                        borderRadius: 7,
                        border: '1px solid rgba(148, 163, 184, 0.35)',
                        background: 'rgba(30, 41, 59, 0.9)',
                        color: '#f8fafc',
                        fontSize: 11,
                      }}
                    />
                  </div>
                  {waveHoldNotice && (
                    <div
                      role="status"
                      data-testid="hq-wave-hold-notice"
                      style={{
                        padding: '6px 8px',
                        borderRadius: 7,
                        background: 'rgba(245, 158, 11, 0.16)',
                        border: '1px solid rgba(245, 158, 11, 0.45)',
                        fontSize: 11,
                        color: '#fde68a',
                      }}
                    >
                      {waveHoldNotice}
                    </div>
                  )}
                  <button
                    type="button"
                    data-testid="hq-wave-execute-btn"
                    disabled={executing}
                    onClick={() => void handleExecuteWave()}
                    style={{
                      padding: '8px 12px',
                      borderRadius: 8,
                      border: 'none',
                      background: executing ? '#475569' : '#7c3aed',
                      color: '#ffffff',
                      fontSize: 12,
                      fontWeight: 700,
                      cursor: executing ? 'wait' : 'pointer',
                    }}
                  >
                    {executing ? 'Paralel dalga yürütülüyor…' : 'Çoklu Ajan Dalgasını Başlat'}
                  </button>
                  {waveError && (
                    <div role="alert" style={{fontSize: 11, color: '#fca5a5'}}>
                      {waveError}
                    </div>
                  )}
                  {lastRun && (
                    <div
                      style={{
                        padding: 8,
                        borderRadius: 8,
                        background: 'rgba(16, 185, 129, 0.12)',
                        border: '1px solid rgba(16, 185, 129, 0.35)',
                        fontSize: 11,
                      }}
                    >
                      <strong>Son Dalga:</strong> {lastRun.blueprint ?? blueprint} · Aşama: {lastRun.stages?.length ?? 0} ·
                      QA: {lastRun.qa_verdict?.verdict ?? '—'} · Token: {lastRun.total_tokens ?? 0}
                    </div>
                  )}
                  {recentRuns.length > 0 && (
                    <div style={{display: 'grid', gap: 4}}>
                      <div style={{fontSize: 11, color: '#94a3b8', fontWeight: 600}}>Son Dalga Koşuları</div>
                      {recentRuns.map((run, idx) => (
                        <div
                          key={run.run_id ?? idx}
                          style={{
                            padding: '5px 8px',
                            borderRadius: 6,
                            background: 'rgba(30, 41, 59, 0.7)',
                            fontSize: 11,
                            display: 'flex',
                            justifyContent: 'space-between',
                            gap: 8,
                          }}
                        >
                          <span style={{overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}}>
                            {run.blueprint ?? 'run'} · {run.user_request ?? ''}
                          </span>
                          <span style={{color: '#a5b4fc', whiteSpace: 'nowrap'}}>
                            {run.qa_verdict?.verdict ?? run.outcome ?? 'OK'}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      )}

      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          background: 'rgba(15, 23, 42, 0.9)',
          backdropFilter: 'blur(10px)',
          border: '1px solid rgba(148, 163, 184, 0.3)',
          borderRadius: 999,
          padding: '6px 10px',
          boxShadow: '0 8px 24px rgba(2, 6, 23, 0.45)',
        }}
      >
        <button
          type="button"
          data-testid="hq-dock-toggle-pavilions"
          onClick={() => {
            setTab('pavilions');
            setOpen(v => (tab === 'pavilions' ? !v : true));
          }}
          style={{
            padding: '5px 10px',
            borderRadius: 999,
            border: 'none',
            background: open && tab === 'pavilions' ? '#0284c7' : 'rgba(51, 65, 85, 0.85)',
            color: '#f8fafc',
            fontSize: 12,
            fontWeight: 600,
            cursor: 'pointer',
          }}
        >
          7 Yaşam Pavyonu
        </button>
        <button
          type="button"
          data-testid="hq-dock-toggle-waves"
          onClick={() => {
            setTab('waves');
            setOpen(v => (tab === 'waves' ? !v : true));
          }}
          style={{
            padding: '5px 10px',
            borderRadius: 999,
            border: 'none',
            background: open && tab === 'waves' ? '#7c3aed' : 'rgba(51, 65, 85, 0.85)',
            color: '#f8fafc',
            fontSize: 12,
            fontWeight: 600,
            cursor: 'pointer',
          }}
        >
          Dalga Yürütücüsü
        </button>
        <a
          href={company ? '/office/hq' : '/office/hq?view=company'}
          style={{
            padding: '5px 9px',
            borderRadius: 999,
            background: 'rgba(14, 165, 233, 0.16)',
            color: '#7dd3fc',
            fontSize: 11,
            fontWeight: 600,
            textDecoration: 'none',
          }}
        >
          {company ? 'Örnek Mod' : 'Şirket Verisi'}
        </a>
        <a
          href="/office"
          style={{
            padding: '5px 9px',
            borderRadius: 999,
            background: 'rgba(148, 163, 184, 0.15)',
            color: '#e2e8f0',
            fontSize: 11,
            textDecoration: 'none',
          }}
        >
          Çok Katlı Ofis
        </a>
      </div>
    </aside>
  );
}
