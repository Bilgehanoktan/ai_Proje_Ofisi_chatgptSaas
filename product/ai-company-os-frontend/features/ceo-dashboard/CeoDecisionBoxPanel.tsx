"use client";
import {useCallback, useEffect, useState} from 'react';

type DecisionOption = {id: string; label: string};

type DecisionItem = {
  decision_id: string;
  title: string;
  category: string;
  autonomy_level?: string;
  risk_level: string;
  status: string;
  revision: number;
  source_ref: string;
  directive_id?: string;
  artifact_id?: string;
  hired_agent_ids?: string[];
  summary: string;
  options: DecisionOption[];
  evidence_digest: string;
  resolved_by: string | null;
  chosen_option: string | null;
  rationale: string | null;
  spend_impact_usd: number;
};

type UnifiedQueueItem = {
  queue_id: string;
  source_type: 'DECISION' | 'ADVISOR_PROPOSAL' | 'COMMS_DRAFT' | 'READINESS_GATE';
  item_id: string;
  autonomy_level: string;
  priority: string;
  category: string;
  title: string;
  summary: string;
  status: string;
  is_pending: boolean;
  source_ref?: string;
};

/** CEO-03 & Stage 7 Unified H01 Approval Queue: explicit H01 sign-off, A3 staffing/escalation & advisor/comms consolidation. */
export default function CeoDecisionBoxPanel({
  refreshSignal = 0,
  onResolved,
}: {
  refreshSignal?: number;
  onResolved?: () => void;
}) {
  const [items, setItems] = useState<DecisionItem[]>([]);
  const [unifiedExtras, setUnifiedExtras] = useState<UnifiedQueueItem[]>([]);
  const [pendingCount, setPendingCount] = useState(0);
  const [unifiedPendingCount, setUnifiedPendingCount] = useState(0);
  const [queueFilter, setQueueFilter] = useState<'ALL' | 'DECISIONS' | 'PROPOSALS' | 'COMMS'>('ALL');
  const [selectedOptions, setSelectedOptions] = useState<Record<string, string>>({});
  const [rationales, setRationales] = useState<Record<string, string>>({});
  const [autoReviseOnSave, setAutoReviseOnSave] = useState<boolean>(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [revisingId, setRevisingId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadDecisions = useCallback(async () => {
    try {
      const [res, qRes] = await Promise.all([
        fetch('/api/ceo/decisions', {method: 'GET', cache: 'no-store'}),
        fetch('/api/ceo/ai-ceo/approval-queue', {method: 'GET', cache: 'no-store'}).catch(() => null),
      ]);
      if (res.status === 200) {
        const data = (await res.json()) as {items?: DecisionItem[]; pending_count?: number};
        if (Array.isArray(data.items)) {
          setItems(data.items);
          setPendingCount(Number(data.pending_count ?? 0));
          setSelectedOptions(prev => {
            const next = {...prev};
            for (const d of data.items ?? []) {
              if (!next[d.decision_id] && d.options[0]) next[d.decision_id] = d.options[0].id;
            }
            return next;
          });
        }
      }
      if (qRes && qRes.status === 200) {
        const qData = (await qRes.json()) as {items?: UnifiedQueueItem[]; pending_count?: number};
        setUnifiedPendingCount(Number(qData.pending_count ?? 0));
        if (Array.isArray(qData.items)) {
          setUnifiedExtras(qData.items.filter(u => u.source_type !== 'DECISION'));
        }
      }
    } catch {
      // fail-closed silent keep
    }
  }, []);

  useEffect(() => {
    void loadDecisions();
  }, [loadDecisions, refreshSignal]);

  async function handleResolve(item: DecisionItem) {
    const chosen = selectedOptions[item.decision_id] ?? item.options[0]?.id;
    const rationale = (rationales[item.decision_id] ?? '').trim();
    if (!chosen) return;
    if (rationale.length < 3) {
      setErrorMsg('Kararı kaydetmek için en az 3 karakterlik H01 gerekçesi girin.');
      return;
    }
    setBusyId(item.decision_id);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await fetch(`/api/ceo/decisions/${encodeURIComponent(item.decision_id)}/resolve`, {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          chosen_option: chosen,
          expected_revision: item.revision,
          rationale,
        }),
      });
      const data = (await res.json()) as {reason?: string; decision?: DecisionItem};
      if (res.status === 200) {
        let msg = `Karar kaydedildi: ${item.decision_id} (${chosen}) · revizyon ${item.revision + 1}`;
        const hired = data.decision?.hired_agent_ids;
        if (Array.isArray(hired) && hired.length > 0) {
          msg += ` · Katalogdan kalıcı kadroya atanan uzmanlar: ${hired.join(', ')}`;
        }
        if (chosen === 'REQUEST_REVISION' && autoReviseOnSave && item.directive_id) {
          const revRes = await fetch(`/api/ceo/directives/${encodeURIComponent(item.directive_id)}/revise`, {
            method: 'POST',
            cache: 'no-store',
            headers: {'Content-Type': 'application/json', Accept: 'application/json'},
            body: JSON.stringify({
              revision_note: rationale,
              mode: 'ollama',
              max_output_tokens_per_stage: 192,
            }),
          });
          if (revRes.status === 200) {
            msg += ' · Yeni revizyon turu başlatıldı ve Karar Kutusuna eklendi.';
          } else {
            msg += ' · Revizyon turu elle yeniden başlatılabilir.';
          }
        }
        setFeedback(msg);
        await loadDecisions();
        onResolved?.();
      } else {
        setErrorMsg(String(data.reason ?? `HTTP ${res.status}`));
      }
    } catch {
      setErrorMsg('CEO_DECISION_BACKEND_UNREACHABLE');
    } finally {
      setBusyId(null);
    }
  }

  async function handleTriggerRevision(item: DecisionItem) {
    if (!item.directive_id) return;
    const note = (item.rationale || 'H01 revizyon talebi').trim();
    setRevisingId(item.decision_id);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await fetch(`/api/ceo/directives/${encodeURIComponent(item.directive_id)}/revise`, {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          revision_note: note.length >= 3 ? note : 'H01 revizyon talebi',
          mode: 'ollama',
          max_output_tokens_per_stage: 192,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200) {
        setFeedback(`Revizyon turu tamamlandı (${item.directive_id}) · yeni karar kartı açıldı.`);
        await loadDecisions();
        onResolved?.();
      } else {
        setErrorMsg(String(data.reason ?? `HTTP ${res.status}`));
      }
    } catch {
      setErrorMsg('CEO_DECISION_BACKEND_UNREACHABLE');
    } finally {
      setRevisingId(null);
    }
  }

  async function handleSnoozeProposal(proposalId: string) {
    setBusyId(proposalId);
    try {
      const res = await fetch(`/api/ceo/operations/proposals/${encodeURIComponent(proposalId)}/snooze`, {
        method: 'POST',
        cache: 'no-store',
      });
      if (res.ok) {
        setFeedback(`Öneri kuyruktan ertelendi: ${proposalId}`);
        await loadDecisions();
        onResolved?.();
      }
    } catch {
      // ignore
    } finally {
      setBusyId(null);
    }
  }

  const showDecisions = queueFilter === 'ALL' || queueFilter === 'DECISIONS';
  const visibleExtras = unifiedExtras.filter(u => {
    if (queueFilter === 'ALL') return true;
    if (queueFilter === 'PROPOSALS') return u.source_type === 'ADVISOR_PROPOSAL';
    if (queueFilter === 'COMMS') return u.source_type === 'COMMS_DRAFT' || u.source_type === 'READINESS_GATE';
    return false;
  });

  return (
    <section className="panel" aria-label="Kararlar" data-testid="ceo-decision-box">
      <div className="bar">
        <div>
          <div className="eyebrow">AŞAMA 7 · BİRLEŞİK H01 ONAY KUYRUĞU</div>
          <h2>Kararlar &amp; H01 Onay Kuyruğu</h2>
          <p className="sub">
            Teslimat kabulleri, A3 kadro/yetki eskalasyonları, proaktif öneriler ve dış gönderimi kilitli iletişim
            taslakları tek kuyrukta toplanır. Her karar için H01 gerekçesi zorunludur.
          </p>
        </div>
        <span className="pill" data-testid="ceo-decision-pending-pill">
          Bekleyen Karar: {pendingCount} · Birleşik Kuyruk: {unifiedPendingCount || pendingCount}
        </span>
      </div>

      <div className="chips" style={{marginTop: '10px'}} role="group" aria-label="Birleşik kuyruk filtresi">
        <button type="button" aria-pressed={queueFilter === 'ALL'} onClick={() => setQueueFilter('ALL')}>
          Tümü ({items.length + unifiedExtras.length})
        </button>
        <button type="button" aria-pressed={queueFilter === 'DECISIONS'} onClick={() => setQueueFilter('DECISIONS')}>
          Teslimat &amp; A3 Kararları ({items.length})
        </button>
        <button
          type="button"
          aria-pressed={queueFilter === 'PROPOSALS'}
          onClick={() => setQueueFilter('PROPOSALS')}
        >
          Proaktif Öneriler ({unifiedExtras.filter(x => x.source_type === 'ADVISOR_PROPOSAL').length})
        </button>
        <button type="button" aria-pressed={queueFilter === 'COMMS'} onClick={() => setQueueFilter('COMMS')}>
          İletişim &amp; A4 Kapıları ({unifiedExtras.filter(x => x.source_type !== 'ADVISOR_PROPOSAL').length})
        </button>
      </div>

      {feedback && (
        <div className="notice" style={{borderLeft: '3px solid #10b981'}} data-testid="ceo-decision-feedback">
          {feedback}
        </div>
      )}
      {errorMsg && (
        <div className="notice" style={{borderLeft: '3px solid #ef4444'}} data-testid="ceo-decision-error">
          Karar reddedildi: <strong>{errorMsg}</strong>
        </div>
      )}

      <div className="ceo-decision-list">
        {showDecisions &&
          items.map(d => {
            const pending = d.status === 'PENDING_H01';
            return (
              <article
                key={d.decision_id}
                className={`ceo-decision-card ${pending ? 'is-pending' : 'is-resolved'}`}
                data-testid={`decision-card-${d.decision_id}`}
              >
                <div className="bar">
                  <div>
                    <h3>{d.title}</h3>
                    <small>
                      {d.autonomy_level ? `${d.autonomy_level} · ` : ''}
                      {d.category} · Risk: <strong>{d.risk_level}</strong> · Kaynak: {d.source_ref} · Rev {d.revision} ·
                      Kanıt: {d.evidence_digest.slice(0, 19)}…
                    </small>
                  </div>
                  <span className={`ceo-status-tag ${pending ? 'tag-amber' : 'tag-emerald'}`}>{d.status}</span>
                </div>
                <p style={{fontSize: '0.86rem', margin: '0.5rem 0'}}>{d.summary}</p>
                {d.category === 'A3_FACTORY_DELIVERABLE' && d.source_ref && (
                  <p style={{fontSize: '0.82rem', margin: '0 0 0.5rem 0'}}>
                    <a
                      href={`/api/ceo/factory/preview/${encodeURIComponent(d.source_ref)}/index.html`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      ▶ Fabrika Canlı Önizlemesini Aç ({d.source_ref})
                    </a>
                  </p>
                )}

                {pending ? (
                  <div className="ceo-decision-controls">
                    <select
                      aria-label={`${d.title} karar seçeneği`}
                      data-testid={`decision-option-${d.decision_id}`}
                      value={selectedOptions[d.decision_id] ?? d.options[0]?.id ?? ''}
                      onChange={e => setSelectedOptions(prev => ({...prev, [d.decision_id]: e.target.value}))}
                    >
                      {d.options.map(o => (
                        <option key={o.id} value={o.id}>
                          {o.label}
                        </option>
                      ))}
                    </select>
                    <input
                      type="text"
                      aria-label={`${d.title} H01 karar gerekçesi`}
                      data-testid={`decision-rationale-${d.decision_id}`}
                      placeholder="H01 karar gerekçesini yazın..."
                      value={rationales[d.decision_id] ?? ''}
                      onChange={e => setRationales(prev => ({...prev, [d.decision_id]: e.target.value}))}
                      className="ceo-input"
                    />
                    {(selectedOptions[d.decision_id] ?? d.options[0]?.id) === 'REQUEST_REVISION' && d.directive_id && (
                      <label style={{fontSize: '0.78rem', display: 'inline-flex', alignItems: 'center', gap: '0.35rem'}}>
                        <input
                          type="checkbox"
                          data-testid={`decision-auto-revise-${d.decision_id}`}
                          checked={autoReviseOnSave}
                          onChange={e => setAutoReviseOnSave(e.target.checked)}
                        />
                        Kaydederken revizyon turunu hemen başlat
                      </label>
                    )}
                    <button
                      type="button"
                      className="btn-accent"
                      data-testid={`decision-resolve-btn-${d.decision_id}`}
                      disabled={busyId === d.decision_id}
                      onClick={() => void handleResolve(d)}
                    >
                      {busyId === d.decision_id ? 'Kaydediliyor...' : 'Kararı Kaydet'}
                    </button>
                  </div>
                ) : (
                  <div className="ceo-resolved-meta" data-testid={`decision-resolved-${d.decision_id}`}>
                    Seçim: <strong>{d.chosen_option}</strong> · Onaylayan: <strong>{d.resolved_by}</strong> · Gerekçe:{' '}
                    {d.rationale}
                    {Array.isArray(d.hired_agent_ids) && d.hired_agent_ids.length > 0 && (
                      <span> · Atanan Ajanlar: <strong>{d.hired_agent_ids.join(', ')}</strong></span>
                    )}
                    {d.chosen_option === 'REQUEST_REVISION' && d.directive_id && (
                      <button
                        type="button"
                        style={{marginLeft: '0.6rem'}}
                        data-testid={`decision-trigger-revise-${d.decision_id}`}
                        disabled={revisingId === d.decision_id}
                        onClick={() => void handleTriggerRevision(d)}
                      >
                        {revisingId === d.decision_id ? 'Revizyon çalıştırılıyor...' : 'Revizyon Turunu Başlat'}
                      </button>
                    )}
                  </div>
                )}
              </article>
            );
          })}

        {visibleExtras.map(u => (
          <article
            key={u.queue_id}
            className={`ceo-decision-card ${u.is_pending ? 'is-pending' : 'is-resolved'}`}
            data-testid={`unified-queue-card-${u.item_id}`}
          >
            <div className="bar">
              <div>
                <h3>{u.title}</h3>
                <small>
                  {u.autonomy_level} · {u.source_type} · Kategori: {u.category} · Öncelik: <strong>{u.priority}</strong>
                </small>
              </div>
              <span className={`ceo-status-tag ${u.is_pending ? 'tag-amber' : 'tag-slate'}`}>{u.status}</span>
            </div>
            <p style={{fontSize: '0.85rem', margin: '0.5rem 0'}}>{u.summary}</p>
            {u.source_type === 'ADVISOR_PROPOSAL' && (
              <div className="chips">
                <button
                  type="button"
                  disabled={busyId === u.item_id}
                  onClick={() => void handleSnoozeProposal(u.item_id)}
                >
                  {busyId === u.item_id ? 'İşleniyor...' : 'Öneriyi Ertele'}
                </button>
              </div>
            )}
            {u.source_type === 'COMMS_DRAFT' && (
              <small>Dış gönderim (outbound_send_allowed=false) kilitlidir; taslak salt-okunur H01 incelemesindedir.</small>
            )}
          </article>
        ))}

        {(!showDecisions || items.length === 0) && visibleExtras.length === 0 && (
          <div className="empty">Bu filtrede bekleyen H01 kararı bulunmuyor.</div>
        )}
      </div>
    </section>
  );
}
