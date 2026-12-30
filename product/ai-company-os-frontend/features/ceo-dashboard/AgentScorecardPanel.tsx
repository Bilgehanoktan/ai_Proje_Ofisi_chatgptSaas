"use client";
import {useCallback, useEffect, useState} from 'react';

type AgentScoreRow = {
  agent_instance_id: string;
  display_name: string;
  role: string;
  department_id: string;
  runs: number;
  total_tokens: number;
  avg_latency_ms: number;
  h01_approved_runs: number;
  revision_requested_runs: number;
  approval_rate_pct: number;
};

export default function AgentScorecardPanel() {
  const [rows, setRows] = useState<AgentScoreRow[]>([]);

  const loadScorecard = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/operations/scorecard', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as {items?: AgentScoreRow[]};
        if (Array.isArray(data.items)) setRows(data.items);
      } else {
        setRows([]);
      }
    } catch {
      setRows([]);
    }
  }, []);

  useEffect(() => {
    void loadScorecard();
    const onAuth = () => void loadScorecard();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadScorecard]);

  return (
    <section className="panel" aria-label="Ajan Performans Karnesi" data-testid="agent-scorecard-panel">
      <div className="bar">
        <div>
          <div className="eyebrow">AJAN PERFORMANS KARNESİ &amp; ROI</div>
          <h2>H01 Onay Oranı, Token &amp; Hız Ölçümü</h2>
          <p className="sub">
            Hangi ajanın ilk seferde H01 onayı aldığı, kaç kez revizyona düştüğü ve ortalama yanıt süresi burada izlenir.
          </p>
        </div>
        <button type="button" onClick={() => void loadScorecard()}>
          Yenile
        </button>
      </div>

      {rows.length === 0 ? (
        <div className="empty" style={{marginTop: '0.6rem'}}>
          Henüz ölçülmüş ajan aşaması yok. Direktif çalıştırıp Karar Kutusundan onayladığınızda karne otomatik dolar.
        </div>
      ) : (
        <div className="sectiongrid" style={{marginTop: '0.7rem'}} data-testid="agent-scorecard-list">
          {rows.map(r => (
            <article key={r.agent_instance_id} className="item">
              <div className="bar">
                <h3 style={{margin: 0}}>{r.display_name}</h3>
                <span className="pill">%{r.approval_rate_pct} H01 Onay</span>
              </div>
              <small>
                {r.role} · {r.department_id} · {r.runs} aşama · {r.total_tokens} token · ort. {r.avg_latency_ms} ms
              </small>
              <p style={{fontSize: '0.78rem', marginTop: '0.35rem'}}>
                Onaylı: <strong>{r.h01_approved_runs}</strong> · Revizyon istenen: <strong>{r.revision_requested_runs}</strong>
              </p>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
