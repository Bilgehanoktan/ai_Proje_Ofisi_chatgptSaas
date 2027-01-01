'use client';

import {useCallback, useEffect, useRef, useState} from 'react';
import type {DirectiveFlowRecord} from './AgentTaskFlowViewer';
import {reasonLabel, type Routing} from './TeamCoordination';
import styles from './TeamQueue.module.css';

type Profile = {id:string; label:string; fast:string; expert:string};
type TransferAction = 'SUPPORT'|'HANDOFF'|'REVIEW'|'DISCUSS'|'CHALLENGE'|'ESCALATE';
type Transfer = {task:string; source:string; target:string; action:TransferAction; verb?:string; steps:number};
type CollaborationEvent = {verb:string; source?:string; target?:string; note?:string};
export type QueueItem = {
  id:string; goal:string; state:string; version:number; profile:string; done:number; total:number;
  spent:number; budget:number; models:Record<string,number>; requests:Transfer[];
  collaboration_events?:CollaborationEvent[]; issue?:string;
};
type QueueState = {profiles:Profile[]; jobs:QueueItem[]; max_budget:number; running:boolean};
const labels: Record<string,string> = {
  READY:'Sırada', PAUSED:'Duraklatıldı', CANCELLED:'İptal edildi',
  COMPLETED:'Karar Kutusunda', REVISION_REQUIRED:'H01 revizyonu gerekiyor',
};
const errors: Record<string,string> = {
  QUEUE_STALE_VERSION:'Başka bir işlem kuyruğu güncelledi. Liste yenilendi.',
  QUEUE_FIFO:'Önce sıradaki ilk görevi çalıştırın.',
  QUEUE_MODEL_NOT_INSTALLED:'Seçilen model bu sunucuda yüklü değil.',
  QUEUE_PROFILE_CHANGED:'Model profili değişti. Yeni profil ile yeniden planlayın.',
  QUEUE_REQUEST_DENIED:'Ekip kapsamı veya devir sınırı nedeniyle talep engellendi.',
  QUEUE_NO_ELIGIBLE_PEER:'Devir için yetkili başka uzman bulunamadı.',
  QUEUE_BUDGET_EXHAUSTED:'Ayrılan bütçe tavanı doldu; iş güvenli biçimde duraklatıldı. H01 bütçe artırımıyla devam edebilir.',
  QUEUE_ESCALATED_TO_H01:'Ajan konuyu H01 incelemesine taşıdı.',
  DISPATCH_ADMISSION_REQUIRED:'Yürütme onayı bekleniyor veya bu adım daha önce işlendi.',
};
const transferLabels: Record<TransferAction, string> = {
  SUPPORT: 'Destek talebi',
  HANDOFF: 'İş devri',
  REVIEW: 'İnceleme',
  DISCUSS: 'Tartışma',
  CHALLENGE: 'Karşı itiraz',
  ESCALATE: 'H01 eskalasyonu',
};
export function buildBudgetChoices(maxBudget: number, recommendedBudget?: number): number[] {
  const cap = Math.max(40000, Math.min(500000, maxBudget || 40000));
  const base = [40000, 120000, 200000, cap];
  if (recommendedBudget && recommendedBudget >= 40000 && recommendedBudget <= cap) base.push(recommendedBudget);
  return Array.from(new Set(base.filter(v => v <= cap))).sort((a, b) => a - b);
}
export function QueueProgress({job}: {job:QueueItem}) {
  return <div className={styles.progress}>
    <div className={styles.line}><strong>{job.goal}</strong><span>{labels[job.state] ?? job.state}</span></div>
    <progress aria-label="Tamamlanan adımlar" value={job.done} max={job.total}/>
    <div className={styles.line}>
      <small>{job.done} / {job.total} adım</small>
      <small>{Object.entries(job.models).map(([m,n])=>m+' × '+n).join(' · ') || job.profile}</small>
    </div>
    {job.requests.map(r=><p key={r.task}>
      <b>{transferLabels[r.action] ?? r.action}</b> · {r.source} → {r.target} · {r.steps} ek adım
    </p>)}
    {job.collaboration_events && job.collaboration_events.length > 0 && (
      <small data-testid="queue-verb-trail">
        İş birliği izi: {job.collaboration_events.map(e => e.verb).join(' → ')}
      </small>
    )}
    {job.issue && <p role="alert">{errors[job.issue] ?? job.issue}</p>}
  </div>;
}

async function call(path:string, body?:object) {
  const res=await fetch('/api/ceo/ai-ceo/queue'+path,{
    method:body?'POST':'GET', cache:'no-store',
    headers:{'Content-Type':'application/json',Accept:'application/json'},
    body:body ? JSON.stringify(body):undefined,
  });
  const data=await res.json();
  if (!res.ok || res.status===202) {
    const code=String(data.reason ?? data.detail ?? 'Kuyruk isteği reddedildi.');
    throw Error(errors[code] ?? reasonLabel(code));
  }
  return data;
}

export default function TeamQueue({goal,routing,disabled,recommendedBudget,onComplete}:{
  goal:string; routing:Routing; disabled:boolean; recommendedBudget?:number; onComplete:(record:DirectiveFlowRecord)=>void;
}) {
  const [state,setState]=useState<QueueState|null>(null);
  const [profile,setProfile]=useState('');
  const [selectedBudget,setSelectedBudget]=useState<number>(40000);
  const [busy,setBusy]=useState('');
  const [message,setMessage]=useState('');
  const generation=useRef(0);
  const lock=useRef(false);
  const seen=useRef(new Set<string>());
  const active=useRef(true);
  const load=useCallback(async()=>{
    const epoch=generation.current;
    const data:QueueState=await call('');
    if(active.current && generation.current===epoch) setState(data);
    return data;
  },[]);
  useEffect(()=>{
    active.current=true;
    const reset=()=>{
      generation.current++;
      seen.current.clear();
      setState(null);
      setMessage('');
      void load().catch(()=>setState(null));
    };
    reset();
    window.addEventListener('aicos:auth-changed',reset);
    return ()=>{active.current=false;generation.current++;window.removeEventListener('aicos:auth-changed',reset);};
  },[load]);

  useEffect(()=>{
    if(!state?.running) return;
    let stopped=false;
    let timer:ReturnType<typeof setTimeout>;
    const poll=async()=>{
      try {
        const fresh=await load();
        if(!stopped && !fresh.running && fresh.jobs.some(j=>j.state==='READY')) {
          setMessage('Sıra durdu. Bekleyen iş için Tek adım ile kontrol edebilirsiniz.');
        }
      } catch {
        if(!stopped) timer=setTimeout(poll,3000);
      }
    };
    timer=setTimeout(poll,1200);
    return ()=>{stopped=true;clearTimeout(timer);};
  },[state,load]);

  useEffect(()=>{
    if(!state) return;
    const latest=state.jobs.slice().reverse().find(j=>j.state==='COMPLETED'||j.state==='REVISION_REQUIRED');
    if(!latest || seen.current.has(latest.id)) return;
    const epoch=generation.current;
    seen.current.add(latest.id);
    void call('?result_id='+encodeURIComponent(latest.id)).then(data=>{
      if(data.directive_record && active.current && epoch===generation.current) onComplete(data.directive_record);
    }).catch(()=>{seen.current.delete(latest.id);});
  },[state,onComplete]);

  useEffect(()=>{
    if(recommendedBudget && state?.max_budget) {
      setSelectedBudget(Math.min(state.max_budget, Math.max(40000, recommendedBudget)));
    }
  },[recommendedBudget, state?.max_budget]);

  const chosen=state?.profiles.find(p=>p.id===profile) ?? state?.profiles[0];
  const head=state?.jobs.find(j=>j.state==='READY');
  const budgetChoices=buildBudgetChoices(state?.max_budget ?? 40000, recommendedBudget);
  const effectiveBudget=budgetChoices.includes(selectedBudget) ? selectedBudget : budgetChoices[0];
  async function run(action:string, item?:QueueItem) {
    if(lock.current || !state || !chosen) return;
    lock.current=true;
    const epoch=generation.current;
    setBusy(action);
    setMessage('');
    try {
      if(action==='enqueue') {
        await call('/dispatch',{action,directive:goal.trim(),routing,profile:chosen.id,
          total_budget_micro_usd:effectiveBudget,request_id:crypto.randomUUID()});
        setMessage('Görev kaydedildi. Tek adım ilerleyebilir veya sırayı çalıştırabilirsiniz.');
      } else if(action==='run' && head) {
        await call('/run',{id:head.id,version:head.version});
        if(epoch===generation.current) setMessage('Sunucuya iletildi. Tamamlanan işler geçmişe taşınır.');
      } else if(action==='step' && head) {
        await call('/dispatch',{action:'step',id:head.id,version:head.version,
          directive:'queue/'+head.id+'/'+head.version,
          total_budget_micro_usd:Math.max(100,head.budget-head.spent)});
      } else if(action==='topup' && item) {
        const nextCap=Math.min(state.max_budget, Math.max(item.budget + 40000, effectiveBudget));
        await call('/control',{id:item.id, version:item.version, action:'topup', budget_micro_usd:nextCap});
        setMessage(`Bütçe ${nextCap.toLocaleString('tr-TR')} mikro-USD olarak artırıldı ve iş sıraya alındı.`);
      } else if(item) await call('/control',{id:item.id, version:item.version, action});
    } catch(err) {
      setMessage(err instanceof Error ? err.message : 'Kuyruğa ulaşılamadı.');
    } finally {
      try {await load();} catch {setMessage('Kuyruk yenilenemedi. Bağlantıyı kontrol edin.');}
      lock.current=false;
      setBusy('');
    }
  }
  if(!state || !chosen) return null;
  const blocked=!!busy || disabled;
  const pending=state.jobs.filter(j=>['READY','PAUSED'].includes(j.state));
  const history=state.jobs.filter(j=>!['READY','PAUSED'].includes(j.state)).reverse();
  return <section className={styles.queue} aria-label="Kalıcı görev kuyruğu">
    <div className={styles.line}><h3>Kalıcı görev kuyruğu</h3>
      <small>{pending.length} bekleyen · {history.length} kapanan</small></div>
    <p>Sırayı çalıştırdığınızda sunucu, sekme kapansa da mevcut işleri sürdürür. Oturum biterse veya sunucu yeniden başlarsa son kayıttan devam edebilirsiniz.</p>
    <div className={styles.tools}>
      <label>Model profili
        <select value={chosen.id} disabled={!!busy} onChange={e=>setProfile(e.target.value)}>
          {state.profiles.map(p=><option key={p.id} value={p.id}>{p.label}</option>)}
        </select>
      </label>
      <label>Bütçe tavanı
        <select data-testid="queue-budget-select" value={effectiveBudget} disabled={!!busy}
          onChange={e=>setSelectedBudget(Number(e.target.value))}>
          {budgetChoices.map(b=><option key={b} value={b}>
            {b.toLocaleString('tr-TR')} mikro-USD{b===recommendedBudget?' (Önerilen)':''}
          </option>)}
        </select>
      </label>
      <button type="button" data-testid="queue-add" disabled={blocked||goal.trim().length<3}
        onClick={()=>void run('enqueue')}>Kuyruğa ekle</button>
      <button type="button" disabled={!head||!!busy||state.running} onClick={()=>void run('step')}>Tek adım</button>
      <button type="button" disabled={!head||!!busy||state.running} onClick={()=>void run('run')}>
        {state.running?'Sunucuda çalışıyor…':'Sırayı çalıştır'}
      </button>
    </div>
    <small aria-live="polite">{busy?'İşleniyor…':message}</small>
    {pending.map(job=><article key={job.id}>
      <QueueProgress job={job}/>
      <div className={styles.tools}>
        <button type="button" disabled={!!busy} onClick={()=>void run(job.state==='PAUSED'?'resume':'pause',job)}>
          {job.state==='PAUSED'?'Sıraya geri al':'Duraklat'}</button>
        {job.issue==='QUEUE_BUDGET_EXHAUSTED' && state.max_budget > job.budget && (
          <button type="button" data-testid={`queue-topup-${job.id}`} disabled={!!busy}
            onClick={()=>void run('topup', job)}>Bütçeyi Artır ve Devam Et</button>
        )}
        <button type="button" disabled={!!busy} onClick={()=>void run('cancel',job)}>İptal et</button>
      </div>
    </article>)}
    {history.length>0&&<details><summary>Geçmiş görevler ({history.length})</summary>
      {history.map(job=><article key={job.id}><QueueProgress job={job}/></article>)}
    </details>}
  </section>;
}
