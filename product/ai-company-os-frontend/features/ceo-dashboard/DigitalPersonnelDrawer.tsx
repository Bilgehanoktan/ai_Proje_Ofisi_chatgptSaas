"use client";
import {useEffect, useMemo, useState} from 'react';
import {
  normalizeCanonicalAgentState,
  type CanonicalAgentState,
} from '../office/office3dEngine';

export type DossierTabId =
  | 'tasks'
  | 'authority'
  | 'memory'
  | 'models'
  | 'performance'
  | 'errors'
  | 'relations'
  | 'cost';

export const DOSSIER_TABS: ReadonlyArray<{id: DossierTabId; label: string}> = [
  {id: 'tasks', label: 'Görev Geçmişi'},
  {id: 'authority', label: 'Yetki ve Roller'},
  {id: 'memory', label: 'Hafıza ve Bilgi'},
  {id: 'models', label: 'Model ve Araçlar'},
  {id: 'performance', label: 'Performans'},
  {id: 'errors', label: 'Hata Kayıtları'},
  {id: 'relations', label: 'İş İlişkileri'},
  {id: 'cost', label: 'Maliyet Geçmişi'},
];

export type PersonnelDossierRecord = {
  agent_instance_id: string;
  display_name: string;
  role: string;
  department_id?: string;
  department_name: string;
  department_color?: string;
  floor_id?: string;
  room_id?: string;
  operational_state: string;
  canonical_state?: CanonicalAgentState;
  active_model?: string;
  provider?: string;
  lease_status?: 'ACTIVE' | 'STALE' | 'EXPIRED';
  last_heartbeat_at?: string | null;
  handoff_target_room_id?: string | null;
  allowed_skills?: string[];
  runs?: number;
  total_tokens?: number;
  last_tokens?: number;
  avg_latency_ms?: number;
  last_latency_ms?: number;
  h01_approved_runs?: number;
  revision_requested_runs?: number;
  approval_rate_pct?: number;
  is_real_local_model?: boolean | null;
  ai_ceo_managed?: boolean;
  current_task?: string;
};

type RemoteDossierPayload = {
  agent_instance_id?: string;
  active_model?: string;
  provider?: string;
  lease_status?: 'ACTIVE' | 'STALE' | 'EXPIRED';
  last_heartbeat_at?: string | null;
  ai_ceo_managed?: boolean;
  recent_tasks?: Array<{task_id: string; title: string; status: string; latency_ms?: number; created_at?: string}>;
  error_logs?: Array<{code: string; message: string; occurred_at?: string}>;
  handoff_partners?: Array<{agent_id: string; display_name: string; direction: string; count: number}>;
  memory_namespaces?: string[];
  cost_usd?: number | null;
};

export function isIndependentOversightDepartment(
  departmentId?: string | null,
  departmentName?: string | null,
): boolean {
  const hay = `${departmentId || ''} ${departmentName || ''}`.toLowerCase();
  return (
    hay.includes('security') ||
    hay.includes('güvenlik') ||
    hay.includes('guvenlik') ||
    hay.includes('soc') ||
    hay.includes('independent_verification') ||
    hay.includes('bağımsız doğrulama') ||
    hay.includes('bagimsiz dogrulama') ||
    /\biv\b/.test(hay)
  );
}

const CANONICAL_LABELS: Record<CanonicalAgentState, {label: string; color: string}> = {
  RUNNING: {label: 'Görev Yürütüyor', color: '#10b981'},
  WAITING: {label: 'Başka Ajanı Bekliyor', color: '#38bdf8'},
  HANDOFF: {label: 'Görev Devrediyor', color: '#22d3ee'},
  MEETING: {label: 'Toplantıda', color: '#a78bfa'},
  VERIFYING: {label: 'Sonuç Doğruluyor (QA)', color: '#06b6d4'},
  APPROVAL_PENDING: {label: 'H01 Yetki / Onay Bekliyor', color: '#f59e0b'},
  ERROR: {label: 'Hata / Engelli', color: '#ef4444'},
  OFFLINE: {label: 'Çevrimdışı / Lease Süresi Doldu', color: '#94a3b8'},
  IDLE: {label: 'Hazır (Yeni Görev Bekliyor)', color: '#64748b'},
};

export default function DigitalPersonnelDrawer({
  agent,
  open,
  readOnly = false,
  onClose,
}: {
  agent: PersonnelDossierRecord | null;
  open: boolean;
  readOnly?: boolean;
  onClose: () => void;
}) {
  const [activeTab, setActiveTab] = useState<DossierTabId>('tasks');
  const [remote, setRemote] = useState<RemoteDossierPayload | null>(null);
  const [loadingRemote, setLoadingRemote] = useState(false);

  useEffect(() => {
    if (!open) return;
    setActiveTab('tasks');
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, agent?.agent_instance_id, onClose]);

  useEffect(() => {
    if (!open || !agent || readOnly) {
      setRemote(null);
      return;
    }
    let cancelled = false;
    setLoadingRemote(true);
    fetch(`/api/ceo/operations/agents/${encodeURIComponent(agent.agent_instance_id)}/dossier`, {
      method: 'GET',
      cache: 'no-store',
    })
      .then(async res => {
        if (!cancelled && res.ok) {
          const payload = (await res.json()) as RemoteDossierPayload;
          setRemote(payload);
        } else if (!cancelled) {
          setRemote(null);
        }
      })
      .catch(() => {
        if (!cancelled) setRemote(null);
      })
      .finally(() => {
        if (!cancelled) setLoadingRemote(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, agent, readOnly]);

  const canonicalState = useMemo(
    () =>
      agent
        ? agent.canonical_state ??
          normalizeCanonicalAgentState(agent.operational_state, remote?.lease_status ?? agent.lease_status)
        : 'IDLE',
    [agent, remote?.lease_status],
  );

  if (!open || !agent) return null;

  const stateMeta = CANONICAL_LABELS[canonicalState];
  const isIndependent =
    agent.ai_ceo_managed === false ||
    remote?.ai_ceo_managed === false ||
    isIndependentOversightDepartment(agent.department_id, agent.department_name);

  const activeModel =
    remote?.active_model ||
    agent.active_model ||
    (agent.is_real_local_model === true ? 'Yerel Ollama (Ücretsiz)' : 'Model Gateway (Bağımsız Kimlik)');
  const leaseStatus = remote?.lease_status || agent.lease_status || 'ACTIVE';
  const tokens = agent.total_tokens ?? agent.last_tokens ?? 0;
  const latency = agent.avg_latency_ms ?? agent.last_latency_ms ?? 0;
  const runs = agent.runs ?? (tokens > 0 ? 1 : 0);
  const approvalPct = agent.approval_rate_pct ?? (agent.h01_approved_runs && runs > 0 ? Math.round((agent.h01_approved_runs / runs) * 100) : null);
  const skills = agent.allowed_skills ?? [];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`${agent.display_name} Dijital Personel Dosyası`}
      data-testid="digital-personnel-drawer"
      onClick={e => {
        if (e.target === e.currentTarget) onClose();
      }}
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 90,
        background: 'rgba(2, 6, 23, 0.72)',
        display: 'flex',
        justifyContent: 'flex-end',
      }}
    >
      <div
        style={{
          width: 'min(620px, 96vw)',
          height: '100%',
          overflowY: 'auto',
          background: '#0f172a',
          color: '#f1f5f9',
          borderLeft: '1px solid rgba(56, 189, 248, 0.35)',
          padding: '1.1rem 1.25rem',
          display: 'grid',
          alignContent: 'start',
          gap: '0.85rem',
          boxShadow: '-12px 0 36px rgba(0, 0, 0, 0.45)',
        }}
      >
        <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '0.75rem'}}>
          <div>
            <div style={{fontSize: '0.72rem', letterSpacing: '0.08em', color: '#38bdf8', fontWeight: 700}}>
              DİJİTAL PERSONEL DOSYASI · {agent.agent_instance_id}
            </div>
            <h2 style={{margin: '0.2rem 0 0.15rem', fontSize: '1.22rem'}}>{agent.display_name}</h2>
            <div style={{fontSize: '0.82rem', color: '#cbd5e1'}}>
              {agent.department_name} · {agent.role}
              {agent.floor_id ? ` · ${agent.floor_id}` : ''}
              {agent.room_id ? ` / ${agent.room_id}` : ''}
            </div>
          </div>
          <button
            type="button"
            data-testid="dossier-close-btn"
            onClick={onClose}
            style={{padding: '0.35rem 0.65rem', cursor: 'pointer'}}
          >
            Kapat ✕
          </button>
        </div>

        {/* Status + Identity vs. Model Separation Strip */}
        <div style={{display: 'flex', flexWrap: 'wrap', gap: '0.4rem', alignItems: 'center'}}>
          <span
            data-testid="dossier-canonical-state"
            style={{
              fontSize: '0.75rem',
              fontWeight: 700,
              padding: '0.2rem 0.55rem',
              borderRadius: '999px',
              border: `1px solid ${stateMeta.color}`,
              color: stateMeta.color,
            }}
          >
            ● {stateMeta.label} ({canonicalState})
          </span>
          <span
            style={{
              fontSize: '0.74rem',
              padding: '0.2rem 0.55rem',
              borderRadius: '999px',
              border: '1px solid rgba(148,163,184,0.35)',
              color: '#e2e8f0',
            }}
          >
            Aktif Model: {activeModel}
          </span>
          {isIndependent && (
            <span
              data-testid="dossier-independence-badge"
              style={{
                fontSize: '0.74rem',
                fontWeight: 700,
                padding: '0.2rem 0.55rem',
                borderRadius: '999px',
                border: '1px solid #f43f5e',
                background: 'rgba(244, 63, 94, 0.14)',
                color: '#fda4af',
              }}
            >
              Bağımsız Denetim · AI CEO Yönetimine Tabi Değil
            </span>
          )}
        </div>

        {/* Top KPI Cards */}
        <div style={{display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: '0.5rem'}}>
          <div className="item" style={{padding: '0.55rem 0.7rem'}}>
            <small style={{opacity: 0.75}}>Ölçülen Aşama</small>
            <div style={{fontSize: '1.1rem', fontWeight: 800}}>{runs}</div>
          </div>
          <div className="item" style={{padding: '0.55rem 0.7rem'}}>
            <small style={{opacity: 0.75}}>H01 / QA Başarı</small>
            <div style={{fontSize: '1.1rem', fontWeight: 800}}>{approvalPct !== null ? `%${approvalPct}` : '—'}</div>
          </div>
          <div className="item" style={{padding: '0.55rem 0.7rem'}}>
            <small style={{opacity: 0.75}}>Token / Gecikme</small>
            <div style={{fontSize: '0.95rem', fontWeight: 800}}>
              {tokens.toLocaleString('tr-TR')} · {latency} ms
            </div>
          </div>
        </div>

        {/* 8 Profile Tabs */}
        <div
          role="tablist"
          aria-label="Dijital personel dosya sekmeleri"
          style={{display: 'flex', flexWrap: 'wrap', gap: '0.32rem'}}
        >
          {DOSSIER_TABS.map(tab => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                data-testid={`dossier-tab-${tab.id}`}
                onClick={() => setActiveTab(tab.id)}
                style={{
                  fontSize: '0.75rem',
                  padding: '0.32rem 0.58rem',
                  borderRadius: '0.45rem',
                  cursor: 'pointer',
                  border: active ? '1px solid #38bdf8' : '1px solid rgba(148,163,184,0.3)',
                  background: active ? 'rgba(56,189,248,0.18)' : 'rgba(15,23,42,0.55)',
                  color: active ? '#e0f2fe' : '#cbd5e1',
                  fontWeight: active ? 700 : 500,
                }}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {/* Tab Body */}
        <div className="item" style={{padding: '0.85rem', display: 'grid', gap: '0.6rem'}} data-testid={`dossier-panel-${activeTab}`}>
          {loadingRemote && (
            <small style={{color: '#38bdf8'}}>Canlı personel kayıtları senkronize ediliyor...</small>
          )}

          {activeTab === 'tasks' && (
            <>
              <h3 style={{margin: 0, fontSize: '0.92rem'}}>Görev Geçmişi &amp; Aktif Yürütme</h3>
              <p style={{margin: 0, fontSize: '0.8rem', opacity: 0.85}}>
                Aktif görev: <strong>{agent.current_task || (canonicalState === 'IDLE' ? 'Atama bekliyor' : `${agent.role} operasyonu`)}</strong>
              </p>
              {remote?.recent_tasks && remote.recent_tasks.length > 0 ? (
                <div style={{display: 'grid', gap: '0.4rem'}}>
                  {remote.recent_tasks.map(t => (
                    <div key={t.task_id} style={{padding: '0.45rem 0.6rem', borderRadius: '0.4rem', background: 'rgba(30,41,59,0.65)', fontSize: '0.78rem'}}>
                      <strong>{t.title}</strong> · <span>{t.status}</span>
                      {t.latency_ms ? ` · ${t.latency_ms} ms` : ''}
                    </div>
                  ))}
                </div>
              ) : (
                <p style={{margin: 0, fontSize: '0.78rem', opacity: 0.75}}>
                  Kayıtlı aşama sayısı: <strong>{runs}</strong> · H01 onaylı: <strong>{agent.h01_approved_runs ?? 0}</strong> · Revizyon: <strong>{agent.revision_requested_runs ?? 0}</strong>.
                </p>
              )}
            </>
          )}

          {activeTab === 'authority' && (
            <>
              <h3 style={{margin: 0, fontSize: '0.92rem'}}>Yetki Sınırları &amp; IAM/ORG Rolü</h3>
              <ul style={{margin: 0, paddingLeft: '1.1rem', fontSize: '0.8rem', display: 'grid', gap: '0.3rem'}}>
                <li>Yönetim kapsamı: <strong>{isIndependent ? 'Bağımsız Denetim (AI CEO yetkisine tabi değil)' : 'AI CEO Operasyon Yönetimi (H01 nihai onaylı)'}</strong></li>
                <li>Fail-closed kurallar: <code>auto_execute=false</code> · <code>h01_approval_required=true</code> · <code>outbound_send_allowed=false</code> · <code>spend_allowed=false</code></li>
                <li>Kat transferi yetkiyi genişletmez (B-AT-15).</li>
                <li>İzinli beceriler ({skills.length}): {skills.length > 0 ? skills.join(', ') : 'Standart rol yetkisi'}</li>
              </ul>
            </>
          )}

          {activeTab === 'memory' && (
            <>
              <h3 style={{margin: 0, fontSize: '0.92rem'}}>Kurumsal Hafıza &amp; Kalıcı Kimlik</h3>
              <p style={{margin: 0, fontSize: '0.8rem', opacity: 0.88}}>
                Personel kimliği (<code>{agent.agent_instance_id}</code>) kullanılan yapay zekâ modelinden ayrı tutulur. Model değiştiğinde görev geçmişi, yetkileri ve departman hafızası korunur.
              </p>
              <div style={{fontSize: '0.78rem', opacity: 0.8}}>
                Hafıza kapsamları:{' '}
                <strong>
                  {remote?.memory_namespaces?.length
                    ? remote.memory_namespaces.join(', ')
                    : `org/${agent.department_id || 'company'}, agent/${agent.agent_instance_id}`}
                </strong>
              </div>
            </>
          )}

          {activeTab === 'models' && (
            <>
              <h3 style={{margin: 0, fontSize: '0.92rem'}}>Model Bağlantısı, Lease &amp; Araçlar</h3>
              <div style={{display: 'grid', gap: '0.35rem', fontSize: '0.8rem'}}>
                <div>Aktif Model: <strong>{activeModel}</strong></div>
                <div>Sağlayıcı: <strong>{remote?.provider || agent.provider || (agent.is_real_local_model ? 'Ollama (Yerel)' : 'Model Gateway')}</strong></div>
                <div>Runtime Lease Durumu: <strong>{leaseStatus}</strong>{remote?.last_heartbeat_at ? ` · Son sinyal: ${remote.last_heartbeat_at}` : ''}</div>
                <div>Yetkili Araçlar: <strong>{skills.length > 0 ? skills.join(', ') : 'Salt-okunur analiz araçları'}</strong></div>
              </div>
            </>
          )}

          {activeTab === 'performance' && (
            <>
              <h3 style={{margin: 0, fontSize: '0.92rem'}}>Rol Bazlı KPI &amp; Performans Karnesi</h3>
              <p style={{margin: 0, fontSize: '0.78rem', opacity: 0.82}}>
                {isIndependent
                  ? 'Güvenlik ve Bağımsız Doğrulama rolleri ham hız yerine politika uyumu, bulgu isabeti ve sıfır yetki sızıntısı kriterleriyle ölçülür.'
                  : 'Performans; ilk seferde QA/H01 onayı, yeniden çalışma oranı ve gecikme dengesi üzerinden ölçülür.'}
              </p>
              <div style={{display: 'grid', gap: '0.4rem', fontSize: '0.8rem'}}>
                <div>İlk Seferde H01 Onay Oranı: <strong>{approvalPct !== null ? `%${approvalPct}` : 'Henüz veri yok'}</strong></div>
                <div>Ortalama Yanıt Süresi: <strong>{latency > 0 ? `${latency} ms` : '—'}</strong></div>
                <div>Yeniden Çalışma (Revizyon) Sayısı: <strong>{agent.revision_requested_runs ?? 0}</strong></div>
              </div>
            </>
          )}

          {activeTab === 'errors' && (
            <>
              <h3 style={{margin: 0, fontSize: '0.92rem'}}>Hata &amp; Engel Kayıtları</h3>
              {remote?.error_logs && remote.error_logs.length > 0 ? (
                <div style={{display: 'grid', gap: '0.4rem'}}>
                  {remote.error_logs.map((err, i) => (
                    <div key={`${err.code}-${i}`} style={{padding: '0.45rem 0.6rem', borderRadius: '0.4rem', borderLeft: '3px solid #ef4444', background: 'rgba(127,29,29,0.25)', fontSize: '0.78rem'}}>
                      <strong>{err.code}</strong>: {err.message}
                    </div>
                  ))}
                </div>
              ) : canonicalState === 'ERROR' || canonicalState === 'OFFLINE' ? (
                <p style={{margin: 0, fontSize: '0.8rem', color: '#fca5a5'}}>
                  Ajan şu anda <strong>{canonicalState}</strong> durumunda. İzinli retry/recovery süreci yalnızca policy kapısı üzerinden başlatılabilir.
                </p>
              ) : (
                <p style={{margin: 0, fontSize: '0.8rem', opacity: 0.78}}>Aktif arıza veya politika ihlali kaydı yok.</p>
              )}
            </>
          )}

          {activeTab === 'relations' && (
            <>
              <h3 style={{margin: 0, fontSize: '0.92rem'}}>İş İlişkileri &amp; Handoff Ağı</h3>
              <p style={{margin: 0, fontSize: '0.8rem', opacity: 0.85}}>
                Konum: <strong>{agent.floor_id || 'Atanmamış Kat'}</strong> / <strong>{agent.room_id || 'Departman Odası'}</strong>
                {agent.handoff_target_room_id ? ` → Devir hedefi: ${agent.handoff_target_room_id}` : ''}
              </p>
              {remote?.handoff_partners && remote.handoff_partners.length > 0 ? (
                <div style={{display: 'grid', gap: '0.35rem', fontSize: '0.78rem'}}>
                  {remote.handoff_partners.map(p => (
                    <div key={`${p.agent_id}-${p.direction}`}>
                      {p.display_name} ({p.agent_id}) · {p.direction} · {p.count} devir
                    </div>
                  ))}
                </div>
              ) : (
                <p style={{margin: 0, fontSize: '0.78rem', opacity: 0.75}}>
                  Çoklu ajan DAG yürütmeleri çalıştıkça devir ve bağımlılık ilişkileri burada birikir.
                </p>
              )}
            </>
          )}

          {activeTab === 'cost' && (
            <>
              <h3 style={{margin: 0, fontSize: '0.92rem'}}>Token &amp; Maliyet Geçmişi</h3>
              <div style={{display: 'grid', gap: '0.35rem', fontSize: '0.8rem'}}>
                <div>Toplam Token Tüketimi: <strong>{tokens.toLocaleString('tr-TR')}</strong></div>
                <div>
                  Ölçülen Maliyet:{' '}
                  <strong>
                    {typeof remote?.cost_usd === 'number'
                      ? `$${remote.cost_usd.toFixed(4)}`
                      : agent.is_real_local_model === true
                        ? '$0.00 (Yerel Ollama)'
                        : '—'}
                  </strong>
                </div>
                <div style={{fontSize: '0.76rem', opacity: 0.75}}>
                  Bütçe kuralı: Harcama izni kapalı (<code>spend_allowed=false</code>); ücretli dış sağlayıcı çağrıları H01 onayına tabidir.
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
