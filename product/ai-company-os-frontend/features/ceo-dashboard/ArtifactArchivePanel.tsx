"use client";
import {useCallback, useEffect, useState} from 'react';

type ArchivedArtifactItem = {
  artifact_id: string;
  version: number;
  version_count: number;
  title: string;
  format_name: string;
  content_preview: string;
  content_sha256: string;
  created_by: string;
  created_at_epoch: number;
  h01_approved: boolean;
};

export default function ArtifactArchivePanel() {
  const [items, setItems] = useState<ArchivedArtifactItem[]>([]);
  const [loaded, setLoaded] = useState(false);

  const loadArchive = useCallback(async () => {
    try {
      const res = await fetch('/api/ceo/operations/artifacts', {method: 'GET', cache: 'no-store'});
      if (res.status === 200) {
        const data = (await res.json()) as {items?: ArchivedArtifactItem[]};
        if (Array.isArray(data.items)) {
          setItems(data.items);
          setLoaded(true);
        }
      } else {
        setItems([]);
        setLoaded(false);
      }
    } catch {
      setItems([]);
      setLoaded(false);
    }
  }, []);

  useEffect(() => {
    void loadArchive();
    const onAuth = () => void loadArchive();
    window.addEventListener('aicos:auth-changed', onAuth);
    return () => window.removeEventListener('aicos:auth-changed', onAuth);
  }, [loadArchive]);

  return (
    <section className="panel" aria-label="Sürümlü Çıktı Arşivi" data-testid="artifact-archive-panel">
      <div className="bar">
        <div>
          <div className="eyebrow">SÜRÜMLÜ ÇIKTI ARŞİVİ · H01 ONAY KAYDI</div>
          <h2>Üretilen Raporlar &amp; Sürüm Geçmişi</h2>
          <p className="sub">
            Her CEO direktifi ve revizyon turu SHA-256 özetiyle sürümlü olarak saklanır; yalnızca H01 onayıyla onaylı duruma geçer.
          </p>
        </div>
        <div className="chips">
          <span className="pill" data-testid="artifact-archive-count">
            {items.length} kayıt · {loaded ? 'Canlı arşiv' : 'Beklemede'}
          </span>
          <button type="button" onClick={() => void loadArchive()}>
            Yenile
          </button>
        </div>
      </div>

      {items.length === 0 ? (
        <div className="empty" style={{marginTop: '0.65rem'}}>
          Henüz arşivlenmiş rapor yok. Komuta Merkezi'nden bir CEO direktifi çalıştırdığınızda sürüm kaydı otomatik oluşur.
        </div>
      ) : (
        <div className="sectiongrid" style={{marginTop: '0.7rem'}} data-testid="artifact-archive-list">
          {items.map(art => (
            <article key={art.artifact_id} className="item">
              <div className="bar">
                <h3 style={{margin: 0}}>{art.title}</h3>
                <span className="pill">
                  v{art.version} · {art.h01_approved ? 'H01 Onaylı' : 'H01 Onayı Bekliyor'}
                </span>
              </div>
              <small>
                ID: {art.artifact_id} · {art.version_count} sürüm · {art.format_name.toUpperCase()} ·{' '}
                {art.content_sha256.slice(0, 19)}…
              </small>
              <details style={{marginTop: '0.45rem'}}>
                <summary style={{cursor: 'pointer', fontSize: '0.8rem', fontWeight: 600}}>Rapor önizlemesini aç</summary>
                <p style={{whiteSpace: 'pre-wrap', fontSize: '0.8rem', marginTop: '0.35rem'}}>{art.content_preview}</p>
              </details>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
