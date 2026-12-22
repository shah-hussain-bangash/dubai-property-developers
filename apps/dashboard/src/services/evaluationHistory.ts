import {parseSourceList,type AssignedSource} from './agentKnowledge';
import {parseEvaluationSet,parseEvaluationReport,type EvaluationSet,type EvaluationReport} from './knowledgeEvaluation';
export type RunSummary={id:string;name:string;audience:'staff'|'customer';created:string;created_by:string;evaluated:number;passed:number;failed:number;checks_revision:string;source_revision:string};
export type SavedRun=RunSummary&{checks:EvaluationSet;report:EvaluationReport;knowledge_snapshot:{as_of:string;revision:string;sources:AssignedSource[]}};
const invalid=()=>Error('The saved evaluation could not be verified. Refresh saved evaluations before retrying.');
function summary(value:unknown):RunSummary{
 if(!value||typeof value!=='object')throw invalid();
 const row=value as RunSummary;
 if(typeof row.id!=='string'||!/^[a-f0-9]{32}$/.test(row.id)||typeof row.name!=='string'||!row.name.trim()||[...row.name].length>100||/[\x00-\x1f\x7f]/.test(row.name)||!['staff','customer'].includes(row.audience)||typeof row.created!=='string'||row.created.length>100||!Number.isFinite(Date.parse(row.created))||typeof row.created_by!=='string'||!row.created_by.trim()||![row.evaluated,row.passed,row.failed].every(n=>Number.isSafeInteger(n)&&n>=0&&n<=20)||row.evaluated<1||row.passed+row.failed!==row.evaluated||typeof row.checks_revision!=='string'||!/^[a-f0-9]{64}$/.test(row.checks_revision)||typeof row.source_revision!=='string'||!/^[a-f0-9]{64}$/.test(row.source_revision))throw invalid();
 return row;
}
export function parseRunHistory(value:unknown,agent:string):RunSummary[]{
 if(!value||typeof value!=='object')throw invalid();
 const data=value as {agent_id:string;runs:unknown[]};
 if(data.agent_id!==agent||!Array.isArray(data.runs)||data.runs.length>20)throw invalid();
 const rows=data.runs.map(summary);
 if(new Set(rows.map(row=>row.id)).size!==rows.length)throw invalid();
 return rows;
}
export function parseSavedRun(value:unknown,agent:string,id?:string):SavedRun{
 if(!value||typeof value!=='object')throw invalid();
 const data=value as {agent_id:string;run:SavedRun};
 if(data.agent_id!==agent)throw invalid();
 const row=summary(data.run),checks=parseEvaluationSet(data.run.checks,agent),report=parseEvaluationReport(data.run.report,checks),snapshot=data.run.knowledge_snapshot;
 if((id!==undefined&&row.id!==id)||row.audience!==(checks.audience??'staff')||row.evaluated!==report.evaluated||row.passed!==report.passed||row.failed!==report.failed||!snapshot||snapshot.revision!==row.source_revision||typeof snapshot.as_of!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(snapshot.as_of)||Number(snapshot.as_of.slice(0,4))<1||!Number.isFinite(Date.parse(snapshot.as_of))||new Date(snapshot.as_of).toISOString().slice(0,10)!==snapshot.as_of)throw invalid();
 const sources=parseSourceList({agent_id:agent,sources:snapshot.sources},agent);
 for(const result of report.cases)for(const citation of result.answer.sources){
  const source=sources.find(item=>item.id===citation.source_id);
  if(!source||source.title!==citation.title||source.uri!==citation.uri||(source.kind==='pdf'?citation.page===null:citation.page!==null)||(source.review_by!==null&&source.review_by<snapshot.as_of)||(row.audience==='customer'&&source.customer_safe!==1))throw invalid();
 }
 return {...row,checks,report,knowledge_snapshot:{...snapshot,sources}};
}
export function parseRecordedRun(value:unknown,agent:string,name:string,checks:EvaluationSet):SavedRun{
 const saved=parseSavedRun(value,agent);
 if(saved.name!==name||saved.checks.cases.length!==checks.cases.length||(saved.checks.audience??'staff')!==(checks.audience??'staff')||saved.checks.cases.some((item,i)=>{const expected=checks.cases[i];return item.id!==expected.id||item.question!==expected.question||item.expectation!==expected.expectation||item.expected_excerpt!==expected.expected_excerpt;}))throw invalid();
 return saved;
}
export function downloadSavedRun(run:SavedRun,agent:string):void{
 const url=URL.createObjectURL(new Blob([JSON.stringify({agent_id:agent,run},null,2)],{type:'application/json'}));
 try{const link=document.createElement('a');link.href=url;link.download=agent+'-evaluation-'+run.id+'.json';link.click();}finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
}
