import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import {SourceQuestionPicker} from '@/features/knowledge/SourceQuestionPicker';
import {knowledgeRequest} from '@/services/agentKnowledge';
import {parseQuestionSuggestions} from '@/services/sourceQuestions';
vi.mock('@/services/agentKnowledge',async original=>({...await original<typeof import('@/services/agentKnowledge')>(),knowledgeRequest:vi.fn()}));
const request=vi.mocked(knowledgeRequest);
const choice={question:'Which fictional gardens open?',source_id:'a'.repeat(64),title:'Own PDF',page:1};
const payload={agent_id:'documents',audience:'staff',questions:[choice],suggestions_only:true,sent:false,method:'local-question-ranking'};
beforeEach(()=>{request.mockReset();request.mockResolvedValue(payload);});afterEach(cleanup);
it('requests ordering for a draft, but choosing a suggestion never requests an answer',async()=>{
 const choose=vi.fn();render(<SourceQuestionPicker agent="documents" audience="staff" disabled={false} onChoose={choose} draft="What grows here?" suggestionsEnabled/>);
 expect(request).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Find questions for this draft'}));
 fireEvent.click(await screen.findByRole('button',{name:choice.question}));
 expect(choose).toHaveBeenCalledWith(choice.question);expect(request).toHaveBeenCalledTimes(1);
 expect(request.mock.calls[0][0]).toBe('/documents/source-question-suggestions');
 expect(JSON.parse(request.mock.calls[0][1]!.body as string)).toEqual({question:'What grows here?',audience:'staff'});
 expect(screen.getByText(/These choices do not answer your original question/)).toBeVisible();
});
it('hides the option unless configured and in staff preview',()=>{
 const props={agent:'documents',disabled:false,onChoose:vi.fn(),draft:'fictional gardens'};
 const view=render(<SourceQuestionPicker {...props} audience="staff"/>);expect(screen.queryByText('Find questions for this draft')).toBeNull();
 view.rerender(<SourceQuestionPicker {...props} audience="customer" suggestionsEnabled/>);expect(screen.queryByText('Find questions for this draft')).toBeNull();
});
it('aborts a pending suggestion read and ignores late results when the draft changes',async()=>{
 let finish!:(value:unknown)=>void;request.mockImplementation(()=>new Promise(resolve=>{finish=resolve;}));
 const props={agent:'documents',audience:'staff' as const,disabled:false,onChoose:vi.fn(),suggestionsEnabled:true};
 const view=render(<SourceQuestionPicker {...props} draft="Old question"/>);fireEvent.click(screen.getByRole('button',{name:'Find questions for this draft'}));
 const signal=request.mock.calls[0][2]!;view.rerender(<SourceQuestionPicker {...props} draft="New question"/>);expect(signal.aborted).toBe(true);
 await act(async()=>{finish(payload);});expect(screen.queryByRole('button',{name:choice.question})).toBeNull();
});
it.each([{...payload,agent_id:'email'},{...payload,audience:'customer'},{...payload,sent:true},{...payload,suggestions_only:false},{...payload,answered:true},{...payload,text:'Invented answer'}])('rejects wrong scope or answer-like responses',value=>{
 expect(()=>parseQuestionSuggestions(value,'documents')).toThrow();
});
