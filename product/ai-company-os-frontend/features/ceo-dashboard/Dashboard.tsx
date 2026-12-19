"use client";
import {useState} from 'react';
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
 {!officeOnly&&<aside className="sidebar"><div className="brand"><span className="mark">◈</span><div>AI COMPANY OS<small>CEO · 267 Ajan · Çok Katlı</small></div></div><div className="navlabel">OPERASYON MERKEZİ</div><Navigation items={ui.nav.map(([name,icon])=>[name,icon] as const)} current={currentView} onNavigate={navigate}/><div className="profile"><span className="avatar">H01</span><div><strong>İnsan CEO</strong><small>Nihai Otorite · H01</small></div></div></aside>}
 <main id="main-content" tabIndex={-1}><header className="topline"><div><div className="eyebrow">AI COMPANY OS · EXECUTIVE COMMAND CENTER</div><h1>{currentView==='Genel Bakış'?'CEO Command Center':currentView}</h1><div className="sub">H01 İnsan CEO · 18 Departman / 267 Uzman Ajan · 3D Atelier Çok Katlı Ofis</div></div><div className="chips"><ThemeToggle/>{officeOnly&&<Link className="action-link" href="/">← CEO paneli</Link>}<span className="pill pill-live">● YEREL OLLAMA AKTİF · $0</span></div></header>
 {ceo&&<SectionSwitcher label="CEO bölümleri" options={ceoSections} current={ceoSection} onChange={changeCeoSection}/>}
 {work&&<SectionSwitcher label="İş ve Denetim bölümleri" options={workSections} current={workSection} onChange={changeWorkSection}/>}
 {ceo&&ceoSection==='summary'&&<><CeoCommandHeroPanel onOpenCatalog={()=>navigate('AI Çalışanlar')} onOpenDecisions={()=>navigate('Karar Kutusu')} onDataChanged={()=>setCeoRefresh(v=>v+1)}/><MultiFloorOfficeCenter key={`mf-${ceoRefresh}`}/><CeoDecisionBoxPanel refreshSignal={ceoRefresh} onResolved={()=>setCeoRefresh(v=>v+1)}/><div className="exec-secondary-grid"><LivePilotOfficePanel compact/><CommercialActivationPanel/></div><details className="legacy-drawer"><summary><span>Geliştirici &amp; D0 Tanılama Stüdyoları (Tarihsel Readback, Metrikler &amp; Kaynak Bağlamı)</span><small>İsteğe bağlı açılır panel</small></summary><div className="legacy-drawer-body"><SnapshotStrip/><MetricsStrip/><OperationalReadback/><ResearchRequestPanel/><ResearchWorkItemProjectionPanel/><LiveStudiosPanel/><SharedSnapshotPanel/><section className="panel" aria-label="Yönetim bağlamı"><div className="bar"><h2>Şirket yönetim bağlamı</h2><span className="pill">18 Departman · 267 Uzman Katalog</span></div><p className="sub">Dört çekirdek rol şablonu başlangıç omurgasıdır; 18 departmanlı 267 uzman profiline AI Çalışanlar menüsünden erişebilirsiniz.</p><div className="sectiongrid">{ui.roles.map(r=><article className="item" key={r.id}><h3>{r.department}</h3><p>{r.name} · {r.description}</p><small>Çekirdek rol omurgası</small></article>)}</div><div className="chips"><button type="button" onClick={()=>navigate('AI Çalışanlar')}>267 Uzman Ajan Kataloğu</button><button type="button" onClick={()=>navigate('Hedefler')}>Hedef kataloğu</button><button type="button" onClick={()=>navigate('Karar Kutusu')}>Karar kutusu</button></div></section></div></details></>}
 {officeOnly&&<><MultiFloorOfficeCenter/><LivePilotOfficePanel compact/><details className="legacy-drawer"><summary><span>D0 Statik Kat Planı, Yaşam Döngüsü &amp; Geometri İnceleyici</span><small>İsteğe bağlı açılır panel</small></summary><div className="legacy-drawer-body"><SnapshotStrip/><div className="workspace"><OfficePanel floors={fixture.floors} floorId={floorId} onFloor={changeFloor} display={display} onDisplay={changeDisplay} officeOnly={officeOnly} stations={stationList()} demoFloor={demoFloor} layoutRevision={String(core.layout.revision)} snapshotRevision={String(fixture.layout_revision)} geometryReason={demoLayout.ok?'Kat bulunamadı':demoLayout.reason}/><OperationPanel panel={panel} onPanel={setPanel} stations={stationList()} detail={details}/></div><LifecycleReadback key={"terminal-"+floorId} context="office"/><LifecyclePrefixReadback key={floorId} context="office"/></div></details></>}
 {ceo&&ceoSection==='operations'&&<><div className="workspace"><OfficePanel floors={fixture.floors} floorId={floorId} onFloor={changeFloor} display={display} onDisplay={changeDisplay} officeOnly={officeOnly} stations={stationList()} demoFloor={demoFloor} layoutRevision={String(core.layout.revision)} snapshotRevision={String(fixture.layout_revision)} geometryReason={demoLayout.ok?'Kat bulunamadı':demoLayout.reason}/><OperationPanel panel={panel} onPanel={setPanel} stations={stationList()} detail={details}/></div><WorkbenchLifecyclePanel/></>}
 {ceo&&ceoSection==='evidence'&&<><SharedSnapshotPanel audit/><LifecycleReadback context="ceo"/><LifecyclePrefixReadback context="ceo"/><CorePreview/><MvpDiagnosticsPanel/><OutboxProjectionPanel/><AdmissionProjectionPanel/><ProjectionReadbackCenter key={currentView} view={currentView}/><PlanProgressPanel/><section className="panel bottom"><div className="bar"><h2>Geliştirme çalışma hatları</h2><span className="sub">Kaynak adayı · kabul edilmedi</span></div><div className="lanegrid">{catalog.lanes.map(x=><div className="lane" key={x.id}><strong>{x.id}</strong>{x.title}<small>{x.scope}</small></div>)}</div></section></>}
 {work&&workSection==='projects'&&<ProjectStudio/>}
 {work&&workSection==='workflow'&&<WorkflowDraft/>}
 {work&&workSection==='audit'&&<><SharedSnapshotPanel audit/><section className="panel"><h2>{currentView} · Durum kataloğu</h2><div className="sectiongrid">{presentCatalogRows(currentView,sections,ui.sections).map(x=><article className="item" key={x.title}><h3>{x.title}</h3><p>{x.description}</p><div className="status">{x.status}</div></article>)}</div></section><CorePreview/><DevelopmentReviewPanel mode="review"/><LifecycleReadback context="workflow"/><LifecyclePrefixReadback context="workflow"/><ProjectionReadbackCenter key={currentView} view={currentView}/><section className="panel bottom"><div className="bar"><h2>Geliştirme çalışma hatları</h2><span className="sub">Kaynak adayı · kabul edilmedi</span></div><div className="lanegrid">{catalog.lanes.map(x=><div className="lane" key={x.id}><strong>{x.id}</strong>{x.title}<small>{x.scope}</small></div>)}</div></section></>}
 {!ceo&&!officeOnly&&!work&&(currentView==='AI Çalışanlar'?<><AgentCatalog267Panel onAgentHired={()=>setCeoRefresh(v=>v+1)}/><section className="panel"><h2>Çekirdek rol şablonları</h2><AgentDirectory roles={ui.roles} selected={role?.id} onSelect={openRole}/>{details}</section></>:currentView==='Karar Kutusu'?<><CeoDecisionBoxPanel refreshSignal={ceoRefresh} onResolved={()=>setCeoRefresh(v=>v+1)}/><section className="panel"><h2>{currentView} · Yönetişim durumu</h2><div className="sectiongrid">{presentCatalogRows(currentView,sections,ui.sections).map(x=><article className="item" key={x.title}><h3>{x.title}</h3><p>{x.description}</p><div className="status">{x.status}</div></article>)}</div></section></>:<section className="panel"><h2>{currentView} · Durum kataloğu</h2><div className="sectiongrid">{presentCatalogRows(currentView,sections,ui.sections).map(x=><article className="item" key={x.title}><h3>{x.title}</h3><p>{x.description}</p><div className="status">{x.status}</div></article>)}</div></section>)}
 {!officeOnly&&['Güvenlik','Olaylar'].includes(currentView)&&<CorePreview/>}
 {!officeOnly&&currentView==='SaaS ve Finans'&&<><CommercialActivationPanel/><FinanceStudio/><AdmissionProjectionPanel/><LifecycleReadback context="finance"/><LifecyclePrefixReadback context="finance"/></>}
 {!officeOnly&&['Güvenlik','Raporlar'].includes(currentView)&&<><SecurityStudio key={currentView} initialTab={currentView==='Raporlar'?'evidence':'controls'}/><OutboxProjectionPanel key={currentView}/><LifecycleReadback key={currentView} context="security"/><LifecyclePrefixReadback key={"prefix-"+currentView} context="security"/></>}
 {!officeOnly&&currentView==='Beceriler'&&<><CapabilityReadback/><LifecyclePrefixReadback context="capability"/></>}
 {currentView==='Sanal Ofis'&&<OfficeDecorPanel key={floorId}/>}
 {!ceo&&!work&&<ProjectionReadbackCenter key={currentView+':'+(currentView==='Sanal Ofis'?floorId:'')} view={currentView}/>}
 {!officeOnly&&!ceo&&!work&&<section className="panel bottom"><div className="bar"><h2>Geliştirme çalışma hatları</h2><span className="sub">Kaynak adayı · kabul edilmedi</span></div><div className="lanegrid">{catalog.lanes.map(x=><div className="lane" key={x.id}><strong>{x.id}</strong>{x.title}<small>{x.scope}</small></div>)}</div></section>}
 <footer>v135 hedef mimari · {version} · A0_SAMPLE_ONLY · NO_RELEASE · ACCEPTANCE HOLD</footer></main></div>;
}
