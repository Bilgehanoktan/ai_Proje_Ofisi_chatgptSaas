'use client';
import {useEffect, useState} from 'react';

type Services = {
  period:string; plan_id:string; usage:{tokens:number}; alert_count:number|null;
  providers:{provider:string; connected:boolean}[]; charging_allowed:boolean;
};
type History = {
  operations_halted: boolean;
  consumed_seq: number;
  pending_workitems: Record<string,{directive:string}>;
  dags: {workitem_id:string; task_count:number; stage_count:number; qa_verdict:{verdict:string}; final_report:string}[];
  workers: {worker_id:string; active_tasks:number; capacity:number}[];
  plans: {plan_id:string; ceo_goal:string; project_count:number}[];
  usage: {tokens:number; completed:number};
  budget_ledger:{company_spent_micro_usd:number};
};
type Hit = {entry_id:string; title:string; version:number; source_workitem_id:string; content:string};

export default function CompanyOperations({revision}:{revision:number}) {
  const [services,setServices]=useState<Services|null>(null);
  const [state,setState]=useState<History|null>(null);
  const [reason,setReason]=useState('');
  const [query,setQuery]=useState('');
  const [hits,setHits]=useState<Hit[]>([]);
  const [notice,setNotice]=useState('');
  const [pending,setPending]=useState(false);
  const [refresh,setRefresh]=useState(0);
  useEffect(()=>{
    const abort=new AbortController();
    setServices(null);
    fetch('/api/ceo/services',{cache:'no-store',signal:abort.signal})
      .then(async r=>r.ok?await r.json():null)
      .then(value=>{if(!abort.signal.aborted)setServices(value);})
      .catch(()=>{if(!abort.signal.aborted)setServices(null);});
    fetch('/api/ceo/history',{cache:'no-store',signal:abort.signal})
      .then(async r=>{if(!r.ok) throw Error(); return r.json();})
      .then(data=>{if(!abort.signal.aborted)setState(data);})
      .catch(()=>{if(!abort.signal.aborted){setState(null);setHits([]);}});
    return ()=>abort.abort();
  },[revision,refresh]);
  async function act(action:'plan'|'halt'|'resume'|'search'){
    setPending(true);setNotice('');setHits([]);
    try {
      const search=action==='search';
      const response=await fetch(search?'/api/ceo/knowledge?q='+encodeURIComponent(query.trim()):'/api/ceo/operations/'+action,
        search?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason:reason.trim()})});
      if(!response.ok) throw Error();
      const body=await response.json();
      if(search){setHits(body.items);setNotice(body.items.length+' kayıt bulundu.');}
      else {setReason('');setRefresh(v=>v+1);setNotice('İşlem kaydedildi.');}
    } catch {setNotice('İşlem tamamlanamadı. Oturumunuzu ve erişim yetkinizi kontrol edin.');}
    finally {setPending(false);}
  }
  if(!state) return <section className="panel"><h2>Görev geçmişi</h2><p>Geçmişe erişilemiyor. Yetkili şirket oturumu gerekiyor.</p><button onClick={()=>setRefresh(v=>v+1)}>Yeniden dene</button></section>;
  const waiting=Object.values(state.pending_workitems);
  return <section className="panel" data-testid="company-operations">
    <h2>Görev geçmişi</h2>
    <p>{state.usage.completed} tamamlandı · {waiting.length} izin bekliyor · {state.usage.tokens.toLocaleString('tr-TR')} token · Son olay {state.consumed_seq}</p>
    <p>Proje harcaması {(state.budget_ledger.company_spent_micro_usd/1e6).toLocaleString('tr-TR',{maximumFractionDigits:6})} USD</p>
    {services && <details data-testid="company-services">
      <summary>{services.period} · {services.plan_id} · {services.usage.tokens.toLocaleString('tr-TR')} token</summary>
      <p>{services.providers.length} servis · {services.alert_count ?? '-'} alarm</p>
      {!services.charging_allowed && <p>Tahsilat devre dışı.</p>}
    </details>}
    {state.workers.map(w=><p key={w.worker_id}>{w.worker_id} · {w.active_tasks}/{w.capacity} görev</p>)}
    {waiting.map((w,i)=><p key={i}>Beklemede · {w.directive}</p>)}
    {state.dags.slice(-10).reverse().map(d=><details key={d.workitem_id}>
      <summary>{d.workitem_id} · {d.stage_count}/{d.task_count} aşama · QA {d.qa_verdict.verdict}</summary>
      <p style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{d.final_report}</p></details>)}
    <details><summary>Proje hafızasında ara</summary>
      <input aria-label="Hafıza araması" maxLength={120} value={query} onChange={e=>setQuery(e.target.value)}/>
      <button disabled={pending||query.trim().length<2} onClick={()=>act('search')}>Ara</button>
      {hits.map(h=><details key={h.entry_id}><summary>{h.title} · v{h.version}</summary><p>{h.content}</p><small>{h.source_workitem_id}</small></details>)}
    </details>
    <details><summary>{state.operations_halted?'Yeni görevler durduruldu':'Plan ve yürütme kontrolü'}</summary>
      {state.plans.map(p=><p key={p.plan_id}>{p.ceo_goal} · {p.project_count} proje</p>)}
      <textarea aria-label="Hedef veya işlem gerekçesi" placeholder="Hedef veya işlem gerekçesi" maxLength={400} value={reason} onChange={e=>setReason(e.target.value)}/>
      <button disabled={pending||state.operations_halted||reason.trim().length<3} onClick={()=>act('plan')}>Plan oluştur</button>
      <button disabled={pending||reason.trim().length<3} onClick={()=>act(state.operations_halted?'resume':'halt')}>{state.operations_halted?'Yeni görevlere izin ver':'Yeni görevleri durdur'}</button>
    </details>
    <p role="status">{notice}</p>
  </section>;
}
