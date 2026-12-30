"use client";
import {useCallback, useEffect, useId, useState} from 'react';

type OfficeAgent = {
  agent_instance_id: string;
  role: string;
  desk: string;
  state: string;
  last_workitem_id: string | null;
  last_tokens: number;
  last_latency_ms: number;
  is_real_local_model?: boolean;
};

type OfficeStateResponse = {
  completed_workitems: number;
  last_workitem_id: string | null;
  last_qa_verdict: string | null;
  agents: OfficeAgent[];
};

type PilotRunResponse = {
  workitem_id: string;
  user_request: string;
  mode: string;
  model_name: string;
  all_real_local_model: boolean;
  any_mock_used: boolean;
  total_tokens: number;
  total_estimated_cost_micro_usd: number;
  qa_verdict: {verdict: string; reviewer_id: string; human_approval_required: boolean};
  final_report: string;
  stages: Array<{task_id: string; role: string; input_tokens: number; output_tokens: number; latency_ms: number}>;
};

/** Faz 13-14: Live Local AI (Ollama) task runner & real-time Virtual Office agent state panel. */
export default function LivePilotOfficePanel({compact = false}: {compact?: boolean}) {
  const id = useId();
  const [userRequest, setUserRequest] = useState(
    "Türkiye'de yapay zekâ destekli proje yönetimi yazılımları için kısa pazar araştırması yap ve yönetici özeti hazırla."
  );
  const [mode, setMode] = useState<'ollama' | 'cmux_auto' | 'cmux_codex' | 'cmux_agy' | 'mock'>('ollama');
  const [modelName, setModelName] = useState('qwen2.5-coder:3b');
  const [running, setRunning] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [officeState, setOfficeState] = useState<OfficeStateResponse | null>(null);
  const [lastResult, setLastResult] = useState<PilotRunResponse | null>(null);
  const [sseEventsCount, setSseEventsCount] = useState(0);

  const refreshOffice = useCallback(async () => {
    try {
      const res = await fetch('/api/pilot/office-state', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as OfficeStateResponse;
        if (Array.isArray(data.agents)) setOfficeState(data);
      }
    } catch {
      // Fail-closed: keep previous state or null without crashing UI
    }
  }, []);

  useEffect(() => {
    void refreshOffice();
    if (typeof EventSource === 'undefined') return;
    const es = new EventSource('/api/pilot/events');
    es.addEventListener('office_snapshot', (ev: MessageEvent) => {
      try {
        const snap = JSON.parse(String(ev.data)) as OfficeStateResponse;
        if (Array.isArray(snap.agents)) setOfficeState(snap);
        setSseEventsCount(c => c + 1);
      } catch {
        // ignore malformed stream frame
      }
    });
    es.addEventListener('agent_transition', () => {
      setSseEventsCount(c => c + 1);
    });
    return () => {
      es.close();
    };
  }, [refreshOffice]);

  async function runWorkflow() {
    setRunning(true);
    setErrorMsg(null);
    try {
      const res = await fetch('/api/pilot/run', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          user_request: userRequest,
          mode,
          model_name:
            mode === 'ollama'
              ? modelName
              : mode === 'cmux_auto'
                ? `cmux:auto+${modelName}`
                : mode === 'cmux_codex'
                  ? 'cmux:codex'
                  : mode === 'cmux_agy'
                    ? 'cmux:agy'
                    : 'mock-v1',
          max_output_tokens_per_stage: 96,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 && typeof data.workitem_id === 'string') {
        setLastResult(data as unknown as PilotRunResponse);
        await refreshOffice();
      } else {
        setErrorMsg(String(data.reason ?? `HTTP ${res.status}`));
      }
    } catch {
      setErrorMsg('PILOT_BACKEND_UNREACHABLE');
    } finally {
      setRunning(false);
    }
  }

  return (
    <section className="panel" aria-label="Canlı Yerel AI ve Sanal Ofis Görev Merkezi" data-testid="live-pilot-office-panel">
      <div className="bar">
        <h2>{compact ? 'Sanal Ofis · Canlı Ajan Durumu ve Yerel AI' : 'Canlı Yerel AI Görev Merkezi & Sanal Ofis'}</h2>
        <span className="pill">
          {lastResult
            ? lastResult.any_mock_used
              ? 'SENTETİK MOCK · GERÇEK AI DEĞİL'
              : lastResult.mode.startsWith('cmux')
                ? 'CMUX AKTİF · CODEX / ANTIGRAVITY / HİBRİT'
                : 'GERÇEK YEREL OLLAMA · ÜCRETSİZ'
            : 'FAZ 13–14 · YEREL & CMUX PİLOT'}
        </span>
      </div>
      <p className="sub">
        3 uzmanlık ajanı (Araştırma → Analiz → Raporlama + bağımsız QA) doğrudan yerel backend ve Ollama üzerinden çalışır. Harici harcama ve dış veri aktarımı kapalıdır.
        <span data-testid="pilot-sse-badge"> · Canlı SSE olayları: {sseEventsCount}</span>
      </p>

      <div style={{display: 'grid', gap: '0.6rem', marginBottom: '0.9rem'}}>
        <label htmlFor={`${id}-req`} style={{fontSize: '0.85rem', fontWeight: 600}}>
          Görev Talebi
        </label>
        <textarea
          id={`${id}-req`}
          data-testid="pilot-request-input"
          rows={2}
          value={userRequest}
          onChange={e => setUserRequest(e.target.value)}
          style={{width: '100%', padding: '0.5rem', borderRadius: '6px', border: '1px solid var(--border, #444)'}}
        />
        <div className="chips" style={{alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem'}}>
          <label htmlFor={`${id}-mode`} style={{fontSize: '0.8rem'}}>Motor:</label>
          <select
            id={`${id}-mode`}
            data-testid="pilot-mode-select"
            value={mode}
            onChange={e => setMode(e.target.value as 'ollama' | 'cmux_auto' | 'cmux_codex' | 'cmux_agy' | 'mock')}
          >
            <option value="ollama">Yerel Ollama (Gerçek AI · Ücretsiz)</option>
            <option value="cmux_auto">CMUX Otomatik Hibrit (Ollama + Codex + Antigravity)</option>
            <option value="cmux_codex">CMUX · Codex</option>
            <option value="cmux_agy">CMUX · Antigravity</option>
            <option value="mock">Sentetik Mock (Test Amaçlı)</option>
          </select>
          {(mode === 'ollama' || mode === 'cmux_auto') && (
            <select
              aria-label="Yerel Ollama modeli"
              data-testid="pilot-model-select"
              value={modelName}
              onChange={e => setModelName(e.target.value)}
            >
              <option value="qwen2.5-coder:3b">qwen2.5-coder:3b (Hızlı)</option>
              <option value="qwen2.5-coder:7b">qwen2.5-coder:7b (Detaylı)</option>
            </select>
          )}
          <button
            type="button"
            data-testid="pilot-run-button"
            disabled={running || !userRequest.trim()}
            onClick={() => void runWorkflow()}
          >
            {running ? 'Ajanlar çalışıyor...' : '3 Ajanlı Görevi Çalıştır'}
          </button>
          <button type="button" onClick={() => void refreshOffice()}>
            Ofis Durumunu Yenile
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="notice" data-testid="pilot-error-box">
          İşlem durduruldu (fail-closed): <strong>{errorMsg}</strong>
        </div>
      )}

      <div className="sectiongrid" data-testid="pilot-office-agents">
        {(officeState?.agents ?? []).map(agent => (
          <article className="item" key={agent.agent_instance_id} data-testid={`office-agent-${agent.role}`}>
            <h3>{agent.desk} · {agent.role}</h3>
            <p>
              Durum: <strong>{running ? 'RUNNING' : agent.state}</strong>
              {agent.last_workitem_id ? ` · Görev: ${agent.last_workitem_id}` : ' · Henüz görev atanmadı'}
            </p>
            <small>
              Token: {agent.last_tokens} · Süre: {agent.last_latency_ms} ms
              {agent.is_real_local_model === true ? ' · Gerçek Yerel AI' : agent.is_real_local_model === false ? ' · Mock' : ''}
            </small>
          </article>
        ))}
        {!officeState && (
          <article className="item">
            <h3>Sanal Ofis Bağlantısı</h3>
            <p>Canlı pilot ofis durumu bekleniyor veya backend kapalı (HOLD).</p>
          </article>
        )}
      </div>

      {lastResult && (
        <div className="panel" style={{marginTop: '0.8rem'}} data-testid="pilot-result-box">
          <div className="bar">
            <h3>Nihai Yönetici Raporu · {lastResult.workitem_id}</h3>
            <span className="pill">
              QA: {lastResult.qa_verdict.verdict} · {lastResult.total_tokens} token
            </span>
          </div>
          <p style={{whiteSpace: 'pre-wrap', lineHeight: 1.5}} data-testid="pilot-final-report">
            {lastResult.final_report}
          </p>
          <small>
            Model: {lastResult.model_name} · Gerçek Yerel AI: {String(lastResult.all_real_local_model)} · Mock: {String(lastResult.any_mock_used)} · İnsan onayı gerekli: {String(lastResult.qa_verdict.human_approval_required)} · Harcama: 0 USD (spend_allowed=false)
          </small>
        </div>
      )}
    </section>
  );
}
