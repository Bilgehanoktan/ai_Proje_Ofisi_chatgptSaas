'use client';

import {useEffect, useMemo, useState} from 'react';
import type {Office3DAgent, Office3DFloorLayer} from '../office3dEngine';
import {buildUnifiedHqLayer, isZoneVisibleForWing, type HqWingFilter} from './hqMasterPlan';
import {isTemplate, isTemplateId, readOfficeCatalog, withOfficeTemplates} from './hqRoster';

export function useHqRoster(layers: Office3DFloorLayer[], source: string | null) {
  const [enabled, setEnabled] = useState(true);
  const [revision, retry] = useState(0);
  const [catalog, setCatalog] = useState<{
    source: string;
    entries: Awaited<ReturnType<typeof readOfficeCatalog>> | null;
    failed: boolean;
  } | null>(null);
  useEffect(() => {
    if (!source) { setCatalog(null); return; }
    const controller = new AbortController();
    readOfficeCatalog(controller.signal).then(entries => {
      if (!controller.signal.aborted) setCatalog({source, entries, failed: false});
    }).catch(() => {
      if (!controller.signal.aborted) setCatalog({source, entries: null, failed: true});
    });
    return () => controller.abort();
  }, [source, revision]);
  const current = source && catalog?.source === source ? catalog : null;
  const hq = useMemo(() => {
    if (!source) return undefined;
    const assigned = buildUnifiedHqLayer(layers, false, undefined, current?.entries?.assignedZones);
    return enabled && current?.entries ? withOfficeTemplates(assigned, current.entries.templates) : assigned;
  }, [source, layers, current, enabled]);
  return {hq, enabled, setEnabled, loading: !current, failed: current?.failed,
    templates: current?.entries?.templates.length ?? 0,
    reload: () => { setCatalog(null); retry(n => n + 1); }};
}

function normalize(text: string) {
  return text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replaceAll('ı', 'i');
}

export default function HqRosterPanel({roster, wing, selected, onSelect, onActivatedAll}: {
  roster: ReturnType<typeof useHqRoster>;
  wing: HqWingFilter;
  selected: string | null;
  onSelect: (id: string | null) => void;
  onActivatedAll?: () => void | Promise<void>;
}) {
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(20);
  const [activatingAll, setActivatingAll] = useState(false);
  const [activateFeedback, setActivateFeedback] = useState<string | null>(null);
  useEffect(() => {setQuery(''); setLimit(20);}, [wing, roster.enabled]);
  const handleActivateAll = async () => {
    if (activatingAll) return;
    setActivatingAll(true);
    setActivateFeedback(null);
    try {
      const res = await fetch('/api/ceo/catalog/hire-all', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({reason: 'ceo_dec22a_activate_all_267'}),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setActivateFeedback(`Aktifleştirme reddedildi (${res.status}): ${data?.detail ?? data?.reason ?? 'Bilinmeyen hata'}`);
        return;
      }
      setActivateFeedback(`+${data.hired_count ?? 0} uzman aktif edildi · Toplam ${data.total_active_in_office ?? 267} ajan`);
      if (onActivatedAll) await onActivatedAll();
      roster.reload();
    } catch {
      setActivateFeedback('Sunucuya erişilemedi · Tekrar deneyin');
    } finally {
      setActivatingAll(false);
    }
  };
  const members = (roster.hq?.agents ?? []).filter(a => isZoneVisibleForWing(a.room_id, wing));
  const assigned = members.filter(a => !isTemplate(a)).length;
  const term = normalize(query.trim());
  const matches = members.filter((a: Office3DAgent) =>
    normalize([a.display_name, a.role, a.department_name, a.agent_instance_id, a.room_id].join(' ')).includes(term));
  return (
    <section className="item" data-testid="hq-roster" aria-label="HQ kadrosu">
      <strong>HQ kadrosu · {members.length}</strong>
      <div style={{fontSize: '0.78rem', marginBlock: 6}} aria-live="polite">
        {assigned} atanmış · {members.length - assigned} katalog rolü
      </div>
      {roster.templates > 0 && onActivatedAll && (
        <div style={{marginBottom: 8, display: 'grid', gap: 4}}>
          <button
            type="button"
            disabled={activatingAll}
            onClick={() => void handleActivateAll()}
            data-testid="hq-activate-all-267"
            style={{fontSize: '0.76rem', fontWeight: 700, padding: '6px 10px', borderRadius: 6}}
          >
            {activatingAll ? '267 ajan aktif ediliyor…' : `Tüm 267 Ajanı Aktif Et (+${roster.templates})`}
          </button>
          {activateFeedback && <small style={{opacity: 0.9}}>{activateFeedback}</small>}
        </div>
      )}
      {roster.loading ? <small>Katalog yükleniyor…</small> : roster.failed ? (
        <button type="button" onClick={roster.reload}>Katalog alınamadı · Tekrar dene</button>
      ) : (
        <label style={{display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.78rem'}}>
          <input type="checkbox" checked={roster.enabled} style={{width: 'auto'}}
            onChange={event => {
              if (isTemplateId(selected)) onSelect(null);
              roster.setEnabled(event.target.checked);
            }} />
          Atanmamış rolleri göster
        </label>
      )}
      <input type="search" aria-label="HQ kadrosunda ara" placeholder="Uzman, rol veya departman ara"
        value={query} onChange={e => {setQuery(e.target.value); setLimit(20);}}
        style={{width: '100%', marginBlock: 8, padding: '0.45rem 0.65rem', borderRadius: 6,
          border: '1px solid var(--border, #3c465e)', background: 'rgba(15, 23, 42, 0.18)', color: 'inherit'}} />
      <div style={{display: 'grid', gap: 4, maxHeight: 190, overflowY: 'auto'}}>
        {!matches.length && <small>Eşleşme yok</small>}
        {matches.slice(0, limit).map(a => (
          <button type="button" key={a.agent_instance_id} aria-pressed={a.agent_instance_id === selected}
            onClick={() => onSelect(a.agent_instance_id)}
            style={{display: 'grid', gap: 2, textAlign: 'left', whiteSpace: 'normal', fontSize: '0.78rem',
              borderLeft: '3px solid ' + a.department_color, borderRadius: 6, padding: '6px 8px'}}>
            {a.display_name}
            <small style={{opacity: 0.8}}>{isTemplate(a) ? 'Katalog · Atanmadı' : 'Ofiste'} · {a.department_name}</small>
          </button>
        ))}
        {limit < matches.length && <button type="button" onClick={() => setLimit(n => n + 20)}>Daha fazla göster</button>}
      </div>
    </section>
  );
}
