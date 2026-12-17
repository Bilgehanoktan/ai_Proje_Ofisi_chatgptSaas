// Governance-only read-only queue derivation. Node standard library; no product runtime.
function deriveQueue(reg) {
 const t=reg.tasks.map(x=>({...x})),g=reg.gates.map(x=>({...x})),gateIds=new Set(g.map(x=>x.id)),nodes=new Map([...t,...g].map(x=>[x.id,x]));
 if(nodes.size!==t.length+g.length)throw Error("DUPLICATE_ID");
 for(const n of nodes.values())for(const id of n.prerequisites)if(!nodes.has(id))throw Error("UNRESOLVED_DEP:"+n.id+":"+id);
 const visiting=new Set(),visited=new Set(),resolved=new Map();
 function walk(id){if(visiting.has(id))throw Error("CYCLE:"+id);if(visited.has(id))return;visiting.add(id);for(const d of nodes.get(id).prerequisites)walk(d);visiting.delete(id);visited.add(id);}
 for(const id of nodes.keys())walk(id);
 const verified=x=>x.proof_verified===true&&Boolean(x.proof_ref)&&x.proof_snapshot===reg.snapshot_id;
 function satisfied(id){return state(id)==="DONE"&&(gateIds.has(id)||nodes.get(id).completion_scope==="PRODUCT_ACTION");}
 function state(id){if(resolved.has(id))return resolved.get(id);const x=nodes.get(id);let s;
 if(gateIds.has(id))s=x.status==="DONE"?(verified(x)&&x.prerequisites.every(satisfied)?"DONE":"HOLD"):x.status;
 else if(x.mode==="SCOPED_DONE")s=x.proof_ref?"DONE":"HOLD";
 else if(x.mode==="PLANNED")s="PLANNED";
 else if(x.prerequisites.some(d=>!satisfied(d)))s="BLOCKED";
 else if(x.authority_hold)s="HOLD";
 else if(x.completion_verified===true&&verified(x)&&(x.mode==="READ_ONLY_REVIEW"||x.completion_scope==="PRODUCT_ACTION"&&x.dependency_review==="VERIFIED_ALL"&&x.write_scope_verified===true))s="DONE";
 else if(x.active_lease?.verified===true&&x.active_lease.valid_for_snapshot===reg.snapshot_id&&((x.mode==="READ_ONLY_REVIEW"&&x.dependency_review==="READ_ONLY_SCOPE_ONLY")||(x.mode==="GATED_PRODUCT_WORK"&&x.dependency_review==="VERIFIED_ALL"&&x.write_scope_verified===true)))s="IN_PROGRESS";
 else if(x.mode==="READ_ONLY_REVIEW"&&x.dependency_review==="READ_ONLY_SCOPE_ONLY")s="READY";
 else if(x.mode==="GATED_PRODUCT_WORK"&&x.dependency_review==="VERIFIED_ALL"&&x.write_scope_verified===true&&x.authority_hold===false)s="READY";
 else if(["PARTIAL","NOT_RUN"].includes(x.execution_outcome))s=x.execution_outcome;
 else s="HOLD";resolved.set(id,s);return s;}
 for(const x of t){x.execution_state=state(x.id);x.unmet_prerequisites=x.prerequisites.filter(id=>!satisfied(id));x.affected_ids=t.filter(y=>y.prerequisites.includes(x.id)).map(y=>y.id);x.related_gate_dependents=t.filter(y=>(x.review_targets??[]).some(k=>y.prerequisites.includes(k))).map(y=>y.id);x.rank=null;}
 const pr={P0:0,P1:1,P2:2,P3:3};
 const ready=t.filter(x=>x.execution_state==="READY").sort((a,b)=>(pr[a.priority]??99)-(pr[b.priority]??99)||a.order_hint-b.order_hint||Number(Boolean(b.critical_path))-Number(Boolean(a.critical_path))||b.affected_ids.length-a.affected_ids.length||a.id.localeCompare(b.id));
 ready.forEach((x,i)=>x.rank=i+1);
 const stats=Object.fromEntries(["READY","IN_PROGRESS","PARTIAL","BLOCKED","HOLD","DONE","NOT_RUN","PLANNED"].map(s=>[s,t.filter(x=>x.execution_state===s).length]));
 return {tasks:t,ready,stats};
}
function deriveViews(c){
 const d=deriveQueue(c.next_tasks),by=new Map(d.tasks.map(x=>[x.id,x])),rows=[...c.sheets.Fonksiyonlar.rows,...c.sheets["WorkType Ayrı Kapsam"].rows].map(x=>({...x})),cols=c.sheets.Fonksiyonlar.columns;
 const extra=["Yürütme sırası","Yürütülebilirlik","Kritik yol","Ön koşul ID","Etkilenen ID'ler","Sıradaki somut işlem","Paralel çalışma grubu","Sorumlu","Çalışma ortamı","Tekrar gerekli mi?","Son işlem"];
 const vals=x=>[x.rank??"—",x.execution_state,x.critical_path||"MVP kritik yol dışı / ayrı kapsam",x.prerequisites.join("; ")||"—",x.affected_ids.join("; ")||"—",(x.execution_state==="DONE"?"— (operasyonel kapsam kapalı; ürün kabulü ayrı)":x.action),x.group,x.responsible,x.execution_environment,x.repeat,x.last_action];
 if(rows.length!==new Set(rows.map(x=>x["Takip ID"])).size||rows.some(x=>!by.has(x["Takip ID"])))throw Error("FUNCTION_ID_MISMATCH");
 for(const row of rows){const x=by.get(row["Takip ID"]);Object.assign(row,Object.fromEntries(extra.map((k,i)=>[k,vals(x)[i]])));if(cols.includes("Güncel görev durumu"))row["Güncel görev durumu"]=x.execution_state;}
 const qcols=["İş ID","Fonksiyon ID","Öncelik","Özgün durum","İş tipi",...extra,"Açık ön koşul","Kapsam sınırı","MI","Kaynak URL","Güncel görev durumu"];
 const qr=x=>Object.fromEntries(qcols.map((k,i)=>[k,[x.id,x.function_id??"—",x.priority,x.original_status,x.kind,...vals(x),x.unmet_prerequisites.join("; ")||"—",x.scope+(x.authority_hold?" | Yetki/onay HOLD":"")+(x.related_gate_dependents.length?" | İnceleme ile ilişkili (açılmış değil): "+x.related_gate_dependents.join(", "):"")+(x.dependency_review==="PARTIAL_GATE_MAPPING_OTHER_CONDITIONS_REMAIN"?" | Diğer ön koşullar: "+x.dependency_note:""),x.mi,x.source_url,x.execution_state][i]]));
 const view=(title,rs)=>({title,columns:qcols,rows:rs.map(qr)});
 const dash=[...Object.entries(c.metrics).map(([k,v])=>({"Ölçüm":k,"Değer":v,"Sınır":"Mevcut metrik — kabul ayrı"})),...Object.entries(d.stats).map(([k,v])=>({"Ölçüm":k,"Değer":v,"Sınır":"İş adımı; kabul paydası değil"})),{"Ölçüm":"Fonksiyon ID","Değer":rows.length,"Sınır":"Stable IDs"},{"Ölçüm":"Teknik alt işlem","Değer":d.tasks.length-rows.length,"Sınır":"Mevcut CL kapsamı"}];
 const project=name=>({...c.sheets[name],rows:rows.map(x=>Object.fromEntries(c.sheets[name].columns.map(k=>[k,x[k]])))});
 return {...d,views:{"Yönetim Paneli":{title:"Yönetim Paneli",columns:["Ölçüm","Değer","Sınır"],rows:dash},"Sıradaki İşler":view("READY only",d.ready),"Aktif İşler":view("IN_PROGRESS — verified lease",d.tasks.filter(x=>x.execution_state==="IN_PROGRESS")),"Kritik Yol":{...c.sheets["Kritik Yol"],rows:c.sheets["Kritik Yol"].rows.map(row=>({...row,"İlgili iş ID":d.tasks.filter(x=>x.critical_path.startsWith(row["Aşama"]+" ")&&x.execution_state!=="DONE").map(x=>x.id).join("; "),"Tamamlanan iş ID":d.tasks.filter(x=>x.critical_path.startsWith(row["Aşama"]+" ")&&x.execution_state==="DONE").map(x=>x.id).join("; ")}))},"Paralel İşler":view("Independent READY actions — no shared writer authority",d.ready),"Engellenen İşler":view("BLOCKED/HOLD/PARTIAL/NOT_RUN",d.tasks.filter(x=>["HOLD","BLOCKED","PARTIAL","NOT_RUN"].includes(x.execution_state))),"Tamamlanan İşler":view("DONE — only scoped proof",d.tasks.filter(x=>x.execution_state==="DONE")),"Ana Fonksiyonlar":{title:"Ana Fonksiyonlar",columns:cols,rows},"Geçmiş Testler":c.sheets["Geçmiş PASS İncelemesi"],"Arıza ve Bakım":project("Arıza ve Bakım"),"Mimari Eşleme":project("Mimari Eşleme"),"Kaynak Farkları":c.sheets["13 Kaynak Farkı"]}};
}
function materializeWorkbookViews(c){
 const v=deriveViews(c).views;
 if(c.next_tasks.workbook_views_storage?.format==="JSON_POINTER_ALIAS_V1"){
  const aliases=c.next_tasks.workbook_views;
  if(Object.keys(v).length!==Object.keys(aliases).length)throw Error("VIEW_ALIAS_COUNT_MISMATCH");
  for(const [k,view] of Object.entries(v)){
   const alias=aliases[k],expected="#/sheets/"+k.replace(/~/g,"~0").replace(/\//g,"~1");
   if(alias?.$ref!==expected||alias?.row_count!==view.rows.length||JSON.stringify(c.sheets[k])!==JSON.stringify(view))throw Error("VIEW_ALIAS_MISMATCH:"+k);
  }
 }
 const result={...c,next_tasks:{...c.next_tasks,workbook_views:v}};
 delete result.next_tasks.workbook_views_storage;
 return result;
}
module.exports={deriveQueue,deriveViews,materializeWorkbookViews};
if(require.main===module){const fs=require('node:fs');const args=process.argv.slice(2);const path=args.find(x=>!x.startsWith('--'))||'progress/GOAL_INTEGRATION.json';const j=JSON.parse(fs.readFileSync(path,'utf8'));const d=deriveViews(j);console.log(JSON.stringify(args.includes('--materialize')?materializeWorkbookViews(j):args.includes('--views')?d.views:{snapshot:j.next_tasks.snapshot_id,stats:d.stats,ready:d.ready},null,2));}
