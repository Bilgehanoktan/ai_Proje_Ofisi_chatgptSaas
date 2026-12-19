import Link from 'next/link';
import SharedSnapshotPanel from '../../../../features/data/SharedSnapshotPanel';
import OfficeWorkbenchPanel from '../../../../features/mvp/OfficeWorkbenchPanel';
import UnifiedOfficePreview from '../../../../office/components/UnifiedOfficePreview';
import MultiFloorOfficeCenter from '../../../../features/office/MultiFloorOfficeCenter';
export const metadata={title:'Unified Office Candidate | AI Company OS'};
export default function UnifiedOfficePage(){
 return <main style={{maxWidth:1600,margin:'0 auto',padding:'20px 16px'}}>
  <header className="topline"><div><div className="eyebrow">U1 / CONTROLLED INTEGRATION</div><h1>Birleşik ofis adayı</h1></div><Link className="action-link" href="/office/premium">Premium laboratuvar</Link></header>
  <MultiFloorOfficeCenter/>
  <SharedSnapshotPanel office/>
  <UnifiedOfficePreview/>
  <section aria-labelledby="historical-office-workbench">
   <h2 id="historical-office-workbench">Tarihsel D0 çalışma alanı</h2>
   <p className="sub">Kayıtlar yalnız okuma düğmeleriyle yüklenir. Paylaşılan anlık görüntü ve dekoratif önizleme ayrı kalır.</p>
   <OfficeWorkbenchPanel/>
  </section>
 </main>;
}
