export type SourceQuestion={question:string;source_id:string;title:string;page:number|null};
export function parseQuestionSuggestions(value:unknown,agent:string):SourceQuestion[]{
 if(!value||typeof value!=='object')throw Error('Question suggestions could not be verified. Browse source questions instead.');
 const data=value as {suggestions_only:unknown;sent:unknown;method:unknown};
 if(data.suggestions_only!==true||data.sent!==false||data.method!=='local-question-ranking'||'answered' in value||'text' in value)throw Error('Question suggestions could not be verified. Browse source questions instead.');
 return parseSourceQuestions(value,agent,'staff');
}
export function parseSourceQuestions(value:unknown,agent:string,audience:'staff'|'customer'):SourceQuestion[]{
 const invalid=()=>Error('Source questions could not be verified. Try loading them again.');
 if(!value||typeof value!=='object')throw invalid();
 const data=value as {agent_id:unknown;audience:unknown;questions:SourceQuestion[]};
 if(data.agent_id!==agent||data.audience!==audience||!Array.isArray(data.questions)||data.questions.length>12)throw invalid();
 const seen=new Set<string>();
 for(const item of data.questions){
  if(!item||typeof item.question!=='string'||!item.question.trim()||[...item.question].length>1000||[...item.question].some(c=>c.charCodeAt(0)<32||c.charCodeAt(0)===127)||typeof item.source_id!=='string'||!/^[a-f0-9]{64}$/.test(item.source_id)||typeof item.title!=='string'||!item.title.trim()||[...item.title].length>200||!(item.page===null||(Number.isInteger(item.page)&&item.page>=1&&item.page<=100)))throw invalid();
  const key=item.question.toLowerCase();if(seen.has(key))throw invalid();seen.add(key);
 }
 return data.questions;
}
