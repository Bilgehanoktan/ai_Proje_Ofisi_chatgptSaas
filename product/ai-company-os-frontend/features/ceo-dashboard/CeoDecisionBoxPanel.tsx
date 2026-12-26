"use client";
import {useCallback, useEffect, useState} from 'react';

type DecisionOption = {id: string; label: string};

type DecisionItem = {
  decision_id: string;
  title: string;
  category: string;
  risk_level: string;
  status: string;
  revision: number;
  source_ref: string;
  directive_id?: string;
  artifact_id?: string;
  summary: string;
  options: DecisionOption[];
  evidence_digest: string;
  resolved_by: string | null;
  chosen_option: string | null;
  rationale: string | null;
  spend_impact_usd: number;
};

/** CEO-03 Executive Decision Box: explicit H01 sign-off, UAT31 stale-revision guard, zero silent auto-sign. */
export default function CeoDecisionBoxPanel({
  refreshSignal = 0,
  onResolved,
}: {
  refreshSignal?: number;
  onResolved?: () => void;
}) {
  const [items, setItems] = useState<DecisionItem[]>([]);
  const [pendingCount, setPendingCount] = useState(0);
  const [selectedOptions, setSelectedOptions] = useState<Record<string, string>>({});
  const [rationales, setRationales] = useState<Record<string, string>>({});
  const [autoReviseOnSave, setAutoReviseOnSave] = useState<boolean>(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [revisingId, setRevisingId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadDecisions = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/decisions', {method: 'GET', cache: 'no-store'});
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
          ceo_principal_id: 'human-ceo-h01',
          rationale,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200) {
        let msg = `Karar kaydedildi: ${item.decision_id} (${chosen}) · revizyon ${item.revision + 1}`;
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

  return (
    <section className="panel" aria-label="CEO-03 Karar Kutusu" data-testid="ceo-decision-box">
      <div className="bar">
        <div>
          <h2>CEO-03 Karar Kutusu</h2>
          <p className="sub">
            Yalnızca H01 insan onayı gerektiren kritik kararlar burada toplanır. Otomatik imza kapalıdır; her karar gerekçe ve revizyon kilidiyle kaydedilir.
          </p>
        </div>
        <span className="pill" data-testid="ceo-decision-pending-pill">
          Bekleyen: {pendingCount} · Toplam: {items.length}
        </span>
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
        {items.map(d => {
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
                    {d.category} · Risk: <strong>{d.risk_level}</strong> · Kaynak: {d.source_ref} · Rev {d.revision} ·
                    Kanıt: {d.evidence_digest.slice(0, 19)}…
                  </small>
                </div>
                <span className={`ceo-status-tag ${pending ? 'tag-amber' : 'tag-emerald'}`}>{d.status}</span>
              </div>
              <p style={{fontSize: '0.86rem', margin: '0.5rem 0'}}>{d.summary}</p>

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
        {items.length === 0 && <div className="empty">Bekleyen CEO kararı bulunmuyor.</div>}
      </div>
    </section>
  );
}
