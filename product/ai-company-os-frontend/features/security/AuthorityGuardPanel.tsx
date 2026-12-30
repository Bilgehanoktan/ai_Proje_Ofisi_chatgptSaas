"use client";
import {useCallback, useEffect, useState} from 'react';

type AuthorityGuardSnapshot = {
  guard_version: string;
  recovery_read_only: boolean;
  quarantined_count: number;
  external_custody_verified: boolean;
  production_grant: boolean;
  readiness_verdict?: string;
  owner_signoffs_approved?: number;
  owner_signoffs_total?: number;
  witness_criteria_verified?: number;
  witness_criteria_total?: number;
  pg_rls_schemas: number;
  pg_rls_tables: number;
  witness_status: string;
};

type ResearchEgressSnapshot = {
  egress_enabled: boolean;
  qa_h01_review_required: boolean;
  allowed_domains: string[];
  audit_log_count: number;
};

export default function AuthorityGuardPanel() {
  const [guard, setGuard] = useState<AuthorityGuardSnapshot | null>(null);
  const [egress, setEgress] = useState<ResearchEgressSnapshot | null>(null);

  const loadState = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/operations/state', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as {
          authority_guard?: AuthorityGuardSnapshot;
          research_egress?: ResearchEgressSnapshot;
        };
        if (data.authority_guard) setGuard(data.authority_guard);
        if (data.research_egress) setEgress(data.research_egress);
      } else {
        setGuard(null);
        setEgress(null);
      }
    } catch {
      setGuard(null);
      setEgress(null);
    }
  }, []);

  useEffect(() => {
    void loadState();
    const onAuth = () => void loadState();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadState]);

  return (
    <section className="panel" aria-label="D-01..D-04 Yetki Koruyucu ve Web Araştırma Günlüğü" data-testid="authority-guard-panel">
      <div className="bar">
        <div>
          <div className="eyebrow">D-01..D-04 YETKİ KORUYUCU &amp; ARAŞTIRMA GÜVENLİK KAPISI</div>
          <h2>Geri Sarma Kilidi, Karantina &amp; Web İzin Günlüğü</h2>
          <p className="sub">
            Tek kullanımlık etki tüketimi, geri sarma koruması, PostgreSQL RLS kataloğu ve salt-okunur web araştırma kapısı durumu.
          </p>
        </div>
        <div className="chips">
          <span className="pill" data-testid="authority-guard-status-pill">
            {guard?.recovery_read_only ? 'RECOVERY_READ_ONLY' : 'ÇEVRİMDIŞI KORUMA HAZIR'}
          </span>
          <button type="button" onClick={() => void loadState()}>
            Yenile
          </button>
        </div>
      </div>

      <div className="ceo-kpi-grid" style={{marginTop: '0.7rem'}}>
        <article className="ceo-kpi-card">
          <span className="ceo-kpi-label">Karantina (Belirsiz Etki)</span>
          <strong className="ceo-kpi-value">{guard?.quarantined_count ?? 0}</strong>
          <small>Çift yürütme ve replay engeli aktif</small>
        </article>
        <article className="ceo-kpi-card">
          <span className="ceo-kpi-label">PostgreSQL RLS Kataloğu</span>
          <strong className="ceo-kpi-value">{guard?.pg_rls_tables ?? 53} tablo</strong>
          <small>{guard?.pg_rls_schemas ?? 8} şema · canlı pg16 testi bekliyor</small>
        </article>
        <article className="ceo-kpi-card ceo-kpi-amber">
          <span className="ceo-kpi-label">Dış Witness / KMS &amp; 16 İmza</span>
          <strong className="ceo-kpi-value">{guard?.external_custody_verified ? 'Doğrulandı' : 'Beklemede'}</strong>
          <small>
            İmza: {guard?.owner_signoffs_approved ?? 0}/{guard?.owner_signoffs_total ?? 16} · Witness:{' '}
            {guard?.witness_criteria_verified ?? 0}/{guard?.witness_criteria_total ?? 4} · production_grant=
            {String(guard?.production_grant ?? false)}
          </small>
        </article>
        <article className="ceo-kpi-card">
          <span className="ceo-kpi-label">Web Araştırma Kapısı</span>
          <strong className="ceo-kpi-value">{egress?.egress_enabled ? 'Açık' : 'Kapalı (Fail-Closed)'}</strong>
          <small>
            {egress?.allowed_domains.length ?? 3} izinli alan adı · {egress?.audit_log_count ?? 0} SHA-256 kayıt
          </small>
        </article>
      </div>

      {egress && egress.allowed_domains.length > 0 && (
        <div className="chips" style={{marginTop: '0.65rem'}} data-testid="research-egress-domains">
          <strong style={{fontSize: '0.78rem'}}>İzinli araştırma alan adları (GET-only · SSRF korumalı):</strong>
          {egress.allowed_domains.map(dom => (
            <span key={dom} className="pill">
              {dom}
            </span>
          ))}
        </div>
      )}
    </section>
  );
}
