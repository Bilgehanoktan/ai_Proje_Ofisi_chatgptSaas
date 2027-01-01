"use client";

import {useCallback, useEffect, useState} from 'react';
import type {Routing} from './TeamCoordination';

export type FactoryRun = {
  run_id: string;
  goal: string;
  project_mode: string;
  worktype_id: string;
  status: string;
  preview_url: string | null;
  departments_count: number;
  agents_count: number;
  files: string[];
  manifest?: {digest?: string; file_count?: number; total_bytes?: number};
  unified_diff?: string;
  verification_report?: {passed?: boolean; total_checks?: number; passed_checks?: number; failed_checks?: number};
  security_report?: {verdict?: string; reviewer_id?: string; findings?: Array<{code: string; path: string; detail: string}>};
  rollback_plan?: {strategy?: string; apply_target_dir?: string; schema_impact?: string};
  decision_id?: string;
  external_publish_requested?: boolean;
};

const statusLabels: Record<string, string> = {
  PENDING_H01: 'H01 Onayı Bekliyor',
  HOLD_SECURITY_OR_TEST: 'Güvenlik / Test Engeli (HOLD)',
  APPLIED: 'Uygulandı',
  ROLLED_BACK: 'Geri Alındı (Rollback)',
  REJECTED: 'Reddedildi',
  REVISION_REQUIRED: 'Revizyon İstendi',
};

export function FactoryDeliveryCard({
  run,
  busy,
  rationale,
  onRationaleChange,
  onAction,
}: {
  run: FactoryRun;
  busy: boolean;
  rationale: string;
  onRationaleChange: (value: string) => void;
  onAction: (action: 'apply' | 'rollback' | 'reject' | 'revise', runId: string) => void;
}) {
  const [showPreview, setShowPreview] = useState(false);
  const ver = run.verification_report ?? {};
  const sec = run.security_report ?? {};
  const gateOk = sec.verdict === 'PASS' && ver.passed === true;

  return (
    <article
      data-testid={`factory-run-${run.run_id}`}
      style={{border: '1px solid rgba(148,163,184,0.35)', borderRadius: 10, padding: 14, display: 'grid', gap: 10}}
    >
      <div style={{display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8}}>
        <div>
          <strong>AI CEO Proje Teslimi</strong> · <span>{run.goal}</span>
        </div>
        <span>{statusLabels[run.status] ?? run.status}</span>
      </div>

      <div style={{display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 8, fontSize: 13}}>
        <div>Departman: <strong>{run.departments_count}</strong></div>
        <div>Görevlendirilen ajan: <strong>{run.agents_count}</strong></div>
        <div>Üretilen dosya: <strong>{run.files.length}</strong></div>
        <div>Test sonucu: <strong>{ver.passed_checks ?? 0} / {ver.total_checks ?? 0}</strong></div>
        <div>Security: <strong>{sec.verdict ?? 'HOLD'}</strong></div>
        <div>İnternet yayını: <strong>{run.external_publish_requested ? 'ONAY BEKLİYOR' : 'YALNIZCA YEREL'}</strong></div>
      </div>

      <div style={{display: 'flex', flexWrap: 'wrap', gap: 8}}>
        {run.preview_url && (
          <button type="button" data-testid={`factory-preview-btn-${run.run_id}`} onClick={() => setShowPreview(v => !v)}>
            {showPreview ? 'Önizlemeyi Gizle' : '▶ Canlı Önizleme'}
          </button>
        )}
        {run.preview_url && (
          <a href={run.preview_url} target="_blank" rel="noreferrer" style={{alignSelf: 'center', fontSize: 13}}>
            Yeni Sekmede Aç
          </a>
        )}
      </div>

      {showPreview && run.preview_url && (
        <iframe
          title={`Canlı önizleme — ${run.run_id}`}
          src={run.preview_url}
          sandbox="allow-scripts"
          style={{width: '100%', height: 340, border: '1px solid rgba(148,163,184,0.35)', borderRadius: 8, background: '#020617'}}
        />
      )}

      <details>
        <summary>Kod Değişiklikleri ve Dosya Listesi ({run.files.length})</summary>
        <ul>
          {run.files.map(f => <li key={f}><code>{f}</code></li>)}
        </ul>
        {run.unified_diff ? <pre style={{maxHeight: 220, overflow: 'auto', fontSize: 12}}>{run.unified_diff}</pre> : null}
      </details>

      <details>
        <summary>Test, Security ve Geri Alma Planı</summary>
        <p style={{fontSize: 13}}>
          Geri alma stratejisi: <code>{run.rollback_plan?.strategy ?? 'ATOMIC_FILE_BACKUP_AND_RESTORE'}</code> ·
          Hedef: <code>{run.rollback_plan?.apply_target_dir ?? '-'}</code> ·
          Şema etkisi: <code>{run.rollback_plan?.schema_impact ?? 'NONE'}</code>
        </p>
        {Array.isArray(sec.findings) && sec.findings.length > 0 && (
          <ul role="alert">
            {sec.findings.map((f, idx) => <li key={idx}>{f.code} · {f.path}: {f.detail}</li>)}
          </ul>
        )}
      </details>

      {(run.status === 'PENDING_H01' || run.status === 'APPLIED' || run.status === 'HOLD_SECURITY_OR_TEST') && (
        <div style={{display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center'}}>
          <input
            type="text"
            aria-label="H01 fabrika karar gerekçesi"
            placeholder="H01 karar gerekçesi (en az 3 karakter)"
            value={rationale}
            disabled={busy}
            onChange={e => onRationaleChange(e.target.value)}
            style={{flex: '1 1 220px'}}
          />
          {run.status === 'PENDING_H01' && gateOk && (
            <button type="button" data-testid={`factory-apply-${run.run_id}`} disabled={busy} onClick={() => onAction('apply', run.run_id)}>
              Onayla ve Uygula
            </button>
          )}
          {run.status === 'APPLIED' && (
            <button type="button" data-testid={`factory-rollback-${run.run_id}`} disabled={busy} onClick={() => onAction('rollback', run.run_id)}>
              Geri Al (Rollback)
            </button>
          )}
          {(run.status === 'PENDING_H01' || run.status === 'HOLD_SECURITY_OR_TEST') && (
            <>
              <button type="button" disabled={busy} onClick={() => onAction('revise', run.run_id)}>Revizyon İste</button>
              <button type="button" disabled={busy} onClick={() => onAction('reject', run.run_id)}>Reddet</button>
            </>
          )}
        </div>
      )}
    </article>
  );
}

export default function FactoryStudioPanel({
  goal,
  routing,
  disabled,
  onFactoryChanged,
}: {
  goal: string;
  routing: Routing;
  disabled: boolean;
  onFactoryChanged?: () => void;
}) {
  const [runs, setRuns] = useState<FactoryRun[]>([]);
  const [mode, setMode] = useState<'auto' | 'ollama' | 'mock'>('auto');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [rationales, setRationales] = useState<Record<string, string>>({});

  const loadRuns = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/factory/runs', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as {runs?: FactoryRun[]};
        if (Array.isArray(data.runs)) setRuns(data.runs);
      }
    } catch {
      // fail-closed silent
    }
  }, []);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns]);

  async function createRun() {
    if (busy || disabled || goal.trim().length < 3) return;
    setBusy(true);
    setMessage('');
    try {
      const res = await fetch('/api/ceo/factory/runs', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({goal: goal.trim(), routing, mode}),
      });
      const data = (await res.json()) as {run?: FactoryRun; reason?: string};
      if (res.status === 201 && data.run) {
        setMessage(`Fabrika teslimi hazır: ${data.run.run_id} (${data.run.files.length} dosya)`);
        await loadRuns();
        onFactoryChanged?.();
      } else {
        setMessage(String(data.reason ?? `HTTP ${res.status}`));
      }
    } catch {
      setMessage('Fabrika servisine ulaşılamadı.');
    } finally {
      setBusy(false);
    }
  }

  async function handleAction(action: 'apply' | 'rollback' | 'reject' | 'revise', runId: string) {
    const rationale = (rationales[runId] ?? '').trim();
    if (rationale.length < 3) {
      setMessage('İşlem için en az 3 karakterlik H01 gerekçesi girin.');
      return;
    }
    setBusy(true);
    setMessage('');
    const endpoint = action === 'revise' ? 'reject' : action;
    const payload = action === 'revise' ? {rationale, request_revision: true} : {rationale};
    try {
      const res = await fetch(`/api/ceo/factory/runs/${encodeURIComponent(runId)}/${endpoint}`, {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify(payload),
      });
      const data = (await res.json()) as {run?: FactoryRun; reason?: string};
      if (res.status === 200 && data.run) {
        setMessage(`Fabrika durumu güncellendi: ${data.run.status}`);
        await loadRuns();
        onFactoryChanged?.();
      } else {
        setMessage(String(data.reason ?? `HTTP ${res.status}`));
      }
    } catch {
      setMessage('Fabrika işlemi tamamlanamadı.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      aria-label="İzole Yazılım ve Proje Fabrikası"
      data-testid="factory-studio-panel"
      style={{display: 'grid', gap: 12, marginTop: 14, padding: 14, borderRadius: 10, border: '1px solid rgba(148,163,184,0.3)'}}
    >
      <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8}}>
        <div>
          <h3 style={{margin: 0}}>İzole Yazılım ve Proje Fabrikası</h3>
          <small>Çıktılar izole sandbox içinde test edilir; canlı önizleme, diff ve güvenlik taraması sonrası H01 onayıyla uygulanır.</small>
        </div>
        <div style={{display: 'flex', gap: 8, alignItems: 'center'}}>
          <select aria-label="Fabrika model modu" value={mode} disabled={busy} onChange={e => setMode(e.target.value as 'auto' | 'ollama' | 'mock')}>
            <option value="auto">Yerel 3B/7B (Otomatik)</option>
            <option value="ollama">Ollama (Canlı)</option>
            <option value="mock">Sentetik Doğrulama</option>
          </select>
          <button type="button" data-testid="factory-create-run" disabled={busy || disabled || goal.trim().length < 3} onClick={() => void createRun()}>
            {busy ? 'Üretiliyor…' : 'İzole Projeyi Üret'}
          </button>
        </div>
      </div>

      {message && <p role="status" style={{margin: 0}}>{message}</p>}

      {runs.map(run => (
        <FactoryDeliveryCard
          key={run.run_id}
          run={run}
          busy={busy}
          rationale={rationales[run.run_id] ?? ''}
          onRationaleChange={v => setRationales(prev => ({...prev, [run.run_id]: v}))}
          onAction={(a, id) => void handleAction(a, id)}
        />
      ))}
    </section>
  );
}
