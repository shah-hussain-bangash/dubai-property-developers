import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {AgentKnowledgePanel} from '@/features/knowledge/AgentKnowledgePanel';
import {knowledgeRequest,parseSavedSource,parseSourceList} from '@/services/agentKnowledge';
vi.mock('@/services/agentKnowledge',async original=>({...await original<typeof import('@/services/agentKnowledge')>(),knowledgeRequest:vi.fn()}));
const request=vi.mocked(knowledgeRequest);
const index={configured:true,agents:[{id:'documents',name:'Document Agent',status:'partial'}]};
const filename='🌴'.repeat(120)+'.txt';
const source={id:'fictional-unicode-source',title:filename,kind:'text',uri:null,chars:35,created:'2026-11-30T00:00:00Z',review_by:null,customer_safe:0};
beforeEach(()=>request.mockReset());afterEach(cleanup);

it.each(['🌴'.repeat(200),'🌴'.repeat(100)+'a'.repeat(100),filename])('accepts API-valid Unicode titles in source lists and save confirmations %#',title=>{
 const saved={...source,title};
 expect(parseSourceList({agent_id:'documents',sources:[saved]},'documents')).toEqual([saved]);
 expect(parseSavedSource({agent_id:'documents',source:saved},'documents')).toEqual(saved);
});
it.each(['🌴'.repeat(201),'a'.repeat(201)])('still rejects titles exceeding 200 code points %#',title=>{
 const saved={...source,title};
 expect(()=>parseSourceList({agent_id:'documents',sources:[saved]},'documents')).toThrow();
 expect(()=>parseSavedSource({agent_id:'documents',source:saved},'documents')).toThrow();
});
it('loads an existing 200-code-point title and enables the knowledge workspace',async()=>{
 const saved={...source,title:'🌴'.repeat(200)};
 request.mockImplementation(async path=>path===''?index:{agent_id:'documents',sources:[saved]});
 render(<AgentKnowledgePanel/>);
 expect(await screen.findByText(saved.title,{selector:'strong'})).toBeVisible();
 expect(screen.getByRole('button',{name:'Save source for this agent'})).toBeEnabled();
 expect(screen.queryByRole('alert')).toBeNull();
});
it('accepts an uploaded Unicode filename, confirms the save and refreshes its source',async()=>{
 let saved=false;
 request.mockImplementation(async(path,init)=>{
  if(path==='')return index;
  if(init?.method==='POST'){saved=true;return {agent_id:'documents',source};}
  return {agent_id:'documents',sources:saved?[source]:[]};
 });
 render(<AgentKnowledgePanel/>);
 await waitFor(()=>expect(screen.getByRole('button',{name:'Save source for this agent'})).toBeEnabled());
 fireEvent.change(screen.getByLabelText('Choose a file'),{target:{files:[new File(['Fictional Unicode titlemarker policy.'],filename,{type:'text/plain'})]}});
 fireEvent.submit(screen.getByRole('button',{name:'Save source for this agent'}).closest('form')!);
 await screen.findByText(/Source saved for Document Agent/);
 expect(await screen.findByText(filename,{selector:'strong'})).toBeVisible();
 expect(screen.queryByRole('alert')).toBeNull();
 const posts=request.mock.calls.filter(([,init])=>init?.method==='POST');
 expect(posts).toHaveLength(1);
 expect(new URLSearchParams(posts[0][0].split('?')[1]).get('title')).toBe(filename);
});
