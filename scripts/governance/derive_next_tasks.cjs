// Governance-only read-only queue derivation. Node standard library; no product runtime.
function deriveQueue(reg){
  const t=reg.tasks.map(x=>({...x})),g=reg.gates.map(x=>({...x})),nodes=new Map([...t,...g].map(x=>[x.id,x]));
  if(nodes.size!==t.length+g.length)throw Error("DUPLICATE_ID");
  for(const n of nodes.values()){for(const id of n.prerequisites)if(!nodes.has(id))throw Error("UNRESOLVED_DEP:"+n.id+":"+id);}
  const visiting=new Set(),visited=new Set();
  function walk(id){if(visiting.has(id))throw Error("CYCLE:"+id);if(visited.has(id))return;visiting.add(id);for(const d of nodes.get(id).prerequisites)walk(d);visiting.delete(id);visited.add(id);}
  for(const id of nodes.keys())walk(id);
  const resolved=new Map();
  function state(id){if(resolved.has(id))return resolved.get(id);const x=nodes.get(id);let s;if(g.some(y=>y.id===id)){s=x.status==="DONE"&&x.proof_ref&&x.prerequisites.every(d=>state(d)==="DONE")?"DONE":x.status==="DONE"?"HOLD":x.status;}else if(x.mode==="SCOPED_DONE"){s=x.proof_ref?"DONE":"HOLD";}else if(x.mode==="PLANNED")s="PLANNED";else if(x.prerequisites.some(d=>state(d)!=="DONE"))s="BLOCKED";else if(x.authority_hold)s="HOLD";else if(x.active_lease&&x.active_lease.verified===true&&x.active_lease.valid_for_snapshot===reg.snapshot_id)s="IN_PROGRESS";else if(x.mode==="READ_ONLY_REVIEW"&&x.dependency_review==="READ_ONLY_SCOPE_ONLY")s="READY";else if(x.mode==="GATED_PRODUCT_WORK"&&x.dependency_review==="VERIFIED_ALL"&&x.write_scope_verified===true&&x.authority_hold===false)s="READY";else s="HOLD";resolved.set(id,s);return s;}
  for(const x of t){x.execution_state=state(x.id);x.unmet_prerequisites=x.prerequisites.filter(id=>state(id)!=="DONE");x.affected_ids=t.filter(y=>y.prerequisites.includes(x.id)||(x.review_targets??[]).some(k=>y.prerequisites.includes(k))).map(y=>y.id);x.rank=null;}
  const rankPriority={"P0":0,"P1":1,"P2":2,"P3":3};const ready=t.filter(x=>x.execution_state==="READY").sort((a,b)=>(rankPriority[a.priority]??99)-(rankPriority[b.priority]??99)||a.order_hint-b.order_hint||Number(Boolean(b.critical_path))-Number(Boolean(a.critical_path))||b.affected_ids.length-a.affected_ids.length||a.id.localeCompare(b.id));
  ready.forEach((x,i)=>x.rank=i+1);
  const stats=Object.fromEntries(["READY","IN_PROGRESS","PARTIAL","BLOCKED","HOLD","DONE","NOT_RUN","PLANNED"].map(s=>[s,t.filter(x=>x.execution_state===s).length]));
  return {tasks:t,ready,stats};
}
module.exports={deriveQueue};
if(require.main===module){const fs=require('node:fs');const p=process.argv[2]||'progress/GOAL_INTEGRATION.json';const j=JSON.parse(fs.readFileSync(p,'utf8'));const d=deriveQueue(j.next_tasks);console.log(JSON.stringify({snapshot:j.next_tasks.snapshot_id,stats:d.stats,ready:d.ready},null,2));}
