"use strict";
// Governance-only, pinned 26-ID reconciliation. No product runtime, network, or acceptance.
const KEY="h01_planned26_exact_evidence_reconciliation_20261213";
function reconcile(goal, rec, engine) {
  const {deriveQueue,deriveViews}=engine, j=JSON.parse(JSON.stringify(goal)), reg=j.next_tasks;
  if(reg.snapshot_id!==rec.previous_snapshot || j.pins.current_canonical_verified!==rec.canonical) throw Error("STALE_SNAPSHOT_OR_PRODUCT_PIN");
  const before=deriveQueue(reg), expected={READY:0,IN_PROGRESS:0,PARTIAL:0,BLOCKED:5,HOLD:52,DONE:122,NOT_RUN:0,PLANNED:0};
  if(JSON.stringify(before.stats)!==JSON.stringify(expected)||before.tasks.length!==179||reg.gates.length!==26)throw Error("BASELINE_CHANGED");
  const targets=new Set(rec.tasks.map(t=>t.id)), rows=[...j.sheets.Fonksiyonlar.rows,...j.sheets["WorkType Ayrı Kapsam"].rows], by=new Map(rows.map(r=>[r["Takip ID"],r]));
  if(targets.size!==26||rows.length!==141||by.size!==141)throw Error("STABLE_ID_MISMATCH");
  let carried=0;
  for(const t of [...reg.tasks,...reg.gates])if(!targets.has(t.id)&&t.proof_snapshot===rec.previous_snapshot){t.proof_snapshot=rec.snapshot;carried++;}
  reg.snapshot_id=rec.snapshot;reg.canonical=rec.canonical;
  for(const x of rec.tasks){
    const t=reg.tasks.find(t=>t.id===x.id),r=by.get(x.id);
    if(!t||!r||r["Kabul testi / oracle eşlemesi"]!==x.original_oracle||t.completion_verified!==x.previous_claim.completion_verified||t.proof_verified!==x.previous_claim.proof_verified||t.proof_snapshot!==x.previous_claim.proof_snapshot||t.authority_hold!==x.previous_claim.authority_hold)throw Error("PREIMAGE_MISMATCH:"+x.id);
    const gap=x.remaining_criterion, dev=x.reported_dev_scope, fields=x.proof_fields.join("; ");
    Object.assign(t,{proof_ref:rec.proof_url,proof_snapshot:rec.snapshot,proof_verified:false,completion_verified:false,completion_scope:"SCOPED_DEV_EVIDENCE",dependency_review:"PARTIAL_GATE_MAPPING_OTHER_CONDITIONS_REMAIN",action:gap,scope:"D0 kaynak/raporlanan fiziksel DEV eşlendi; özgün ürün/oracle HOLD",last_action:t.last_action+" | 13.12 kanıt eşlemesi: "+dev+"; "+x.source_symbols+"; "+fields+". Kalan: "+gap,repeat:"KOŞULLU — geçerli fiziksel DEV kanıtını tekrarlama; eksik exact oracle/etkilenen kaynak",dev_evidence:{source_path:x.source_path,source_blob:x.source_blob,source_symbols:x.source_symbols,proof_ref:rec.proof_url,proof_blob:rec.proof_blob,proof_fields:x.proof_fields,scope:dev,status:"REPORTED_SCOPED_PASS_SOURCE_REVIEWED_NOT_RERUN",snapshot:rec.snapshot}});
    Object.assign(r,{"Kaynak konumu (inceleme başlangıcı)":x.source_path,"Kaynak blob / doğrulama":x.source_blob+" @ "+rec.canonical+"; D0 semboller okundu; tam byte rehash NOT_RUN","Kesin sınıf/metot/API/DB/event":x.source_symbols,"Mevcut kanıt / tekrar etme":dev+" | "+rec.proof_url+" | "+fields+"; raporlanmış DEV, bu tur NOT_RUN","Kapanan alt kapsam":dev,"Kalan ürün durumu":"HOLD — "+gap,"Sadece kalan iş":gap,"Onarım doğrulaması":"Mevcut oracle: "+x.original_oracle+"; D0 kanıt: "+fields+"; kalan: "+gap,"Bakım olayı durumu":"D0 kaynak/DEV kanıtı eşlendi; gerçek incident/onarım yok; PROD/bağımsız kabul HOLD","Eşleme doğrulama durumu":"SOURCE_SYMBOL_AND_REPORTED_DEV_RECEIPT_MAPPED; exact oracle/real authority NOT_ESTABLISHED","Gerçek kabul durumu":"HOLD — "+gap,"Geçmiş test kanıtı referansı":rec.proof_url,"Onarım yaklaşımı (öneri)":"Mevcut sembolde belirtilen oracle/otorite açığını gider; güvenlik ve rollback sınırı korunur."});
  }
  const after=deriveQueue(reg);
  if(JSON.stringify(before.stats)!==JSON.stringify(after.stats)||after.tasks.some((x,i)=>x.id!==before.tasks[i].id||x.execution_state!==before.tasks[i].execution_state))throw Error("UNEXPECTED_STATE_DELTA");
  const dv=deriveViews(j);
  if(Object.keys(dv.views).length!==12||dv.views["Ana Fonksiyonlar"].rows.length!==141)throw Error("VIEW_SCOPE");
  for(const [k,v] of Object.entries(dv.views))j.sheets[k]=v;
  reg.workbook_views=dv.views;reg.snapshot_summary={...reg.snapshot_summary,counts:after.stats,ready_ids:[],function_count:141,technical_action_count:38,derived_snapshot:true};
  const dr=new Map(dv.views["Ana Fonksiyonlar"].rows.map(x=>[x["Takip ID"],x]));
  for(const r of rows)for(const k of ["Yürütme sırası","Yürütülebilirlik","Kritik yol","Ön koşul ID","Etkilenen ID'ler","Sıradaki somut işlem","Paralel çalışma grubu","Sorumlu","Çalışma ortamı","Tekrar gerekli mi?","Son işlem"])r[k]=dr.get(r["Takip ID"])[k];
  j.sheets["Özet"].rows[0][0]="13.12.2026 • 141 fonksiyon + 38 teknik adım; güncel kuyruk Yönetim Paneli; özgün sınıflama tarihsel";
  j.sheets["Özet"].rows[3].splice(0,4,"Kanonik manifest kaydı (aday eşitliği değil)","634","634","1");
  const summary={...rec,application_status:"APPLIED_LOCAL_DERIVED_VIEWS",stats_before:before.stats,stats_after:after.stats,previous_proof_bindings_carried:carried,carry_rule:"Administrative rebind of previously matching proof references; no new verification or acceptance. Out-of-scope mismatched refs unchanged.",rollback:"Normal scoped governance revert."};
  j[KEY]=summary;j.maintenance.planned26_exact_evidence_mapping={snapshot:rec.snapshot,rows:26,source_symbol_mapped:26,full_behavior_oracle_verified:0,record:"progress/GOAL_INTEGRATION.json#"+KEY};
  const csvNames=["01_dashboard.csv","02_next_tasks.csv","03_active.csv","04_critical_path.csv","05_parallel.csv","06_blocked.csv","07_done.csv","08_functions.csv","09_historical_tests.csv","10_maintenance.csv","11_architecture.csv","12_source_diffs.csv"];
  const csv=v=>"\uFEFF"+[v.columns,...v.rows.map(r=>v.columns.map(k=>r[k]??""))].map(a=>a.map(x=>'"'+String(x).replace(/"/g,'""')+'"').join(",")).join("\r\n")+"\r\n";
  const csvs=Object.fromEntries(Object.values(dv.views).map((v,i)=>["progress/views/"+csvNames[i],csv(v)]));
  return {goal:j,summary,views:dv.views,csvs};
}
module.exports={reconcile};
if(require.main===module){
  const fs=require("node:fs"),path=require("node:path"),cp=require("node:child_process"),crypto=require("node:crypto");
  const root=path.resolve(__dirname,"../.."),read=p=>fs.readFileSync(path.join(root,p),"utf8"),git=(...a)=>cp.execFileSync("git",a,{cwd:root,encoding:"utf8"}).trim();
  const record=JSON.parse(read("progress/EVIDENCE_MATRIX_108_20261213.json")).planned26_exact_reconciliation;
  const mainPath="progress/GOAL_INTEGRATION.json",source=read(mainPath),hash=s=>crypto.createHash("sha1").update("blob "+Buffer.byteLength(s)+"\0").update(s).digest("hex");
  if(hash(source)!==record.goal_preimage_blob||hash(read("scripts/governance/derive_next_tasks.cjs"))!==record.derive_blob)throw Error("PINNED_PREIMAGE_MISMATCH");
  const result=reconcile(JSON.parse(source),record,require("./derive_next_tasks.cjs"));
  console.log(JSON.stringify({snapshot:record.snapshot,stats:result.summary.stats_after,mapped:record.tasks.length,views:Object.keys(result.views).length,applied:process.argv.includes("--apply")},null,2));
  if(process.argv.includes("--apply")){
    if(git("branch","--show-current")!=="planning/master-integration-governance"||git("status","--porcelain"))throw Error("REQUIRE_CLEAN_GOVERNANCE_BRANCH");
    if(git("rev-parse","refs/remotes/origin/integration/product-dev")!==record.canonical)throw Error("FETCH_AND_VERIFY_PRODUCT_HEAD");
    result.goal.pins.governance=git("rev-parse","HEAD");
    const masterPath="progress/MASTER_INTEGRATION_CURRENT.json",master=JSON.parse(read(masterPath));const {tasks,...summary}=result.summary;master[KEY]=summary;
    const mdPath="progress/GOAL_INTEGRATION.md",report="## 2026-12-13 — 26 görev kaynak/DEV kanıt uzlaştırması\n\n26/26 source symbol + report field mapped; 20 prior DEV claims retained separately; 6 external HOLD. Original oracles unresolved, no DONE promotion. 122 DONE / 52 HOLD / 5 BLOCKED / 0 PLANNED; 179 IDs; 12 views. No product test, no acceptance delta. Snapshot: "+record.snapshot+".\n\n";
    const nextMatrix=JSON.parse(read("progress/EVIDENCE_MATRIX_108_20261213.json"));nextMatrix.planned26_exact_reconciliation.application_status="APPLIED_LOCAL_DERIVED_VIEWS";
    const out={[mainPath]:JSON.stringify(result.goal,null,2)+"\n",[masterPath]:JSON.stringify(master,null,2)+"\n",[mdPath]:report+read(mdPath),"progress/EVIDENCE_MATRIX_108_20261213.json":JSON.stringify(nextMatrix,null,2)+"\n",...result.csvs};
    const temps=[];try{for(const [p,c] of Object.entries(out)){const dest=path.join(root,p),tmp=dest+".reconcile-tmp";fs.writeFileSync(tmp,c,{flag:"wx"});temps.push([tmp,dest]);}for(const [tmp,dest] of temps)fs.renameSync(tmp,dest);}finally{for(const [tmp] of temps)if(fs.existsSync(tmp))fs.unlinkSync(tmp);}
    console.log("Local governance files regenerated; review diff and commit separately. No push or acceptance.");
  }
}
