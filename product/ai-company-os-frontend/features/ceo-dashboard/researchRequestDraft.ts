import {parsePlanProjection} from '../core-review/planProjection';

/** D0 draft only: mirrors the existing Python binder input, not authority or a receipt. */
export function buildResearchRequestDraft(current:unknown,selected:unknown,projectRef:string,key:string){
 if(current!==selected||!current||typeof current!=='object'||!('phase' in current)||current.phase!=='historical'||!('data' in current))return null;
 const plan=parsePlanProjection(current.data);
 // Exact ASCII boundaries from valid_d0_research_project_ref and token; no normalization.
 if(!plan||!projectRef.startsWith('demo-')||projectRef.length>128||/[^A-Za-z0-9_-]/.test(projectRef)||
    !key.length||key.length>128||!/^[A-Za-z0-9]/.test(key)||/[^A-Za-z0-9_.:-]/.test(key))return null;
 return {body:{worktype:'RESEARCH' as const,project_ref:projectRef,plan_ref:plan.plan_id,expected_plan_revision:plan.revision},headers:{'Idempotency-Key':key},decision:'HOLD' as const};
}
