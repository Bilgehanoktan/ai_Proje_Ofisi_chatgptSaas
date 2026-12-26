"use client";
import {useCallback, useEffect, useState} from 'react';
import AgentAvatarBadge from './AgentAvatarBadge';

type DeptStat = {
  department_id: string;
  slug: string;
  name_tr: string;
  name_en: string;
  color_token: string;
  catalog_count: number;
  active_in_office_count: number;
};

type CatalogAgent = {
  catalog_index: number;
  catalog_id: string;
  display_name: string;
  role: string;
  tier: string;
  department_id: string;
  department_slug: string;
  department_name: string;
  color_token: string;
  recommended_floor_template: string;
  capabilities: string[];
  default_skills: string[];
  description_tr: string;
  admission_status: 'ACTIVE_IN_OFFICE' | 'CATALOG_TEMPLATE';
  live_agent_instance_id: string | null;
  floor_id: string | null;
  room_id: string | null;
  station_id: string | null;
  operational_state: string;
};

type CatalogResponse = {
  catalog_total: number;
  departments_total: number;
  filtered_total: number;
  active_in_office_total: number;
  page: number;
  page_size: number;
  total_pages: number;
  items: CatalogAgent[];
};

/** DEC-28B B-03.2 & G5: 18-Department / 267-Agent Master Directory with governed DEC-22A floor deployment. */
export default function AgentCatalog267Panel({onAgentHired}: {onAgentHired?: () => void}) {
  const [departments, setDepartments] = useState<DeptStat[]>([]);
  const [catalog, setCatalog] = useState<CatalogResponse | null>(null);
  const [query, setQuery] = useState('');
  const [department, setDepartment] = useState('');
  const [tier, setTier] = useState('');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'ACTIVE' | 'TEMPLATE'>('ALL');
  const [page, setPage] = useState(1);
  const [targetFloor, setTargetFloor] = useState('floor-1');
  const [hiringId, setHiringId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadDepartments = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/summary', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as {departments?: DeptStat[]};
        if (Array.isArray(data.departments)) setDepartments(data.departments);
      }
    } catch {
      // non-blocking
    }
  }, []);

  const loadCatalog = useCallback(async () => {
    try {
      const params = new URLSearchParams({
        q: query,
        department,
        tier,
        status: statusFilter,
        page: String(page),
        page_size: '24',
      });
      const res = await fetch(`/api/ceo/catalog/agents?${params.toString()}`, {
        method: 'GET',
        cache: 'no-store',
      });
      if (res.status === 200) {
        setCatalog((await res.json()) as CatalogResponse);
      }
    } catch {
      setErrorMsg('CATALOG_BACKEND_UNREACHABLE');
    }
  }, [query, department, tier, statusFilter, page]);

  useEffect(() => {
    void loadDepartments();
  }, [loadDepartments]);

  useEffect(() => {
    void loadCatalog();
  }, [loadCatalog]);

  async function handleHire(agent: CatalogAgent) {
    setHiringId(agent.catalog_id);
    setErrorMsg(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/ceo/catalog/agents/${encodeURIComponent(agent.catalog_id)}/hire`, {
        method: 'POST',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json', Accept: 'application/json'},
        body: JSON.stringify({
          target_floor_id: targetFloor,
          approver_principal_id: 'human-ceo-h01',
          reason: `ceo_catalog_267_hire_${agent.role}`,
        }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (res.status === 200 || res.status === 201) {
        setNotice(
          `${agent.display_name} DEC-22A onayıyla göreve alındı → ${String(data.floor_id ?? targetFloor)} / ${String(
            data.room_id ?? ''
          )} (${String(data.station_id ?? '')})`
        );
        await loadCatalog();
        await loadDepartments();
        onAgentHired?.();
      } else {
        setErrorMsg(String(data.reason ?? `HTTP ${res.status}`));
      }
    } catch {
      setErrorMsg('HIRE_REQUEST_FAILED');
    } finally {
      setHiringId(null);
    }
  }

  return (
    <section className="panel" aria-label="267 Uzman Ajan ve 18 Departman Kataloğu" data-testid="agent-catalog-267-panel">
      <div className="bar">
        <div>
          <h2>Uzman Ajan Kataloğu (267 Uzman · 18 Departman)</h2>
          <p className="sub">
            İstediğiniz uzmanı departman veya yeteneğe göre filtreleyip tek tıkla hedef kata yerleştirebilirsiniz (kadro yeniden başlatmada kalıcıdır).
          </p>
        </div>
        <div style={{display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap'}}>
          <span className="pill" data-testid="catalog-persistent-roster-pill">
            18 Departman Aktif · Kalıcı Kadro
          </span>
          <span className="pill" data-testid="catalog-267-count-pill">
            Toplam: {catalog?.catalog_total ?? 267} Ajan · {catalog?.departments_total ?? 18} Departman · Ofiste Aktif:{' '}
            {catalog?.active_in_office_total ?? 8}
          </span>
        </div>
      </div>

      {/* 18 Department Filter Pills */}
      <div className="dept-pill-strip" data-testid="catalog-18-departments">
        <button
          type="button"
          aria-pressed={department === ''}
          onClick={() => {
            setDepartment('');
            setPage(1);
          }}
        >
          Tümü ({catalog?.catalog_total ?? 267})
        </button>
        {departments.map(d => (
          <button
            key={d.slug}
            type="button"
            aria-pressed={department === d.slug}
            data-testid={`dept-filter-${d.slug}`}
            onClick={() => {
              setDepartment(d.slug);
              setPage(1);
            }}
          >
            <span className="ceo-dot" style={{background: d.color_token}} />
            {d.name_tr} ({d.catalog_count})
            {d.active_in_office_count > 0 ? ` · ${d.active_in_office_count} aktif` : ''}
          </button>
        ))}
      </div>

      {/* Search + Filters + Target Floor Selector */}
      <div className="ceo-catalog-toolbar">
        <input
          type="search"
          aria-label="267 uzman ajan içinde ara"
          data-testid="catalog-267-search"
          className="ceo-input"
          placeholder="267 ajan içinde isim, rol veya yetenek ara (örn. PostgreSQL, SEO, KVKK)..."
          value={query}
          onChange={e => {
            setQuery(e.target.value);
            setPage(1);
          }}
        />
        <select
          aria-label="Kademe filtresi"
          value={tier}
          onChange={e => {
            setTier(e.target.value);
            setPage(1);
          }}
        >
          <option value="">Tüm kademeler</option>
          <option value="CORE">Çekirdek (CORE)</option>
          <option value="LEAD">Lider (LEAD)</option>
          <option value="SPECIALIST">Uzman (SPECIALIST)</option>
        </select>
        <select
          aria-label="Durum filtresi"
          value={statusFilter}
          onChange={e => {
            setStatusFilter(e.target.value as 'ALL' | 'ACTIVE' | 'TEMPLATE');
            setPage(1);
          }}
        >
          <option value="ALL">Tüm durumlar</option>
          <option value="ACTIVE">Ofiste aktif</option>
          <option value="TEMPLATE">Katalog şablonu</option>
        </select>
        <select
          aria-label="Yeni işe alım hedef katı"
          data-testid="catalog-hire-target-floor"
          value={targetFloor}
          onChange={e => setTargetFloor(e.target.value)}
        >
          <option value="floor-0">Hedef: Kat 0 · Çekirdek</option>
          <option value="floor-1">Hedef: Kat 1 · Mühendislik & Araştırma</option>
          <option value="floor-2">Hedef: Kat 2 · İş Operasyonları</option>
        </select>
      </div>

      {notice && (
        <div className="notice" style={{borderLeft: '3px solid #10b981'}} data-testid="catalog-hire-notice">
          {notice}
        </div>
      )}
      {errorMsg && (
        <div className="notice" style={{borderLeft: '3px solid #ef4444'}}>
          İşlem durduruldu: <strong>{errorMsg}</strong>
        </div>
      )}

      <div className="bar" style={{margin: '0.6rem 0', fontSize: '0.82rem', color: 'var(--muted)'}}>
        <span data-testid="catalog-filtered-status">
          Gösterilen: <strong>{catalog?.items.length ?? 0}</strong> / <strong>{catalog?.filtered_total ?? 267}</strong>{' '}
          eşleşen uzman (Sayfa {catalog?.page ?? 1} / {catalog?.total_pages ?? 1})
        </span>
        <div className="chips">
          <button type="button" disabled={page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))}>
            ← Önceki
          </button>
          <button
            type="button"
            disabled={!catalog || page >= catalog.total_pages}
            onClick={() => setPage(p => p + 1)}
          >
            Sonraki →
          </button>
        </div>
      </div>

      {/* 267 Specialist Grid (paginated 24/page for crisp performance) */}
      <div className="catalog-267-grid" data-testid="catalog-267-grid">
        {(catalog?.items ?? []).map(ag => {
          const active = ag.admission_status === 'ACTIVE_IN_OFFICE';
          return (
            <article
              key={ag.catalog_id}
              className={`catalog-agent-card ${active ? 'is-active' : ''}`}
              style={{borderTop: `3px solid ${ag.color_token}`}}
              data-testid={`catalog-card-${ag.catalog_id}`}
            >
              <div className="bar" style={{alignItems: 'flex-start', gap: '0.55rem'}}>
                <div style={{display: 'flex', alignItems: 'center', gap: '0.6rem', minWidth: 0}}>
                  <AgentAvatarBadge
                    role={ag.role}
                    departmentSlug={ag.department_slug}
                    colorToken={ag.color_token}
                    seed={ag.catalog_index}
                  />
                  <div style={{minWidth: 0}}>
                    <h3 style={{fontSize: '0.92rem', margin: 0}}>{ag.display_name}</h3>
                    <small style={{display: 'block'}}>
                      #{ag.catalog_index} · {ag.department_name} · {ag.tier}
                    </small>
                  </div>
                </div>
                <span className={`ceo-status-tag ${active ? 'tag-emerald' : 'tag-slate'}`}>
                  {active ? 'OFİSTE AKTİF' : 'KATALOG'}
                </span>
              </div>
              <p style={{fontSize: '0.79rem', margin: '0.45rem 0', color: 'var(--muted)'}}>{ag.description_tr}</p>
              <div className="chips" style={{gap: '0.3rem', marginBottom: '0.55rem'}}>
                {ag.capabilities.map(c => (
                  <span key={c} className="cap-chip">
                    {c}
                  </span>
                ))}
              </div>
              {active ? (
                <div className="catalog-active-loc">
                  Yerleşim: <strong>{ag.floor_id}</strong> / {ag.room_id} ({ag.operational_state})
                </div>
              ) : (
                <button
                  type="button"
                  className="btn-subtle"
                  data-testid={`hire-btn-${ag.catalog_id}`}
                  disabled={hiringId === ag.catalog_id}
                  onClick={() => void handleHire(ag)}
                >
                  {hiringId === ag.catalog_id ? 'DEC-22A onaylanıyor...' : `DEC-22A ile ${targetFloor} katına yerleştir`}
                </button>
              )}
            </article>
          );
        })}
      </div>
    </section>
  );
}
