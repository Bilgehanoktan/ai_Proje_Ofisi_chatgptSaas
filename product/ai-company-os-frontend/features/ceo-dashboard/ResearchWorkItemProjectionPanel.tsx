"use client";
import {useId,useState} from 'react';

type SessionMembership = {
  project_id: string;
  role_name: string;
  can_create_workitem: boolean;
  can_read_workitem: boolean;
  department: string;
  team: string;
};

type SessionWorkItem = {
  project_id: string;
  workitem_id: string;
  worktype_id: string;
  worktype_version: string;
  state: string;
};

type SessionContextData = {
  outcome?: string;
  reason?: string;
  server_now_epoch?: number;
  tenant_id?: string;
  company_id?: string;
  environment_id?: string;
  issuer_ref?: string;
  session_id?: string;
  principal_id?: string;
  authz_revision?: string;
  memberships?: SessionMembership[];
  workitems?: SessionWorkItem[];
};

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

/** Authorized same-ID live RESEARCH CEO/Office projection readback bound to server-verified T02 session context (no sample IDs or client clock). */
export default function ResearchWorkItemProjectionPanel() {
  const id = useId();
  const [credential, setCredential] = useState('');
  const [sessionCtx, setSessionCtx] = useState<SessionContextData | null>(null);
  const [selectedWorkitemKey, setSelectedWorkitemKey] = useState('');
  const [loading, setLoading] = useState(false);
  const [httpStatus, setHttpStatus] = useState<number | null>(null);
  const [data, setData] = useState<ProjectionData | null>(null);

  async function resolveSessionContext() {
    setLoading(true);
    setSessionCtx(null);
    setSelectedWorkitemKey('');
    setData(null);
    setHttpStatus(null);
    try {
      const res = await fetch('/api/research/session/context', {
        method: 'GET',
        cache: 'no-store',
        headers: {'X-Session-Credential': credential},
      });
      setHttpStatus(res.status);
      const parsed = (await res.json()) as SessionContextData;
      if (res.status === 200 && parsed.tenant_id && parsed.company_id && parsed.issuer_ref) {
        setSessionCtx(parsed);
        const first = parsed.workitems?.[0];
        if (first) {
          setSelectedWorkitemKey(`${first.project_id}::${first.workitem_id}`);
        }
      } else {
        setData({outcome: parsed.outcome ?? 'DENIED', reason: parsed.reason ?? 'T02_AUTHZ_DENIED'});
      }
    } catch {
      setHttpStatus(503);
      setData({outcome: 'HOLD', reason: 'RESEARCH_SESSION_CONTEXT_NETWORK_HOLD'});
    } finally {
      setLoading(false);
    }
  }

  async function readProjection() {
    if (!sessionCtx || !selectedWorkitemKey) return;
    const [projectId, workitemId] = selectedWorkitemKey.split('::');
    if (!projectId || !workitemId) return;
    setLoading(true);
    setData(null);
    setHttpStatus(null);
    try {
      const qs = new URLSearchParams({
        tenant_id: sessionCtx.tenant_id ?? '',
        company_id: sessionCtx.company_id ?? '',
        environment_id: sessionCtx.environment_id ?? 'd0',
        project_id: projectId,
        expected_issuer_ref: sessionCtx.issuer_ref ?? '',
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

  const workitems = sessionCtx?.workitems ?? [];

  return (
    <section className="panel projection-summary" aria-label="Canlı RESEARCH görev projeksiyonu">
      <div className="bar">
        <div>
          <div className="eyebrow">CEO / LIVE RESEARCH · D0 PG16</div>
          <h2>Canlı RESEARCH görev geri okuması</h2>
          <small>Sunucu kontrollü T02 oturum bağlamı + sunucu saati + Model Gateway ölçümü</small>
        </div>
        <span className="pill">{data?.decision ?? 'HOLD'} · NO RELEASE</span>
      </div>
      <div className="sectiongrid">
        <label htmlFor={`${id}-cred`}>
          Oturum Kimliği (saklanmaz)
          <input id={`${id}-cred`} type="password" autoComplete="off" value={credential} onChange={e => setCredential(e.target.value)} />
        </label>
        {sessionCtx ? (
          <label htmlFor={`${id}-wi-select`}>
            Doğrulanmış Proje / WorkItem
            <select id={`${id}-wi-select`} value={selectedWorkitemKey} onChange={e => setSelectedWorkitemKey(e.target.value)}>
              {workitems.length === 0 ? <option value="">Kayıtlı WorkItem yok</option> : null}
              {workitems.map(w => (
                <option key={`${w.project_id}::${w.workitem_id}`} value={`${w.project_id}::${w.workitem_id}`}>
                  {w.project_id} / {w.workitem_id} ({w.worktype_id}@{w.worktype_version})
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>
      <div className="chips">
        <button type="button" disabled={loading || !credential} onClick={resolveSessionContext}>Oturumu doğrula ve bağlamı yükle</button>
        <button type="button" disabled={loading || !sessionCtx || !selectedWorkitemKey} onClick={readProjection}>Canlı RESEARCH kaydını oku</button>
        <button type="button" disabled={loading && !data && !sessionCtx} onClick={() => { setSessionCtx(null); setSelectedWorkitemKey(''); setData(null); setHttpStatus(null); }}>Oturumu ve projeksiyonu temizle</button>
      </div>
      {sessionCtx ? (
        <p data-session-context="verified">
          Oturum: {sessionCtx.principal_id} · {sessionCtx.tenant_id}/{sessionCtx.company_id} · issuer={sessionCtx.issuer_ref} · roller={sessionCtx.memberships?.map(m => `${m.project_id}:${m.role_name}`).join(', ') || 'yok'}
        </p>
      ) : null}
      <p role="status" data-http-status={httpStatus ?? ''}>
        {httpStatus === null
          ? 'Canlı RESEARCH kaydı okunmadı · HOLD'
          : httpStatus === 200 && data?.workitem
            ? `HTTP 200 · ${data.outcome ?? 'PROJECTION_HOLD'} · ${data.workitem.workitem_id} · verdicts=${data.verdicts?.length ?? 0} · dispatch_allowed=${String(data.dispatch_allowed ?? false)}`
            : httpStatus === 200 && sessionCtx
              ? `HTTP 200 · ${sessionCtx.outcome ?? 'SESSION_CONTEXT_VERIFIED'} · ${sessionCtx.principal_id} · workitems=${workitems.length}`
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
            <p>Tasks: {data.dag_tasks?.length ?? 0} · Runs: {data.agent_runs?.length ?? 0} · Model: {data.agent_runs?.[0]?.model_profile_ref ?? 'yok'}</p>
            <p>Budget settled: {data.budget?.settled_micro_usd ?? 0} / {data.budget?.limit_micro_usd ?? 0}</p>
          </article>
          <article className="item">
            <h3>Sonuç &amp; QA/IV/H01</h3>
            <p>Results: {data.workitem_results?.map(r => `${r.result_id}:${r.state}`).join(', ') || 'yok'}</p>
            <p>Verdicts: {data.verdicts?.map(v => `${v.stage}=${v.verdict}(${v.reviewer})`).join(' · ') || 'yok'}</p>
          </article>
        </div>
      ) : null}
    </section>
  );
}
