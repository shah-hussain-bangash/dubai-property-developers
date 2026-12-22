import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {EnquiryInbox} from '@/features/enquiries/EnquiryInbox';
import type {PortalEnquiry} from '@/lib/enquiryWorkflow';

const lead:PortalEnquiry={id:'a'.repeat(32),reference:'DPD-E-AAAAAAAA',name:'Fictional Buyer',email:'fictional@example.com',phone:'',interest:'Marina apartment',message:'Fictional enquiry only.',purpose:'Sale',budgetMax:2000000,preference:'Email',permission:'enquiry',page:'home',source:'website',sourceLabel:'Website enquiry',assignedTo:'',clientId:'',status:'New',notes:'',version:3,createdAt:1,updatedAt:1};
afterEach(cleanup);
function pageExit(){const event=new Event('beforeunload',{cancelable:true});window.dispatchEvent(event);return event.defaultPrevented;}
function select(){fireEvent.click(screen.getByRole('button',{name:/^Fictional Buyer/}));}
function edit(){fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value:'Unsaved fictional note'}});}

it('requests the browser page-exit warning only while review notes are unsaved',()=>{
  render(<EnquiryInbox enquiries={[lead]} admin onReload={vi.fn()}/>);
  expect(pageExit()).toBe(false);select();expect(pageExit()).toBe(false);
  edit();expect(pageExit()).toBe(true);
  fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value:lead.notes}});
  expect(pageExit()).toBe(false);
});

it.each(['status','assignment'])('warns for unsaved %s changes',(field)=>{
  render(<EnquiryInbox enquiries={[lead]} admin agents={[{id:'b'.repeat(32),name:'Fictional Agent',email:'agent@example.com'}]} onReload={vi.fn()}/>);
  select();fireEvent.change(screen.getByLabelText(field==='status'?'Enquiry status':'Assign approved agent'),{target:{value:field==='status'?'Closed':'b'.repeat(32)}});
  expect(pageExit()).toBe(true);
});

it('warns for a retained client-brief draft after its dialog closes',()=>{
  render(<EnquiryInbox enquiries={[{...lead,status:'Assigned'}]} onReload={vi.fn()}/>);
  select();fireEvent.click(screen.getByRole('button',{name:'Create client brief'}));
  expect(pageExit()).toBe(false);
  fireEvent.change(screen.getByLabelText('Community keyword'),{target:{value:'Fictional Marina'}});
  fireEvent.click(screen.getByRole('button',{name:'Cancel'}));
  expect(pageExit()).toBe(true);
});

it('warns during an unchanged review save and removes the warning after acknowledgement',async()=>{
  let resolve!:(value:unknown)=>void;
  const request=vi.fn(()=>new Promise(done=>{resolve=done;}));
  render(<EnquiryInbox enquiries={[lead]} admin onReload={vi.fn()} request={request}/>);
  select();fireEvent.submit(screen.getByRole('button',{name:'Save enquiry'}).closest('form')!);
  expect(pageExit()).toBe(true);resolve({});
  await screen.findByText('Review details saved. No message sent.');
  expect(pageExit()).toBe(false);
  edit();expect(pageExit()).toBe(true);
  expect(request).toHaveBeenCalledOnce();
});

it('retains the warning after a failed save',async()=>{
  render(<EnquiryInbox enquiries={[lead]} admin onReload={vi.fn()} request={vi.fn().mockRejectedValue(new Error('Fictional save failure'))}/>);
  select();edit();fireEvent.submit(screen.getByRole('button',{name:'Save enquiry'}).closest('form')!);
  await screen.findByText('Fictional save failure');expect(pageExit()).toBe(true);
});

it('warns during conversion and clears an acknowledged client-brief draft',async()=>{
  let resolve!:(value:unknown)=>void;
  const request=vi.fn(()=>new Promise(done=>{resolve=done;}));
  render(<EnquiryInbox enquiries={[{...lead,status:'Assigned'}]} onReload={vi.fn()} request={request}/>);
  select();fireEvent.click(screen.getByRole('button',{name:'Create client brief'}));
  fireEvent.change(screen.getByLabelText('Community keyword'),{target:{value:'Fictional Marina'}});
  fireEvent.submit(screen.getByRole('button',{name:'Confirm client brief'}).closest('form')!);
  expect(pageExit()).toBe(true);resolve({});
  await screen.findByText('Client brief created from this enquiry.');
  expect(pageExit()).toBe(false);
});

it('removes the listener when the editor unmounts',()=>{
  const view=render(<EnquiryInbox enquiries={[lead]} admin onReload={vi.fn()}/>);
  select();edit();expect(pageExit()).toBe(true);
  view.unmount();expect(pageExit()).toBe(false);
});

it('removes the old warning after a confirmed switch to a clean record',()=>{
  const other={...lead,id:'b'.repeat(32),reference:'DPD-E-BBBBBBBB',name:'Other Fictional Buyer'};
  render(<EnquiryInbox enquiries={[lead,other]} admin onReload={vi.fn()}/>);
  select();edit();fireEvent.click(screen.getByRole('button',{name:/Other Fictional Buyer/}));
  fireEvent.click(screen.getByRole('button',{name:'Discard changes and switch'}));
  expect(pageExit()).toBe(false);
});

it('cleans up the old listener when the selected record is removed or revised',async()=>{
  const props={admin:true,onReload:vi.fn()};
  const view=render(<EnquiryInbox {...props} enquiries={[lead]}/>);
  select();edit();
  view.rerender(<EnquiryInbox {...props} enquiries={[{...lead,version:4,notes:'Server update'}]}/>);
  expect(pageExit()).toBe(false);
  edit();expect(pageExit()).toBe(true);
  view.rerender(<EnquiryInbox {...props} enquiries={[]}/>);
  await waitFor(()=>expect(pageExit()).toBe(false));
});
