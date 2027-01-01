'use client';
import {useEffect,useRef,useState} from 'react';
import styles from './TaskGuide.module.css';
import FormattedReport from './FormattedReport';

const steps=['Hedefi yaz','Ekibi incele','Onayla','Sonucu izle'];
const jobs=['Araştırma','Analiz','Rapor'];
const starterPrompts=[
  "AI Company OS'u hangi konularda geliştirmeliyiz? En kritik 3 öneriyi sırala.",
  'Sanal ofis ve Komuta Merkezi deneyimini iyileştirmek için 3 somut öneri sun.',
  'Yeni ürün lansmanı için 3 günlük aksiyon planı hazırla.',
];
type Depth='smart'|'fast';
type GuideMode='ollama'|'cmux_auto'|'cmux_codex'|'cmux_agy';
type Plan={key:string;goal:string;team:string[];depth?:Depth;mode?:GuideMode;suggestions?:string[]};
type Result={workitem_id:string;mode?:string;final_report:string;model_name:string;total_tokens:number;
  stages:{role:string;provider?:string;model_name?:string;output_text:string;latency_ms:number}[];qa_verdict:{verdict:string};
  next_suggestions?:string[]};

async function send(body:object){
  const r=await fetch('/api/pilot/guide',{method:'POST',headers:{'Content-Type':'application/json'},
    cache:'no-store',body:JSON.stringify(body)});
  if(!r.ok)throw new Error(String(r.status));
  return r.json();
}

export default function TaskGuide({onDelegate}:{onDelegate?:(text:string)=>void}={}){
  const [goal,setGoal]=useState('');
  const [depth,setDepth]=useState<Depth>('smart');
  const [mode,setMode]=useState<GuideMode>('ollama');
  const [followUp,setFollowUp]=useState('');
  const [contextSummary,setContextSummary]=useState('');
  const [plan,setPlan]=useState<Plan|null>(null);
  const [result,setResult]=useState<Result|null>(null);
  const [step,setStep]=useState(0);
  const [busy,setBusy]=useState(false);
  const [stage,setStage]=useState(0);
  const [seconds,setSeconds]=useState(0);
  const [error,setError]=useState('');
  const locked=useRef(false);
  const field=useRef<HTMLTextAreaElement>(null);

  useEffect(()=>{
    if(!busy||step!==3||!plan)return;
    let stopped=false,waiting=false;
    const start=Date.now();
    const timer=setInterval(async()=>{
      setSeconds(Math.floor((Date.now()-start)/1000));
      if(waiting)return;
      waiting=true;
      try{
        const info=await send({action:'status',key:plan.key});
        if(!stopped&&info.stage)setStage(info.stage);
      }catch{/* The final response may arrive before the last poll. */}
      finally{waiting=false}
    },1000);
    return ()=>{stopped=true;clearInterval(timer)};
  },[busy,step,plan]);

  function reset(clear=false){
    if(locked.current)return;
    if(plan&&step<3)void send({action:'cancel',key:plan.key}).catch(()=>{});
    if(clear){setGoal('');setContextSummary('');setFollowUp('');}
    setPlan(null);setResult(null);setError('');setStep(0);setStage(0);setSeconds(0);
    requestAnimationFrame(()=>field.current?.focus());
  }

  async function propose(overrideGoal?:string, priorContext?:string){
    const text=(overrideGoal??goal).trim();
    if(locked.current||!text)return;
    locked.current=true;setBusy(true);setError('');
    const ctx=(priorContext??contextSummary).trim();
    try{
      const payload:Record<string,unknown>={action:'plan',goal:text,depth,mode};
      if(ctx)payload.follow_up_context=ctx;
      const data=await send(payload);
      if(!data.key||data.team?.length!==3)throw Error();
      setGoal(text);
      if(priorContext!==undefined)setContextSummary(ctx);
      setResult(null);setFollowUp('');setStage(0);setSeconds(0);
      setPlan(data);setStep(1);
    }catch(e){
      const code=e instanceof Error?e.message:'';
      setError(code==='503'?'Ekip eşleştirme servisi geçici olarak yanıt veremedi (503). Backend sürecini yenileyip tekrar deneyin.':
        code==='403'?'İstek reddedildi (403). Sayfayı http://127.0.0.1:3000 adresinden açtığınızdan emin olun.':
        code==='422'?'Hedef metni geçersiz veya çok uzun (422). 1–1500 karakter arası bir hedef yazın.':
        'Ekip önerisi alınamadı. Yerel pilot bağlantısını kontrol edip yeniden deneyin.');
    }
    finally{locked.current=false;setBusy(false)}
  }

  async function execute(){
    if(!plan||step!==2||locked.current)return;
    locked.current=true;setBusy(true);setStep(3);setError('');
    try{
      const data=await send({...plan,action:'approve',approved:true});
      const isCmux=typeof data.mode==='string'&&data.mode.startsWith('cmux');
      if((!isCmux&&!data.all_real_local_model)||data.any_mock_used||!data.final_report?.trim()||
        data.stages?.length!==3||data.qa_verdict?.verdict!=='PASS')throw Error('invalid');
      setResult(data);
    }catch(e){
      const reason=e instanceof Error?e.message:'';
      setError(reason==='410'||reason==='409'?'Öneri süresi doldu veya daha önce kullanıldı. Ekibi yeniden oluşturun.':
        'Sonuç doğrulanamadı. Seçilen motor (Ollama / CMUX) bağlantısını ve görev geçmişini kontrol edin. Otomatik tekrar yapılmadı.');
    }finally{locked.current=false;setBusy(false)}
  }

  function continueWith(nextGoal:string){
    const summary=result?.final_report?.trim().slice(0,700)??contextSummary;
    void propose(nextGoal, summary);
  }

  return <section className={styles.card} data-testid="task-guide" aria-label="Yerel görev">
    <ol className={styles.steps}>{steps.map((s,i)=><li key={s} aria-current={step===i?'step':undefined}>
      <span>{step>i?'✓':i+1}</span>{s}</li>)}</ol>
    <div className={styles.body}>
      <div className={styles.metaBar}>
        <small>
          {mode==='ollama'
            ? `Yerel pilot · Ollama (${depth==='smart'?'Akıllı 7B':'Hızlı 3B'}) · Şirket kayıtlarından ayrı`
            : mode==='cmux_auto'
              ? 'CMUX Otomatik Hibrit (Ollama + Codex + Antigravity) · Şirket kayıtlarından ayrı'
              : mode==='cmux_codex'
                ? 'CMUX · Codex (Salt okunur sandbox) · Şirket kayıtlarından ayrı'
                : 'CMUX · Antigravity · Şirket kayıtlarından ayrı'}
        </small>
        {step<3&&<div className={styles.modeSwitch} role="group" aria-label="Çalışma motoru ve derinlik">
          <button type="button" className={mode==='cmux_auto'?styles.modeActive:''} disabled={busy} onClick={()=>setMode('cmux_auto')}>CMUX Oto</button>
          <button type="button" className={mode==='cmux_codex'?styles.modeActive:''} disabled={busy} onClick={()=>setMode('cmux_codex')}>Codex</button>
          <button type="button" className={mode==='cmux_agy'?styles.modeActive:''} disabled={busy} onClick={()=>setMode('cmux_agy')}>Antigravity</button>
          <button type="button" className={mode==='ollama'&&depth==='smart'?styles.modeActive:''} disabled={busy} onClick={()=>{setMode('ollama');setDepth('smart');}}>Akıllı (7B)</button>
          <button type="button" className={mode==='ollama'&&depth==='fast'?styles.modeActive:''} disabled={busy} onClick={()=>{setMode('ollama');setDepth('fast');}}>Hızlı (3B)</button>
        </div>}
      </div>
      {step===0?<form onSubmit={e=>{e.preventDefault();void propose()}}>
        <h2><label htmlFor="pilot-goal">Ne hazırlayalım?</label></h2>
        <textarea id="pilot-goal" ref={field} data-testid="ceo-directive-input" rows={3} maxLength={1500}
          placeholder="Örn. AI Company OS'u hangi konularda geliştirmeliyiz? veya Yeni ürün için 3 günlük açılış planı hazırla." value={goal}
          disabled={busy} onChange={e=>setGoal(e.target.value)}/>
        <div className={styles.starters} aria-label="Örnek hedefler">
          {starterPrompts.map(p=><button key={p} type="button" className={styles.suggestionBtn} disabled={busy} onClick={()=>setGoal(p)}>{p}</button>)}
        </div>
        {onDelegate&&<button className={styles.primary} type="button" disabled={goal.trim().length<3||busy}
          onClick={()=>onDelegate(goal.trim())}>CEO ile ekip planla</button>}
        <div className={styles.row}><span>Ayrı pilot · Onayınıza kadar model çalışmaz.</span>
          <button className={styles.primary} disabled={!goal.trim()||busy}>{busy?'Ekip hazırlanıyor…':'Ekip öner →'}</button></div>
      </form>:plan&&<>
        <h2>{step===1?'Önerilen ekip':step===2?'Bu görev başlatılsın mı?':busy?'Ekip çalışıyor…':result?'Rapor ve öneriler hazır':'Görev durumu'}</h2>
        <p className={styles.goal}>{plan.goal}</p>
        {contextSummary&&<small className={styles.contextTag}>Önceki rapor bağlamı dahil edildi</small>}
        <div className={styles.team}>{plan.team.map((name,i)=><article key={i}>
          <small>{jobs[i]} {result||stage>i+1?'✓':busy&&stage===i+1?'· Çalışıyor':''}</small>
          <strong>{name}</strong></article>)}</div>
        {step===1&&<p>Hedefinizle eşleşen bu üç uzmanlık, sırasıyla araştırma, analiz ve somut önerili rapor yazımında kullanılacak.</p>}
        {step===2&&<p>Onayınızla seçili motor ({mode==='ollama'?(depth==='smart'?'qwen2.5-coder:7b':'qwen2.5-coder:3b'):mode==='cmux_auto'?'CMUX Hibrit (Ollama + Codex + Antigravity)':mode==='cmux_codex'?'CMUX · Codex':'CMUX · Antigravity'}) üç aşamayı çalıştıracak.</p>}
        {step<3&&<div className={styles.row}><button onClick={()=>reset()}>Hedefi düzenle</button>
          {step===1?<button className={styles.primary} onClick={()=>setStep(2)}>Onaya geç →</button>:
          <button className={styles.primary} data-testid="ceo-dispatch-button" onClick={execute}>Onayla ve çalıştır</button>}</div>}
        {busy&&<p role="status">{stage?jobs[stage-1]+' sürüyor':'Model hazırlanıyor'} · {seconds} sn · Bu ekranı açık tutun.</p>}
        {result&&<div data-testid="ceo-directive-result" aria-live="polite">
          <FormattedReport text={result.final_report} className={styles.report}/>
          <small>{result.model_name} · {result.total_tokens} token · 3 aşama tamamlandı</small>
          {result.next_suggestions&&result.next_suggestions.length>0&&<div className={styles.suggestionsBox} data-testid="guide-next-suggestions">
            <strong>Önerilen sonraki adımlar (tek tıkla devam et):</strong>
            <div className={styles.starters}>
              {result.next_suggestions.map(s=><button key={s} type="button" className={styles.suggestionBtn} disabled={busy} onClick={()=>continueWith(s)}>→ {s}</button>)}
            </div>
          </div>}
          <form className={styles.followUpRow} onSubmit={e=>{e.preventDefault();if(followUp.trim())continueWith(followUp.trim());}}>
            <input type="text" value={followUp} onChange={e=>setFollowUp(e.target.value)} placeholder="Bu sonucun üzerine takip sorusu veya yeni yönerge yazın…" maxLength={600} disabled={busy}/>
            <button type="submit" className={styles.primary} disabled={!followUp.trim()||busy}>Bağlamla devam et →</button>
          </form>
          <details><summary>Çalışma adımları ve görev numarası</summary>
            {result.stages.map((s,i)=><div key={i}><strong>{jobs[i]}{s.model_name?` · ${s.model_name}`:''} · {(s.latency_ms/1000).toFixed(1)} sn</strong>
              <p className={styles.report}>{s.output_text}</p></div>)}
            <small>{result.workitem_id}</small></details>
          <div className={styles.row}><button onClick={()=>reset()}>Hedefi değiştir</button>
          <button className={styles.primary} onClick={()=>reset(true)}>Yeni görev</button></div>
        </div>}
      </>}
      {error&&<div role="alert"><p>{error}</p>{step===3&&<button onClick={()=>reset()}>Hedefe dön</button>}</div>}
    </div>
  </section>
}
