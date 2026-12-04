'use client';
import {useEffect,useRef,useState} from 'react';
import {knowledgeRequest} from '@/services/agentKnowledge';
import {parseSourceQuestions,parseQuestionSuggestions,type SourceQuestion} from '@/services/sourceQuestions';

export function SourceQuestionPicker({agent,audience,disabled,onChoose,draft='',suggestionsEnabled=false}:{agent:string;audience:'staff'|'customer';disabled:boolean;onChoose:(question:string)=>void;draft?:string;suggestionsEnabled?:boolean}){
 const [questions,setQuestions]=useState<SourceQuestion[]|null>(null),[loading,setLoading]=useState(false),[error,setError]=useState('');
 const active=useRef<AbortController|null>(null),timer=useRef<ReturnType<typeof setTimeout>|null>(null);
 const mode=useRef<'browse'|'suggest'>('browse'),requestedDraft=useRef('');
 useEffect(()=>()=>{const controller=active.current;active.current=null;controller?.abort();if(timer.current)clearTimeout(timer.current);},[]);
 useEffect(()=>{if(mode.current==='suggest'&&requestedDraft.current!==draft){const controller=active.current;active.current=null;controller?.abort();if(timer.current)clearTimeout(timer.current);setLoading(false);setQuestions(null);setError('');}},[draft]);
 async function load(suggest=false){
  if(active.current)return;
  mode.current=suggest?'suggest':'browse';requestedDraft.current=draft;
  const controller=new AbortController();active.current=controller;setLoading(true);setError('');setQuestions(null);
  const timeout=setTimeout(()=>{controller.abort();setError('Source questions took too long to load. Try again.');setLoading(false);active.current=null;},45000);
  timer.current=timeout;
  try{
   const path=suggest?'/'+agent+'/source-question-suggestions':'/'+agent+'/source-questions?audience='+audience;
   const init=suggest?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:draft,audience:'staff'})}:{};
   const data=await knowledgeRequest<unknown>(path,init,controller.signal);
   if(!controller.signal.aborted)setQuestions(suggest?parseQuestionSuggestions(data,agent):parseSourceQuestions(data,agent,audience));
  }catch(e){if(!controller.signal.aborted)setError((e as Error).message);}
  finally{clearTimeout(timeout);if(active.current===controller){active.current=null;setLoading(false);}}
 }
 return <section aria-label="Questions from assigned sources"><button type="button" className="btn" disabled={disabled||loading} onClick={()=>void load()}>{loading?'Loading source questionsâ€¦':'Browse source questions'}</button>
 {suggestionsEnabled&&audience==='staff'&&<button type="button" className="btn" disabled={disabled||loading||draft.trim().length<3} onClick={()=>void load(true)}>Find questions for this draft</button>}
 {error&&<p role="alert">{error}</p>}
 {questions&&<><p>Choose a question your sources cover. This replaces your draft; review it before asking. These choices do not answer your original question.</p>
 {!questions.length?<p>No explicit FAQ questions were found in this agentâ€™s eligible sources. Add relevant material or ask about its saved text.</p>:<ul>{questions.map(item=><li key={item.question}><button type="button" className="btn" disabled={disabled} onClick={()=>onChoose(item.question)}>{item.question}</button><p>{item.title}{item.page?' Â· Page '+item.page:''}</p></li>)}</ul>}</>}
 </section>;
}
