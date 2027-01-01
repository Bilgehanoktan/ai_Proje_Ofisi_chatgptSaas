"use client";
import {useEffect, useMemo, useState} from 'react';
import FormattedReport from './FormattedReport';
import {CoordinationTrail, type CoordinationPlan} from './TeamCoordination';
import styles from './AgentTaskFlowViewer.module.css';

export type TaskFlowStage = {
  wave: number;
  task_id: string;
  run_id: string;
  agent_instance_id: string;
  display_name: string;
  role: string;
  department_id: string;
  floor_id: string;
  room_id: string;
  station_id: string;
  provider: string;
  model_name: string;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  is_mock: boolean;
  is_real_local_model: boolean;
  output_text: string;
};

export type TaskFlowWave = {
  wave: number;
  parallel_tasks: number;
  task_ids: string[];
  floors_involved: string[];
};

export type TaskFlowHandoff = {
  wave: number;
  from_task_id: string;
  to_task_id: string;
  from_agent_id: string;
  to_agent_id: string;
  from_floor_id: string;
  to_floor_id: string;
  routable: boolean;
  step_count: number;
};

export type DirectiveAttachmentMeta = {
  filename: string;
  extension: string;
  byte_size: number;
  content_sha256: string;
  read_only: boolean;
};

export type CriticIssue = {
  code: string;
  severity: string;
  stage_id: string;
  message_tr: string;
};

export type CriticReport = {
  verdict: string;
  quality_score: number;
  stages_reviewed: number;
  issues: CriticIssue[];
  auto_correction_applied: boolean;
  revised_summary_note?: string;
};

export type DirectiveFlowRecord = {
  ai_ceo_plan?: CoordinationPlan | null;
  directive_id: string;
  status?: string;
  directive: string;
  priority: string;
  blueprint?: string;
  workitem_id: string;
  decision_id: string;
  revision_number?: number;
  revision_of_directive_id?: string | null;
  revision_note?: string | null;
  attachments?: DirectiveAttachmentMeta[];
  critic_report?: CriticReport;
  floors_touched: string[];
  cross_floor_handoff_count: number;
  wave_count: number;
  waves?: TaskFlowWave[];
  stages?: TaskFlowStage[];
  portal_handoffs?: TaskFlowHandoff[];
  total_tokens: number;
  all_real_local_model: boolean;
  any_mock_used: boolean;
  qa_verdict: {verdict: string; iv_verified: boolean; human_approval_required: boolean};
  final_report: string;
};

const BLUEPRINT_LABELS: Record<string, string> = {
  multi_floor_company: 'Çok Katlı Şirket (3 Kat)',
  core_4: 'Çekirdek Kat (Kat 0)',
  dynamic_delegation: 'Akıllı Dinamik Delegasyon',
};

function formatFloor(floorId: string): string {
  const m = /^floor-(\d+)$/.exec(floorId);
  return m ? `Kat ${m[1]}` : floorId;
}

export default function AgentTaskFlowViewer({
  activeRecord,
  history,
  revising,
  onSelectRecord,
  onRevise,
}: {
  activeRecord: DirectiveFlowRecord | null;
  history: DirectiveFlowRecord[];
  revising: boolean;
  onSelectRecord: (rec: DirectiveFlowRecord) => void;
  onRevise: (directiveId: string, revisionNote: string) => Promise<void>;
}) {
  const [revisionNote, setRevisionNote] = useState('');
  const [exportingFmt, setExportingFmt] = useState<string | null>(null);
  const [exportMsg, setExportMsg] = useState<string | null>(null);
  const [streamEvents, setStreamEvents] = useState<Array<{seq: number; event_type: string}>>([]);
  const [streamUpdatedAt, setStreamUpdatedAt] = useState<string>('');
  const [streamRefreshing, setStreamRefreshing] = useState(false);

  const loadSseSnapshot = async () => {
    if (!activeRecord?.directive_id) return;
    setStreamRefreshing(true);
    try {
      const res = await fetch('/api/ceo/directives/stream?once=true&after_seq=0', {
        method: 'GET',
        cache: 'no-store',
      });
      if (!res.ok) return;
      const raw = await res.text();
      const parsed: Array<{seq: number; event_type: string}> = [];
      for (const line of raw.split('\n')) {
        if (line.startsWith('data:')) {
          try {
            const obj = JSON.parse(line.slice(5).trim()) as {seq?: number; event_type?: string};
            if (obj.event_type) parsed.push({seq: Number(obj.seq ?? 0), event_type: obj.event_type});
          } catch {
            // ignore malformed SSE line
          }
        }
      }
      setStreamEvents(parsed.slice(-6));
      setStreamUpdatedAt(new Date().toLocaleTimeString('tr-TR'));
    } catch {
      // non-blocking SSE snapshot
    } finally {
      setStreamRefreshing(false);
    }
  };

  useEffect(() => {
    if (!activeRecord?.directive_id) return;
    let cancelled = false;
    async function fetchSseSnapshot() {
      try {
        const res = await fetch('/api/ceo/directives/stream?once=true&after_seq=0', {
          method: 'GET',
          cache: 'no-store',
        });
        if (!res.ok) return;
        const raw = await res.text();
        const parsed: Array<{seq: number; event_type: string}> = [];
        for (const line of raw.split('\n')) {
          if (line.startsWith('data:')) {
            try {
              const obj = JSON.parse(line.slice(5).trim()) as {seq?: number; event_type?: string};
              if (obj.event_type) parsed.push({seq: Number(obj.seq ?? 0), event_type: obj.event_type});
            } catch {
              // ignore malformed SSE line
            }
          }
        }
        if (!cancelled) {
          setStreamEvents(parsed.slice(-6));
          setStreamUpdatedAt(new Date().toLocaleTimeString('tr-TR'));
        }
      } catch {
        // non-blocking SSE snapshot
      }
    }
    void fetchSseSnapshot();
    return () => {
      cancelled = true;
    };
  }, [activeRecord?.directive_id]);

  const stagesByWave = useMemo(() => {
    if (!activeRecord?.stages?.length) return [] as Array<{wave: number; stages: TaskFlowStage[]}>;
    const map = new Map<number, TaskFlowStage[]>();
    for (const st of activeRecord.stages) {
      const list = map.get(st.wave) ?? [];
      list.push(st);
      map.set(st.wave, list);
    }
    return Array.from(map.entries())
      .sort((a, b) => a[0] - b[0])
      .map(([wave, stages]) => ({wave, stages}));
  }, [activeRecord]);

  if (!activeRecord) return null;

  const blueprintLabel = BLUEPRINT_LABELS[activeRecord.blueprint ?? ''] ?? activeRecord.blueprint ?? 'Çok Katlı Akış';
  const revNo = activeRecord.revision_number ?? 1;

  async function submitRevision() {
    if (!activeRecord || revisionNote.trim().length < 3) return;
    const note = revisionNote.trim();
    await onRevise(activeRecord.directive_id, note);
    setRevisionNote('');
  }

  async function handleExport(fmt: 'md' | 'csv' | 'html') {
    if (!activeRecord) return;
    setExportingFmt(fmt);
    setExportMsg(null);
    try {
      const url = `/api/ceo/operations/artifacts/export?directive_id=${encodeURIComponent(activeRecord.directive_id)}&format=${fmt}`;
      const res = await fetch(url, {method: 'GET', cache: 'no-store'});
      const data = (await res.json()) as {filename?: string; media_type?: string; content?: string; reason?: string};
      if (res.status !== 200 || !data.content) {
        setExportMsg(`Dışa aktarma hatası: ${data.reason ?? res.status}`);
        return;
      }
      if (fmt === 'html') {
        const w = window.open('', '_blank', 'noopener,noreferrer');
        if (w) {
          w.document.open();
          w.document.write(data.content);
          w.document.close();
        }
        setExportMsg('Yazdırılabilir PDF/HTML penceresi açıldı.');
      } else {
        const blob = new Blob([data.content], {type: data.media_type ?? 'text/plain;charset=utf-8'});
        const href = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = href;
        a.download = data.filename ?? `rapor.${fmt}`;
        a.click();
        URL.revokeObjectURL(href);
        setExportMsg(`${a.download} indirildi.`);
      }
    } catch {
      setExportMsg('Dışa aktarma servisine ulaşılamadı.');
    } finally {
      setExportingFmt(null);
    }
  }

  return (
    <div className={styles.flowWrap} data-testid="agent-task-flow-viewer">
      {history.length > 0 && (
        <div className={styles.historyBar} aria-label="Son direktif akışları" data-testid="directive-history-bar">
          <strong>Görev geçmişi</strong>
          {history.map(item => {
            const isCurrent = item.directive_id === activeRecord.directive_id;
            const rNum = item.revision_number ?? 1;
            return (
              <button
                key={item.directive_id}
                aria-pressed={isCurrent}
                title={item.directive}
                type="button"
                className={`${styles.historyBtn} ${isCurrent ? styles.historyBtnActive : ''}`}
                onClick={() => onSelectRecord(item)}
              >
                {rNum > 1 ? `Rev #${rNum} · ` : ''}
                {item.directive.slice(0, 34)}
                {item.directive.length > 34 ? '…' : ''}
              </button>
            );
          })}
        </div>
      )}

      <p data-testid="directive-title">{activeRecord.directive}</p>
      <div className={styles.flowHeader}>
        <h3 className={styles.flowTitle}>
          Görev Akışı ({activeRecord.workitem_id}) · {blueprintLabel}
        </h3>
        <div className={styles.flowMeta}>
          {revNo > 1 && <span className={`${styles.badge} ${styles.badgeRev}`}>Revizyon #{revNo}</span>}
          {activeRecord.status === 'REVISION_REQUIRED' && <span className={styles.badgeRev}>H01 revizyonu gerekiyor</span>}
          {activeRecord.status === 'COMPLETED' && <span className={styles.badge}>Tamamlandı</span>}
          <span className={styles.badge}>{activeRecord.wave_count} dalga</span>
          <span className={styles.badge}>{activeRecord.floors_touched.length} kat</span>
          <span className={styles.badge}>{activeRecord.cross_floor_handoff_count} portal geçişi</span>
          <span className={`${styles.badge} ${activeRecord.qa_verdict.verdict === 'PASS' ? styles.badgePass : ''}`}>
            QA: {activeRecord.qa_verdict.verdict} · H01 Onayı (IV N/A)
          </span>
        </div>
      </div>

      <CoordinationTrail plan={activeRecord.ai_ceo_plan} stages={activeRecord.stages} />
      {activeRecord.revision_note && (
        <p style={{fontSize: '0.78rem', margin: '0 0 0.6rem', opacity: 0.86}}>
          <strong>H01 Revizyon Notu:</strong> {activeRecord.revision_note}
        </p>
      )}

      {activeRecord.attachments && activeRecord.attachments.length > 0 && (
        <div className={styles.handoffStrip} data-testid="task-flow-attachments">
          <strong>Ekli salt-okunur belgeler:</strong>
          {activeRecord.attachments.map(att => (
            <span key={att.content_sha256} className={styles.handoffChip}>
              📄 {att.filename} ({Math.max(1, Math.round(att.byte_size / 1024))} KB · Salt Okunur)
            </span>
          ))}
        </div>
      )}

      {stagesByWave.length > 0 && (
        <div className={styles.wavesGrid} data-testid="task-flow-waves-grid">
          {stagesByWave.map(group => (
            <div key={group.wave} className={styles.waveCol}>
              <div className={styles.waveHead}>
                <span>Dalga {group.wave}</span>
                <span>{group.stages.length > 1 ? `${group.stages.length} ajan paralel` : '1 ajan'}</span>
              </div>
              <div className={styles.stageList}>
                {group.stages.map(st => (
                  <article key={st.run_id} className={styles.stageCard}>
                    <div className={styles.stageTop}>
                      <div>
                        <div className={styles.stageName}>{st.display_name}</div>
                        <div className={styles.stageSub}>
                          {formatFloor(st.floor_id)} · {st.role} · {st.is_real_local_model ? 'Ollama' : 'Mock'}
                        </div>
                      </div>
                      <div className={styles.stageStats}>
                        {st.input_tokens + st.output_tokens} tok · {st.latency_ms} ms
                      </div>
                    </div>
                    <details className={styles.stageDetails}>
                      <summary>Aşama çıktısını incele</summary>
                      <div className={styles.stageOutput}>{st.output_text}</div>
                    </details>
                  </article>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {activeRecord.portal_handoffs && activeRecord.portal_handoffs.length > 0 && (
        <div className={styles.handoffStrip} data-testid="task-flow-portal-handoffs">
          <strong>Katlar arası devir:</strong>
          {activeRecord.portal_handoffs.map((h, i) => (
            <span key={`${h.from_task_id}-${h.to_task_id}-${i}`} className={styles.handoffChip}>
              {formatFloor(h.from_floor_id)} → {formatFloor(h.to_floor_id)} ({h.step_count} adım)
            </span>
          ))}
        </div>
      )}

      {activeRecord.critic_report && (
        <div className={styles.handoffStrip} data-testid="task-flow-critic-report">
          <strong>Eleştirmen (Critic) Çapraz Kontrol:</strong>
          <span
            className={`${styles.badge} ${
              activeRecord.critic_report.verdict === 'PASS' ? styles.badgePass : styles.badgeRev
            }`}
          >
            Skor: {activeRecord.critic_report.quality_score}/100 · {activeRecord.critic_report.verdict}
          </span>
          {activeRecord.critic_report.issues.slice(0, 3).map((iss, idx) => (
            <span key={`${iss.code}-${idx}`} className={styles.handoffChip}>
              [{iss.severity}] {iss.message_tr}
            </span>
          ))}
        </div>
      )}

      {streamEvents.length > 0 && (
        <div className={styles.handoffStrip} data-testid="live-wave-stream-bar">
          <strong>Olay Anlık Kopyası (SSE):</strong>
          {streamEvents.map((ev, idx) => (
            <span key={`${ev.seq}-${ev.event_type}-${idx}`} className={styles.handoffChip}>
              #{ev.seq} {ev.event_type}
            </span>
          ))}
          {streamUpdatedAt && <small style={{opacity: 0.8}}>Okuma: {streamUpdatedAt}</small>}
          <button type="button" disabled={streamRefreshing} onClick={() => void loadSseSnapshot()}>
            {streamRefreshing ? 'Yenileniyor…' : 'Akışı Yenile'}
          </button>
        </div>
      )}

      <h3>Görev raporu</h3>
      <FormattedReport text={activeRecord.final_report} testId="directive-final-report" />

      <div className={styles.handoffStrip} data-testid="task-flow-export-bar" style={{marginTop: '0.5rem'}}>
        <strong>Raporu Dışa Aktar:</strong>
        <button
          type="button"
          data-testid="export-md-btn"
          disabled={exportingFmt !== null}
          onClick={() => void handleExport('md')}
        >
          {exportingFmt === 'md' ? 'Hazırlanıyor...' : 'Markdown (.md)'}
        </button>
        <button
          type="button"
          data-testid="export-csv-btn"
          disabled={exportingFmt !== null}
          onClick={() => void handleExport('csv')}
        >
          {exportingFmt === 'csv' ? 'Hazırlanıyor...' : 'CSV (.csv)'}
        </button>
        <button
          type="button"
          data-testid="export-pdf-btn"
          disabled={exportingFmt !== null}
          onClick={() => void handleExport('html')}
        >
          {exportingFmt === 'html' ? 'Açılıyor...' : 'PDF / Yazdır'}
        </button>
        {exportMsg && <small style={{opacity: 0.85}}>{exportMsg}</small>}
      </div>

      <div style={{marginTop: '0.5rem', fontSize: '0.76rem', opacity: 0.8}}>
        Karar ID: {activeRecord.decision_id} · Toplam: {activeRecord.total_tokens} token · Yerel AI:{' '}
        {activeRecord.all_real_local_model ? 'Evet (Ollama)' : 'Mock'} · Harcama: $0.00
      </div>

      <div className={styles.reviseBox} data-testid="task-flow-revise-box">
        <input
          type="text"
          className={styles.reviseInput}
          data-testid="task-flow-revise-input"
          value={revisionNote}
          onChange={e => setRevisionNote(e.target.value)}
          placeholder="H01 revizyon notu yazın (örn: Maliyet kırılımını TL bazında detaylandır)..."
        />
        <button
          type="button"
          data-testid="task-flow-revise-button"
          disabled={revising || revisionNote.trim().length < 3}
          onClick={() => void submitRevision()}
        >
          {revising ? 'Revizyon çalıştırılıyor...' : 'Revizyon Turunu Başlat'}
        </button>
      </div>
    </div>
  );
}
