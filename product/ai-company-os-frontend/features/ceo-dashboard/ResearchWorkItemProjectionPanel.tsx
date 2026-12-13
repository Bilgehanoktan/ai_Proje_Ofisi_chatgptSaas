"use client";
import {useId,useState} from 'react';

type ProjectionData = {
  status_code?: number;
  outcome?: string;
  reason?: string;
  decision?: string;
  dispatch_allowed?: boolean;
  company?: {name: string; status: string; version: number} | null;
  org_context?: {principal_id: string; department: string; team: string; role: string};
  workitem?: {workitem_id: string; worktype_id: string; worktype_version: string; state: string; version: number};
  dag_tasks?: Array<{task_id: string; required_role: string; state: string}>;
  agent_runs?: Array<{run_id: string; task_id: string; model_profile_ref: string; reserved_micro_usd: number; settled_micro_usd: number; state: string}>;
  workitem_results?: Array<{result_id: string; terminal_anchor: string; state: string}>;
  verdicts?: Array<{stage: string; verdict: string; reviewer: string; release_allowed: boolean}>;
  budget?: {limit_micro_usd: number; reserved_micro_usd: number; settled_micro_usd: number; active_runs: number} | null;
};

/** Authorized same-ID live RESEARCH CEO/Office projection readback (D0 PG 16.16 -> FastAPI -> Next.js). */
export default function ResearchWorkItemProjectionPanel() {
  const id = useId();
  const [tenantId, setTenantId] = useState('tenant-a');
  const [companyId, setCompanyId] = useState('comp-a');
  const [projectId, setProjectId] = useState('proj-1');
  const [workitemId, setWorkitemId] = useState('wi-live-1');
  const [issuerRef, setIssuerRef] = useState('iss-a');
  const [nowEpoch, setNowEpoch] = useState('500');
  const [credential, setCredential] = useState('');
  const [loading, setLoading] = useState(false);
  const [httpStatus, setHttpStatus] = useState<number | null>(null);
  const [data, setData] = useState<ProjectionData | null>(null);

  async function readProjection() {
    setLoading(true);
    setData(null);
    setHttpStatus(null);
    try {
      const qs = new URLSearchParams({
        tenant_id: tenantId,
        company_id: companyId,
        environment_id: 'd0',
        project_id: projectId,
        expected_issuer_ref: issuerRef,
        now_epoch: nowEpoch,
      });
      const res = await fetch(`/api/research/workitems/${encodeURIComponent(workitemId)}/projection?${qs.toString()}`, {
        method: 'GET',
        cache: 'no-store',
        headers: {'X-Session-Credential': credential},
      });
      setHttpStatus(res.status);
      const parsed = (await res.json()) as ProjectionData;
      setData(parsed);
    } catch {
      setHttpStatus(503);
      setData({outcome: 'HOLD', reason: 'RESEARCH_PROJECTION_NETWORK_HOLD'});
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="panel projection-summary" aria-label="Canlı RESEARCH görev projeksiyonu">
      <div className="bar">
        <div>
          <div className="eyebrow">CEO / LIVE RESEARCH · D0 PG16</div>
          <h2>Canlı RESEARCH görev geri okuması</h2>
          <small>T02 IAM/ORG + T03/T05 + E03/E04/E09 + E05/E08 yetkili same-ID projection</small>
        </div>
        <span className="pill">{data?.decision ?? 'HOLD'} · NO RELEASE</span>
      </div>
      <div className="sectiongrid">
        <label htmlFor={`${id}-proj`}>Proje ID <input id={`${id}-proj`} value={projectId} onChange={e => setProjectId(e.target.value)} /></label>
        <label htmlFor={`${id}-wi`}>WorkItem ID <input id={`${id}-wi`} value={workitemId} onChange={e => setWorkitemId(e.target.value)} /></label>
        <label htmlFor={`${id}-tenant`}>Tenant / Şirket <input id={`${id}-tenant`} value={tenantId} onChange={e => setTenantId(e.target.value)} /></label>
        <label htmlFor={`${id}-comp`}>Şirket ID <input id={`${id}-comp`} value={companyId} onChange={e => setCompanyId(e.target.value)} /></label>
        <label htmlFor={`${id}-iss`}>Issuer Ref <input id={`${id}-iss`} value={issuerRef} onChange={e => setIssuerRef(e.target.value)} /></label>
        <label htmlFor={`${id}-epoch`}>Epoch <input id={`${id}-epoch`} value={nowEpoch} onChange={e => setNowEpoch(e.target.value)} /></label>
        <label htmlFor={`${id}-cred`}>Oturum Kimliği (saklanmaz) <input id={`${id}-cred`} type="password" autoComplete="off" value={credential} onChange={e => setCredential(e.target.value)} /></label>
      </div>
      <div className="chips">
        <button type="button" disabled={loading || !workitemId} onClick={readProjection}>Canlı RESEARCH kaydını oku</button>
        <button type="button" disabled={loading && !data} onClick={() => { setData(null); setHttpStatus(null); }}>Projeksiyonu temizle</button>
      </div>
      <p role="status" data-http-status={httpStatus ?? ''}>
        {httpStatus === null
          ? 'Canlı RESEARCH kaydı okunmadı · HOLD'
          : httpStatus === 200
            ? `HTTP 200 · ${data?.outcome ?? 'PROJECTION_HOLD'} · ${data?.workitem?.workitem_id ?? ''} · verdicts=${data?.verdicts?.length ?? 0} · dispatch_allowed=${String(data?.dispatch_allowed ?? false)}`
            : `HTTP ${httpStatus} · ${data?.outcome ?? 'HOLD'} · ${data?.reason ?? 'UNKNOWN'}`}
      </p>
      {httpStatus === 200 && data?.workitem ? (
        <div className="sectiongrid" aria-label="Canlı RESEARCH kanıt özeti">
          <article className="item">
            <h3>WorkItem &amp; ORG</h3>
            <p>{data.workitem.workitem_id} · {data.workitem.worktype_id}@{data.workitem.worktype_version}</p>
            <p>{data.org_context?.principal_id} · {data.org_context?.department}/{data.org_context?.role}</p>
          </article>
          <article className="item">
            <h3>DAG &amp; AgentRun</h3>
            <p>Tasks: {data.dag_tasks?.length ?? 0} · Runs: {data.agent_runs?.length ?? 0}</p>
            <p>Budget settled: {data.budget?.settled_micro_usd ?? 0} / {data.budget?.limit_micro_usd ?? 0}</p>
          </article>
          <article className="item">
            <h3>Sonuç &amp; QA/IV/H01</h3>
            <p>Results: {data.workitem_results?.map(r => `${r.result_id}:${r.state}`).join(', ') || 'yok'}</p>
            <p>Verdicts: {data.verdicts?.map(v => `${v.stage}=${v.verdict}`).join(' · ') || 'yok'}</p>
          </article>
        </div>
      ) : null}
    </section>
  );
}
