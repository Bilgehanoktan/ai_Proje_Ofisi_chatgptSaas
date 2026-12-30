"use client";
import {useEffect, useState} from 'react';
import styles from './ProactiveAdvisorPanel.module.css';

export type AdvisorPriority = 'HIGH' | 'MEDIUM' | 'LOW';

export type AdvisorProposalItem = {
  id: string;
  categoryLabel: string;
  priority: AdvisorPriority;
  title: string;
  recommendation: string;
  actionLabel: string;
  target: 'decisions' | 'catalog' | 'finance';
};

type BackendProposal = {
  proposal_id: string;
  category: string;
  priority: AdvisorPriority;
  title: string;
  recommendation: string;
  suggested_action: string;
  snoozed?: boolean;
};

type OperationsStateResponse = {
  source?: string;
  advisor_proposals?: BackendProposal[];
  snoozed_ids?: string[];
  budget_meter?: {
    hard_cap_micro_usd?: number;
    spent_micro_usd?: number;
    used_ratio?: number;
    ceo_total_tokens_used?: number;
    local_model_mode?: string;
    cloud_api_status?: string;
  };
};

const INITIAL_PROPOSALS: readonly AdvisorProposalItem[] = [
  {
    id: 'prop-research-egress',
    categoryLabel: 'Araştırma',
    priority: 'HIGH',
    title: 'Pazar araştırması izin listesi tanımlı değil',
    recommendation:
      'Araştırma uzmanlarının güvenilir kaynaklardan canlı veri okuyabilmesi için Tercihler ekranından izinli alan adlarını belirleyin.',
    actionLabel: 'Karar Kutusunda İncele',
    target: 'decisions',
  },
  {
    id: 'prop-budget-cap',
    categoryLabel: 'Bütçe',
    priority: 'MEDIUM',
    title: 'Yerel Ollama ($0) aktif · bulut harcama limiti beklemede',
    recommendation:
      'Ücretli bulut API (Gemini/OpenAI) açmadan önce departman bazlı aylık tavan limitini Finance ekranında onaylayın.',
    actionLabel: 'Finans & Limitleri Aç',
    target: 'finance',
  },
  {
    id: 'prop-staffing-267',
    categoryLabel: 'Kadro',
    priority: 'LOW',
    title: '267 uzman katalogdan öncelikli ekip seçimi',
    recommendation:
      'Aktif iş yüküne göre Araştırma, Mühendislik ve QA rollerinden hedefe özel uzman önerisi oluşturabilirsiniz.',
    actionLabel: '267 Ajan Kataloğunu Aç',
    target: 'catalog',
  },
];

function mapBackendProposal(p: BackendProposal): AdvisorProposalItem {
  const catMap: Record<string, {label: string; target: AdvisorProposalItem['target']; action: string}> = {
    budget: {label: 'Bütçe', target: 'finance', action: 'Finans & Limitleri Aç'},
    reliability: {label: 'Güvenilirlik', target: 'decisions', action: 'Karar Kutusunda İncele'},
    governance: {label: 'Yönetişim', target: 'decisions', action: 'Karar Kutusunu Aç'},
    delivery: {label: 'Teslimat', target: 'decisions', action: 'Karar Kutusunda İncele'},
    staffing: {label: 'Kadro', target: 'catalog', action: '267 Ajan Kataloğunu Aç'},
  };
  const mapped = catMap[p.category] ?? {label: p.category, target: 'decisions' as const, action: 'Karar Kutusunda İncele'};
  return {
    id: p.proposal_id,
    categoryLabel: mapped.label,
    priority: p.priority,
    title: p.title,
    recommendation: p.recommendation,
    actionLabel: mapped.action,
    target: mapped.target,
  };
}

export default function ProactiveAdvisorPanel({
  onOpenDecisions,
  onOpenCatalog,
  onOpenFinance,
}: {
  onOpenDecisions?: () => void;
  onOpenCatalog?: () => void;
  onOpenFinance?: () => void;
}) {
  const [filter, setFilter] = useState<'ALL' | 'HIGH' | 'ACTIVE'>('ACTIVE');
  const [proposals, setProposals] = useState<readonly AdvisorProposalItem[]>(INITIAL_PROPOSALS);
  const [snoozed, setSnoozed] = useState<Record<string, boolean>>({});
  const [liveSynced, setLiveSynced] = useState(false);
  const [spentUsd, setSpentUsd] = useState(0);
  const [capUsd, setCapUsd] = useState(20);
  const [tokensUsed, setTokensUsed] = useState(0);

  useEffect(() => {
    let active = true;
    async function loadAdvisor() {
      try {
        const res = await fetch('/api/ceo/operations/state', {method: 'GET', cache: 'no-store'});
        if (!active) return;
        if (res.status !== 200) {
          setLiveSynced(false);
          setProposals(INITIAL_PROPOSALS);
          setSnoozed({});
          setSpentUsd(0);
          setCapUsd(20);
          setTokensUsed(0);
          return;
        }
        const data = (await res.json()) as OperationsStateResponse;
        setLiveSynced(data.source === 'live_backend');
        if (Array.isArray(data.advisor_proposals) && data.advisor_proposals.length > 0) {
          setProposals(data.advisor_proposals.map(mapBackendProposal));
        }
        if (Array.isArray(data.snoozed_ids)) {
          const map: Record<string, boolean> = {};
          for (const id of data.snoozed_ids) map[id] = true;
          setSnoozed(map);
        }
        if (data.budget_meter) {
          setSpentUsd((data.budget_meter.spent_micro_usd ?? 0) / 1_000_000);
          setCapUsd((data.budget_meter.hard_cap_micro_usd ?? 20_000_000) / 1_000_000);
          setTokensUsed(data.budget_meter.ceo_total_tokens_used ?? 0);
        }
      } catch {
        if (active) setLiveSynced(false);
      }
    }
    void loadAdvisor();
    const onAuth = () => void loadAdvisor();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => {
      active = false;
      window.removeEventListener('aicos:auth-changed', onAuth);
    };
  }, []);

  const visible = proposals.filter(item => {
    if (filter === 'HIGH') return item.priority === 'HIGH';
    if (filter === 'ACTIVE') return !snoozed[item.id];
    return true;
  });

  const usedPct = capUsd > 0 ? Math.min(100, Math.max(2, Math.round((spentUsd / capUsd) * 100))) : 2;

  function handleAction(target: AdvisorProposalItem['target']) {
    if (target === 'decisions' && onOpenDecisions) onOpenDecisions();
    if (target === 'catalog' && onOpenCatalog) onOpenCatalog();
    if (target === 'finance' && onOpenFinance) onOpenFinance();
  }

  async function toggleSnooze(id: string) {
    if (!liveSynced) return;
    setSnoozed(prev => ({...prev, [id]: !prev[id]}));
    try {
      const res = await fetch(`/api/ceo/operations/proposals/${encodeURIComponent(id)}/snooze`, {
        method: 'POST',
        cache: 'no-store',
      });
      if (res.status === 401 || res.status === 403) {
        setLiveSynced(false);
        setSnoozed(prev => ({...prev, [id]: !prev[id]}));
      }
    } catch {
      // revert optimistic toggle if backend unreachable
      setSnoozed(prev => ({...prev, [id]: !prev[id]}));
    }
  }

  return (
    <section
      className={styles.panel}
      aria-label="Proaktif CEO önerileri ve bütçe göstergesi"
      data-testid="proactive-advisor-panel"
    >
      <div className={styles.head}>
        <div>
          <div className="eyebrow">PROAKTİF DANIŞMAN &amp; BÜTÇE SAYACI</div>
          <h2 className={styles.title}>CEO Öneri Kutusu ve Anlık Tavan Limiti</h2>
          <p className={styles.sub}>
            Öneriler otomatik uygulanmaz; tüm kritik kararlar yalnızca İnsan CEO (H01) onayıyla yürürlüğe girer.
          </p>
        </div>
        <span className="pill">
          {liveSynced ? '● CANLI BACKEND BAĞLI · H01' : 'OTOMATİK UYGULAMA KAPALI · H01'}
        </span>
      </div>

      <div className={styles.budgetBox} data-testid="live-budget-meter-bar">
        <div className={styles.budgetTop}>
          <span className={styles.budgetLabel}>Aylık Model &amp; Token Tavanı (LiveUsageMeter)</span>
          <span className={styles.budgetNums}>
            Kullanılan: <strong>${spentUsd.toFixed(2)}</strong> / Tavan: ${capUsd.toFixed(2)} · {tokensUsed} token · Yerel Ollama ($0)
          </span>
        </div>
        <div className={styles.barTrack} role="progressbar" aria-valuenow={usedPct} aria-valuemin={0} aria-valuemax={100}>
          <div className={styles.barFill} style={{width: `${usedPct}%`}} />
        </div>
        <div className={styles.budgetMeta}>
          <span>Hard-Cap Koruması: Aktif (limit dolduğunda işlem durur)</span>
          <span>Bulut API: Kilitli (HOLD) · Çıktı tavanı: 256 token/aşama</span>
        </div>
      </div>

      <div className={styles.filters} role="group" aria-label="Öneri filtresi">
        <button type="button" aria-pressed={filter === 'ACTIVE'} onClick={() => setFilter('ACTIVE')}>
          Aktif Öneriler ({proposals.filter(i => !snoozed[i.id]).length})
        </button>
        <button type="button" aria-pressed={filter === 'HIGH'} onClick={() => setFilter('HIGH')}>
          Yüksek Öncelik
        </button>
        <button type="button" aria-pressed={filter === 'ALL'} onClick={() => setFilter('ALL')}>
          Tümü ({proposals.length})
        </button>
      </div>

      <div className={styles.list}>
        {visible.length === 0 ? (
          <div className="empty">Bu filtrede bekleyen öneri yok. “Tümü” sekmesinden ertelenenleri görebilirsiniz.</div>
        ) : (
          visible.map(item => {
            const isSnoozed = Boolean(snoozed[item.id]);
            const prioClass =
              item.priority === 'HIGH'
                ? styles.prioHigh
                : item.priority === 'MEDIUM'
                  ? styles.prioMed
                  : styles.prioLow;
            const prioText =
              item.priority === 'HIGH' ? 'Yüksek' : item.priority === 'MEDIUM' ? 'Orta' : 'Bilgi';

            return (
              <article className={`${styles.card} ${isSnoozed ? styles.cardDim : ''}`} key={item.id}>
                <div className={styles.cardTop}>
                  <span className={prioClass}>{prioText}</span>
                  <span className={styles.cat}>{item.categoryLabel}</span>
                </div>
                <h3 className={styles.cardTitle}>{item.title}</h3>
                <p className={styles.cardDesc}>{item.recommendation}</p>
                <div className={styles.cardActions}>
                  <button type="button" onClick={() => handleAction(item.target)}>
                    {item.actionLabel} →
                  </button>
                  <button type="button" disabled={!liveSynced} onClick={() => void toggleSnooze(item.id)}>
                    {isSnoozed ? 'Geri Al' : 'Ertele'}
                  </button>
                </div>
              </article>
            );
          })
        )}
      </div>

      <div className={styles.footnote}>
        {liveSynced
          ? 'Canlı veri: /api/ceo/operations/state üzerinden ProactiveAdvisorLoop ve LiveUsageMeter ile eşitlendi.'
          : 'Yerel taslak görünümü: Backend başlatıldığında /api/ceo/operations/state üzerinden otomatik eşitlenir.'}
      </div>
    </section>
  );
}
