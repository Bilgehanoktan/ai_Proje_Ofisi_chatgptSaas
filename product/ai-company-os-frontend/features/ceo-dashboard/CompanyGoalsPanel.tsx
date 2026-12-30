"use client";
import {useCallback, useEffect, useState} from 'react';

type CeoSummaryMetrics = {
  catalog_agents_total: number;
  departments_total: number;
  active_office_agents: number;
  active_floors: number;
  total_floors: number;
  pending_decisions_count: number;
  resolved_decisions_count: number;
  completed_directives_count: number;
  total_workflow_runs: number;
  total_tokens_used: number;
  estimated_cost_usd: number;
};

type ScorecardItem = {
  agent_instance_id: string;
  runs: number;
  approval_rate_pct: number;
};

type ReadinessMetrics = {
  verdict: string;
  production_grant: boolean;
  owner_signoffs_approved: number;
  owner_signoffs_total: number;
  witness_criteria_verified: number;
  witness_criteria_total: number;
  blocking_reasons: string[];
};

export default function CompanyGoalsPanel({onNavigate}: {onNavigate?: (view: string) => void}) {
  const [summary, setSummary] = useState<CeoSummaryMetrics | null>(null);
  const [readiness, setReadiness] = useState<ReadinessMetrics | null>(null);
  const [avgApprovalPct, setAvgApprovalPct] = useState<number | null>(null);
  const [measuredAgents, setMeasuredAgents] = useState<number>(0);
  const [loading, setLoading] = useState(false);

  const loadGoals = useCallback(async () => {
    setLoading(true);
    try {
      const [summaryRes, scoreRes, readyRes] = await Promise.all([
        fetch('/api/ceo/summary', {method: 'GET', cache: 'no-store'}),
        fetch('/api/ceo/operations/scorecard', {method: 'GET', cache: 'no-store'}),
        fetch('/api/ceo/operations/readiness', {method: 'GET', cache: 'no-store'}),
      ]);

      if (summaryRes.status === 200) {
        const s = (await summaryRes.json()) as Partial<CeoSummaryMetrics>;
        setSummary({
          catalog_agents_total: Number(s.catalog_agents_total ?? 267),
          departments_total: Number(s.departments_total ?? 18),
          active_office_agents: Number(s.active_office_agents ?? 0),
          active_floors: Number(s.active_floors ?? 0),
          total_floors: Number(s.total_floors ?? 0),
          pending_decisions_count: Number(s.pending_decisions_count ?? 0),
          resolved_decisions_count: Number(s.resolved_decisions_count ?? 0),
          completed_directives_count: Number(s.completed_directives_count ?? 0),
          total_workflow_runs: Number(s.total_workflow_runs ?? 0),
          total_tokens_used: Number(s.total_tokens_used ?? 0),
          estimated_cost_usd: Number(s.estimated_cost_usd ?? 0),
        });
      } else {
        setSummary(null);
      }

      if (scoreRes.status === 200) {
        const sc = (await scoreRes.json()) as {items?: ScorecardItem[]};
        const items = Array.isArray(sc.items) ? sc.items : [];
        setMeasuredAgents(items.length);
        if (items.length > 0) {
          const avg = items.reduce((acc, row) => acc + Number(row.approval_rate_pct ?? 0), 0) / items.length;
          setAvgApprovalPct(Math.round(avg * 10) / 10);
        } else {
          setAvgApprovalPct(null);
        }
      } else {
        setMeasuredAgents(0);
        setAvgApprovalPct(null);
      }

      if (readyRes.status === 200) {
        const r = (await readyRes.json()) as Partial<ReadinessMetrics>;
        setReadiness({
          verdict: String(r.verdict ?? 'HOLD'),
          production_grant: Boolean(r.production_grant),
          owner_signoffs_approved: Number(r.owner_signoffs_approved ?? 0),
          owner_signoffs_total: Number(r.owner_signoffs_total ?? 0),
          witness_criteria_verified: Number(r.witness_criteria_verified ?? 0),
          witness_criteria_total: Number(r.witness_criteria_total ?? 0),
          blocking_reasons: Array.isArray(r.blocking_reasons) ? r.blocking_reasons.map(String) : [],
        });
      } else {
        setReadiness(null);
      }
    } catch {
      // fail closed cleanly
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadGoals();
    const onAuth = () => void loadGoals();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadGoals]);

  const activationPct =
    summary && summary.catalog_agents_total > 0
      ? Math.round((summary.active_office_agents / summary.catalog_agents_total) * 100)
      : null;

  return (
    <section className="panel" aria-label="Canlı Şirket Hedefleri ve İlerleme" data-testid="company-goals-panel">
      <div className="bar">
        <div>
          <div className="eyebrow">CANLI OPERASYONEL HEDEF İLERLEMESİ</div>
          <h2>Kadro, Teslimat, Kalite ve Canlıya Geçiş Hedefleri</h2>
          <p className="sub">
            Operasyonel metrikler canlı backend kayıtlarından okunur; dış muhasebe bağlanmayan gelir/tahsilat alanları dürüstçe “—” kalır.
          </p>
        </div>
        <button type="button" className="btn-accent" onClick={() => void loadGoals()} disabled={loading}>
          {loading ? 'Yükleniyor…' : 'Canlı Veriyi Yenile'}
        </button>
      </div>

      <div className="sectiongrid" style={{marginTop: '0.75rem'}}>
        <article className="item">
          <div className="bar">
            <h3 style={{margin: 0}}>Kadro Aktivasyonu</h3>
            <span className="pill">{activationPct !== null ? `%${activationPct}` : '—'}</span>
          </div>
          <p style={{marginTop: '0.35rem'}}>
            {summary
              ? `${summary.active_office_agents} / ${summary.catalog_agents_total} uzman ajan · ${summary.departments_total} departman`
              : 'Oturum açıldığında canlı kadro sayısı görünür.'}
          </p>
          <small>
            {summary ? `${summary.active_floors}/${summary.total_floors} aktif kat` : 'Ölçüm bekleniyor'}
          </small>
        </article>

        <article className="item">
          <div className="bar">
            <h3 style={{margin: 0}}>Direktif &amp; Karar Kapanışı</h3>
            <span className="pill">{summary ? `${summary.completed_directives_count} Tamamlandı` : '—'}</span>
          </div>
          <p style={{marginTop: '0.35rem'}}>
            {summary
              ? `Çözülen H01 karar: ${summary.resolved_decisions_count} · Bekleyen: ${summary.pending_decisions_count}`
              : 'Direktif özeti bekleniyor.'}
          </p>
          <small>
            {summary
              ? `${summary.total_workflow_runs} dalga koşusu · ${summary.total_tokens_used} token · $${summary.estimated_cost_usd.toFixed(2)}`
              : 'Yerel model · $0'}
          </small>
        </article>

        <article className="item">
          <div className="bar">
            <h3 style={{margin: 0}}>H01 İlk Seferde Onay Oranı</h3>
            <span className="pill">{avgApprovalPct !== null ? `%${avgApprovalPct}` : 'Ölçüm Yok'}</span>
          </div>
          <p style={{marginTop: '0.35rem'}}>
            {measuredAgents > 0
              ? `${measuredAgents} ajanın canlı karne verisinden hesaplandı.`
              : 'Henüz onaylanmış ajan aşaması bulunmuyor.'}
          </p>
          <small>Kaynak: /api/ceo/operations/scorecard</small>
        </article>

        <article className="item">
          <div className="bar">
            <h3 style={{margin: 0}}>Canlıya Geçiş Kapısı (Readiness)</h3>
            <span className="pill">{readiness ? readiness.verdict : '—'}</span>
          </div>
          <p style={{marginTop: '0.35rem'}}>
            {readiness
              ? `Owner Onayı: ${readiness.owner_signoffs_approved}/${readiness.owner_signoffs_total} · Witness: ${readiness.witness_criteria_verified}/${readiness.witness_criteria_total}`
              : 'Readiness verisi bekleniyor.'}
          </p>
          <small>
            {readiness && readiness.blocking_reasons.length > 0
              ? `Açık blokaj: ${readiness.blocking_reasons.length}`
              : 'Production grant yalnızca tam kanıtla açılır'}
          </small>
        </article>

        <article className="item">
          <div className="bar">
            <h3 style={{margin: 0}}>Nisan 2027 Gelir &amp; Tahsilat</h3>
            <span className="pill">Hedef: 10.000.000 TRY</span>
          </div>
          <p style={{marginTop: '0.35rem'}}>
            Gerçekleşen Fatura Geliri: <strong>—</strong> · Kasaya Giren Tahsilat: <strong>—</strong>
          </p>
          <small>Dış muhasebe/ödeme entegrasyonu bağlı olmadığı için doğrulanmamış rakam üretilmez.</small>
        </article>
      </div>

      {onNavigate && (
        <div className="chips" style={{marginTop: '0.85rem'}}>
          <button type="button" onClick={() => onNavigate('AI Çalışanlar')}>
            267 Ajan Kadrosu →
          </button>
          <button type="button" onClick={() => onNavigate('Güvenlik')}>
            Canlıya Geçiş Kapısı →
          </button>
          <button type="button" onClick={() => onNavigate('SaaS ve Finans')}>
            Bütçe &amp; SaaS →
          </button>
        </div>
      )}
    </section>
  );
}
