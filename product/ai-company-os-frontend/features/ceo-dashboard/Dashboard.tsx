"use client";
import {useState} from 'react';
import './simple.css';
import TaskGuide from './TaskGuide';
import CeoSessionBar from './CeoSessionBar';
import Link from 'next/link';
import Navigation from '../../design-system/Navigation';
import {ThemeToggle} from '../../design-system/ThemeFrame';
import {presentCatalogRows} from '../../design-system/catalogPresentation';
import CorePreview from '../core-review/CorePreview';
import {validateDemoLayout} from '../../office/engine/geometry';
import core from '../../fixtures/core.preview.json';
import fixture from '../../fixtures/office.snapshot.json';
import catalog from '../../fixtures/company.catalog.json';
import ui from '../uiCatalog.json';
import SnapshotStrip from '../../components/dashboard/SnapshotStrip';
import SharedSnapshotPanel from '../data/SharedSnapshotPanel';
import ResearchRequestPanel from './ResearchRequestPanel';
import ResearchWorkItemProjectionPanel from './ResearchWorkItemProjectionPanel';
import LiveStudiosPanel from './LiveStudiosPanel';
import LivePilotOfficePanel from './LivePilotOfficePanel';
import CommercialActivationPanel from './CommercialActivationPanel';
import MultiFloorOfficeCenter from '../office/MultiFloorOfficeCenter';
import CompanyOperations from './CompanyOperations';
import CeoCommandHeroPanel from './CeoCommandHeroPanel';
import CeoDecisionBoxPanel from './CeoDecisionBoxPanel';
import AgentCatalog267Panel from './AgentCatalog267Panel';
import MetricsStrip from '../../components/dashboard/MetricsStrip';
import OfficePanel,{type Display,type SnapshotFloor} from '../../components/dashboard/OfficePanel';
import AgentDetail,{RoleButton,type Role} from '../../components/dashboard/AgentDetail';
import OperationPanel,{type Panel} from '../../components/dashboard/OperationPanel';
import DevelopmentReviewPanel from '../../components/dashboard/DevelopmentReviewPanel';
import FinanceStudio from '../finance/FinanceStudio';
import SecurityStudio from '../security/SecurityStudio';
import MvpDiagnosticsPanel from '../mvp/MvpDiagnosticsPanel';
import WorkbenchLifecyclePanel from '../mvp/WorkbenchLifecyclePanel';
import OutboxProjectionPanel from '../mvp/OutboxProjectionPanel';
import AdmissionProjectionPanel from '../mvp/AdmissionProjectionPanel';
import PlanProgressPanel from '../progress/PlanProgressPanel';
import OperationalReadback from './OperationalReadback';
import LifecyclePrefixReadback from '../mvp/LifecyclePrefixReadback';
import LifecycleReadback from '../mvp/LifecycleReadback';
import CapabilityReadback from '../capabilities/CapabilityReadback';
import WorkflowDraft from '../workflow/WorkflowDraft';
import ProjectionReadbackCenter from '../workflow/ProjectionReadbackCenter';
import OfficeDecorPanel from '../workflow/OfficeDecorPanel';
import AgentDirectory from '../evidence/AgentDirectory';
import ProjectStudio from '../project-management/ProjectStudio';
import SectionSwitcher from './SectionSwitcher';
import {ceoSections,workSections,type CeoSection,type WorkSection} from './sectionModel';

type Station=SnapshotFloor['stations'][number];
type Selection={floorId:string;stationId:string}|{roleId:string}|null;
const sections=catalog.sections as Record<string,{title:string;description:string;status:string}[]>;
const demoLayout=validateDemoLayout(core.layout);
const version='UI-P10J-14 · D0 çekirdek ve stüdyo entegrasyonu';
const layoutKey=`${fixture.layout_revision}:${core.layout.revision}`;
// Key resets all controlled presentation state when static layout or entry view changes.
export default function Dashboard({initialView}:{initialView:'overview'|'office'}){
 return <DashboardView key={`${initialView}:${layoutKey}`} initialView={initialView}/>;
}
function DashboardView({initialView}:{initialView:'overview'|'office'}){
 const officeOnly=initialView==='office';
 const [view,setView]=useState('Genel Bakış');
 const [ceoSection,setCeoSection]=useState<CeoSection>('summary');
 const [workSection,setWorkSection]=useState<WorkSection>('projects');
 const [floorId,setFloorId]=useState(fixture.floors[0].id);
 const [panel,setPanel]=useState<Panel>('Ajanlar');
 const [selected,setSelected]=useState<Selection>(null);
 const [detail,setDetail]=useState('Genel Bakış');
 const [display,setDisplay]=useState<Display>('scene');
 const [ceoRefresh,setCeoRefresh]=useState(0);
 const currentView=officeOnly?'Sanal Ofis':view, ceo=currentView==='Genel Bakış', work=currentView==='İş ve Denetim';
 const floor=fixture.floors.find(f=>f.id===floorId);
 const demoFloor=demoLayout.ok?demoLayout.layout.floors.find(f=>f.id===floorId):undefined;
 const station=selected&&'stationId' in selected&&selected.floorId===floorId?floor?.stations.find(s=>s.id===selected.stationId):undefined;
 const role=ui.roles.find(r=>r.id===(selected&&'roleId' in selected?selected.roleId:station?.role_template_id));
 function resetContext(){setSelected(null);setDetail('Genel Bakış');setPanel('Ajanlar');}
 function changeFloor(id:string){if(id!==floorId&&fixture.floors.some(f=>f.id===id)){setFloorId(id);resetContext();}}
 function changeDisplay(d:Display){if(d!==display){setDisplay(d);resetContext();}}
 function resetSections(){resetContext();setDisplay('scene');setFloorId(fixture.floors[0].id);}
 function navigate(name:string){if(name!==view){setView(name);setCeoSection('summary');setWorkSection('projects');resetSections();}}
 function changeCeoSection(id:CeoSection){if(id!==ceoSection){setCeoSection(id);resetSections();}}
 function changeWorkSection(id:WorkSection){if(id!==workSection){setWorkSection(id);resetSections();}}
 function openStation(s:Station){if(!floor?.stations.some(x=>x.id===s.id)||!ui.roles.some(r=>r.id===s.role_template_id))return;setSelected({floorId,stationId:s.id});setPanel('Seçili Bağlam');setDetail('Genel Bakış');}
 function openRole(r:Role){setSelected({roleId:r.id});setPanel('Seçili Bağlam');setDetail('Genel Bakış');}
 function changeDetail(t:string){if(catalog.agent_detail_tabs.includes(t))setDetail(t);}
 function stationList(){return floor?.stations.length?<div className="station-list">{floor.stations.map(s=>{const r=ui.roles.find(x=>x.id===s.role_template_id);return r?<RoleButton key={s.id} role={r} pressed={station?.id===s.id} onSelect={()=>openStation(s)}/>:<div className="empty" key={s.id}>Bilinmeyen rol · HOLD · {s.id}</div>;})}</div>:<div className="empty">Bu katta istasyon yok. Yeni kat aktivasyonu veya ajan ataması yapılmadı.</div>;}
 const details=<AgentDetail role={role} context={station?`${floorId} / ${station.id}`:'Organizasyon rol şablonu · istasyon seçilmedi'} tabs={catalog.agent_detail_tabs} detail={detail} onDetail={changeDetail}/>;
 return <div className={`shell ${officeOnly?'shell-office':''}`}><a className="skip-link" href="#main-content">Ana içeriğe geç</a>
 {!officeOnly&&<aside className="sidebar"><div className="brand"><span className="mark">◈</span>AI Company OS</div>
 <nav className="simple-nav" aria-label="Ana menü">
 {([['Genel Bakış','Komuta merkezi'],['Sanal Ofis','Sanal ofis'],['AI Çalışanlar','Ekip'],['İş ve Denetim','Operasyon ve finans'],['evidence','Sistem ve kanıtlar']] as const).map(([key,label])=>
 key==='Sanal Ofis'?<Link key={key} href="/office?preview=atelier">{label}</Link>:
 <button key={key} aria-current={(key==='evidence'?ceo&&ceoSection!=='summary':key==='Genel Bakış'?ceo&&ceoSection==='summary':key==='İş ve Denetim'?work||currentView==='SaaS ve Finans':currentView===key)?'page':undefined} onClick={()=>{if(key==='evidence'){navigate('Genel Bakış');setCeoSection('evidence')}else{navigate(key);setCeoSection('summary')}}}>{label}</button>)}
 </nav>
 <details className="more-tools"><summary>Tüm araçlar</summary><Navigation items={ui.nav.map(([name,icon])=>[name,icon] as const)} current={currentView} onNavigate={name=>name==='Sanal Ofis'?window.location.assign('/office'):navigate(name)}/></details></aside>}
 <main id="main-content" tabIndex={-1}><header className="topline"><div><div className="eyebrow">AI COMPANY OS</div><h1>{ceo?(ceoSection==='summary'?'Komuta merkezi':'Sistem ve kanıtlar'):work?'Operasyon ve finans':currentView==='AI Çalışanlar'?'Ekip':currentView}</h1></div><div className="chips"><CeoSessionBar onAuthChanged={()=>setCeoRefresh(v=>v+1)}/>{officeOnly&&<Link className="action-link" href="/">← Komuta merkezi</Link>}<ThemeToggle/></div></header>
 {ceo&&ceoSection!=='summary'&&<div className="simple-tabs"><button aria-pressed={ceoSection==='evidence'} onClick={()=>changeCeoSection('evidence')}>Sistem durumu</button><button aria-pressed={ceoSection==='operations'} onClick={()=>changeCeoSection('operations')}>Operasyon ayrıntıları</button></div>}
 {(work||currentView==='SaaS ve Finans')&&<div className="simple-tabs"><button aria-pressed={work} onClick={()=>navigate('İş ve Denetim')}>Projeler ve işler</button><button aria-pressed={!work} onClick={()=>navigate('SaaS ve Finans')}>Finans</button></div>}
 {work&&<SectionSwitcher label="İş ve Denetim bölümleri" options={workSections} current={workSection} onChange={changeWorkSection}/>}
 {ceo&&ceoSection==='summary'&&<><TaskGuide/><details className="legacy-drawer"><summary>Yetkili şirket görevi</summary><CeoCommandHeroPanel key={`hero-${ceoRefresh}`} onOpenCatalog={()=>navigate('AI Çalışanlar')} onOpenDecisions={()=>navigate('Karar Kutusu')} onDataChanged={()=>setCeoRefresh(v=>v+1)}/></details><details className="legacy-drawer"><summary>Görev geçmişi ve kullanım</summary><CompanyOperations revision={ceoRefresh}/></details><CeoDecisionBoxPanel refreshSignal={ceoRefresh} onResolved={()=>setCeoRefresh(v=>v+1)}/></>}
 {officeOnly&&<MultiFloorOfficeCenter key={`office-${ceoRefresh}`}/>}
 {ceo&&ceoSection==='operations'&&<><div className="workspace"><OfficePanel floors={fixture.floors} floorId={floorId} onFloor={changeFloor} display={display} onDisplay={changeDisplay} officeOnly={officeOnly} stations={stationList()} demoFloor={demoFloor} layoutRevision={String(core.layout.revision)} snapshotRevision={String(fixture.layout_revision)} geometryReason={demoLayout.ok?'Kat bulunamadı':demoLayout.reason}/><OperationPanel panel={panel} onPanel={setPanel} stations={stationList()} detail={details}/></div><WorkbenchLifecyclePanel/></>}
 {ceo&&ceoSection==='evidence'&&<><details className="legacy-drawer"><summary>Ofis ve yerleşim</summary><div className="legacy-drawer-body"><LivePilotOfficePanel compact/><OfficeDecorPanel key={floorId}/></div></details><details className="legacy-drawer"><summary>Kaynak ve ölçümler</summary><div className="legacy-drawer-body"><SnapshotStrip/><MetricsStrip/><OperationalReadback/></div></details><details className="legacy-drawer"><summary>Araştırma ve çalışma alanları</summary><div className="legacy-drawer-body"><ResearchRequestPanel/><ResearchWorkItemProjectionPanel/><LiveStudiosPanel/><SharedSnapshotPanel/></div></details><details className="legacy-drawer"><summary>Şirket ve roller</summary><div className="legacy-drawer-body"><section className="panel" aria-label="Yönetim bağlamı"><div className="bar"><h2>Şirket yönetim bağlamı</h2><span className="pill">18 Departman · 267 Uzman Katalog</span></div><p className="sub">Dört çekirdek rol şablonu başlangıç omurgasıdır; 18 departmanlı 267 uzman profiline AI Çalışanlar menüsünden erişebilirsiniz.</p><div className="sectiongrid">{ui.roles.map(r=><article className="item" key={r.id}><h3>{r.department}</h3><p>{r.name} · {r.description}</p><small>Çekirdek rol omurgası</small></article>)}</div><div className="chips"><button type="button" onClick={()=>navigate('AI Çalışanlar')}>267 Uzman Ajan Kataloğu</button><button type="button" onClick={()=>navigate('Hedefler')}>Hedef kataloğu</button><button type="button" onClick={()=>navigate('Karar Kutusu')}>Karar kutusu</button></div></section></div></details><details className="legacy-drawer"><summary>İşlem geçmişi</summary><div className="legacy-drawer-body"><SharedSnapshotPanel audit/><LifecycleReadback context="ceo"/><LifecyclePrefixReadback context="ceo"/></div></details><details className="legacy-drawer"><summary>Teknik tanılama</summary><div className="legacy-drawer-body"><CorePreview/><MvpDiagnosticsPanel/><OutboxProjectionPanel/><AdmissionProjectionPanel/><ProjectionReadbackCenter key={currentView} view={currentView}/></div></details><details className="legacy-drawer"><summary>Geliştirme planı</summary><div className="legacy-drawer-body"><PlanProgressPanel/><section className="panel bottom"><div className="bar"><h2>Geliştirme çalışma hatları</h2><span className="sub">Kaynak adayı · kabul edilmedi</span></div><div className="lanegrid">{catalog.lanes.map(x=><div className="lane" key={x.id}><strong>{x.id}</strong>{x.title}<small>{x.scope}</small></div>)}</div></section></div></details></>}
 {work&&workSection==='projects'&&<ProjectStudio/>}
 {work&&workSection==='workflow'&&<WorkflowDraft/>}
 {work&&workSection==='audit'&&<><SharedSnapshotPanel audit/><section className="panel"><h2>{currentView} · Durum kataloğu</h2><div className="sectiongrid">{presentCatalogRows(currentView,sections,ui.sections).map(x=><article className="item" key={x.title}><h3>{x.title}</h3><p>{x.description}</p><div className="status">{x.status}</div></article>)}</div></section><CorePreview/><DevelopmentReviewPanel mode="review"/><LifecycleReadback context="workflow"/><LifecyclePrefixReadback context="workflow"/><ProjectionReadbackCenter key={currentView} view={currentView}/><section className="panel bottom"><div className="bar"><h2>Geliştirme çalışma hatları</h2><span className="sub">Kaynak adayı · kabul edilmedi</span></div><div className="lanegrid">{catalog.lanes.map(x=><div className="lane" key={x.id}><strong>{x.id}</strong>{x.title}<small>{x.scope}</small></div>)}</div></section></>}
 {!ceo&&!officeOnly&&!work&&(currentView==='AI Çalışanlar'?<><AgentCatalog267Panel key={`cat-${ceoRefresh}`} onAgentHired={()=>setCeoRefresh(v=>v+1)}/><details className="legacy-drawer"><summary>Rol şablonları</summary><div className="legacy-drawer-body"><section className="panel"><h2>Çekirdek rol şablonları</h2><AgentDirectory roles={ui.roles} selected={role?.id} onSelect={openRole}/>{details}</section></div></details></>:currentView==='Karar Kutusu'?<><CeoDecisionBoxPanel refreshSignal={ceoRefresh} onResolved={()=>setCeoRefresh(v=>v+1)}/><section className="panel"><h2>{currentView} · Yönetişim durumu</h2><div className="sectiongrid">{presentCatalogRows(currentView,sections,ui.sections).map(x=><article className="item" key={x.title}><h3>{x.title}</h3><p>{x.description}</p><div className="status">{x.status}</div></article>)}</div></section></>:<section className="panel"><h2>{currentView} · Durum kataloğu</h2><div className="sectiongrid">{presentCatalogRows(currentView,sections,ui.sections).map(x=><article className="item" key={x.title}><h3>{x.title}</h3><p>{x.description}</p><div className="status">{x.status}</div></article>)}</div></section>)}
 {!officeOnly&&['Güvenlik','Olaylar'].includes(currentView)&&<CorePreview/>}
 {!officeOnly&&currentView==='SaaS ve Finans'&&<><FinanceStudio/><details className="legacy-drawer"><summary>Plan ve abonelik</summary><div className="legacy-drawer-body"><CommercialActivationPanel/></div></details><details className="legacy-drawer"><summary>Finans kayıtları</summary><div className="legacy-drawer-body"><AdmissionProjectionPanel/><LifecycleReadback context="finance"/><LifecyclePrefixReadback context="finance"/></div></details></>}
 {!officeOnly&&['Güvenlik','Raporlar'].includes(currentView)&&<><SecurityStudio key={currentView} initialTab={currentView==='Raporlar'?'evidence':'controls'}/><OutboxProjectionPanel key={currentView}/><LifecycleReadback key={currentView} context="security"/><LifecyclePrefixReadback key={"prefix-"+currentView} context="security"/></>}
 {!officeOnly&&currentView==='Beceriler'&&<><CapabilityReadback/><LifecyclePrefixReadback context="capability"/></>}

{!officeOnly&&!ceo&&!work&&<details className="legacy-drawer"><summary>Teknik ayrıntılar</summary><div className="legacy-drawer-body"><ProjectionReadbackCenter key={currentView} view={currentView}/></div></details>}

 </main></div>;
}
