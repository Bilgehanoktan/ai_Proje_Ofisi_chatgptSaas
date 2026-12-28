"use client";
import {useId,useRef,useState} from 'react';
import {readPlanProjection} from '../core-review/planProjection';
import {reviewDraft} from './draftGraph';
import {draftOverview} from './draftOverview';
import PlanGraph from '../graph/PlanGraph';
import {editDraft,emptyDraftHistory,type DraftAction} from './draftHistory';
import styles from './ParallelStudio.module.css';
import DraftInspector from './WorkflowDraftInspector';
import {useSharedSnapshot} from '../data/SharedSnapshotProvider';
import {readStatus} from '../data/projectionRead';
import StudioContextPanel from '../mvp/StudioContextPanel';
import {buildPlaybookPayloadFromDraft} from './workflowPlaybookBridge';
export default function WorkflowDraft(){
 const [draft,setDraft]=useState(emptyDraftHistory),[from,setFrom]=useState(''),[to,setTo]=useState('');
 const [graphPick,setGraphPick]=useState<'from'|'to'|'inspect'>('from');
 const [inspected,setInspected]=useState('plan');
 const [playbookTitle,setPlaybookTitle]=useState('Workflow Studio DAG Akışı');
 const [playbookDept,setPlaybookDept]=useState('operations');
 const [savingPlaybook,setSavingPlaybook]=useState(false);
 const [playbookNotice,setPlaybookNotice]=useState<string|null>(null);
 const {edges,message}=draft;
 const dragSource=useRef<string|null>(null);
 const {planRead}=useSharedSnapshot();
 const historicalPlan=planRead.state.phase==='historical'?planRead.state.data:undefined;
 const sourceId=useId(),targetId=useId(),pbTitleId=useId(),pbDeptId=useId(),base=readPlanProjection(historicalPlan);
 if(!base.ok)return <section className="panel" role="alert">Workflow taslağı · HOLD · {base.reason}</section>;
 const review=reviewDraft(base.plan.tasks,edges);
 const summary=review.ok?draftOverview(review.waves,base.plan.edges.length,edges.length):null;
 function edit(action:DraftAction){if(base.ok)setDraft(current=>editDraft(base.plan.tasks,current,action));}
 function addEdge(source:string,target:string){edit({kind:'add',edge:{from:source,to:target}});}
 async function saveAsPlaybook(){
  if(!base.ok||!review.ok||savingPlaybook)return;
  setSavingPlaybook(true);
  setPlaybookNotice(null);
  try{
   const payload=buildPlaybookPayloadFromDraft({
    title:playbookTitle,
    departmentSlug:playbookDept,
    tasks:base.plan.tasks,
    waves:review.waves,
    baseEdges:base.plan.edges,
    draftEdges:edges,
   });
   const res=await fetch('/api/ceo/operations/playbooks',{
    method:'POST',
    headers:{'Content-Type':'application/json'},
    credentials:'same-origin',
    body:JSON.stringify(payload),
   });
   const data=await res.json().catch(()=>({}));
   if(!res.ok){
    setPlaybookNotice(`Playbook kaydı reddedildi (${res.status}): ${data?.reason??data?.detail??'Hata'}`);
    return;
   }
   setPlaybookNotice(`Playbook kaydedildi: ${data?.playbook?.playbook_id??payload.playbook_id} (${payload.steps.length} adım · auto_execute=False · H01 onayı gerekir)`);
  }catch{
   setPlaybookNotice('Playbook servisine erişilemedi · Tekrar deneyin.');
  }finally{
   setSavingPlaybook(false);
  }
 }
 return <section className={`panel ${styles.studio}`} aria-label="Yerel workflow taslak editörü"><div className="bar"><div><div className="eyebrow">WORKFLOW / DESIGN SANDBOX</div><h2>Bağımlılık tasarım stüdyosu</h2><small>Kanonik plan değişmez · onaylı taslak Playbook olarak kaydedilebilir</small></div><span className="pill">DRAFT · HOLD</span></div>
 <p className="sub" role="status" aria-label="Plan kaynak durumu">{readStatus(planRead.state,{idle:'Backend planı okunmadı',loading:'Backend planı okunuyor',historical:'Backend derleyici yanıtı sabit planla eşleşti · HOLD',hold:'Backend planı reddedildi · HOLD'})}{historicalPlan?' · tarihsel D0':' · çevrimdışı referans'} · gerçek yürütme yok</p>
 <div className="chips" role="group" aria-label="Ortak plan okuma işlemleri"><button type="button" onClick={planRead.read} disabled={planRead.state.phase==='loading'}>Plan kaydını oku</button><button type="button" onClick={planRead.reset} disabled={planRead.state.phase==='idle'}>Ortak planı temizle</button></div>
 <div className={styles.controls}><label htmlFor={sourceId}>Ön koşul<select id={sourceId} value={from} onChange={e=>setFrom(e.target.value)}><option value="">Seçin</option>{base.plan.tasks.map(t=><option key={t.id} value={t.id}>{t.label}</option>)}</select></label><label htmlFor={targetId}>Bağımlı görev<select id={targetId} value={to} onChange={e=>setTo(e.target.value)}><option value="">Seçin</option>{base.plan.tasks.map(t=><option key={t.id} value={t.id}>{t.label}</option>)}</select></label><button type="button" disabled={!from||!to} onClick={()=>addEdge(from,to)}>Taslak bağlantı ekle</button><button type="button" disabled={!draft.past.length} onClick={()=>edit({kind:'undo'})}>Geri al</button><button type="button" disabled={!draft.future.length} onClick={()=>edit({kind:'redo'})}>İleri al</button><button type="button" onClick={()=>{dragSource.current=null;edit({kind:'reset'});setFrom('');setTo('');setGraphPick('from');setInspected('plan');}}>Sıfırla</button></div>
 <p role="status" className="sub">{message||'Bir görevi başka göreve sürükleyerek veya seçim kutularıyla bağlantı ekleyin. Referans bağlantılar korunur.'}</p>
 {summary&&<div className={styles.overview} aria-label="Taslak topoloji özeti"><span>Görev <strong>{summary.taskCount}</strong></span><span>Dalga <strong>{summary.waveCount}</strong></span><span>En geniş dalga <strong>{summary.largestWave}</strong></span><span>Referans bağlantı <strong>{summary.baseEdgeCount}</strong></span><span>Ek bağlantı <strong>{summary.addedEdgeCount}</strong></span></div>}
 {review.ok&&<div className={styles.controls} data-testid="workflow-save-playbook-bar" aria-label="Taslağı Playbook olarak kaydet"><label htmlFor={pbTitleId}>Playbook adı<input id={pbTitleId} type="text" value={playbookTitle} maxLength={160} onChange={e=>setPlaybookTitle(e.target.value)}/></label><label htmlFor={pbDeptId}>Departman<select id={pbDeptId} value={playbookDept} onChange={e=>setPlaybookDept(e.target.value)}><option value="operations">Operasyonlar</option><option value="engineering">Mühendislik</option><option value="research">Araştırma</option><option value="product">Ürün</option><option value="finance">Finans</option><option value="marketing">Pazarlama</option><option value="security">Güvenlik</option></select></label><button type="button" data-testid="workflow-save-playbook-btn" disabled={savingPlaybook||!playbookTitle.trim()} onClick={()=>void saveAsPlaybook()}>{savingPlaybook?'Kaydediliyor…':'Playbook olarak kaydet'}</button></div>}
 {playbookNotice&&<p role="status" className="sub" data-testid="workflow-playbook-notice">{playbookNotice}</p>}
 {review.ok?<div className={styles.waves} role="region" aria-label="Taslak bağımlılık dalgaları" tabIndex={0}>{review.waves.map((wave,i)=><article className={styles.wave} key={i}><strong>Taslak dalga {i+1}</strong>{wave.map(id=><div className={styles.node} key={id} draggable onDragStart={e=>{dragSource.current=id;e.dataTransfer.effectAllowed="link";e.dataTransfer.setData("text/plain",id);}} onDragEnd={()=>{dragSource.current=null;}} onDragOver={e=>{if(dragSource.current){e.preventDefault();e.dataTransfer.dropEffect="link";}}} onDrop={e=>{e.preventDefault();const source=dragSource.current;dragSource.current=null;if(source)addEdge(source,id);}}>{base.plan.tasks.find(t=>t.id===id)?.label??id}<small>HOLD</small></div>)}</article>)}</div>:<p role="alert">Taslak HOLD · {review.reason}</p>}
 {review.ok&&<><div className="chips" role="group" aria-label="Grafikten bağlantı ucu seçimi"><button type="button" aria-pressed={graphPick==='from'} onClick={()=>setGraphPick('from')}>Ön koşulu seç</button><button type="button" aria-pressed={graphPick==='to'} onClick={()=>setGraphPick('to')}>Bağımlıyı seç</button><button type="button" aria-pressed={graphPick==='inspect'} onClick={()=>setGraphPick('inspect')}>Düğümü incele</button></div><PlanGraph tasks={base.plan.tasks} waves={review.waves} links={[...base.plan.edges.map(e=>({...e,kind:'reference' as const})),...edges.map(e=>({...e,kind:'draft' as const}))]} selected={from} secondary={to} onSelect={id=>{setInspected(id);if(graphPick==='from')setFrom(id);else if(graphPick==='to')setTo(id);}} label="Yerel taslak DAG"/><small>Grafik düğmeleri seçili moda göre bağlantı ucunu veya denetçiyi günceller. Bağlantı eklemek için yukarıdaki doğrulamalı ekleme işlemini kullanın.</small></>}
 <DraftInspector tasks={base.plan.tasks} draft={draft} selected={inspected} from={from} to={to} onSelect={setInspected} onSource={setFrom} onTarget={setTo} onRemove={edge=>edit({kind:'remove',edge})}/>
 <StudioContextPanel selection={{kind:'task',id:inspected}}/>
 <h3>Ek taslak bağlantılar · {edges.length}</h3>{edges.length?<ul className={styles.edges}>{edges.map(e=><li key={JSON.stringify(e)}><span>{e.from} → {e.to}</span><button type="button" onClick={()=>edit({kind:'remove',edge:e})}>Kaldır</button></li>)}</ul>:<p className="sub">Ek bağlantı yok.</p>}<p className="sub">Dalga hesabı yalnız tasarım geri bildirimi; kaydedilen Playbooklar H01 onayı olmadan otomatik yürütülmez.</p></section>;
}
