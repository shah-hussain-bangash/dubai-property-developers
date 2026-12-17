import {getApiBaseUrl,getApiCredentials} from '@/lib/config';
export type TaskSummary={id:string;lead_id:string;channel:'email'|'whatsapp';due_at:string;state:'scheduled'|'preparing'|'prepared'|'needs_review'|'cancelled';created:string;created_by:string;preparation_attempts:number;prepared_by:string|null;prepared_at:string|null};
export type ScheduleInput={lead_id:string;contact_first_name:string;channel:'email'|'whatsapp';due_at:string;knowledge_query:string;email?:string;to_e164?:string;last_inbound_at?:string;consent_whatsapp:boolean;customer_replied_since:boolean};
type Citation={document_id:string;title:string;version:number;chunk_id:string;excerpt:string};
type Plan={actions:{task_id:string;lead_id:string;channel:string;draft_text:string;requires_approval:true;send_status:null;approval_id:null;error:null;template:null;citations:Citation[]}[];escalations:{task_id:string;reason:string}[];skipped:{task_id:string;reason:string}[]};
export type SavedTask=TaskSummary&{task:Omit<ScheduleInput,'email'|'to_e164'|'last_inbound_at'>&{task_id:string;status:string;attempts:number;email:string|null;to_e164:string|null;last_inbound_at:string|null};result:{plan:Plan|null;error:string|null}|null};
const invalid=()=>Error('The follow-up response could not be verified. Refresh tasks before trying again.');
function stamp(value:unknown):value is string{return typeof value==='string'&&value.length<=100&&/^\d{4}-\d{2}-\d{2}T.*(Z|[+-]\d{2}:\d{2})$/.test(value)&&Number.isFinite(Date.parse(value));}
function summary(value:unknown):TaskSummary{
 if(!value||typeof value!=='object')throw invalid();const row=value as TaskSummary;
 if(typeof row.id!=='string'||!/^[a-f0-9]{32}$/.test(row.id)||typeof row.lead_id!=='string'||!row.lead_id.trim()||[...row.lead_id].length>100||!['email','whatsapp'].includes(row.channel)||!['scheduled','preparing','prepared','needs_review','cancelled'].includes(row.state)||!stamp(row.due_at)||!stamp(row.created)||typeof row.created_by!=='string'||!row.created_by.trim()||!Number.isSafeInteger(row.preparation_attempts)||row.preparation_attempts<0||row.preparation_attempts>3||!(row.prepared_by===null||typeof row.prepared_by==='string')||!(row.prepared_at===null||stamp(row.prepared_at)))throw invalid();return row;
}
export function parseTaskList(value:unknown):{tasks:TaskSummary[];scheduler_configured:boolean}{
 if(!value||typeof value!=='object')throw invalid();const data=value as {tasks:unknown[];scheduler_configured:boolean;sent:boolean};
 if(data.sent!==false||typeof data.scheduler_configured!=='boolean'||!Array.isArray(data.tasks)||data.tasks.length>200)throw invalid();const tasks=data.tasks.map(summary);if(new Set(tasks.map(row=>row.id)).size!==tasks.length)throw invalid();return {tasks,scheduler_configured:data.scheduler_configured};
}
export function parseTask(value:unknown,id?:string):SavedTask{
 if(!value||typeof value!=='object')throw invalid();const data=value as {task:SavedTask;sent:boolean};if(data.sent!==false)throw invalid();const row=summary(data.task),task=data.task.task,result=data.task.result;
 if((id!==undefined&&row.id!==id)||!task||task.task_id!==row.id||task.lead_id!==row.lead_id||task.channel!==row.channel||!stamp(task.due_at)||Date.parse(task.due_at)!==Date.parse(row.due_at)||typeof task.contact_first_name!=='string'||!task.contact_first_name.trim()||typeof task.knowledge_query!=='string'||[...task.knowledge_query.trim()].length<3||[...task.knowledge_query.trim()].length>1000||typeof task.consent_whatsapp!=='boolean'||typeof task.customer_replied_since!=='boolean'||task.attempts!==0||task.status!=='open'||(row.channel==='email'?typeof task.email!=='string':typeof task.to_e164!=='string'))throw invalid();
 if(['scheduled','preparing','cancelled'].includes(row.state)){if(result!==null)throw invalid();}
 else{
  if(!result||typeof result!=='object')throw invalid();
  if(result.plan===null){if(row.state!=='needs_review'||typeof result.error!=='string'||!result.error.trim())throw invalid();}
  else{
   const plan=result.plan;if(result.error!==null||!Array.isArray(plan.actions)||plan.actions.length>1||!Array.isArray(plan.escalations)||plan.escalations.length>2||!Array.isArray(plan.skipped)||plan.skipped.length>1)throw invalid();
   for(const item of [...plan.escalations,...plan.skipped])if(!item||item.task_id!==row.id||typeof item.reason!=='string'||!item.reason.trim())throw invalid();
   for(const action of plan.actions){if(!action||action.task_id!==row.id||action.lead_id!==row.lead_id||action.channel!==row.channel||action.requires_approval!==true||action.send_status!==null||action.approval_id!==null||action.error!==null||action.template!==null||!Array.isArray(action.citations)||!action.citations.length||action.citations.length>3)throw invalid();for(const c of action.citations)if(!c||typeof c.document_id!=='string'||typeof c.chunk_id!=='string'||typeof c.title!=='string'||!c.title.trim()||c.version!==1||typeof c.excerpt!=='string'||!c.excerpt.trim())throw invalid();if(action.draft_text!==action.citations.map(c=>c.excerpt).join('\n\n'))throw invalid();}
   if(row.state==='prepared'&&(!plan.actions.length||plan.escalations.length||plan.skipped.length))throw invalid();
  }
 }
 return {...row,task,result};
}
export function parseCreatedTask(value:unknown,input:ScheduleInput):SavedTask{
 const row=parseTask(value);if(row.state!=='scheduled'||row.preparation_attempts!==0||['lead_id','contact_first_name','channel','knowledge_query','consent_whatsapp','customer_replied_since'].some(key=>row.task[key as keyof ScheduleInput]!==input[key as keyof ScheduleInput])||Date.parse(row.due_at)!==Date.parse(input.due_at)||(input.channel==='email'?row.task.email!==input.email:row.task.to_e164!==input.to_e164)||(input.last_inbound_at?(!stamp(row.task.last_inbound_at)||Date.parse(row.task.last_inbound_at)!==Date.parse(input.last_inbound_at)):row.task.last_inbound_at!==null))throw invalid();return row;
}
export function parsePreparation(value:unknown):{claimed:number;prepared:number;needs_review:number;discarded:number}{
 if(!value||typeof value!=='object')throw invalid();const data=value as {claimed:number;prepared:number;needs_review:number;discarded:number;sent:boolean};if(data.sent!==false||![data.claimed,data.prepared,data.needs_review,data.discarded].every(n=>Number.isSafeInteger(n)&&n>=0&&n<=25)||data.claimed!==data.prepared+data.needs_review+data.discarded)throw invalid();return data;
}
export function parseTaskRemoval(value:unknown):void{if(!value||typeof value!=='object'||(value as {removed:unknown;sent:unknown}).removed!==true||(value as {sent:unknown}).sent!==false)throw invalid();}
export function dubaiDue(value:string):string{
 const date=new Date(value+'+04:00');if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)||!Number.isFinite(date.getTime())||new Date(date.getTime()+4*3600000).toISOString().slice(0,16)!==value)throw Error('Choose a valid Dubai date and time.');return date.toISOString();
}
export async function followupRequest(path:string,init:RequestInit={},signal?:AbortSignal):Promise<unknown>{
 const response=await fetch(getApiBaseUrl().replace(/\/$/,'')+'/api/v1/followups'+path,{...init,signal,credentials:getApiCredentials(),cache:'no-store',redirect:'error'});
 const data=await response.json().catch(()=>{throw Error('The follow-up service returned an unreadable response.');});
 if(!response.ok){const error=data&&typeof data==='object'?data as {detail?:unknown;error?:{message?:unknown}}:{};throw Error(typeof error.detail==='string'?error.detail:typeof error.error?.message==='string'?error.error.message:'The follow-up request could not finish. Refresh tasks to check.');}return data;
}
