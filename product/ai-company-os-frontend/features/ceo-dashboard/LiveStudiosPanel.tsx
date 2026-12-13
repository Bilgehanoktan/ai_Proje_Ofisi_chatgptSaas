"use client";
import {useId,useState} from 'react';

type SessionCtx = {
  tenant_id: string;
  company_id: string;
  environment_id: string;
  issuer_ref: string;
  principal_id: string;
  memberships: Array<{project_id: string; role_name: string}>;
};

type DomainKey = 'memory' | 'projects' | 'organization' | 'agents' | 'finance';

const DOMAINS: Array<{key: DomainKey; label: string; idCode: string}> = [
  {key: 'memory', label: 'Memory / Knowledge', idCode: 'E05-10'},
  {key: 'projects', label: 'Project Studio', idCode: 'E07-10'},
  {key: 'organization', label: 'Organization Studio', idCode: 'E07-12'},
  {key: 'agents', label: 'Agent Studio', idCode: 'E07-13'},
  {key: 'finance', label: 'Finance Studio', idCode: 'E07-16'},
];

/** Live PG 16.16 RLS Studio readback for E05-10, E07-10, E07-12, E07-13, E07-16 bound to server-verified T02 session. */
export default function LiveStudiosPanel() {
  const id = useId();
  const [credential, setCredential] = useState('');
  const [ctx, setCtx] = useState<SessionCtx | null>(null);
  const [projectId, setProjectId] = useState('');
  const [domain, setDomain] = useState<DomainKey>('projects');
  const [expectedPlanRev, setExpectedPlanRev] = useState('');
  const [expectedProvenance, setExpectedProvenance] = useState('');
  const [expectedMembershipRev, setExpectedMembershipRev] = useState('');
  const [status, setStatus] = useState<number | null>(null);
  const [payload, setPayload] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(false);

  async function verifySession() {
    setLoading(true);
    setCtx(null);
    setProjectId('');
    setPayload(null);
    setStatus(null);
    try {
      const res = await fetch('/api/research/session/context', {
        method: 'GET',
        cache: 'no-store',
        headers: {'X-Session-Credential': credential},
      });
      setStatus(res.status);
      const parsed = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 && typeof parsed.tenant_id === 'string') {
        const sc = parsed as unknown as SessionCtx;
        setCtx(sc);
        setProjectId(sc.memberships?.[0]?.project_id ?? '');
      } else {
        setPayload(parsed);
      }
    } catch {
      setStatus(503);
      setPayload({outcome: 'HOLD', reason: 'LIVE_STUDIOS_NETWORK_HOLD'});
    } finally {
      setLoading(false);
    }
  }

  async function readDomain(targetDomain: DomainKey) {
    if (!ctx || !projectId) return;
    setDomain(targetDomain);
    setLoading(true);
    setPayload(null);
    setStatus(null);
    try {
      const qs = new URLSearchParams({
        tenant_id: ctx.tenant_id,
        company_id: ctx.company_id,
        environment_id: ctx.environment_id,
        project_id: projectId,
        expected_issuer_ref: ctx.issuer_ref,
      });
      if (targetDomain === 'projects' && expectedPlanRev.trim()) {
        qs.set('expected_plan_revision', expectedPlanRev.trim());
      }
      if (targetDomain === 'memory' && expectedProvenance.trim()) {
        qs.set('expected_provenance_digest', expectedProvenance.trim());
      }
      if (targetDomain === 'organization' && expectedMembershipRev.trim()) {
        qs.set('expected_membership_revision', expectedMembershipRev.trim());
      }
      const res = await fetch(`/api/studios/${targetDomain}?${qs.toString()}`, {
        method: 'GET',
        cache: 'no-store',
        headers: {'X-Session-Credential': credential},
      });
      setStatus(res.status);
      setPayload((await res.json()) as Record<string, unknown>);
    } catch {
      setStatus(503);
      setPayload({outcome: 'HOLD', reason: 'LIVE_STUDIO_NETWORK_HOLD'});
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="panel projection-summary" aria-label="Canlı 5 Studio PG16 Bağlantısı">
      <div className="bar">
        <div>
          <div className="eyebrow">LIVE STUDIOS · E05-10 / E07-10 / E07-12 / E07-13 / E07-16</div>
          <h2>Canlı PostgreSQL 16 Studio Okumaları</h2>
          <small>Otoritatif PG16 RLS kaynakları · sıfır tarihsel fixture karışımı · fail-closed HOLD</small>
        </div>
        <span className="pill">LIVE D0 PG16 · HOLD</span>
      </div>
      <div className="sectiongrid">
        <label htmlFor={`${id}-cred`}>
          Studio Oturum Kimliği (saklanmaz)
          <input id={`${id}-cred`} type="password" autoComplete="off" value={credential} onChange={e => setCredential(e.target.value)} />
        </label>
        {ctx ? (
          <label htmlFor={`${id}-proj`}>
            Proje
            <select id={`${id}-proj`} value={projectId} onChange={e => setProjectId(e.target.value)}>
              {ctx.memberships.map(m => (
                <option key={m.project_id} value={m.project_id}>{m.project_id} ({m.role_name})</option>
              ))}
            </select>
          </label>
        ) : null}
        {ctx ? (
          <label htmlFor={`${id}-planrev`}>
            Beklenen Plan Revizyonu (opsiyonel)
            <input id={`${id}-planrev`} value={expectedPlanRev} onChange={e => setExpectedPlanRev(e.target.value)} placeholder="sha256:..." />
          </label>
        ) : null}
        {ctx ? (
          <label htmlFor={`${id}-prov`}>
            Beklenen Memory Provenance (opsiyonel)
            <input id={`${id}-prov`} value={expectedProvenance} onChange={e => setExpectedProvenance(e.target.value)} placeholder="sha256:..." />
          </label>
        ) : null}
        {ctx ? (
          <label htmlFor={`${id}-orgrev`}>
            Beklenen ORG Üyelik Revizyonu (opsiyonel)
            <input id={`${id}-orgrev`} value={expectedMembershipRev} onChange={e => setExpectedMembershipRev(e.target.value)} placeholder="1" />
          </label>
        ) : null}
      </div>
      <div className="chips">
        <button type="button" disabled={loading || !credential} onClick={verifySession}>Studio oturumunu doğrula</button>
        {DOMAINS.map(d => (
          <button key={d.key} type="button" disabled={loading || !ctx || !projectId} aria-pressed={domain === d.key} onClick={() => void readDomain(d.key)}>
            {d.idCode} · {d.label}
          </button>
        ))}
      </div>
      <p role="status" data-studio-status={status ?? ''}>
        {status === null
          ? 'Canlı Studio okuması yapılmadı · HOLD'
          : status === 200 && payload
            ? `HTTP 200 · ${String(payload.outcome ?? 'LIVE_OK')} · freshness=${String(payload.freshness ?? 'UNKNOWN')} · source=${String(payload.source_kind ?? 'LIVE_POSTGRES_D0')}`
            : status === 200 && ctx
              ? `HTTP 200 · STUDIO_SESSION_VERIFIED · ${ctx.principal_id} · ${ctx.tenant_id}/${ctx.company_id}`
              : `HTTP ${status} · ${String(payload?.outcome ?? 'HOLD')} · ${String(payload?.reason ?? 'UNKNOWN')}`}
      </p>
      {payload ? (
        <pre aria-label="Canlı Studio JSON özeti" style={{maxHeight: '180px', overflow: 'auto', fontSize: '12px'}}>
          {JSON.stringify(payload, null, 2)}
        </pre>
      ) : null}
    </section>
  );
}
