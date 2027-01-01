"use client";
import {useEffect, useState} from 'react';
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
import {isSyntheticAtriumPreview, type OfficePreviewMode} from '../office/atrium3d/previewMode';
import CeoCommandHeroPanel from './CeoCommandHeroPanel';
import AiCeoExecutiveCenterPanel from './AiCeoExecutiveCenterPanel';
import CeoDecisionBoxPanel from './CeoDecisionBoxPanel';
import AgentCatalog267Panel from './AgentCatalog267Panel';
import AgentOperationsCenter from './AgentOperationsCenter';
import TechnicalAuditPanel from './TechnicalAuditPanel';
import ExecutiveSectionOverview, {hasExecutiveOverview} from './ExecutiveSectionOverview';
import ProactiveAdvisorPanel from './ProactiveAdvisorPanel';
import OperationalControlsPanel from './OperationalControlsPanel';
import OperationsSuitePanel from './OperationsSuitePanel';
import ArtifactArchivePanel from './ArtifactArchivePanel';
import AgentScorecardPanel from './AgentScorecardPanel';
import CommsDraftsPanel from './CommsDraftsPanel';
import LiveEventsPanel from './LiveEventsPanel';
import WorkTypeRunnerPanel from './WorkTypeRunnerPanel';
import CompanyGoalsPanel from './CompanyGoalsPanel';
import LiveProjectsPanel from './LiveProjectsPanel';
import MetricsStrip from '../../components/dashboard/MetricsStrip';
import OfficePanel,{type Display,type SnapshotFloor} from '../../components/dashboard/OfficePanel';
import AgentDetail,{RoleButton,type Role} from '../../components/dashboard/AgentDetail';
import OperationPanel,{type Panel} from '../../components/dashboard/OperationPanel';
import DevelopmentReviewPanel from '../../components/dashboard/DevelopmentReviewPanel';
import FinanceStudio from '../finance/FinanceStudio';
import LiveBudgetMeterPanel from '../finance/LiveBudgetMeterPanel';
import SecurityStudio from '../security/SecurityStudio';
import AuthorityGuardPanel from '../security/AuthorityGuardPanel';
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
const version='ATRIUM-UI-20261226 · H01 (IV N/A) · 23 Bölge HQ';
const layoutKey=`${fixture.layout_revision}:${core.layout.revision}`;
// Key resets all controlled presentation state when static layout or entry view changes.
export default function Dashboard({initialView,previewMode=null}:{initialView:'overview'|'office';previewMode?:OfficePreviewMode}){
 return <DashboardView key={`${initialView}:${previewMode??'live'}:${layoutKey}`} initialView={initialView} previewMode={previewMode}/>;
}
function DashboardView({initialView,previewMode=null}:{initialView:'overview'|'office';previewMode?:OfficePreviewMode}){
 const officeOnly=initialView==='office';
 const isAtriumPreview=officeOnly&&isSyntheticAtriumPreview(previewMode);
 const [view,setView]=useState('Genel Bakış');
 const [ceoSection,setCeoSection]=useState<CeoSection>('summary');
 const [workSection,setWorkSection]=useState<WorkSection>('projects');
 const [floorId,setFloorId]=useState(fixture.floors[0].id);
 const [panel,setPanel]=useState<Panel>('Ajanlar');
 const [selected,setSelected]=useState<Selection>(null);
 const [detail,setDetail]=useState('Genel Bakış');
 const [display,setDisplay]=useState<Display>('scene');
 const [ceoRefresh,setCeoRefresh]=useState(0);
 const [guidedGoal,setGuidedGoal]=useState<{text:string}>();
 const [showDebug,setShowDebug]=useState(false);
 useEffect(()=>{if(typeof window!=='undefined'){setShowDebug(new URLSearchParams(window.location.search).get('debug')==='1');}},[]);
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
 {!officeOnly&&<aside className="sidebar"><div className="brand"><span className="mark">◈</span><div>AI COMPANY OS<small>CEO · 267 Ajan · Çok Katlı</small></div></div><div className="navlabel">OPERASYON MERKEZİ</div><Navigation items={ui.nav.map(([name,icon])=>[name,icon] as const)} current={currentView} onNavigate={name=>name==='Sanal Ofis'?window.location.assign('/office'):navigate(name)}/><div className="profile"><span className="avatar">H01</span><div><strong>İnsan CEO</strong><small>Nihai Otorite · H01</small></div></div></aside>}
 <main id="main-content" tabIndex={-1}><header className="topline"><div><div className="eyebrow">AI COMPANY OS</div><h1>{currentView==='Genel Bakış'?'Komuta Merkezi':currentView}</h1><div className="sub">İnsan CEO (H01) · 18 Departman · 267 Uzman Ajan · Çok Katlı Sanal Ofis</div></div><div className="chips"><CeoSessionBar onAuthChanged={()=>setCeoRefresh(v=>v+1)}/><ThemeToggle/>{officeOnly&&<Link className="action-link" href="/">← Komuta Merkezi</Link>}{!officeOnly&&currentView!=='Sanal Ofis'&&<Link className="action-link" href="/office">Sanal Ofis ↗</Link>}{isAtriumPreview?<span className="pill" data-testid="atrium-preview-header-pill">ÖNİZLEME · SENTETİK · SALT OKUNUR</span>:<span className="pill pill-live">● Yerel Ollama · $0</span>}</div></header>
 {ceo&&<SectionSwitcher label="CEO bölümleri" options={ceoSections} current={ceoSection} onChange={changeCeoSection}/>}
 {work&&<SectionSwitcher label="İş ve Denetim bölümleri" options={workSections} current={workSection} onChange={changeWorkSection}/>}
 {ceo&&ceoSection==='summary'&&<><AiCeoExecutiveCenterPanel guidedGoal={guidedGoal} refreshSignal={ceoRefresh} onOpenCatalog={()=>navigate('AI Çalışanlar')} onOpenDecisions={()=>navigate('Karar Kutusu')} onDataChanged={()=>setCeoRefresh(v=>v+1)}/><details className="legacy-drawer"><summary><span>Manuel Görev Atama, Belge Eki &amp; Gelişmiş Model Seçimi</span><small>İsteğe bağlı manuel kontrol</small></summary><div className="legacy-drawer-body"><TaskGuide onDelegate={text=>setGuidedGoal({text})}/><CeoCommandHeroPanel key={`hero-${ceoRefresh}`} onOpenCatalog={()=>navigate('AI Çalışanlar')} onOpenDecisions={()=>navigate('Karar Kutusu')} onDataChanged={()=>setCeoRefresh(v=>v+1)}/></div></details><CeoDecisionBoxPanel refreshSignal={ceoRefresh} onResolved={()=>setCeoRefresh(v=>v+1)}/><ProactiveAdvisorPanel onOpenDecisions={()=>navigate('Karar Kutusu')} onOpenCatalog={()=>navigate('AI Çalışanlar')} onOpenFinance={()=>navigate('SaaS ve Finans')}/><details className="legacy-drawer"><summary>Görev geçmişi ve kullanım</summary><CompanyOperations revision={ceoRefresh}/></details><section className="panel office-shortcut-card" aria-label="Sanal Ofis özeti"><div className="bar"><div><div className="eyebrow">ÇOK KATLI SANAL OFİS</div><h2>3D &amp; 2D Sanal Ofis Sahnesi</h2><p className="sub">Katları, aktif ajanları, asansör portal geçişlerini ve paralel dalga yürütücüyü ayrı ofis ekranında odakla yönetin.</p></div><div className="chips"><Link className="btn-accent action-link" href="/office">Tam Ekran Sanal Ofisi Aç ↗</Link><button type="button" onClick={()=>changeCeoSection('operations')}>Operasyonlar Sekmesinde Göster</button></div></div></section>{showDebug&&<details className="legacy-drawer"><summary><span>Sistem Durumu, Pilot &amp; D0 Tanılama Stüdyoları</span><small>Teknik mod (?debug=1)</small></summary><div className="legacy-drawer-body"><div className="exec-secondary-grid"><LivePilotOfficePanel compact/><CommercialActivationPanel/></div><SnapshotStrip/><MetricsStrip/><OperationalReadback/><ResearchRequestPanel/><ResearchWorkItemProjectionPanel/><LiveStudiosPanel/><SharedSnapshotPanel/><section className="panel" aria-label="Yönetim bağlamı"><div className="bar"><h2>Şirket yönetim bağlamı</h2><span className="pill">18 Departman · 267 Uzman Katalog</span></div><p className="sub">Dört çekirdek rol şablonu başlangıç omurgasıdır; 18 departmanlı 267 uzman profiline AI Çalışanlar menüsünden erişebilirsiniz.</p><div className="sectiongrid">{ui.roles.map(r=><article className="item" key={r.id}><h3>{r.department}</h3><p>{r.name} · {r.description}</p><small>Çekirdek rol omurgası</small></article>)}</div><div className="chips"><button type="button" onClick={()=>navigate('AI Çalışanlar')}>267 Uzman Ajan Kataloğu</button><button type="button" onClick={()=>navigate('Hedefler')}>Hedef kataloğu</button><button type="button" onClick={()=>navigate('Karar Kutusu')}>Karar kutusu</button></div></section></div></details>}</>}
 {officeOnly&&(isAtriumPreview?<MultiFloorOfficeCenter key={`office-${ceoRefresh}`} previewMode="atrium3d"/>:<><MultiFloorOfficeCenter key={`office-${ceoRefresh}`} previewMode={previewMode}/>{showDebug&&<details className="legacy-drawer"><summary><span>Pilot Durumu, D0 Statik Kat Planı &amp; Geometri İnceleyici</span><small>Teknik mod (?debug=1)</small></summary><div className="legacy-drawer-body"><LivePilotOfficePanel compact/><SnapshotStrip/><div className="workspace"><OfficePanel floors={fixture.floors} floorId={floorId} onFloor={changeFloor} display={display} onDisplay={changeDisplay} officeOnly={officeOnly} stations={stationList()} demoFloor={demoFloor} layoutRevision={String(core.layout.revision)} snapshotRevision={String(fixture.layout_revision)} geometryReason={demoLayout.ok?'Kat bulunamadı':demoLayout.reason}/><OperationPanel panel={panel} onPanel={setPanel} stations={stationList()} detail={details}/></div><LifecycleReadback key={"terminal-"+floorId} context="office"/><LifecyclePrefixReadback key={floorId} context="office"/></div></details>}</>)}
 {ceo&&ceoSection==='operations'&&<><MultiFloorOfficeCenter compact key={`mf-ops-${ceoRefresh}`}/><AgentOperationsCenter key={`aoc-ops-${ceoRefresh}`}/><OperationsSuitePanel initialTab="rag"/>{showDebug&&<details className="legacy-drawer"><summary><span>D0 Statik Ofis Paneli &amp; Workbench Yaşam Döngüsü</span><small>Teknik mod (?debug=1)</small></summary><div className="legacy-drawer-body"><div className="workspace"><OfficePanel floors={fixture.floors} floorId={floorId} onFloor={changeFloor} display={display} onDisplay={changeDisplay} officeOnly={officeOnly} stations={stationList()} demoFloor={demoFloor} layoutRevision={String(core.layout.revision)} snapshotRevision={String(fixture.layout_revision)} geometryReason={demoLayout.ok?'Kat bulunamadı':demoLayout.reason}/><OperationPanel panel={panel} onPanel={setPanel} stations={stationList()} detail={details}/></div><WorkbenchLifecyclePanel/></div></details>}</>}
 {ceo&&ceoSection==='evidence'&&(showDebug?<><SharedSnapshotPanel audit/><LifecycleReadback context="ceo"/><LifecyclePrefixReadback context="ceo"/><CorePreview/><MvpDiagnosticsPanel/><OutboxProjectionPanel/><AdmissionProjectionPanel/><ProjectionReadbackCenter key={currentView} view={currentView}/><PlanProgressPanel/><section className="panel bottom"><div className="bar"><h2>Geliştirme çalışma hatları</h2><span className="sub">Kaynak adayı · kabul edilmedi</span></div><div className="lanegrid">{catalog.lanes.map(x=><div className="lane" key={x.id}><strong>{x.id}</strong>{x.title}<small>{x.scope}</small></div>)}</div></section></>:<><ArtifactArchivePanel/><AgentScorecardPanel/></>)}
 {ceo&&ceoSection==='evidence'&&!showDebug&&<TechnicalAuditPanel key={`ta-ev-${ceoRefresh}`}/>}
 {work&&workSection==='projects'&&<><LiveProjectsPanel onOpenWorkflow={()=>changeWorkSection('workflow')} onNavigate={navigate}/>{showDebug&&<details className="legacy-drawer"><summary><span>Eski D0 Proje Stüdyosu (Çevrimdışı Referans Planı)</span><small>Teknik mod (?debug=1)</small></summary><div className="legacy-drawer-body"><ProjectStudio/></div></details>}</>}
 {work&&workSection==='workflow'&&<WorkflowDraft/>}
 {work&&workSection==='audit'&&<><ArtifactArchivePanel/><AgentScorecardPanel/>{showDebug&&<details className="legacy-drawer"><summary><span>D0 Denetim Kataloğu, Yaşam Döngüsü &amp; Projeksiyonlar</span><small>Teknik mod (?debug=1)</small></summary><div className="legacy-drawer-body"><SharedSnapshotPanel audit/><section className="panel"><h2>{currentView} · Durum kataloğu</h2><div className="sectiongrid">{presentCatalogRows(currentView,sections,ui.sections).map(x=><article className="item" key={x.title}><h3>{x.title}</h3><p>{x.description}</p><div className="status">{x.status}</div></article>)}</div></section><CorePreview/><DevelopmentReviewPanel mode="review"/><LifecycleReadback context="workflow"/><LifecyclePrefixReadback context="workflow"/><ProjectionReadbackCenter key={currentView} view={currentView}/><section className="panel bottom"><div className="bar"><h2>Geliştirme çalışma hatları</h2><span className="sub">Kaynak adayı · kabul edilmedi</span></div><div className="lanegrid">{catalog.lanes.map(x=><div className="lane" key={x.id}><strong>{x.id}</strong>{x.title}<small>{x.scope}</small></div>)}</div></section></div></details>}<TechnicalAuditPanel key={`ta-work-${ceoRefresh}`}/></>}
 {!ceo&&!officeOnly&&!work&&hasExecutiveOverview(currentView)&&<ExecutiveSectionOverview view={currentView} onNavigate={navigate}/>}
 {!ceo&&!officeOnly&&!work&&currentView==='AI Çalışanlar'&&<><AgentCatalog267Panel key={`cat-${ceoRefresh}`} onAgentHired={()=>setCeoRefresh(v=>v+1)}/><AgentOperationsCenter key={`aoc-staff-${ceoRefresh}`}/>{showDebug&&<section className="panel"><h2>Çekirdek rol şablonları (D0)</h2><AgentDirectory roles={ui.roles} selected={role?.id} onSelect={openRole}/>{details}</section>}</>}
 {!ceo&&!officeOnly&&!work&&currentView==='Karar Kutusu'&&<><CeoDecisionBoxPanel refreshSignal={ceoRefresh} onResolved={()=>setCeoRefresh(v=>v+1)}/><CommsDraftsPanel/></>}
 {!officeOnly&&currentView==='SaaS ve Finans'&&<><LiveBudgetMeterPanel/><CommercialActivationPanel/>{showDebug&&<FinanceStudio/>}</>}
 {!officeOnly&&currentView==='Güvenlik'&&<><AuthorityGuardPanel/><TechnicalAuditPanel key={`ta-sec-${ceoRefresh}`}/><OperationsSuitePanel initialTab="readiness"/></>}
 {!officeOnly&&currentView==='Raporlar'&&<><ArtifactArchivePanel/><AgentScorecardPanel/></>}
 {!officeOnly&&showDebug&&['Güvenlik','Raporlar'].includes(currentView)&&<SecurityStudio key={currentView} initialTab={currentView==='Raporlar'?'evidence':'controls'}/>}
 {!officeOnly&&currentView==='Beceriler'&&<><OperationsSuitePanel initialTab="playbooks"/>{showDebug&&<CapabilityReadback/>}</>}
 {!ceo&&!officeOnly&&!work&&currentView==='WorkType'&&<WorkTypeRunnerPanel onNavigate={navigate} onDataChanged={()=>setCeoRefresh(v=>v+1)}/>}
 {!ceo&&!officeOnly&&!work&&currentView==='Hedefler'&&<CompanyGoalsPanel onNavigate={navigate}/>}
 {!ceo&&!officeOnly&&!work&&currentView==='Olaylar'&&<LiveEventsPanel onNavigate={navigate}/>}
 {!officeOnly&&currentView==='Tercihler'&&<OperationalControlsPanel/>}
 {showDebug&&currentView==='Sanal Ofis'&&!isAtriumPreview&&<OfficeDecorPanel key={floorId}/>}
 {!ceo&&!officeOnly&&!work&&showDebug&&<details className="legacy-drawer"><summary><span>Teknik D0 Katalog, Projeksiyon &amp; Geliştirme Hatları</span><small>Teknik mod (?debug=1)</small></summary><div className="legacy-drawer-body"><section className="panel"><h2>{currentView} · Teknik D0 kataloğu</h2><div className="sectiongrid">{presentCatalogRows(currentView,sections,ui.sections).map(x=><article className="item" key={x.title}><h3>{x.title}</h3><p>{x.description}</p><div className="status">{x.status}</div></article>)}</div></section>{['Güvenlik','Olaylar'].includes(currentView)&&<CorePreview/>}{currentView==='SaaS ve Finans'&&<><AdmissionProjectionPanel/><LifecycleReadback context="finance"/><LifecyclePrefixReadback context="finance"/></>}{['Güvenlik','Raporlar'].includes(currentView)&&<><OutboxProjectionPanel key={currentView}/><LifecycleReadback key={currentView} context="security"/><LifecyclePrefixReadback key={"prefix-"+currentView} context="security"/></>}{currentView==='Beceriler'&&<LifecyclePrefixReadback context="capability"/>}<ProjectionReadbackCenter key={currentView} view={currentView}/><section className="panel bottom"><div className="bar"><h2>Geliştirme çalışma hatları</h2><span className="sub">Kaynak adayı · kabul edilmedi</span></div><div className="lanegrid">{catalog.lanes.map(x=><div className="lane" key={x.id}><strong>{x.id}</strong>{x.title}<small>{x.scope}</small></div>)}</div></section></div></details>}
 {showDebug&&officeOnly&&!isAtriumPreview&&<ProjectionReadbackCenter key={'Sanal Ofis:'+floorId} view="Sanal Ofis"/>}
 <footer>AI Company OS · {version} · QA + Teknik Kanıt → H01 · Yerel PostgreSQL &amp; Ollama Aktif · Fail-Closed Koruma</footer></main></div>;
}
