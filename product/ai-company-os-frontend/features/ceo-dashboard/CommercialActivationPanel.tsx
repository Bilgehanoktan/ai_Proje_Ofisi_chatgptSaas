"use client";
import {useEffect, useState} from 'react';

type PlanItem = {
  plan_id: string;
  display_name: string;
  monthly_price_usd: number;
  max_projects: number;
  max_concurrent_runs: number;
  cloud_llm_included: boolean;
  is_free_tier: boolean;
};

type GateItem = {
  gate_id: string;
  label: string;
  status: string;
  reason: string;
  spend_allowed: boolean;
};

type CommercialStatus = {
  operating_mode: string;
  paid_infrastructure_ready: boolean;
  spend_allowed: boolean;
  external_egress: boolean;
  commercial_charging_allowed: boolean;
  plans: PlanItem[];
  gates: GateItem[];
};

type PreflightResponse = {
  outcome: string;
  transition?: {from_plan: string; to_plan: string; direction: string; price_delta_minor_usd: number};
  invoice_draft?: {total_minor_usd: number; currency: string; status: string; invoice_digest: string};
  payment_gate_status?: string;
  payment_gate_reason?: string;
  reason?: string;
};

/** Faz 16-17: Closed Pilot -> Commercial Activation Governance & Dry-Run Preflight Panel. */
export default function CommercialActivationPanel() {
  const [status, setStatus] = useState<CommercialStatus | null>(null);
  const [targetPlan, setTargetPlan] = useState('PRO_TEAM');
  const [preflight, setPreflight] = useState<PreflightResponse | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void (async () => {
      try {
        const r = await fetch('/api/commercial/status', {method: 'GET', cache: 'no-store'});
        if (r.status === 200) setStatus((await r.json()) as CommercialStatus);
      } catch {
        // fail-closed
      }
    })();
  }, []);

  async function runPreflight() {
    setBusy(true);
    try {
      const r = await fetch('/api/commercial/preflight', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          tenant_id: 'pilot-tenant-01',
          current_plan_id: 'FREE_LOCAL',
          target_plan_id: targetPlan,
          active_projects: 2,
          billing_period: '2026-12',
        }),
      });
      setPreflight((await r.json()) as PreflightResponse);
    } catch {
      setPreflight({outcome: 'HOLD', reason: 'COMMERCIAL_PREFLIGHT_NETWORK_HOLD'});
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel" aria-label="Faz 16-17 Kapalı Pilot ve Ticari Aktivasyon Kapıları" data-testid="commercial-activation-panel">
      <div className="bar">
        <h2>Kapalı Pilot & Ticari Aktivasyon Yönetişimi (Faz 16–17)</h2>
        <span className="pill">{status ? status.operating_mode : 'HOLD'}</span>
      </div>
      <p className="sub">
        Ücretsiz yerel Ollama modu aktif; ücretli bulut LLM ve Stripe tahsilat altyapısı H01 aktivasyon kapısı arkasında hazırdır.
      </p>

      {status && (
        <>
          <div className="sectiongrid" style={{marginBottom: '0.8rem'}}>
            {status.gates.map(g => (
              <article className="item" key={g.gate_id} data-testid={`gate-${g.gate_id}`}>
                <h3>{g.label}</h3>
                <p>Durum: <strong>{g.status}</strong></p>
                <small>{g.reason}</small>
              </article>
            ))}
          </div>

          <div className="chips" style={{alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap'}}>
            <label htmlFor="commercial-target-plan" style={{fontSize: '0.82rem'}}>Plan Ön-Kontrolü (Dry-Run):</label>
            <select
              id="commercial-target-plan"
              data-testid="commercial-plan-select"
              value={targetPlan}
              onChange={e => setTargetPlan(e.target.value)}
            >
              {status.plans.map(p => (
                <option key={p.plan_id} value={p.plan_id}>
                  {p.display_name} (${p.monthly_price_usd}/ay · {p.max_projects} proje)
                </option>
              ))}
            </select>
            <button type="button" data-testid="commercial-preflight-button" disabled={busy} onClick={() => void runPreflight()}>
              {busy ? 'Kontrol ediliyor...' : 'H01 Ticari Ön-Kontrol Çalıştır'}
            </button>
          </div>
        </>
      )}

      {preflight && (
        <div className="notice" style={{marginTop: '0.7rem'}} data-testid="commercial-preflight-result">
          <strong>{preflight.outcome}</strong>
          {preflight.transition && ` · ${preflight.transition.from_plan} → ${preflight.transition.to_plan} (${preflight.transition.direction})`}
          {preflight.invoice_draft && ` · Fatura Taslağı: $${(preflight.invoice_draft.total_minor_usd / 100).toFixed(2)} ${preflight.invoice_draft.currency}`}
          {preflight.payment_gate_reason && ` · Kapı: ${preflight.payment_gate_reason}`}
          {preflight.reason && ` · ${preflight.reason}`}
        </div>
      )}
    </section>
  );
}
