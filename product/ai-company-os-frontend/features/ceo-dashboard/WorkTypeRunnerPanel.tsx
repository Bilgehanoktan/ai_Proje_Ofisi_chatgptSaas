"use client";
import {useCallback, useEffect, useState} from 'react';
import {directiveError, dispatchOptions, type DispatchLimits} from './dispatchOptions';

type WorkTypeId = 'research_analysis' | 'excel_table_w1' | 'obligation_deadline';

type WorkTypeSpec = {
  id: WorkTypeId;
  title: string;
  priority: 'STRATEGIC' | 'OPERATIONAL' | 'URGENT';
  departmentHint: string;
  gateLabel: string;
  defaultPrompt: string;
};

type PlaybookSummary = {
  playbook_id: string;
  title: string;
  department_slug: string;
  description: string;
  steps?: {step_id: string; title: string; kind: string}[];
  auto_execute: boolean;
  h01_approval_required: boolean;
};

const WORKTYPE_SPECS: readonly WorkTypeSpec[] = [
  {
    id: 'research_analysis',
    title: 'Araştırma & Belge Analizi',
    priority: 'STRATEGIC',
    departmentHint: 'Araştırma & Strateji',
    gateLabel: 'QA + Teknik Kanıt → H01 Onayı',
    defaultPrompt:
      'Kurumsal belge ve pazar verilerini kaynaklı şekilde karşılaştır; yönetici özeti, risk tablosu ve H01 karar önerisi üret.',
  },
  {
    id: 'excel_table_w1',
    title: 'Excel & Tablo İşlemleri (W1)',
    priority: 'OPERATIONAL',
    departmentHint: 'Finans & Veri Analizi',
    gateLabel: 'Staging + Formül Doğrulama → H01 Onayı',
    defaultPrompt:
      'Bütçe, maliyet ve departman KPI tablolarını staging alanında doğrula; sapma analizini ve formül kontrollerini H01 onayına hazırla.',
  },
  {
    id: 'obligation_deadline',
    title: 'Yükümlülük ve Termin Takibi',
    priority: 'URGENT',
    departmentHint: 'Hukuk, Uyum & Operasyon',
    gateLabel: 'Termin Risk Taraması → H01 Onayı',
    defaultPrompt:
      'Yaklaşan sözleşme yükümlülüklerini, teslim tarihlerini ve kritik uyum aksiyonlarını öncelik sırasına koyarak H01 uyarı raporu hazırla.',
  },
];

export default function WorkTypeRunnerPanel({
  onNavigate,
  onDataChanged,
}: {
  onNavigate?: (view: string) => void;
  onDataChanged?: () => void;
}) {
  const [selectedId, setSelectedId] = useState<WorkTypeId>('research_analysis');
  const [brief, setBrief] = useState<string>(WORKTYPE_SPECS[0].defaultPrompt);
  const [mode, setMode] = useState<'ollama' | 'mock'>('ollama');
  const [limits, setLimits] = useState<DispatchLimits | undefined>(undefined);
  const [authorized, setAuthorized] = useState(false);
  const [playbooks, setPlaybooks] = useState<PlaybookSummary[]>([]);
  const [running, setRunning] = useState(false);
  const [playbookRunningId, setPlaybookRunningId] = useState<string | null>(null);
  const [resultMsg, setResultMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const selected = WORKTYPE_SPECS.find(item => item.id === selectedId) ?? WORKTYPE_SPECS[0];
  const {defaultQuota, defaultDepth, quotas, depths} = dispatchOptions(limits);
  const noCapacity = limits !== undefined && (!quotas.length || !depths.length);

  const loadContext = useCallback(async () => {
    try {
      const [summaryRes, pbRes] = await Promise.all([
        fetch('/api/ceo/summary', {method: 'GET', cache: 'no-store'}),
        fetch('/api/ceo/operations/playbooks', {method: 'GET', cache: 'no-store'}),
      ]);
      if (summaryRes.status === 200) {
        const data = (await summaryRes.json()) as {dispatch_limits?: DispatchLimits};
        setLimits(data.dispatch_limits);
        setAuthorized(true);
      } else {
        setAuthorized(false);
        setLimits(undefined);
      }
      if (pbRes.status === 200) {
        const pbData = (await pbRes.json()) as {playbooks?: PlaybookSummary[]};
        setPlaybooks(Array.isArray(pbData.playbooks) ? pbData.playbooks : []);
      } else {
        setPlaybooks([]);
      }
    } catch {
      setAuthorized(false);
      setPlaybooks([]);
    }
  }, []);

  useEffect(() => {
    void loadContext();
    const onAuth = () => void loadContext();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadContext]);

  function selectWorkType(spec: WorkTypeSpec) {
    setSelectedId(spec.id);
    setBrief(spec.defaultPrompt);
    setResultMsg(null);
    setErrorMsg(null);
  }

  async function handleRunWorkType() {
    if (!brief.trim() || noCapacity) return;
    setRunning(true);
    setResultMsg(null);
    setErrorMsg(null);
    try {
      const taggedDirective = `[WorkType:${selected.id}] ${brief.trim()}`;
      const res = await fetch('/api/ceo/directives/dispatch', {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          directive: taggedDirective,
          priority: selected.priority,
          blueprint: 'dynamic_delegation',
          mode,
          model_name: mode === 'ollama' ? 'qwen2.5-coder:3b' : 'mock-v1',
          concurrent_run_quota: defaultQuota,
          max_output_tokens_per_stage: defaultDepth,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 && data.directive_record && typeof data.directive_record === 'object') {
        const rec = data.directive_record as {directive_id?: string; status?: string};
        setResultMsg(
          `WorkType akışı başlatıldı (${rec.directive_id ?? 'kaydedildi'} · durum: ${rec.status ?? 'OK'}). Sonuçlar Karar Kutusu ve Raporlar sekmesine aktarıldı.`,
        );
        onDataChanged?.();
      } else if (res.status === 202 && data.outcome === 'HOLD') {
        setErrorMsg(
          `Yürütme izni beklemede (HOLD · ${String(data.workitem_id ?? 'workitem')}): Bu iş kalemi ayrı yürütme kabulü bekliyor; otomatik başlatılmadı.`,
        );
      } else if (res.status === 423) {
        setErrorMsg('Operasyonlar H01 tarafından durdurulmuş (HOLD). Devam etmek için Genel Bakış üzerinden sürdürün.');
      } else {
        setErrorMsg(directiveError(res.status, data));
      }
    } catch {
      setErrorMsg('WorkType çalıştırma servisine ulaşılamadı.');
    } finally {
      setRunning(false);
    }
  }

  async function handleDryRunPlaybook(playbookId: string) {
    setPlaybookRunningId(playbookId);
    setResultMsg(null);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/ceo/operations/playbooks/${encodeURIComponent(playbookId)}/run`, {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({dry_run: true, auto_execute: false}),
      });
      const data = (await res.json()) as {summary?: string; status?: string; reason?: string};
      if (res.status === 200) {
        setResultMsg(`Playbook dry-run tamamlandı (${data.status ?? 'OK'}): ${data.summary ?? playbookId}`);
      } else {
        setErrorMsg(`Playbook çalıştırılamadı (${res.status}): ${data.reason ?? 'Yetki veya oturum gerekli'}`);
      }
    } catch {
      setErrorMsg('Playbook servisine ulaşılamadı.');
    } finally {
      setPlaybookRunningId(null);
    }
  }

  return (
    <section className="panel" aria-label="Canlı WorkType Çalıştırıcısı" data-testid="worktype-runner-panel">
      <div className="bar">
        <div>
          <div className="eyebrow">CANLI WORKTYPE ÇALIŞTIRICI</div>
          <h2>Standart İş Akışı Başlat (H01 Onay Kapılı)</h2>
          <p className="sub">
            Bir iş tipi şablonu seçin, kapsamı özelleştirin ve yerel model üzerinden H01 onaylı genel direktif hattına gönderin. Özel dosya/Excel işleme ve dış termin entegrasyonları ayrı kabul kapsamındadır.
          </p>
        </div>
        <div className="chips">
          <span className="pill">Harcama: $0 (Yerel)</span>
          <span className="pill">Dış Gönderim: Kapalı</span>
        </div>
      </div>

      {!authorized && (
        <div className="empty" style={{marginTop: '0.7rem'}} data-testid="worktype-auth-notice">
          WorkType akışı veya Playbook çalıştırmak için üst çubuktan H01 CEO oturumu açın.
        </div>
      )}

      <div className="sectiongrid" style={{marginTop: '0.75rem'}}>
        {WORKTYPE_SPECS.map(spec => {
          const active = spec.id === selected.id;
          return (
            <article className="item" key={spec.id}>
              <div className="bar">
                <h3 style={{margin: 0}}>{spec.title}</h3>
                <span className="pill">{spec.priority}</span>
              </div>
              <small>
                {spec.departmentHint} · {spec.gateLabel}
              </small>
              <div className="chips" style={{marginTop: '0.6rem'}}>
                <button
                  type="button"
                  className={active ? 'btn-accent' : undefined}
                  onClick={() => selectWorkType(spec)}
                >
                  {active ? 'Seçili İş Tipi' : 'Bu İş Tipini Seç'}
                </button>
              </div>
            </article>
          );
        })}
      </div>

      <div style={{marginTop: '0.85rem', display: 'grid', gap: '0.55rem'}}>
        <label htmlFor="worktype-brief-input">
          <strong>{selected.title}</strong> · Görev kapsamı
        </label>
        <textarea
          id="worktype-brief-input"
          rows={3}
          value={brief}
          onChange={e => setBrief(e.target.value)}
          style={{width: '100%', padding: '0.65rem', borderRadius: '8px'}}
        />
        <div className="chips">
          <label style={{display: 'inline-flex', alignItems: 'center', gap: '0.4rem'}}>
            Mod:
            <select value={mode} onChange={e => setMode(e.target.value === 'mock' ? 'mock' : 'ollama')}>
              <option value="ollama">Yerel Ollama (qwen2.5-coder:3b · $0)</option>
              <option value="mock">Hızlı Simülasyon (Mock)</option>
            </select>
          </label>
          <button
            type="button"
            className="btn-accent"
            onClick={() => void handleRunWorkType()}
            disabled={!authorized || running || !brief.trim() || noCapacity}
          >
            {running ? 'Çalıştırılıyor…' : 'H01 Onaylı İş Akışı Başlat'}
          </button>
          {onNavigate && (
            <button type="button" onClick={() => onNavigate('Karar Kutusu')}>
              Karar Kutusunu Aç →
            </button>
          )}
        </div>
      </div>

      {resultMsg && (
        <div className="item" style={{marginTop: '0.75rem'}} data-testid="worktype-runner-result">
          <strong>Sonuç:</strong> {resultMsg}
        </div>
      )}
      {errorMsg && (
        <div className="empty" style={{marginTop: '0.75rem'}} data-testid="worktype-runner-error">
          {errorMsg}
        </div>
      )}

      {playbooks.length > 0 && (
        <div style={{marginTop: '1rem'}}>
          <div className="bar">
            <h3 style={{margin: 0}}>Kayıtlı Standart Playbook Şablonları ({playbooks.length})</h3>
            <small>Tüm şablonlar auto_execute=false ve H01 onaylıdır</small>
          </div>
          <div className="sectiongrid" style={{marginTop: '0.55rem'}}>
            {playbooks.slice(0, 6).map(pb => (
              <article className="item" key={pb.playbook_id}>
                <div className="bar">
                  <h3 style={{margin: 0}}>{pb.title}</h3>
                  <span className="pill">{pb.department_slug}</span>
                </div>
                <p style={{marginTop: '0.3rem'}}>{pb.description}</p>
                <div className="chips" style={{marginTop: '0.45rem'}}>
                  <button
                    type="button"
                    disabled={!authorized || playbookRunningId === pb.playbook_id}
                    onClick={() => void handleDryRunPlaybook(pb.playbook_id)}
                  >
                    {playbookRunningId === pb.playbook_id
                      ? 'Dry-Run Çalışıyor…'
                      : `Dry-Run Çalıştır (${pb.steps?.length ?? 0} adım)`}
                  </button>
                </div>
              </article>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
