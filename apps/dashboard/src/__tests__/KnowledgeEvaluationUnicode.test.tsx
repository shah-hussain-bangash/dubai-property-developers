import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {AgentKnowledgePanel} from '@/features/knowledge/AgentKnowledgePanel';
import {knowledgeRequest} from '@/services/agentKnowledge';
import {parseEvaluationSet,serializeEvaluationSet,type EvaluationCase,type EvaluationSet} from '@/services/knowledgeEvaluation';
vi.mock('@/services/agentKnowledge',async original=>({...await original<typeof import('@/services/agentKnowledge')>(),knowledgeRequest:vi.fn()}));
const request=vi.mocked(knowledgeRequest);
const base:EvaluationCase={id:'unicode-policy',question:'Fictional gardens',expectation:'answer',expected_excerpt:'gardens'};
const long='🌴'.repeat(1000);
beforeEach(()=>{request.mockReset();});
afterEach(()=>{cleanup();vi.restoreAllMocks();});

it.each([
 {question:'🌴'.repeat(3)},
 {question:long},
 {expected_excerpt:long},
 {question:' '+long+' ',expected_excerpt:' '+long+' '},
 {question:'🌴'.repeat(500)+'a'.repeat(500)},
])('round-trips API-valid normalized code-point boundaries %#',patch=>{
 const original={agent_id:'documents',cases:[{...base,...patch}]};
 const parsed=parseEvaluationSet(original,'documents');
 expect(parsed.cases[0].question).toBe(original.cases[0].question.trim());
 expect(parsed.cases[0].expected_excerpt).toBe(original.cases[0].expected_excerpt?.trim());
 expect(parseEvaluationSet(JSON.parse(serializeEvaluationSet(parsed)),'documents')).toEqual(parsed);
});
it.each([
 {question:'🌴a'},
 {question:'🌴🌴'},
 {question:'🌴'.repeat(1001)},
 {expected_excerpt:'🌴'.repeat(1001)},
])('rejects questions or excerpts outside API code-point limits %#',patch=>{
 expect(()=>parseEvaluationSet({agent_id:'documents',cases:[{...base,...patch}]},'documents')).toThrow();
});
function blobText(blob:Blob):Promise<string>{return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result));reader.onerror=()=>reject(reader.error);reader.readAsText(blob);});}
it.each(['staff','customer'] as const)('loads, downloads and runs a boundary Unicode %s question file',async audience=>{
 const checks:EvaluationSet={agent_id:'documents',...(audience==='customer'?{audience}:{}),cases:[{id:'unicode-no-answer',question:long,expectation:'no_answer',expected_excerpt:null}]};
 const answer={agent_id:'documents',...(audience==='customer'?{audience}:{}),answered:false,supplied_sources_only:true,method:'source-excerpts',sent:false,text:"I could not find an answer in this agent's supplied sources. Add a relevant source or ask a more specific question.",sources:[]};
 request.mockImplementation(async path=>{
  if(path==='')return {configured:true,agents:[{id:'documents',name:'Document Agent'}]};
  if(path.endsWith('/evaluate'))return {agent_id:'documents',...(audience==='customer'?{audience}:{}),supplied_sources_only:true,sent:false,evaluated:1,passed:1,failed:0,cases:[{id:'unicode-no-answer',passed:true,answer}]};
  return {agent_id:'documents',sources:[]};
 });
 let saved:Blob|undefined;
 vi.spyOn(URL,'createObjectURL').mockImplementation(blob=>{saved=blob as Blob;return 'blob:unicode-questions';});
 vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});
 vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
 render(<AgentKnowledgePanel/>);
 await waitFor(()=>expect(screen.getByRole('button',{name:'Run saved checks'})).toBeEnabled());
 const file=new File([JSON.stringify(checks)],'unicode-questions.json',{type:'application/json'});
 Object.defineProperty(file,'text',{value:async()=>JSON.stringify(checks)});
 fireEvent.change(screen.getByLabelText('Load question set for this agent'),{target:{files:[file]}});
 await waitFor(()=>expect(screen.getByLabelText('Question 1')).toHaveValue(long));
 expect(screen.getByLabelText('Saved checks audience')).toHaveValue(audience);
 fireEvent.click(screen.getByRole('button',{name:'Save question set'}));
 expect(saved).toBeDefined();
 expect(JSON.parse(await blobText(saved!))).toEqual(checks);
 fireEvent.submit(screen.getByRole('button',{name:'Run saved checks'}).closest('form')!);
 await screen.findByText('1 of 1 checks passed');
 const posts=request.mock.calls.filter(([,init])=>init?.method==='POST');
 expect(posts).toHaveLength(1);
 expect(posts[0][0]).toBe('/documents/evaluate');
 expect(JSON.parse(posts[0][1]?.body as string)).toEqual(checks);
 expect(request.mock.calls.some(([path,init])=>path.includes('/sources')&&init?.method)).toBe(false);
});
