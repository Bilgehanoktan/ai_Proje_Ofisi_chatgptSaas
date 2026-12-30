"use client";
import {useCallback, useEffect, useState} from 'react';

export type OperationsSuiteTab = 'rag' | 'routines' | 'playbooks' | 'readiness';

type RagHit = {
  chunk_id: string;
  doc_id: string;
  title: string;
  department_slug: string;
  score: number;
  excerpt: string;
  untrusted_source: boolean;
};

type RoutineItem = {
  routine_id: string;
  title: string;
  routine_kind: string;
  department_slug: string;
  cadence: string;
  paused: boolean;
  auto_execute: boolean;
  h01_approval_required: boolean;
};

type RoutineRun = {
  run_id: string;
  routine_id: string;
  status: string;
  summary: string;
  trigger_mode: string;
};

type PlaybookItem = {
  playbook_id: string;
  title: string;
  department_slug: string;
  description: string;
  steps: {step_id: string; title: string; kind: string}[];
  auto_execute: boolean;
  h01_approval_required: boolean;
};

type OwnerSignoff = {
  pin: string;
  status: string;
  owner_principal_id: string;
  evidence_sha256: string;
};

type WitnessProof = {
  criterion_id: string;
  description: string;
  verified: boolean;
  witness_domain_id: string;
};

type ReadinessState = {
  verdict: string;
  production_grant: boolean;
  external_custody_verified: boolean;
  owner_signoffs_approved: number;
  owner_signoffs_total: number;
  witness_criteria_verified: number;
  witness_criteria_total: number;
  blocking_reasons: string[];
  owner_signoffs: OwnerSignoff[];
  witness_proofs: WitnessProof[];
};

const TABS: {id: OperationsSuiteTab; label: string}[] = [
  {id: 'rag', label: 'Kurumsal Belge Hafızası (RAG)'},
  {id: 'routines', label: 'Zamanlanmış Rutinler'},
  {id: 'playbooks', label: 'Playbook & Python Sandbox'},
  {id: 'readiness', label: 'Canlıya Geçiş Kapısı (Öncelik 3)'},
];

export default function OperationsSuitePanel({initialTab = 'rag'}: {initialTab?: OperationsSuiteTab}) {
  const [tab, setTab] = useState<OperationsSuiteTab>(initialTab);
  const [authorized, setAuthorized] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string>('');

  // RAG state
  const [ragDocId, setRagDocId] = useState('doc-policy-1');
  const [ragDept, setRagDept] = useState('finance');
  const [ragTitle, setRagTitle] = useState('Finans Onay Politikası');
  const [ragText, setRagText] = useState('Aylık bulut bütçesi 500 USD tavanlıdır; tüm ödemeler H01 İnsan CEO onayına tabidir.');
  const [ragQuery, setRagQuery] = useState('bütçe tavanı H01');
  const [ragScope, setRagScope] = useState('finance');
  const [ragAuthorized, setRagAuthorized] = useState(false);
  const [ragHits, setRagHits] = useState<RagHit[]>([]);

  // Routines state
  const [routines, setRoutines] = useState<RoutineItem[]>([]);
  const [routineRuns, setRoutineRuns] = useState<RoutineRun[]>([]);

  // Playbooks & Sandbox state
  const [playbooks, setPlaybooks] = useState<PlaybookItem[]>([]);
  const [sandboxAuth, setSandboxAuth] = useState(false);
  const [sandboxCode, setSandboxCode] = useState(
    "planned = float(inputs.get('planned_usd', 1000))\nactual = float(inputs.get('actual_usd', 760))\nresult = {'variance_usd': round(planned - actual, 2), 'usage_pct': round((actual / planned) * 100, 1)}",
  );
  const [sandboxOutput, setSandboxOutput] = useState<string>('');

  // Readiness state
  const [readiness, setReadiness] = useState<ReadinessState | null>(null);
  const [signPin, setSignPin] = useState('KS-C1');
  const [signOwner, setSignOwner] = useState('owner-kernel-01');
  const [signSha, setSignSha] = useState('');

  const loadAuthState = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/operations/state', {method: 'GET', cache: 'no-store'});
      setAuthorized(res.status === 200);
    } catch {
      setAuthorized(false);
    }
  }, []);

  const loadRoutines = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/operations/routines', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as {routines?: RoutineItem[]; recent_runs?: RoutineRun[]};
        setAuthorized(true);
        setRoutines(data.routines ?? []);
        setRoutineRuns(data.recent_runs ?? []);
      } else {
        setAuthorized(false);
        setRoutines([]);
        setRoutineRuns([]);
      }
    } catch {
      setAuthorized(false);
      setRoutines([]);
      setRoutineRuns([]);
    }
  }, []);

  const loadPlaybooks = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/operations/playbooks', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as {playbooks?: PlaybookItem[]};
        setAuthorized(true);
        setPlaybooks(data.playbooks ?? []);
      } else {
        setAuthorized(false);
        setPlaybooks([]);
      }
    } catch {
      setAuthorized(false);
      setPlaybooks([]);
    }
  }, []);

  const loadReadiness = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/operations/readiness', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as ReadinessState;
        setAuthorized(true);
        setReadiness(data);
      } else {
        setAuthorized(false);
        setReadiness(null);
      }
    } catch {
      setAuthorized(false);
      setReadiness(null);
    }
  }, []);

  useEffect(() => {
    const refresh = () => {
      if (tab === 'rag') void loadAuthState();
      if (tab === 'routines') void loadRoutines();
      if (tab === 'playbooks') void loadPlaybooks();
      if (tab === 'readiness') void loadReadiness();
    };
    refresh();
    window.addEventListener('aicos:auth-changed', refresh);
    return () => window.removeEventListener('aicos:auth-changed', refresh);
  }, [tab, loadAuthState, loadRoutines, loadPlaybooks, loadReadiness]);

  async function handleRagIndex() {
    setStatusMsg('');
    try {
      const res = await fetch('/api/ceo/operations/rag/index', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          doc_id: ragDocId.trim(),
          department_slug: ragDept.trim(),
          title: ragTitle.trim(),
          text: ragText,
        }),
      });
      const data = (await res.json()) as {outcome?: string; chunk_count?: number; reason?: string};
      setStatusMsg(res.ok ? `Belge indekslendi (${data.chunk_count ?? 0} parça).` : `Reddedildi: ${data.reason ?? res.status}`);
    } catch {
      setStatusMsg('Backend erişilemiyor.');
    }
  }

  async function handleRagSearch() {
    setStatusMsg('');
    try {
      const depts = ragScope
        .split(',')
        .map(s => s.trim())
        .filter(Boolean);
      const res = await fetch('/api/ceo/operations/rag/search', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          query: ragQuery,
          allowed_departments: depts,
          retrieval_authorized: ragAuthorized,
        }),
      });
      const data = (await res.json()) as {hits?: RagHit[]; outcome?: string; reason?: string};
      if (res.ok) {
        setRagHits(data.hits ?? []);
        setStatusMsg(`${(data.hits ?? []).length} güvenli eşleşme bulundu.`);
      } else {
        setRagHits([]);
        setStatusMsg(`${data.outcome ?? 'HOLD'}: ${data.reason ?? res.status}`);
      }
    } catch {
      setStatusMsg('Backend erişilemiyor.');
    }
  }

  async function handleToggleRoutine(id: string, paused: boolean) {
    setStatusMsg('');
    try {
      const res = await fetch(`/api/ceo/operations/routines/${id}/pause`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({paused}),
      });
      if (res.ok) {
        setStatusMsg(paused ? `Rutin duraklatıldı: ${id}` : `Rutin etkinleştirildi: ${id}`);
        await loadRoutines();
      }
    } catch {
      setStatusMsg('Backend erişilemiyor.');
    }
  }

  async function handleRunRoutine(id: string) {
    setStatusMsg('');
    try {
      const res = await fetch(`/api/ceo/operations/routines/${id}/run`, {method: 'POST'});
      const data = (await res.json()) as {run?: RoutineRun; reason?: string};
      setStatusMsg(res.ok && data.run ? `${data.run.status}: ${data.run.summary}` : `Hata: ${data.reason ?? res.status}`);
      await loadRoutines();
    } catch {
      setStatusMsg('Backend erişilemiyor.');
    }
  }

  async function handleRunPlaybook(id: string) {
    setStatusMsg('');
    try {
      const res = await fetch(`/api/ceo/operations/playbooks/${id}/run`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({inputs: {planned_usd: 1000, actual_usd: 760}, sandbox_authorized: sandboxAuth}),
      });
      const data = (await res.json()) as Record<string, unknown>;
      setSandboxOutput(JSON.stringify(data, null, 2));
      setStatusMsg(res.ok ? `Playbook dry-run tamamlandı: ${id}` : `Engellendi (${res.status}): ${String(data.reason ?? data.outcome ?? '')}`);
    } catch {
      setStatusMsg('Backend erişilemiyor.');
    }
  }

  async function handleSandboxEval() {
    setStatusMsg('');
    try {
      const res = await fetch('/api/ceo/operations/sandbox/eval', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          code: sandboxCode,
          inputs: {planned_usd: 1000, actual_usd: 760},
          sandbox_authorized: sandboxAuth,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      setSandboxOutput(JSON.stringify(data, null, 2));
      setStatusMsg(res.ok ? 'İzole Python hesaplaması tamamlandı.' : `Engellendi (${res.status}): ${String(data.reason ?? data.outcome ?? '')}`);
    } catch {
      setStatusMsg('Backend erişilemiyor.');
    }
  }

  async function handleRecordSignoff() {
    setStatusMsg('');
    try {
      const res = await fetch('/api/ceo/operations/readiness/signoff', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          pin: signPin,
          owner_principal_id: signOwner.trim(),
          evidence_sha256: signSha.trim(),
        }),
      });
      const data = (await res.json()) as {outcome?: string; reason?: string; verdict?: string};
      setStatusMsg(res.ok ? `İmza kaydedildi (${signPin}) · Durum: ${data.verdict ?? ''}` : `Reddedildi: ${data.reason ?? res.status}`);
      await loadReadiness();
    } catch {
      setStatusMsg('Backend erişilemiyor.');
    }
  }

  return (
    <section className="panel" aria-label="Faz 21 ve Öncelik 3 Operasyon Modülleri" data-testid="operations-suite-panel">
      <div className="bar">
        <div>
          <div className="eyebrow">FAZ 21 &amp; ÖNCELİK 3 · KURUMSAL OPERASYON MODÜLLERİ</div>
          <h2>Belge Hafızası, Rutinler, Playbook Sandbox &amp; Canlıya Geçiş Kapısı</h2>
          <p className="sub">Tüm modüller fail-closed kilitlidir: auto_execute=false, H01 onayı ve açık yetki kapısı zorunludur.</p>
        </div>
        <div className="chips">
          {TABS.map(t => (
            <button
              key={t.id}
              type="button"
              className={tab === t.id ? 'btn-accent' : undefined}
              onClick={() => {
                setTab(t.id);
                setStatusMsg('');
              }}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {!authorized && (
        <div className="empty" style={{marginTop: '0.65rem'}} data-testid="ops-suite-auth-notice">
          Kurumsal belge hafızası, rutinler, Playbook sandbox ve canlıya geçiş kapısı için üst çubuktan H01 CEO oturumu açın.
        </div>
      )}

      {statusMsg && (
        <div className="pill" style={{marginTop: '0.6rem', display: 'inline-block'}} data-testid="ops-suite-status">
          {statusMsg}
        </div>
      )}

      {tab === 'rag' && (
        <div className="sectiongrid" style={{marginTop: '0.75rem'}}>
          <article className="item">
            <h3>Belge İndeksle (PII Maskeli)</h3>
            <div style={{display: 'grid', gap: '0.4rem', marginTop: '0.5rem'}}>
              <input value={ragDocId} onChange={e => setRagDocId(e.target.value)} placeholder="Belge ID" />
              <input value={ragDept} onChange={e => setRagDept(e.target.value)} placeholder="Departman (ör. finance)" />
              <input value={ragTitle} onChange={e => setRagTitle(e.target.value)} placeholder="Başlık" />
              <textarea rows={3} value={ragText} onChange={e => setRagText(e.target.value)} />
              <button type="button" className="btn-accent" disabled={!authorized} onClick={() => void handleRagIndex()}>
                Belgeyi İndeksle
              </button>
            </div>
          </article>
          <article className="item">
            <h3>Departman Bazlı Güvenli Arama</h3>
            <div style={{display: 'grid', gap: '0.4rem', marginTop: '0.5rem'}}>
              <input value={ragQuery} onChange={e => setRagQuery(e.target.value)} placeholder="Arama sorgusu" />
              <input value={ragScope} onChange={e => setRagScope(e.target.value)} placeholder="İzinli departmanlar (virgülle)" />
              <label style={{display: 'flex', gap: '0.4rem', alignItems: 'center', fontSize: '0.85rem'}}>
                <input type="checkbox" checked={ragAuthorized} onChange={e => setRagAuthorized(e.target.checked)} />
                <span>Arama yetkisini açıkça onayla (retrieval_authorized=true)</span>
              </label>
              <button type="button" disabled={!authorized} onClick={() => void handleRagSearch()}>
                Güvenli Ara
              </button>
              {ragHits.map(h => (
                <div key={h.chunk_id} style={{padding: '0.45rem', border: '1px solid var(--line)', borderRadius: 6, fontSize: '0.82rem'}}>
                  <strong>[{h.department_slug}] {h.title}</strong> (skor: {h.score})
                  <p style={{margin: '0.25rem 0 0'}}>{h.excerpt}</p>
                </div>
              ))}
            </div>
          </article>
        </div>
      )}

      {tab === 'routines' && (
        <div style={{marginTop: '0.75rem'}}>
          <div className="sectiongrid">
            {routines.map(r => (
              <article className="item" key={r.routine_id}>
                <h3>{r.title}</h3>
                <p>
                  {r.department_slug} · {r.cadence} · {r.paused ? 'DURAKLATILDI' : 'AKTİF'}
                </p>
                <div className="chips" style={{marginTop: '0.45rem'}}>
                  <button type="button" disabled={!authorized} onClick={() => void handleRunRoutine(r.routine_id)}>
                    Önizle (Taslak)
                  </button>
                  <button type="button" disabled={!authorized} onClick={() => void handleToggleRoutine(r.routine_id, !r.paused)}>
                    {r.paused ? 'Devam Et' : 'Duraklat'}
                  </button>
                </div>
              </article>
            ))}
          </div>
          {routineRuns.length > 0 && (
            <div style={{marginTop: '0.75rem'}}>
              <strong style={{fontSize: '0.85rem'}}>Son Çalışma Kayıtları (Salt Okunur Taslak)</strong>
              <div className="sectiongrid" style={{marginTop: '0.4rem'}}>
                {routineRuns.slice(0, 4).map(run => (
                  <article className="item" key={run.run_id}>
                    <strong>{run.routine_id}</strong> · <span className="pill">{run.status}</span>
                    <p style={{marginTop: '0.3rem'}}>{run.summary}</p>
                  </article>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {tab === 'playbooks' && (
        <div className="sectiongrid" style={{marginTop: '0.75rem'}}>
          <article className="item">
            <h3>Kurumsal Playbook Şablonları</h3>
            <label style={{display: 'flex', gap: '0.4rem', alignItems: 'center', fontSize: '0.85rem', margin: '0.45rem 0'}}>
              <input type="checkbox" checked={sandboxAuth} onChange={e => setSandboxAuth(e.target.checked)} />
              <span>İzole sandbox çalıştırma yetkisi (sandbox_authorized=true)</span>
            </label>
            <div style={{display: 'grid', gap: '0.5rem'}}>
              {playbooks.map(pb => (
                <div key={pb.playbook_id} style={{padding: '0.5rem', border: '1px solid var(--line)', borderRadius: 6}}>
                  <strong>{pb.title}</strong>
                  <p style={{fontSize: '0.82rem', margin: '0.25rem 0'}}>{pb.description}</p>
                  <button type="button" disabled={!authorized} onClick={() => void handleRunPlaybook(pb.playbook_id)}>
                    Dry-Run Çalıştır ({pb.steps.length} adım)
                  </button>
                </div>
              ))}
            </div>
          </article>
          <article className="item">
            <h3>İzole Python Sandbox (Sıfır Ağ / Sıfır Disk)</h3>
            <textarea rows={5} style={{width: '100%', fontFamily: 'monospace', marginTop: '0.4rem'}} value={sandboxCode} onChange={e => setSandboxCode(e.target.value)} />
            <div className="chips" style={{marginTop: '0.45rem'}}>
              <button type="button" className="btn-accent" disabled={!authorized} onClick={() => void handleSandboxEval()}>
                Sandbox Hesapla
              </button>
            </div>
            {sandboxOutput && (
              <pre style={{marginTop: '0.5rem', fontSize: '0.76rem', overflowX: 'auto', padding: '0.5rem', border: '1px solid var(--line)', borderRadius: 6}}>
                {sandboxOutput}
              </pre>
            )}
          </article>
        </div>
      )}

      {tab === 'readiness' && (
        <div style={{marginTop: '0.75rem'}}>
          <div className="ceo-kpi-grid">
            <article className="ceo-kpi-card ceo-kpi-amber">
              <span className="ceo-kpi-label">Canlıya Geçiş Kararı</span>
              <strong className="ceo-kpi-value">{readiness?.verdict ?? 'HOLD_PRE_PRODUCTION'}</strong>
              <small>production_grant={String(readiness?.production_grant ?? false)}</small>
            </article>
            <article className="ceo-kpi-card">
              <span className="ceo-kpi-label">16 Sözleşme Sahip İmzası</span>
              <strong className="ceo-kpi-value">
                {readiness?.owner_signoffs_approved ?? 0} / {readiness?.owner_signoffs_total ?? 16}
              </strong>
              <small>KS-C1..C8 ve NS-C1..C8</small>
            </article>
            <article className="ceo-kpi-card">
              <span className="ceo-kpi-label">Dış Witness / KMS Kanıtı</span>
              <strong className="ceo-kpi-value">
                {readiness?.witness_criteria_verified ?? 0} / {readiness?.witness_criteria_total ?? 4}
              </strong>
              <small>external_custody_verified={String(readiness?.external_custody_verified ?? false)}</small>
            </article>
          </div>

          <div className="sectiongrid" style={{marginTop: '0.7rem'}}>
            <article className="item">
              <h3>Sahip İmzası Kaydet (SHA-256 Kanıtlı)</h3>
              <div style={{display: 'grid', gap: '0.4rem', marginTop: '0.45rem'}}>
                <select value={signPin} onChange={e => setSignPin(e.target.value)}>
                  {(readiness?.owner_signoffs ?? []).map(s => (
                    <option key={s.pin} value={s.pin}>
                      {s.pin} ({s.status})
                    </option>
                  ))}
                </select>
                <input value={signOwner} onChange={e => setSignOwner(e.target.value)} placeholder="Sahip kimliği (ör. owner-kernel-01)" />
                <input value={signSha} onChange={e => setSignSha(e.target.value)} placeholder="64 haneli SHA-256 kanıt özeti" />
                <button type="button" className="btn-accent" disabled={!authorized} onClick={() => void handleRecordSignoff()}>
                  İmzayı Kaydet
                </button>
              </div>
            </article>
            <article className="item">
              <h3>Dış Witness / KMS Kriterleri</h3>
              <div style={{display: 'grid', gap: '0.35rem', marginTop: '0.45rem', fontSize: '0.82rem'}}>
                {(readiness?.witness_proofs ?? []).map(w => (
                  <div key={w.criterion_id} style={{padding: '0.4rem', border: '1px solid var(--line)', borderRadius: 6}}>
                    <strong>{w.criterion_id}</strong> · <span className="pill">{w.verified ? 'DOĞRULANDI' : 'BEKLEMEDE'}</span>
                    <p style={{margin: '0.2rem 0 0'}}>{w.description}</p>
                  </div>
                ))}
              </div>
            </article>
          </div>
        </div>
      )}
    </section>
  );
}
