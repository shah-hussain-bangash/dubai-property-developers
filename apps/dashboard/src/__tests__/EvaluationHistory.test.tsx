import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {AgentKnowledgePanel} from '@/features/knowledge/AgentKnowledgePanel';
import {knowledgeRequest} from '@/services/agentKnowledge';
import {parseRunHistory,parseSavedRun,parseRecordedRun} from '@/services/evaluationHistory';
vi.mock('@/services/agentKnowledge',async original=>({...await original<typeof import('@/services/agentKnowledge')>(),knowledgeRequest:vi.fn()}));
const request=vi.mocked(knowledgeRequest);
const index={configured:true,agents:[{id:'documents',name:'Document Agent'},{id:'marketing',name:'Marketing Agent'}]};
const source={id:'fictional-history-source',title:'Fictional historical policy',kind:'text',uri:null,chars:55,created:'2026-11-30T00:00:00Z',review_by:'2030-01-02',customer_safe:1};
const checks={agent_id:'documents',audience:'customer' as const,cases:[{id:'case-1',question:'historicmarker gardens',expectation:'answer' as const,expected_excerpt:'two visits'}]};
const answer={agent_id:'documents',audience:'customer' as const,answered:true,supplied_sources_only:true as const,method:'source-excerpts' as const,sent:false as const,text:'[1] Fictional historicmarker gardens require two visits.',sources:[{source_id:source.id,title:source.title,uri:null,label:'1',page:null,excerpt:'Fictional historicmarker gardens require two visits.'}]};
const report={agent_id:'documents',audience:'customer' as const,supplied_sources_only:true as const,sent:false as const,evaluated:1,passed:1,failed:0,cases:[{id:'case-1',passed:true,answer}]};
const run={id:'a'.repeat(32),name:'Fictional historical run',audience:'customer' as const,created:'2030-01-01T00:00:00Z',created_by:'fictional-reviewer',evaluated:1,passed:1,failed:0,checks_revision:'b'.repeat(64),source_revision:'c'.repeat(64),checks,report,knowledge_snapshot:{as_of:'2030-01-01',revision:'c'.repeat(64),sources:[source]}};
const wrapped={agent_id:'documents',run};
beforeEach(()=>{request.mockReset();request.mockImplementation(async path=>path===''?index:path.endsWith('/evaluation-runs')?{agent_id:path.split('/')[1],runs:[run]}:path.includes('/evaluation-runs/')?wrapped:{agent_id:path.split('/')[1],sources:[]});});
afterEach(()=>{cleanup();vi.useRealTimers();vi.restoreAllMocks();});
async function ready(){render(<AgentKnowledgePanel/>);await waitFor(()=>expect(screen.getByRole('button',{name:'Run and save current checks'})).toBeEnabled());}
function fill(){fireEvent.change(screen.getByLabelText('Question 1'),{target:{value:checks.cases[0].question}});fireEvent.change(screen.getByLabelText('Expected passage 1'),{target:{value:'two visits'}});fireEvent.change(screen.getByLabelText('Saved checks audience'),{target:{value:'customer'}});fireEvent.change(screen.getByLabelText('Evaluation run name'),{target:{value:run.name}});}
async function refresh(){fireEvent.click(screen.getByRole('button',{name:'Refresh saved evaluations'}));await screen.findByRole('button',{name:'View saved evaluation: '+run.name});}
async function view(){fireEvent.click(screen.getByRole('button',{name:'View saved evaluation: '+run.name}));await screen.findByRole('region',{name:'Saved evaluation result'});}
function blobText(blob:Blob):Promise<string>{return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result));reader.onerror=()=>reject(reader.error);reader.readAsText(blob);});}

it('records current checks, downloads the verified historical result and keeps editor changes separate',async()=>{
 const base=request.getMockImplementation()!;request.mockImplementation((path,init,signal)=>init?.method==='POST'?Promise.resolve(wrapped):base(path,init,signal));
 let downloaded:Blob|undefined;vi.spyOn(URL,'createObjectURL').mockImplementation(blob=>{downloaded=blob as Blob;return 'blob:saved-run';});vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
 await ready();expect(request.mock.calls.some(([path])=>path.includes('/evaluation-runs'))).toBe(false);
 fill();fireEvent.click(screen.getByRole('button',{name:'Run and save current checks'}));
 await screen.findByRole('region',{name:'Saved evaluation result'});
 expect(screen.getByText('Knowledge snapshot reference: '+run.source_revision)).toBeVisible();
 const posted=request.mock.calls.find(([,init])=>init?.method==='POST');
 expect(posted?.[0]).toBe('/documents/evaluation-runs');expect(JSON.parse(posted?.[1]?.body as string)).toEqual({name:run.name,checks});
 fireEvent.change(screen.getByLabelText('Question 1'),{target:{value:'Fictional new draft'}});
 expect(screen.getByRole('region',{name:'Saved evaluation result'})).toHaveTextContent(checks.cases[0].question);
 fireEvent.click(screen.getByRole('button',{name:'Download saved evaluation'}));expect(JSON.parse(await blobText(downloaded!))).toEqual(wrapped);
 await refresh();fireEvent.click(screen.getByRole('button',{name:'Close saved evaluation'}));await view();
 expect(screen.getByLabelText('Question 1')).toHaveValue('Fictional new draft');
 fireEvent.change(screen.getByLabelText('Agent'),{target:{value:'marketing'}});await screen.findByText('Saved checks for Marketing Agent');
 expect(screen.queryByRole('region',{name:'Saved evaluation result'})).toBeNull();expect(screen.getByLabelText('Evaluation run name')).toHaveValue('');
 expect(request.mock.calls.filter(([,init])=>init?.method==='POST')).toHaveLength(1);
 expect(request.mock.calls.some(([path,init])=>path.includes('/sources')&&init?.method)).toBe(false);
});
it('keeps an uncertain save draft and never automatically repeats the run',async()=>{
 const base=request.getMockImplementation()!;request.mockImplementation((path,init,signal)=>init?.method==='POST'?Promise.resolve({}):base(path,init,signal));
 await ready();fill();fireEvent.click(screen.getByRole('button',{name:'Run and save current checks'}));await screen.findByRole('alert');
 expect(screen.getByLabelText('Question 1')).toHaveValue(checks.cases[0].question);expect(screen.queryByRole('region',{name:'Saved evaluation result'})).toBeNull();
 await refresh();await view();expect(request.mock.calls.filter(([,init])=>init?.method==='POST')).toHaveLength(1);
});
it('retains the known list after a malformed history read',async()=>{
 await ready();await refresh();const base=request.getMockImplementation()!;
 request.mockImplementation((path,init,signal)=>path.endsWith('/evaluation-runs')?Promise.resolve({agent_id:'documents',runs:null}):base(path,init,signal));
 fireEvent.click(screen.getByRole('button',{name:'Refresh saved evaluations'}));await screen.findByRole('alert');
 expect(screen.getByRole('button',{name:'View saved evaluation: '+run.name})).toBeVisible();
});
it('rejects a foreign detail without overwriting the editor',async()=>{
 const base=request.getMockImplementation()!;request.mockImplementation((path,init,signal)=>path.includes('/evaluation-runs/')?Promise.resolve({...wrapped,agent_id:'marketing'}):base(path,init,signal));
 await ready();fill();await refresh();fireEvent.click(screen.getByRole('button',{name:'View saved evaluation: '+run.name}));await screen.findByRole('alert');
 expect(screen.queryByRole('region',{name:'Saved evaluation result'})).toBeNull();expect(screen.getByLabelText('Question 1')).toHaveValue(checks.cases[0].question);
});
it('deletes retained results separately from the editor and sources',async()=>{
 const base=request.getMockImplementation()!;request.mockImplementation((path,init,signal)=>init?.method==='DELETE'?Promise.resolve({removed:true}):base(path,init,signal));
 await ready();fill();await refresh();await view();fireEvent.click(screen.getByRole('button',{name:'Remove saved evaluation: '+run.name}));
 fireEvent.click(screen.getByRole('button',{name:'Confirm saved evaluation removal'}));await screen.findByText('Saved evaluation and its retained excerpts removed.');
 expect(screen.queryByRole('region',{name:'Saved evaluation result'})).toBeNull();expect(screen.getByLabelText('Question 1')).toHaveValue(checks.cases[0].question);
 expect(request.mock.calls.filter(([,init])=>init?.method==='DELETE')).toHaveLength(1);
});
it('reconciles uncertain removal with a read and clears retained excerpts',async()=>{
 let removed=false;const base=request.getMockImplementation()!;request.mockImplementation((path,init,signal)=>{if(init?.method==='DELETE'){removed=true;return Promise.resolve({removed:false});}if(removed&&path.endsWith('/evaluation-runs'))return Promise.resolve({agent_id:'documents',runs:[]});return base(path,init,signal);});
 await ready();await refresh();await view();fireEvent.click(screen.getByRole('button',{name:'Remove saved evaluation: '+run.name}));fireEvent.click(screen.getByRole('button',{name:'Confirm saved evaluation removal'}));await screen.findByRole('alert');
 expect(screen.getByRole('region',{name:'Saved evaluation result'})).toBeVisible();
 fireEvent.click(screen.getByRole('button',{name:'Refresh saved evaluations'}));await screen.findByText('No saved evaluations for this agent.');
 expect(screen.queryByRole('region',{name:'Saved evaluation result'})).toBeNull();
});
it('ignores a recorded result arriving after timeout and agent switch',async()=>{
 vi.useFakeTimers();let finish!:(value:unknown)=>void;const base=request.getMockImplementation()!;request.mockImplementation((path,init,signal)=>init?.method==='POST'?new Promise(resolve=>{finish=resolve;}):base(path,init,signal));
 render(<AgentKnowledgePanel/>);await act(async()=>{});fill();fireEvent.click(screen.getByRole('button',{name:'Run and save current checks'}));
 await act(async()=>vi.advanceTimersByTimeAsync(45000));await act(async()=>fireEvent.change(screen.getByLabelText('Agent'),{target:{value:'marketing'}}));await act(async()=>finish(wrapped));
 expect(screen.queryByRole('region',{name:'Saved evaluation result'})).toBeNull();expect(screen.getByLabelText('Evaluation run name')).toHaveValue('');
});
it.each([null,{agent_id:'marketing',runs:[run]},{agent_id:'documents',runs:[run,run]},{agent_id:'documents',runs:[{...run,id:'../run'}]},{agent_id:'documents',runs:[{...run,failed:1}]},{agent_id:'documents',runs:[{...run,source_revision:'bad'}]}])('rejects invalid history metadata %#',value=>{expect(()=>parseRunHistory(value,'documents')).toThrow();});
it.each([
 {...wrapped,agent_id:'marketing'},
 {agent_id:'documents',run:{...run,id:'d'.repeat(32)}},
 {agent_id:'documents',run:{...run,knowledge_snapshot:{...run.knowledge_snapshot,sources:[]}}},
 {agent_id:'documents',run:{...run,knowledge_snapshot:{...run.knowledge_snapshot,revision:'d'.repeat(64)}}},
 {agent_id:'documents',run:{...run,knowledge_snapshot:{...run.knowledge_snapshot,as_of:'2030-02-30'}}},
 ...[{customer_safe:0},{review_by:'2029-01-01'},{title:'Different title'}].map(patch=>({agent_id:'documents',run:{...run,knowledge_snapshot:{...run.knowledge_snapshot,sources:[{...source,...patch}]}}})),
 {agent_id:'documents',run:{...run,report:{...report,cases:[{...report.cases[0],passed:false}]}}},
])('rejects inconsistent saved reports and source captures %#',value=>{expect(()=>parseSavedRun(value,'documents',run.id)).toThrow();});
it('rejects a save response for different questions or name',()=>{
 expect(()=>parseRecordedRun(wrapped,'documents','Other run',checks)).toThrow();
 expect(()=>parseRecordedRun(wrapped,'documents',run.name,{...checks,cases:[{...checks.cases[0],question:'Changed query'}]})).toThrow();
});
