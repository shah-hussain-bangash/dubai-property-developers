'use client';
import {useState} from 'react';
import {knowledgeRequest} from '@/services/agentKnowledge';
import type {EvaluationSet} from '@/services/knowledgeEvaluation';
import {parseRunHistory,parseSavedRun,parseRecordedRun,downloadSavedRun,type RunSummary,type SavedRun} from '@/services/evaluationHistory';
import {parseQuestionSetRemoval} from '@/services/questionLibrary';
import s from './AgentKnowledgePanel.module.css';

export function EvaluationHistory({agent,disabled,perform,getChecks}:{agent:string;disabled:boolean;perform:(action:(signal:AbortSignal)=>Promise<void>)=>Promise<void>;getChecks:()=>EvaluationSet}){
 const [name,setName]=useState(''),[rows,setRows]=useState<RunSummary[]|null>(null),[selected,setSelected]=useState<SavedRun|null>(null),[notice,setNotice]=useState(''),[removing,setRemoving]=useState<string|null>(null);
 const route='/'+agent+'/evaluation-runs';
 async function record(){setNotice('');await perform(async signal=>{
  const normalized=name.trim();
  if(!normalized||[...normalized].length>100||/[\x00-\x1f\x7f]/.test(normalized))throw Error('Enter an evaluation run name between 1 and 100 characters.');
  const checks=getChecks();
  const result=await knowledgeRequest(route,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:normalized,checks})},signal);
  if(signal.aborted)return;
  setSelected(parseRecordedRun(result,agent,normalized,checks));setRows(null);setNotice('Evaluation completed and saved. Refresh saved evaluations to see the full history.');
 });}
 async function refresh(){setNotice('');await perform(async signal=>{
  const result=await knowledgeRequest(route,{},signal);if(signal.aborted)return;
  const loaded=parseRunHistory(result,agent);setRows(loaded);setSelected(current=>current&&loaded.some(row=>row.id===current.id)?current:null);setNotice('Saved evaluations refreshed.');
 });}
 async function view(id:string){setNotice('');await perform(async signal=>{const result=await knowledgeRequest(route+'/'+id,{},signal);if(signal.aborted)return;setSelected(parseSavedRun(result,agent,id));});}
 async function remove(id:string){setRemoving(null);setNotice('');await perform(async signal=>{const result=await knowledgeRequest(route+'/'+id,{method:'DELETE'},signal);if(signal.aborted)return;parseQuestionSetRemoval(result);setRows(current=>current?.filter(row=>row.id!==id)??null);setSelected(current=>current?.id===id?null:current);setNotice('Saved evaluation and its retained excerpts removed.');});}
 return <section className={s.box} aria-labelledby="evaluation-history-title"><h4 id="evaluation-history-title">Saved evaluation history</h4><p>Run the current editor questions and save the actual result, citations and knowledge reference. Up to 20 runs per agent, private to authorized staff in your organization. Each click creates a new run; refresh after a timeout before running again.</p><p>Saved runs retain quoted passages even if sources or question sets are later removed. Delete saved runs separately. Historical results do not prove a source is still current or customer-approved. The existing “Run saved checks” button remains a preview that saves no history.</p>
 <fieldset disabled={disabled}><label htmlFor="evaluation-run-name">Evaluation run name</label><input id="evaluation-run-name" value={name} onChange={event=>{setName(event.target.value);setNotice('');}} placeholder="For example, project policy review"/><button type="button" className="btn" onClick={()=>void record()}>Run and save current checks</button><button type="button" className="btn" onClick={()=>void refresh()}>Refresh saved evaluations</button>
 {rows===null?<p>Refresh to load this agent’s saved evaluation history.</p>:rows.length===0?<p>No saved evaluations for this agent.</p>:<ul>{rows.map(row=><li key={row.id}><strong>{row.name}</strong><p>{row.audience==='customer'?'Customer':'Staff'} · {row.passed}/{row.evaluated} passed · {row.created_by} · <time dateTime={row.created}>{row.created}</time></p><button type="button" className="btn" onClick={()=>void view(row.id)}>View saved evaluation: {row.name}</button>{removing===row.id?<><p>Delete this saved run and its stored questions and answer excerpts?</p><button type="button" className="btn" onClick={()=>void remove(row.id)}>Confirm saved evaluation removal</button><button type="button" className="btn" onClick={()=>setRemoving(null)}>Cancel saved evaluation removal</button></>:<button type="button" className="btn" onClick={()=>setRemoving(row.id)}>Remove saved evaluation: {row.name}</button>}</li>)}</ul>}
 {selected&&<section className={s.answer} aria-label="Saved evaluation result"><h5>{selected.name}</h5><p>Historical {selected.audience} result · Passed {selected.passed} / {selected.evaluated} · Captured for server day {selected.knowledge_snapshot.as_of}</p><p>Knowledge snapshot reference: {selected.source_revision}</p><p>Question snapshot reference: {selected.checks_revision}</p><ol>{selected.report.cases.map((result,i)=><li key={result.id}><strong>{result.passed?'Passed':'Failed'}: {selected.checks.cases[i].question}</strong><p className={s.text}>{result.answer.text}</p>{result.answer.sources.map(source=><p key={source.label}>[{source.label}] {source.title}{source.page?' · Page '+source.page:''}</p>)}</li>)}</ol><button type="button" className="btn" onClick={()=>downloadSavedRun(selected,agent)}>Download saved evaluation</button><button type="button" className="btn" onClick={()=>setSelected(null)}>Close saved evaluation</button></section>}
 </fieldset>{notice&&<p role="status">{notice}</p>}</section>;
}
