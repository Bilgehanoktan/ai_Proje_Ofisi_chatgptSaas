"use client";
import {useCallback, useEffect, useState} from 'react';

type BudgetMeterSnapshot = {
  tenant_id: string;
  hard_cap_micro_usd: number;
  spent_micro_usd: number;
  remaining_micro_usd: number;
  used_ratio: number;
  event_count: number;
  by_department_micro_usd: Record<string, number>;
  ceo_total_tokens_used: number;
  local_model_mode: string;
  cloud_api_status: string;
};

export default function LiveBudgetMeterPanel() {
  const [meter, setMeter] = useState<BudgetMeterSnapshot | null>(null);
  const [live, setLive] = useState(false);

  const loadMeter = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/operations/state', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as {budget_meter?: BudgetMeterSnapshot};
        if (data.budget_meter) {
          setMeter(data.budget_meter);
          setLive(true);
        }
      } else {
        setMeter(null);
        setLive(false);
      }
    } catch {
      setMeter(null);
      setLive(false);
    }
  }, []);

  useEffect(() => {
    void loadMeter();
    const onAuth = () => void loadMeter();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadMeter]);

  const pct = Math.min(100, Math.round((meter?.used_ratio ?? 0) * 100));
  const deptEntries = Object.entries(meter?.by_department_micro_usd ?? {});

  return (
    <section className="panel" aria-label="Canlı Kullanım ve Bütçe Sayacı" data-testid="live-budget-meter-panel">
      <div className="bar">
        <div>
          <div className="eyebrow">CANLI KULLANIM SAYACI · LIVE USAGE METER</div>
          <h2>Departman Bazlı Token &amp; Bütçe Tavanı</h2>
          <p className="sub">
            Tamamlanan tüm CEO direktif ve revizyon turlarının gerçek token kullanımı burada birikir. Bulut harcaması ve dış ödeme kapalıdır.
          </p>
        </div>
        <div className="chips">
          <span className="pill" data-testid="budget-meter-mode-pill">
            {meter?.local_model_mode ?? 'Yerel Ollama ($0)'} · Bulut: {meter?.cloud_api_status ?? 'HOLD'}
          </span>
          <button type="button" onClick={() => void loadMeter()}>
            Yenile
          </button>
        </div>
      </div>

      <div className="ceo-kpi-grid" style={{marginTop: '0.7rem'}}>
        <article className="ceo-kpi-card">
          <span className="ceo-kpi-label">Toplam İşlenen Token</span>
          <strong className="ceo-kpi-value" data-testid="budget-meter-tokens">
            {meter?.ceo_total_tokens_used ?? 0}
          </strong>
          <small>{meter?.event_count ?? 0} aşama kaydı · {live ? 'Canlı backend' : 'Çevrimdışı'}</small>
        </article>
        <article className="ceo-kpi-card ceo-kpi-teal">
          <span className="ceo-kpi-label">Bütçe Tavanı Kullanımı</span>
          <strong className="ceo-kpi-value">%{pct}</strong>
          <small>
            {meter?.spent_micro_usd ?? 0} / {meter?.hard_cap_micro_usd ?? 20000000} micro-USD
          </small>
        </article>
        <article className="ceo-kpi-card">
          <span className="ceo-kpi-label">Kalan Sert Tavan</span>
          <strong className="ceo-kpi-value">
            ${((meter?.remaining_micro_usd ?? 20000000) / 1_000_000).toFixed(2)}
          </strong>
          <small>Harcama kilidi aktif (spend_allowed=false)</small>
        </article>
      </div>

      <div
        style={{
          marginTop: '0.75rem',
          height: '8px',
          borderRadius: '999px',
          background: 'rgba(148, 163, 184, 0.22)',
          overflow: 'hidden',
        }}
        aria-label="Bütçe kullanım çubuğu"
      >
        <div
          style={{
            width: `${pct}%`,
            height: '100%',
            background: pct >= 80 ? '#ef4444' : pct >= 50 ? '#f59e0b' : '#10b981',
            transition: 'width 200ms ease',
          }}
        />
      </div>

      <div style={{marginTop: '0.75rem'}} data-testid="budget-meter-departments">
        <strong style={{fontSize: '0.82rem'}}>Departman kırılımı:</strong>
        {deptEntries.length > 0 ? (
          <div className="chips" style={{marginTop: '0.4rem'}}>
            {deptEntries.map(([dept, micro]) => (
              <span key={dept} className="pill">
                {dept}: {micro} µUSD
              </span>
            ))}
          </div>
        ) : (
          <p className="sub" style={{marginTop: '0.3rem'}}>
            Henüz tamamlanmış görev aşaması yok. Komuta Merkezi'nden bir direktif başlattığınızda departman kırılımı burada görünür.
          </p>
        )}
      </div>
    </section>
  );
}
