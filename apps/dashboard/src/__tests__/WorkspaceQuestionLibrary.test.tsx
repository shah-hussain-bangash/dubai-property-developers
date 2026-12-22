import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {AgentKnowledgePanel} from '@/features/knowledge/AgentKnowledgePanel';
import {knowledgeRequest} from '@/services/agentKnowledge';
import {parseQuestionLibrary,parseQuestionSet,parseQuestionSetSave,parseQuestionSetRemoval} from '@/services/questionLibrary';
vi.mock('@/services/agentKnowledge',async original=>({...await original<typeof import('@/services/agentKnowledge')>(),knowledgeRequest:vi.fn()}));
const request=vi.mocked(knowledgeRequest);
const index={configured:true,agents:[{id:'documents',name:'Document Agent'},{id:'marketing',name:'Marketing Agent'}]};
const checks={agent_id:'documents',audience:'customer' as const,cases:[{id:'original-check',question:'Fictional missing galaxy',expectation:'no_answer' as const,expected_excerpt:null}]};
const record={id:'a'.repeat(64),name:'Fictional workspace checks',audience:'customer' as const,case_count:1,created:'2026-11-30T00:00:00Z',created_by:'fictional-manager',checks};
const wrapped={agent_id:'documents',question_set:record};
beforeEach(()=>{request.mockReset();request.mockImplementation(async path=>path===''?index:path.endsWith('/question-sets')?{agent_id:path.split('/')[1],question_sets:[record]}:path.includes('/question-sets/')?wrapped:{agent_id:path.split('/')[1],sources:[]});});
afterEach(()=>{cleanup();vi.useRealTimers();vi.restoreAllMocks();});
async function ready(){render(<AgentKnowledgePanel/>);await waitFor(()=>expect(screen.getByRole('button',{name:'Save current questions to workspace'})).toBeEnabled());}
function draft(){fireEvent.change(screen.getByLabelText('Question 1'),{target:{value:'Fictional retained draft'}});fireEvent.change(screen.getByLabelText('Expected outcome 1'),{target:{value:'no_answer'}});fireEvent.change(screen.getByLabelText('Workspace question-set name'),{target:{value:record.name}});}
async function refresh(){fireEvent.click(screen.getByRole('button',{name:'Refresh workspace question sets'}));await screen.findByRole('button',{name:'Load workspace set: '+record.name});}

it('saves a snapshot, loads it into the editor and runs checks without changing sources',async()=>{
 const original=request.getMockImplementation()!;
 request.mockImplementation(async(path,init,signal)=>{
  if(path.endsWith('/question-sets')&&init?.method==='POST'){const body=JSON.parse(init.body as string);return {agent_id:'documents',question_set:{...record,...body,audience:body.checks.audience??'staff'}};}
  if(path.endsWith('/evaluate'))return {agent_id:'documents',audience:'customer',supplied_sources_only:true,sent:false,evaluated:1,passed:1,failed:0,cases:[{id:'original-check',passed:true,answer:{agent_id:'documents',audience:'customer',answered:false,supplied_sources_only:true,method:'source-excerpts',sent:false,text:"I could not find an answer in this agent's supplied sources. Add a relevant source or ask a more specific question.",sources:[]}}]};
  return original(path,init,signal);
 });
 await ready();
 expect(request.mock.calls.some(([path])=>path.includes('/question-sets'))).toBe(false);
 draft();fireEvent.click(screen.getByRole('button',{name:'Save current questions to workspace'}));
 await screen.findByText(/Question set saved to this agent/);
 expect(screen.getByLabelText('Question 1')).toHaveValue('Fictional retained draft');
 await refresh();fireEvent.click(screen.getByRole('button',{name:'Load workspace set: '+record.name}));
 await waitFor(()=>expect(screen.getByLabelText('Question 1')).toHaveValue(checks.cases[0].question));
 expect(screen.getByLabelText('Saved checks audience')).toHaveValue('customer');
 fireEvent.submit(screen.getByRole('button',{name:'Run saved checks'}).closest('form')!);
 await screen.findByText('1 of 1 checks passed');
 const run=request.mock.calls.find(([path])=>path.endsWith('/evaluate'));
 expect(JSON.parse(run?.[1]?.body as string)).toEqual(checks);
 expect(request.mock.calls.some(([path,init])=>path.includes('/sources')&&init?.method)).toBe(false);
 fireEvent.change(screen.getByLabelText('Agent'),{target:{value:'marketing'}});
 await screen.findByText('Saved checks for Marketing Agent');
 expect(screen.getByLabelText('Workspace question-set name')).toHaveValue('');
 expect(screen.queryByRole('button',{name:'Load workspace set: '+record.name})).toBeNull();
});
it('keeps the draft and known list after an unreadable save acknowledgement',async()=>{
 const base=request.getMockImplementation()!;
 request.mockImplementation((path,init,signal)=>init?.method==='POST'?Promise.resolve({}):base(path,init,signal));
 await ready();await refresh();draft();fireEvent.click(screen.getByRole('button',{name:'Save current questions to workspace'}));
 await screen.findByRole('alert');expect(screen.getByLabelText('Question 1')).toHaveValue('Fictional retained draft');
 expect(screen.getByRole('button',{name:'Load workspace set: '+record.name})).toBeVisible();
 expect(screen.queryByText(/Question set saved to this agent/)).toBeNull();
 expect(request.mock.calls.filter(([,init])=>init?.method==='POST')).toHaveLength(1);
});
it('rejects a foreign load without replacing questions or audience',async()=>{
 const base=request.getMockImplementation()!;
 request.mockImplementation((path,init,signal)=>path.includes('/question-sets/')?Promise.resolve({...wrapped,agent_id:'marketing'}):base(path,init,signal));
 await ready();draft();await refresh();fireEvent.click(screen.getByRole('button',{name:'Load workspace set: '+record.name}));
 await screen.findByRole('alert');expect(screen.getByLabelText('Question 1')).toHaveValue('Fictional retained draft');
 expect(screen.getByLabelText('Saved checks audience')).toHaveValue('staff');
});
it('retains a known list after malformed refresh',async()=>{
 await ready();await refresh();const base=request.getMockImplementation()!;
 request.mockImplementation((path,init,signal)=>path.endsWith('/question-sets')?Promise.resolve({agent_id:'documents',question_sets:null}):base(path,init,signal));
 fireEvent.click(screen.getByRole('button',{name:'Refresh workspace question sets'}));await screen.findByRole('alert');
 expect(screen.getByRole('button',{name:'Load workspace set: '+record.name})).toBeVisible();
});
it('reconciles an uncertain deletion through a read and retains the current draft',async()=>{
 let removed=false;const base=request.getMockImplementation()!;
 request.mockImplementation((path,init,signal)=>{if(init?.method==='DELETE'){removed=true;return Promise.resolve({removed:false});}if(removed&&path.endsWith('/question-sets'))return Promise.resolve({agent_id:'documents',question_sets:[]});return base(path,init,signal);});
 await ready();draft();await refresh();fireEvent.click(screen.getByRole('button',{name:'Remove workspace set: '+record.name}));
 fireEvent.click(screen.getByRole('button',{name:'Confirm question-set removal'}));await screen.findByRole('alert');
 expect(screen.getByRole('button',{name:'Load workspace set: '+record.name})).toBeVisible();
 fireEvent.click(screen.getByRole('button',{name:'Refresh workspace question sets'}));await screen.findByText('No question sets saved in this agent’s workspace.');
 expect(screen.getByLabelText('Question 1')).toHaveValue('Fictional retained draft');
 expect(request.mock.calls.filter(([,init])=>init?.method==='DELETE')).toHaveLength(1);
});
it('confirms deletion without clearing the question draft',async()=>{
 const base=request.getMockImplementation()!;request.mockImplementation((path,init,signal)=>init?.method==='DELETE'?Promise.resolve({removed:true}):base(path,init,signal));
 await ready();draft();await refresh();fireEvent.click(screen.getByRole('button',{name:'Remove workspace set: '+record.name}));
 fireEvent.click(screen.getByRole('button',{name:'Confirm question-set removal'}));await screen.findByText(/Saved question set removed/);
 expect(screen.getByLabelText('Question 1')).toHaveValue('Fictional retained draft');
 expect(screen.queryByRole('button',{name:'Load workspace set: '+record.name})).toBeNull();
});
it('ignores a library load finishing after timeout and an agent switch',async()=>{
 vi.useFakeTimers();let finish!:(value:unknown)=>void;const base=request.getMockImplementation()!;
 request.mockImplementation((path,init,signal)=>path.includes('/question-sets/')?new Promise(resolve=>{finish=resolve;}):base(path,init,signal));
 render(<AgentKnowledgePanel/>);await act(async()=>{});
 await act(async()=>fireEvent.click(screen.getByRole('button',{name:'Refresh workspace question sets'})));
 fireEvent.click(screen.getByRole('button',{name:'Load workspace set: '+record.name}));
 await act(async()=>vi.advanceTimersByTimeAsync(45000));
 await act(async()=>fireEvent.change(screen.getByLabelText('Agent'),{target:{value:'marketing'}}));
 await act(async()=>finish(wrapped));
 expect(screen.getByLabelText('Question 1')).toHaveValue('');expect(screen.getByLabelText('Saved checks audience')).toHaveValue('staff');
});

it.each([null,{agent_id:'marketing',question_sets:[record]},{agent_id:'documents',question_sets:[record,record]},{agent_id:'documents',question_sets:[{...record,id:'../set'}]},{agent_id:'documents',question_sets:[{...record,case_count:21}]}])('rejects malformed or foreign library metadata %#',value=>{expect(()=>parseQuestionLibrary(value,'documents')).toThrow();});
it.each([{...wrapped,agent_id:'marketing'},{agent_id:'documents',question_set:{...record,audience:'staff'}},{agent_id:'documents',question_set:{...record,case_count:2}},{agent_id:'documents',question_set:{...record,checks:{...checks,agent_id:'marketing'}}}])('rejects inconsistent loaded snapshots %#',value=>{expect(()=>parseQuestionSet(value,'documents')).toThrow();});
it('rejects changed save contents and false deletion confirmations',()=>{
 expect(()=>parseQuestionSetSave(wrapped,'documents',record.name,{...checks,cases:[{...checks.cases[0],question:'Changed question'}]})).toThrow();
 expect(()=>parseQuestionSetSave(wrapped,'documents','Changed name',checks)).toThrow();
 expect(()=>parseQuestionSetRemoval({removed:false})).toThrow();
 expect(()=>parseQuestionSetRemoval([])).toThrow();
});
