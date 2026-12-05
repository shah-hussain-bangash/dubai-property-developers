import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {FollowUpTasksPanel} from '@/features/workflows/FollowUpTasksPanel';
import {followupRequest,parseTask,parseTaskList,parseCreatedTask,parsePreparation,dubaiDue} from '@/services/followupTasks';
vi.mock('@/services/followupTasks',async original=>({...await original<typeof import('@/services/followupTasks')>(),followupRequest:vi.fn()}));
const request=vi.mocked(followupRequest);
const input={lead_id:'fictional-lead',contact_first_name:'Demo',channel:'email' as const,due_at:'2030-01-01T08:00:00.000Z',knowledge_query:'scheduledmarker gardens',email:'fictional@example.test',consent_whatsapp:false,customer_replied_since:false};
const scheduled={id:'a'.repeat(32),lead_id:input.lead_id,channel:input.channel,due_at:input.due_at,state:'scheduled',created:'2026-11-30T00:00:00Z',created_by:'fictional-manager',preparation_attempts:0,prepared_by:null,prepared_at:null,task:{...input,task_id:'a'.repeat(32),status:'open',attempts:0,to_e164:null,last_inbound_at:null},result:null};
const citation={document_id:'tenant-a:'+ 'b'.repeat(64),chunk_id:'b'.repeat(64)+':None:0',title:'Fictional follow-up policy',version:1,excerpt:'Fictional scheduledmarker gardens allow two visits.'};
const action={task_id:scheduled.id,lead_id:input.lead_id,channel:'email',requires_approval:true,send_status:null,approval_id:null,error:null,template:null,draft_text:citation.excerpt,citations:[citation]};
const prepared={...scheduled,state:'prepared',preparation_attempts:1,prepared_by:'fictional-manager',prepared_at:'2030-01-01T08:01:00Z',result:{plan:{actions:[action],escalations:[],skipped:[]},error:null}};
const cancelled={...scheduled,state:'cancelled'};
beforeEach(()=>{request.mockReset();request.mockImplementation(async path=>path===''?{tasks:[scheduled],scheduler_configured:false,sent:false}:{task:scheduled,sent:false});});
afterEach(()=>{cleanup();vi.useRealTimers();vi.restoreAllMocks();});
function fill(){fireEvent.change(screen.getByLabelText('Follow-up lead reference'),{target:{value:input.lead_id}});fireEvent.change(screen.getByLabelText('Follow-up contact first name'),{target:{value:input.contact_first_name}});fireEvent.change(screen.getByLabelText('Follow-up email'),{target:{value:input.email}});fireEvent.change(screen.getByLabelText('Due date and time · Dubai (UTC+04:00)'),{target:{value:'2030-01-01T12:00'}});fireEvent.change(screen.getByLabelText('Question for the Follow-Up Agent’s sources'),{target:{value:input.knowledge_query}});}
function submit(){fireEvent.submit(screen.getByRole('button',{name:'Save follow-up task'}).closest('form')!);}
async function refresh(){fireEvent.click(screen.getByRole('button',{name:'Refresh follow-up tasks'}));await screen.findByRole('button',{name:'View follow-up: '+input.lead_id});}

it('saves a Dubai-time task, prepares a cited draft and supports cancel/removal without a send action',async()=>{
 let saved:typeof scheduled|typeof prepared=scheduled;let removed=false;
 request.mockImplementation(async(path,init)=>{
  if(path==='/prepare-due'){saved=prepared;return {claimed:1,prepared:1,needs_review:0,discarded:0,sent:false};}
  if(path.endsWith('/cancel')){saved=cancelled;return {task:saved,sent:false};}
  if(init?.method==='DELETE'){removed=true;return {removed:true,sent:false};}
  if(init?.method==='POST')return {task:scheduled,sent:false};
  return path===''?{tasks:removed?[]:[saved],scheduler_configured:false,sent:false}:{task:saved,sent:false};
 });
 render(<FollowUpTasksPanel/>);expect(request).not.toHaveBeenCalled();fill();submit();
 await screen.findByText(/Follow-up task saved/);expect(screen.getByLabelText('Follow-up lead reference')).toHaveValue('');
 const created=request.mock.calls.find(([,init])=>init?.method==='POST');expect(JSON.parse(created?.[1]?.body as string)).toEqual(input);
 await refresh();fireEvent.click(screen.getByRole('button',{name:'Prepare due follow-up drafts'}));await screen.findByText(/Prepared 1 drafts/);
 await refresh();fireEvent.click(screen.getByRole('button',{name:'View follow-up: '+input.lead_id}));await screen.findByText(citation.excerpt);
 expect(screen.getByText('Draft for staff review · Not sent')).toBeVisible();expect(screen.getByText(citation.title)).toBeVisible();
 fireEvent.click(screen.getByRole('button',{name:'Cancel follow-up: '+input.lead_id}));await screen.findByText(/Task cancelled and its stored draft cleared/);expect(screen.queryByText(citation.excerpt)).toBeNull();
 await refresh();fireEvent.click(screen.getByRole('button',{name:'Remove follow-up: '+input.lead_id}));fireEvent.click(screen.getByRole('button',{name:'Confirm follow-up removal'}));await screen.findByText('Saved task and its draft removed.');
 expect(screen.queryByRole('region',{name:'Follow-up task details'})).toBeNull();
 expect(request.mock.calls.filter(([,init])=>init?.method==='DELETE')).toHaveLength(1);
 expect(request.mock.calls.every(([path])=>!path.includes('send')&&!path.includes('approvals'))).toBe(true);
});
it('records explicit WhatsApp opt-in and a Dubai inbound timestamp',async()=>{
 const body={...input,channel:'whatsapp' as const,email:undefined,to_e164:'+971500000001',consent_whatsapp:true,last_inbound_at:'2030-01-01T07:00:00.000Z'};
 request.mockResolvedValue({task:{...scheduled,channel:'whatsapp',task:{...scheduled.task,...body,email:null}},sent:false});
 render(<FollowUpTasksPanel/>);fill();fireEvent.change(screen.getByLabelText('Follow-up channel'),{target:{value:'whatsapp'}});fireEvent.change(screen.getByLabelText('Follow-up WhatsApp number'),{target:{value:body.to_e164}});fireEvent.click(screen.getByLabelText('Recorded WhatsApp opt-in'));fireEvent.change(screen.getByLabelText('Last inbound WhatsApp message · Dubai (optional)'),{target:{value:'2030-01-01T11:00'}});submit();
 await screen.findByText(/Follow-up task saved/);expect(JSON.parse(request.mock.calls[0][1]?.body as string)).toEqual({...body,email:undefined});
});
it('retains the form after an uncertain save and reconciles only through a read',async()=>{
 request.mockImplementation(async(_,init)=>init?.method==='POST'?{}:{tasks:[scheduled],scheduler_configured:false,sent:false});
 render(<FollowUpTasksPanel/>);fill();submit();await screen.findByRole('alert');expect(screen.getByLabelText('Follow-up lead reference')).toHaveValue(input.lead_id);
 await refresh();expect(request.mock.calls.filter(([,init])=>init?.method==='POST')).toHaveLength(1);expect(screen.queryByText(/Follow-up task saved/)).toBeNull();
});
it('keeps the known queue after a malformed refresh',async()=>{
 render(<FollowUpTasksPanel/>);await refresh();request.mockResolvedValue({tasks:null,scheduler_configured:false,sent:false});fireEvent.click(screen.getByRole('button',{name:'Refresh follow-up tasks'}));await screen.findByRole('alert');expect(screen.getByRole('button',{name:'View follow-up: '+input.lead_id})).toBeVisible();
});
it('retains a task after an unconfirmed removal',async()=>{
 const original=request.getMockImplementation()!;request.mockImplementation((path,init,signal)=>init?.method==='DELETE'?Promise.resolve({removed:false,sent:false}):original(path,init,signal));
 render(<FollowUpTasksPanel/>);await refresh();fireEvent.click(screen.getByRole('button',{name:'Remove follow-up: '+input.lead_id}));fireEvent.click(screen.getByRole('button',{name:'Confirm follow-up removal'}));await screen.findByRole('alert');expect(screen.getByRole('button',{name:'View follow-up: '+input.lead_id})).toBeVisible();
});
it('releases a stalled save and ignores a late acknowledgement after read recovery',async()=>{
 vi.useFakeTimers();let finish!:(value:unknown)=>void;const original=request.getMockImplementation()!;request.mockImplementation((path,init,signal)=>init?.method==='POST'?new Promise(resolve=>{finish=resolve;}):original(path,init,signal));
 render(<FollowUpTasksPanel/>);fill();submit();expect(screen.getByRole('button',{name:'Refresh follow-up tasks'})).toBeDisabled();await act(async()=>vi.advanceTimersByTimeAsync(45000));
 expect(screen.getByRole('alert')).toHaveTextContent('Refresh tasks');await act(async()=>fireEvent.click(screen.getByRole('button',{name:'Refresh follow-up tasks'})));await act(async()=>finish({task:scheduled,sent:false}));
 expect(screen.getByLabelText('Follow-up lead reference')).toHaveValue(input.lead_id);expect(screen.queryByText(/Follow-up task saved/)).toBeNull();expect(request.mock.calls.filter(([,init])=>init?.method==='POST')).toHaveLength(1);
});
it('aborts active preparation on unmount and handles its late rejection',async()=>{
 let reject!:(value:unknown)=>void;request.mockImplementation(()=>new Promise((_,fail)=>{reject=fail;}));const view=render(<FollowUpTasksPanel/>);fireEvent.click(screen.getByRole('button',{name:'Prepare due follow-up drafts'}));const signal=request.mock.calls[0][2];view.unmount();expect(signal?.aborted).toBe(true);await act(async()=>reject(Error('Fictional late error')));
});
it.each([null,{tasks:[scheduled],scheduler_configured:false,sent:true},{tasks:[scheduled,scheduled],scheduler_configured:false,sent:false},{tasks:[{...scheduled,id:'../task'}],scheduler_configured:false,sent:false},{tasks:[{...scheduled,state:'sent'}],scheduler_configured:false,sent:false},{tasks:[{...scheduled,preparation_attempts:4}],scheduler_configured:false,sent:false}])('rejects invalid queue metadata %#',value=>{expect(()=>parseTaskList(value)).toThrow();});
it.each([
 {...prepared,id:'c'.repeat(32)},
 {...prepared,result:{plan:{...prepared.result.plan,actions:[{...action,requires_approval:false}]},error:null}},
 {...prepared,result:{plan:{...prepared.result.plan,actions:[{...action,send_status:'succeeded'}]},error:null}},
 {...prepared,result:{plan:{...prepared.result.plan,actions:[{...action,draft_text:'Invented reply'}]},error:null}},
 {...prepared,result:{plan:{...prepared.result.plan,actions:[{...action,citations:[]}]},error:null}},
 {...prepared,result:{plan:{...prepared.result.plan,actions:[{...action,lead_id:'foreign-lead'}]},error:null}},
 {...scheduled,result:prepared.result},
])('rejects inconsistent task/draft results %#',task=>{expect(()=>parseTask({task,sent:false},scheduled.id)).toThrow();});
it.each([{claimed:1,prepared:1,needs_review:0,discarded:0,sent:true},{claimed:0,prepared:1,needs_review:0,discarded:0,sent:false}])('rejects unverified preparation counters %#',value=>{expect(()=>parsePreparation(value)).toThrow();});
it('converts explicit Dubai dates and refuses invalid calendar values',()=>{expect(dubaiDue('2030-01-01T12:00')).toBe(input.due_at);expect(()=>dubaiDue('2030-02-30T12:00')).toThrow();expect(()=>dubaiDue('not-a-date')).toThrow();});
it('rejects an acknowledged task with a changed recipient',()=>{expect(()=>parseCreatedTask({task:scheduled,sent:false},{...input,email:'other@example.test'})).toThrow();});
