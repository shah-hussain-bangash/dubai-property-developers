import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {SourceQuestionPicker} from '@/features/knowledge/SourceQuestionPicker';
import {AgentKnowledgePanel} from '@/features/knowledge/AgentKnowledgePanel';
import {knowledgeRequest} from '@/services/agentKnowledge';
import {parseSourceQuestions} from '@/services/sourceQuestions';
vi.mock('@/services/agentKnowledge',async original=>({...await original<typeof import('@/services/agentKnowledge')>(),knowledgeRequest:vi.fn()}));
const request=vi.mocked(knowledgeRequest);
const choice={question:'Which fictional plants grow?',source_id:'a'.repeat(64),title:'Own PDF',page:2};
const payload={agent_id:'documents',audience:'staff',questions:[choice]};
beforeEach(()=>{request.mockReset();request.mockResolvedValue(payload);});
afterEach(()=>{cleanup();vi.useRealTimers();});

it('browses only on request and choosing a question does not send an answer request',async()=>{
 const onChoose=vi.fn();render(<SourceQuestionPicker agent="documents" audience="staff" disabled={false} onChoose={onChoose}/>);
 expect(request).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Browse source questions'}));
 fireEvent.click(await screen.findByRole('button',{name:choice.question}));
 expect(onChoose).toHaveBeenCalledWith(choice.question);expect(request).toHaveBeenCalledTimes(1);
 expect(request).toHaveBeenCalledWith('/documents/source-questions?audience=staff',{},expect.any(AbortSignal));
 expect(screen.getByText('Own PDF Â· Page 2')).toBeVisible();
});
it('uses customer eligibility and rejects a staff response in customer mode',async()=>{
 render(<SourceQuestionPicker agent="documents" audience="customer" disabled={false} onChoose={vi.fn()}/>);
 fireEvent.click(screen.getByRole('button',{name:'Browse source questions'}));
 expect(await screen.findByRole('alert')).toHaveTextContent('could not be verified');expect(screen.queryByRole('button',{name:choice.question})).toBeNull();
 expect(request.mock.calls[0][0]).toBe('/documents/source-questions?audience=customer');
});
it('rejects another agent response',async()=>{
 request.mockResolvedValue({...payload,agent_id:'email'});
 render(<SourceQuestionPicker agent="documents" audience="staff" disabled={false} onChoose={vi.fn()}/>);
 fireEvent.click(screen.getByRole('button',{name:'Browse source questions'}));expect(await screen.findByRole('alert')).toBeVisible();
});
it('explains when no source question is available',async()=>{
 request.mockResolvedValue({...payload,questions:[]});render(<SourceQuestionPicker agent="documents" audience="staff" disabled={false} onChoose={vi.fn()}/>);
 fireEvent.click(screen.getByRole('button',{name:'Browse source questions'}));expect(await screen.findByText(/No explicit FAQ questions/)).toBeVisible();
});
it('aborts pending reads on unmount',()=>{
 request.mockImplementation(()=>new Promise(()=>{}));const view=render(<SourceQuestionPicker agent="documents" audience="staff" disabled={false} onChoose={vi.fn()}/>);
 fireEvent.click(screen.getByRole('button',{name:'Browse source questions'}));const signal=request.mock.calls[0][2]!;view.unmount();expect(signal.aborted).toBe(true);
});
it('times out and ignores a late response before allowing retry',async()=>{
 vi.useFakeTimers();let finish!:(value:unknown)=>void;request.mockImplementationOnce(()=>new Promise(resolve=>{finish=resolve;}));
 render(<SourceQuestionPicker agent="documents" audience="staff" disabled={false} onChoose={vi.fn()}/>);fireEvent.click(screen.getByRole('button',{name:'Browse source questions'}));
 await act(async()=>{vi.advanceTimersByTime(45000);});expect(screen.getByRole('alert')).toHaveTextContent('too long');
 await act(async()=>{finish(payload);});expect(screen.queryByRole('button',{name:choice.question})).toBeNull();
 expect(screen.getByRole('button',{name:'Browse source questions'})).toBeEnabled();
});
it.each([{...choice,page:0},{...choice,source_id:'foreign'},{...choice,question:'x'.repeat(1001)},{...choice,question:'Hidden\nquestion?'},{...choice,title:''}])('rejects malformed choices without rendering them',item=>{
 expect(()=>parseSourceQuestions({...payload,questions:[item]},'documents','staff')).toThrow();
});
it('rejects oversized and duplicated choice lists',()=>{
 expect(()=>parseSourceQuestions({...payload,questions:Array(13).fill(choice)},'documents','staff')).toThrow();
 expect(()=>parseSourceQuestions({...payload,questions:[choice,choice]},'documents','staff')).toThrow();
});
it('replaces the draft for review, then clears choices and draft when changing agent',async()=>{
 request.mockImplementation(async path=>{
  if(path==='')return {configured:true,agents:[{id:'documents',name:'Document Agent',status:'partial'},{id:'email',name:'Email Agent',status:'partial'}]};
  if(path.includes('/source-questions'))return payload;
  if(path.endsWith('/answer'))return {agent_id:'documents',answered:true,supplied_sources_only:true,method:'source-excerpts',sent:false,text:'[1] Eight fictional plants grow.',sources:[{source_id:choice.source_id,label:'1',title:choice.title,uri:null,page:2,excerpt:'Eight fictional plants grow.'}]};
  return {agent_id:path.split('/')[1],sources:[]};
 });
 render(<AgentKnowledgePanel/>);
 await waitFor(()=>expect(screen.getByRole('button',{name:'Browse source questions'})).toBeEnabled());
 fireEvent.change(screen.getByLabelText('Question'),{target:{value:'An unsupported draft question'}});
 fireEvent.click(screen.getByRole('button',{name:'Browse source questions'}));fireEvent.click(await screen.findByRole('button',{name:choice.question}));
 expect(screen.getByLabelText('Question')).toHaveValue(choice.question);
 expect(request.mock.calls.some(([path])=>path.endsWith('/answer'))).toBe(false);
 fireEvent.click(screen.getByRole('button',{name:'Answer from assigned sources'}));
 expect(await screen.findByText('[1] Eight fictional plants grow.')).toBeVisible();
 fireEvent.change(screen.getByLabelText('Agent'),{target:{value:'email'}});
 expect(screen.getByLabelText('Question')).toHaveValue('');
 expect(screen.queryByRole('button',{name:choice.question})).toBeNull();
 expect(screen.queryByText('[1] Eight fictional plants grow.')).toBeNull();
});
