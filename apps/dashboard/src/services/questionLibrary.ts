import {parseEvaluationSet,type EvaluationSet} from './knowledgeEvaluation';
export type QuestionSetSummary={id:string;name:string;audience:'staff'|'customer';case_count:number;created:string;created_by:string};
export type SavedQuestionSet=QuestionSetSummary&{checks:EvaluationSet};
const invalid=()=>Error('The workspace question set response could not be verified. Refresh the library before retrying.');
function summary(value:unknown):QuestionSetSummary{
 if(!value||typeof value!=='object')throw invalid();
 const row=value as QuestionSetSummary;
 if(typeof row.id!=='string'||!/^[a-f0-9]{64}$/.test(row.id)||typeof row.name!=='string'||!row.name.trim()||[...row.name].length>100||/[\x00-\x1f\x7f]/.test(row.name)||!['staff','customer'].includes(row.audience)||!Number.isSafeInteger(row.case_count)||row.case_count<1||row.case_count>20||typeof row.created!=='string'||row.created.length>100||!Number.isFinite(Date.parse(row.created))||typeof row.created_by!=='string'||!row.created_by.trim())throw invalid();
 return row;
}
export function parseQuestionLibrary(value:unknown,agent:string):QuestionSetSummary[]{
 if(!value||typeof value!=='object')throw invalid();
 const data=value as {agent_id:string;question_sets:unknown[]};
 if(data.agent_id!==agent||!Array.isArray(data.question_sets)||data.question_sets.length>20)throw invalid();
 const rows=data.question_sets.map(summary);
 if(new Set(rows.map(row=>row.id)).size!==rows.length)throw invalid();
 return rows;
}
export function parseQuestionSet(value:unknown,agent:string,id?:string):SavedQuestionSet{
 if(!value||typeof value!=='object')throw invalid();
 const data=value as {agent_id:string;question_set:SavedQuestionSet};
 if(data.agent_id!==agent)throw invalid();
 const row=summary(data.question_set),checks=parseEvaluationSet(data.question_set.checks,agent);
 if((id!==undefined&&row.id!==id)||row.case_count!==checks.cases.length||row.audience!==(checks.audience??'staff'))throw invalid();
 return {...row,checks};
}
export function parseQuestionSetSave(value:unknown,agent:string,name:string,checks:EvaluationSet):SavedQuestionSet{
 const saved=parseQuestionSet(value,agent);
 if(saved.name!==name||saved.checks.agent_id!==checks.agent_id||(saved.checks.audience??'staff')!==(checks.audience??'staff')||saved.checks.cases.length!==checks.cases.length||saved.checks.cases.some((item,i)=>{const expected=checks.cases[i];return item.id!==expected.id||item.question!==expected.question||item.expectation!==expected.expectation||item.expected_excerpt!==expected.expected_excerpt;}))throw invalid();
 return saved;
}
export function parseQuestionSetRemoval(value:unknown):void{
 if(!value||typeof value!=='object'||Array.isArray(value)||(value as {removed:unknown}).removed!==true)throw invalid();
}
