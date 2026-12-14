// H01 2026-12-14: policy-only reconciliation; no product execution or evidence promotion.
// Reuse derive_next_tasks.cjs; preserve source evidence snapshots and every stable ID.
function reconcile(goal, tracker, overlay, deriveViews) {
  const before=deriveViews(goal);
  const expected={READY:0,IN_PROGRESS:0,PARTIAL:0,BLOCKED:5,HOLD:52,DONE:122,NOT_RUN:0,PLANNED:0};
  const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  if(!equal(before.stats,expected)||before.tasks.length!==179||before.views["Ana Fonksiyonlar"].rows.length!==141)
    throw Error("Unexpected task baseline; reconcile newer source before applying.");
  if(goal.next_tasks.snapshot_id!=="2026-12-14-live-5studios-p1-637-651175bc"||
     tracker.rows.length!==24||overlay.policy.independent_iv_required!==false)
    throw Error("Unexpected evidence snapshot or H01 policy.");
  const decision=overlay.decision;
  const actions={
    "E01-09":["Exact version QA / teknik doğrulama ve H01 release kaydı","Exact version QA, teknik kanıt ve H01 release kaydı","Exact sürüm/kanıt, yetkili H01 kararı"],
    "E05-05":[null,"D0 exact scope/tombstone restored. Remaining T07/E10 real same-scope permission, retrieval/erase/release and technical evidence; no separate IV sign-off.","Mevcut retrieval/erase/release ve gerçek yetki kontrolleri"],
    "E07-09":[null,"Same-ID sonuç, QA/teknik kanıt/H01, hata ve provenance","Same-ID sonuç, scope, provenance ve H01 readback"],
    "E07-17":[null,"T09/T10/T11: authorized audit/evidence, QA and H01 decisions, scope/freshness/provenance negatives; independent roots unchanged.","Yetkili kanıt, QA ve H01 kararının aynı scope ile okunması"],
    "E08-05":["Teknik reviewer / kanıt ve custody kontrolü","Teknik reviewer ve exact PR10/46/52 kanıtı; ayrı IV onayı aranmaz","Exact kanıt, scope, custody ve Security şartları"],
    "E08-08":["QA / teknik kanıt doğrulaması","Exact sonuç/provenance/bütçe PASS/FAIL/HOLD doğrulaması","QA PASS tek başına release değildir; exact teknik kanıt ve H01 kararı"],
    "E08-09":["H01 release / no release","Teknik doğrulama sonrası H01 nihai karar; olumsuz kararda release yok","Yetkili H01 nihai release"],
    "E08-13":["W8 C05 teknik kapanış","C08 sonrası C05 teknik kapanış, Security/lisans ve H01","C07/C08/C05 gerçek teknik koşulları ve H01"],
    "WT-XW1-08":["Canonical postcommit teknik doğrulama","Postcommit teknik kanıt, restore fixture ve RT-040/041; ayrı IV onayı yok.","RT-040/041; fixture_restore_07; H01 ve gerçek güvenlik şartları"],
    "WT-OBL-05":["Legal ve teknik kanıt / release engeli","Gerçek Legal yetkisi, teknik kanıt ve H01 kararı; ayrı IV onayı yok.","G04 ve HOB release/verifier rejection oracle; gerçek Legal ve H01 koşulları"],
    "CL07:FULL":["W8 tam teknik kapanış","Owner/preflight → C07 → C08 → C05 teknik kapanış ve H01","Tam gerçek W8 zinciri, Security/lisans ve H01"]
  };
  // Only active text fields. Do not rewrite original status, proof ref, last_action,
  // receipt names, source symbols, existing test/oracle names, or historical evidence.
  function active(v){
    if(typeof v!=="string")return v;
    return v.replace(/ilgili MI\/IV\/H01 kapısı/g,"ilgili MI/QA/H01 ve Security koşulları")
      .replace(/Security\/IV bağımsız/g,"Security bağımsız; IV onayı yok")
      .replace(/Codex fiziksel; IV bağımsız; H01/g,"Codex fiziksel; teknik QA; Security; H01")
      .replace(/Sonuç \/ QA \/ IV/g,"Sonuç / QA / teknik kanıt / H01")
      .replace(/QA\/IV\/H01/g,"QA/teknik kanıt/H01")
      .replace(/QA–IV–Evidence/g,"QA–Teknik Kanıt–H01")
      .replace(/QA\/IV(?=\b)/g,"QA/teknik kanıt")
      .replace(/bağımsız C05/gi,"C05 teknik kapanış")
      .replace(/independent C05/gi,"C05 technical closure")
      .replace(/independent IV HOLD/gi,"technical evidence HOLD; separate IV requirement retired")
      .replace(/ve IV HOLD/g,"ve teknik kabul HOLD; ayrı IV onayı kaldırıldı")
      .replace(/Security\/IV HOLD/g,"Security/teknik kabul HOLD")
      .replace(/Independent IV\/H01/g,"Technical evidence verification / H01");
  }
  const changedTasks=[];
  for(const task of goal.next_tasks.tasks){
    const a=actions[task.id];
    let changed=false;
    for(const key of ["action","responsible","scope","dependency_note","critical_path"]){
      const old=task[key],val=(key==="action"&&a)?a[1]:active(old);
      if(val!==old){task[key]=val;changed=true;}
    }
    if(changed){changedTasks.push(task.id);}
  }
  for(const gate of goal.next_tasks.gates){
    if(gate.id==="T10"||gate.id==="W8-C05"){
      gate.historical_name=gate.name;
      gate.name=overlay.stable_ids[gate.id].name;
      gate.h01_policy_revision=decision;
    }
    for(const k of ["scope","residual","latest_preflight"]){
      if(typeof gate[k]==="string")gate[k]=active(gate[k]);
    }
  }
  goal.next_tasks.policy.independent_iv_required=false;
  goal.next_tasks.policy.qa_technical_evidence_required=true;
  goal.next_tasks.policy.h01_final_acceptance=true;
  goal.next_tasks.policy.policy_ref=decision;
  goal.next_tasks.policy_snapshot="2026-12-14-h01-iv-policy";
  // Evidence snapshot and proof_snapshot pins are intentionally retained.
  goal.metrics.iv="N/A";
  goal.pins.current_canonical_verified=overlay.canonical;
  goal.pins.current_canonical_manifest="39bd7c16e7dc79dd63e62fdd3116fbbc545b3ccd";
  goal.pins.current_canonical_manifest_entries=637;
  goal.pins.reporting="09a1b214a8a9fbc2c8644f77d7ae0ddcedf40463";
  for(const name of ["Fonksiyonlar","WorkType Ayrı Kapsam"]){
    for(const row of goal.sheets[name].rows){
      const a=actions[row["Takip ID"]];
      for(const k of ["Alan","Fonksiyon","Bağlantı","Sadece kalan iş","Bağımlılık / engel","Ölçülebilir çıkış","Türkçe işlev açıklaması","Olası arıza belirtisi","İlk teşhis (öneri)","Onarım yaklaşımı (öneri)","Sıradaki somut işlem","Sorumlu","Kritik yol"])
        if(typeof row[k]==="string")row[k]=active(row[k]);
      if(!a)continue;
      if(a[0])row["Fonksiyon"]=a[0];
      row["Sadece kalan iş"]=a[1];row["Sıradaki somut işlem"]=a[1];
      row["Ölçülebilir çıkış"]=a[2];
      if(["E08-05","E08-08","E08-09","E08-13","WT-XW1-08","WT-OBL-05"].includes(row["Takip ID"])){
        row["Türkçe işlev açıklaması"]=a[0]+": "+a[1]+".";
        row["Olası arıza belirtisi"]="Teknik kanıt veya gerçek yetki eksikken sonuç/release kabul edilir. (Olası belirti; incident iddiası değil.)";
        row["İlk teşhis (öneri)"]="Exact kaynak, scope, verdict, receipt, yetki, provenance ve Security şartlarını kontrol et. Ayrı IV onayı aranmaz.";
        row["Onarım yaklaşımı (öneri)"]="Mevcut QA/verdict/receipt ve release bağlantılarını düzelt; gerçek yetki, güvenlik ve kalıcı kanıtı bypass etme.";
      }
      row["Design Master / ADR bağlantısı"]=(row["Design Master / ADR bağlantısı"]||"")+" | Güncel H01 kararı: "+decision;
      row["Kabul testi / oracle eşlemesi"]=(row["Kabul testi / oracle eşlemesi"]||"")+" | Güncel çıkış: "+a[2];
    }
  }
  for(const row of goal.sheets["T01-T12"].rows)if(row.ID==="T10")row["Teslimat"]=overlay.stable_ids.T10.name;
  for(const row of goal.sheets["Kabul"].rows)if(row.Kriter==="MVP-10"){
    row["Fonksiyon / oracle"]="QA, teknik kanıt doğrulaması ve H01 kararı";row["Kaynak URL"]=decision;
  }
  for(const row of goal.sheets["Teknik Engeller"].rows){
    if(row["Alt iş"]==="Kalan kapı — Bağımsız C05 / kabul"){
      row["Alt iş"]="Kalan kapı — C05 teknik kapanış / H01";
      row["Korunan kanıt / tamamlanan"]="Tarihsel IV 0/7; ayrı IV onayı N/A. Mevcut teknik kanıt korunur.";
      row["Eksik alt madde"]="C05 teknik şartları, Security/lisans ve H01 nihai karar";
    }
    for(const k of ["Alt iş","Eksik alt madde","Çıkış koşulu","MI / rol"])if(typeof row[k]==="string")row[k]=active(row[k]);
  }
  for(const row of goal.sheets["Kritik Yol"].rows)
    for(const k of Object.keys(row))if(typeof row[k]==="string")row[k]=active(row[k]);
  const area20=tracker.rows.find(x=>x.id===20);
  area20.sonraki="Son HEAD tam resmî regresyon, W8 C07/C08/C05 teknik şartları, Security ve H01 kabulü; test sayıları toplanmaz.";
  tracker.current_snapshot.iv_policy_revision={decision,active_metric:"N/A",legacy_metric:"0/7",no_score_or_acceptance_delta:true,canonical:overlay.canonical};
  for(const row of goal.sheets["24 Alan"].rows){
    const tr=tracker.rows.find(x=>String(x.id)===String(row.ID));
    if(!tr)throw Error("Missing area "+row.ID);
    row["Kanonik teknik alan"]=tr.alan;
    row["Tasarım ordinal (korunan)"]=tr.tasarim;
    row["Kaynak ordinal (korunan)"]=tr.kaynak;
    row["Puan baz tarihi"]="2026-12-14";
    row["Güncel kanıt kapsamı"]=tr.kanit;
    row["Sadece kalan iş"]=tr.sonraki;
    row["Güncel kanıt referansı"]=tr.tur_kaniti;
    if(tr.id===15){
      row["Güncel kanıt kapsamı"]+=" | Ayrı IV şartı kaldırıldı; teknik uygulama ve gerçek Security açık.";
      row["Güncel kanıt referansı"]+=" | "+decision;
    }
  }
  for(const row of goal.sheets["Özet"].rows){
    if(!Array.isArray(row))continue;
    if(row[0]==="IV kabulü"){row[0]="Bağımsız IV kabulü (kaldırıldı)";row[1]=row[2]=row[3]="N/A";}
    if(row[0]==="INT-E08")row[1]="QA–Teknik Kanıt–H01";
    if(String(row[0]).startsWith("Kanonik manifest kaydı")){row[1]="637";row[2]="637";row[3]="1";}
    if(typeof row[0]==="string")row[0]=active(row[0]);
  }
  const after=deriveViews(goal);
  if(!equal(before.stats,after.stats)||before.tasks.some((x,i)=>x.id!==after.tasks[i].id||x.execution_state!==after.tasks[i].execution_state||!equal(x.prerequisites,after.tasks[i].prerequisites)))
    throw Error("Unexpected queue state, ID or dependency change");
  if(after.views["Ana Fonksiyonlar"].rows.length!==141||Object.keys(after.views).length!==12)throw Error("view mismatch");
  for(const [k,v] of Object.entries(after.views))goal.sheets[k]=v;
  goal.next_tasks.workbook_views=after.views;
  // Base rows share derived values with all corresponding active views.
  const derived=new Map(after.views["Ana Fonksiyonlar"].rows.map(x=>[x["Takip ID"],x]));
  for(const name of ["Fonksiyonlar","WorkType Ayrı Kapsam"])
    goal.sheets[name].rows=goal.sheets[name].rows.map(x=>derived.get(x["Takip ID"]));
  goal.h01_iv_policy_revision_20261214={decision,policy:overlay.policy,policy_snapshot:goal.next_tasks.policy_snapshot,previous_evidence_snapshot:goal.next_tasks.snapshot_id,changed_task_text_ids:changedTasks,task_counts:after.stats,functions:141,views:12,previous_iv_metric:"0/7",active_iv_metric:"N/A",status_delta:0,acceptance_delta:0,product_tests:0,runtime_implementation:"OPEN"};
  const csv=(cols,rows)=>"\uFEFF"+[cols,...rows.map(x=>cols.map(k=>x[k]??""))].map(row=>row.map(v=>'"'+String(v??"").replace(/"/g,'""')+'"').join(",")).join("\r\n")+"\r\n";
  const areaCols=["ID","Kanonik teknik alan","İlgili entegrasyon / CL","Kaynak URL","Önceki tasarım ordinal","Tasarım ordinal","Tasarım delta","Önceki kaynak ordinal","Kaynak ordinal","Kaynak delta","Puan baz tarihi","Güncel kanıt kapsamı","Sadece kalan iş","Güncel kanıt referansı"];
  const areaRows=goal.sheets["24 Alan"].rows.map(row=>{
    const tr=tracker.rows.find(x=>String(x.id)===String(row.ID));
    return {...row,"Önceki tasarım ordinal":tr.onceki_tasarim,"Tasarım ordinal":tr.tasarim,"Tasarım delta":tr.tasarim_delta,"Önceki kaynak ordinal":tr.onceki_kaynak,"Kaynak ordinal":tr.kaynak,"Kaynak delta":tr.kaynak_delta};
  });
  const functionView=after.views["Ana Fonksiyonlar"],readyView=after.views["Sıradaki İşler"];
  return {goal,tracker,changedTasks,stats:after.stats,functions:functionView.rows.length,views:Object.keys(after.views).length,goalCsv:csv(functionView.columns,functionView.rows),trackerCsv:csv(areaCols,areaRows),nextCsv:csv(readyView.columns,readyView.rows)};
}
module.exports={reconcile};
if(require.main===module){
  const fs=require("node:fs"),path=require("node:path"),cp=require("node:child_process");
  const root=process.argv[2]||".",target=process.argv[3]||root;
  const read=p=>JSON.parse(fs.readFileSync(path.join(root,p),"utf8"));
  const source="progress/GOAL_INTEGRATION.json",trackerPath="progress/DEVELOPMENT_TRACKER_24.json";
  const sha=cp.execFileSync("git",["-C",root,"hash-object",source],{encoding:"utf8"}).trim();
  if(sha!=="c619b70be102e53c762bd5b14f8e6b2c511032e2")throw Error("GOAL preimage changed");
  const derive=require(path.resolve(root,"scripts/governance/derive_next_tasks.cjs"));
  const result=reconcile(read(source),read(trackerPath),read("progress/H01_IV_POLICY_REVISION_20261214.json"),derive.deriveViews);
  const put=(p,v)=>{const out=path.join(target,p);fs.mkdirSync(path.dirname(out),{recursive:true});fs.writeFileSync(out,v,"utf8");};
  put(source,JSON.stringify(result.goal,null,2)+"\n");put(trackerPath,JSON.stringify(result.tracker,null,2)+"\n");
  put("progress/GOAL_INTEGRATION.csv",result.goalCsv);put("progress/DEVELOPMENT_TRACKER_24.csv",result.trackerCsv);put("progress/NEXT_TASKS.csv",result.nextCsv);
  process.stdout.write(JSON.stringify({stats:result.stats,functions:result.functions,views:result.views,changed_task_text_ids:result.changedTasks},null,2)+"\n");
}
