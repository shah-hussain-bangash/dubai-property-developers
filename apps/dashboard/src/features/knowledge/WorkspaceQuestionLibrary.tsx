'use client';
import {useState} from 'react';
import {knowledgeRequest} from '@/services/agentKnowledge';
import type {EvaluationSet} from '@/services/knowledgeEvaluation';
import {parseQuestionLibrary,parseQuestionSet,parseQuestionSetSave,parseQuestionSetRemoval,type QuestionSetSummary} from '@/services/questionLibrary';
import s from './AgentKnowledgePanel.module.css';

export function WorkspaceQuestionLibrary({agent,disabled,perform,getChecks,onLoad}:{agent:string;disabled:boolean;perform:(action:(signal:AbortSignal)=>Promise<void>)=>Promise<void>;getChecks:()=>EvaluationSet;onLoad:(checks:EvaluationSet)=>void}){
 const [name,setName]=useState(''),[rows,setRows]=useState<QuestionSetSummary[]|null>(null),[notice,setNotice]=useState(''),[removing,setRemoving]=useState<string|null>(null);
 const route='/'+agent+'/question-sets';
 async function refresh(){setNotice('');await perform(async signal=>{const result=await knowledgeRequest(route,{},signal);if(signal.aborted)return;setRows(parseQuestionLibrary(result,agent));setNotice('Workspace question library refreshed.');});}
 async function save(){setNotice('');await perform(async signal=>{
  const normalized=name.trim();
  if(!normalized||[...normalized].length>100||/[\x00-\x1f\x7f]/.test(normalized))throw Error('Enter a question-set name between 1 and 100 characters.');
  const checks=getChecks();
  const result=await knowledgeRequest(route,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:normalized,checks})},signal);
  if(signal.aborted)return;
  const saved=parseQuestionSetSave(result,agent,normalized,checks);
  setRows(current=>current===null?null:[saved,...current.filter(item=>item.id!==saved.id)]);
  setNotice('Question set saved to this agent’s workspace. Refresh the library to see all saved sets.');
 });}
 return <section className={s.box} aria-labelledby="workspace-question-title"><h4 id="workspace-question-title">Workspace question library</h4><p>Keep up to 20 named question sets for this agent in the workspace, shared with authorized staff in your organization and retained after restart. Questions and expected answers never become knowledge sources. Save creates a snapshot; identical content and name reuse the same snapshot. Loading replaces your current question draft. Removing a snapshot leaves sources and your current draft unchanged.</p>
 <fieldset disabled={disabled}><label htmlFor="workspace-question-name">Workspace question-set name</label><input id="workspace-question-name" value={name} onChange={event=>{setName(event.target.value);setNotice('');}} placeholder="For example, approved project checks"/><button type="button" className="btn" onClick={()=>void save()}>Save current questions to workspace</button><button type="button" className="btn" onClick={()=>void refresh()}>Refresh workspace question sets</button>
 {rows===null?<p>Refresh to load this agent’s saved question sets.</p>:rows.length===0?<p>No question sets saved in this agent’s workspace.</p>:<ul>{rows.map(row=><li key={row.id}><strong>{row.name}</strong><p>{row.audience==='customer'?'Customer':'Staff'} · {row.case_count} checks · Saved by {row.created_by} · <time dateTime={row.created}>{row.created}</time></p><button type="button" className="btn" onClick={()=>void perform(async signal=>{const value=await knowledgeRequest(route+'/'+row.id,{},signal);if(signal.aborted)return;const saved=parseQuestionSet(value,agent,row.id);onLoad(saved.checks);setName(saved.name);setNotice('Saved questions loaded into the editor. Run checks to see current results.');})}>Load workspace set: {row.name}</button>{removing===row.id?<><span>Remove this saved question set?</span><button type="button" className="btn" onClick={()=>{setRemoving(null);void perform(async signal=>{const value=await knowledgeRequest(route+'/'+row.id,{method:'DELETE'},signal);if(signal.aborted)return;parseQuestionSetRemoval(value);setRows(current=>current?.filter(item=>item.id!==row.id)??null);setNotice('Saved question set removed. Your current draft and sources are unchanged.');});}}>Confirm question-set removal</button><button type="button" className="btn" onClick={()=>setRemoving(null)}>Cancel question-set removal</button></>:<button type="button" className="btn" onClick={()=>setRemoving(row.id)}>Remove workspace set: {row.name}</button>}</li>)}</ul>}
 </fieldset>{notice&&<p role="status">{notice}</p>}</section>;
}
