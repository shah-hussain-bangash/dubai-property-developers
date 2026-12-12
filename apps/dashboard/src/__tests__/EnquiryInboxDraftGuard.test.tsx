import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {EnquiryInbox} from '@/features/enquiries/EnquiryInbox';
import type {PortalEnquiry} from '@/lib/enquiryWorkflow';

const first:PortalEnquiry={id:'a'.repeat(32),reference:'DPD-E-AAAAAAAA',name:'Fictional Marina Buyer',email:'fictional@example.com',phone:'',interest:'Marina apartment',message:'Fictional enquiry only.',purpose:'Sale',budgetMax:2000000,preference:'Email',permission:'enquiry',page:'home',source:'website',sourceLabel:'Website enquiry',assignedTo:'',clientId:'',status:'New',notes:'',version:3,createdAt:1,updatedAt:1};
const second={...first,id:'b'.repeat(32),reference:'DPD-E-BBBBBBBB',name:'Fictional Villa Buyer',notes:'Second saved notes'};
afterEach(cleanup);
const selectFirst=()=>fireEvent.click(screen.getByRole('button',{name:/Fictional Marina Buyer/}));
const selectSecond=()=>fireEvent.click(screen.getByRole('button',{name:/Fictional Villa Buyer/}));
const editNotes=()=>fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value:'Keep this unsaved draft'}});

it('keeps the current enquiry and its unsaved notes until switching is explicitly confirmed',()=>{
  const request=vi.fn(),reload=vi.fn();
  render(<EnquiryInbox enquiries={[first,second]} admin onReload={reload} request={request}/>);
  selectFirst();editNotes();selectSecond();
  expect(screen.getByRole('dialog',{name:'Unsaved enquiry changes'})).toBeVisible();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Keep this unsaved draft');
  expect(screen.getByRole('button',{name:/Fictional Marina Buyer/})).toHaveAttribute('aria-pressed','true');
  fireEvent.click(screen.getByRole('button',{name:'Keep editing'}));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Keep this unsaved draft');
  expect(request).not.toHaveBeenCalled();expect(reload).not.toHaveBeenCalled();
});

it('discards only after confirmation and opens the requested record without a save',()=>{
  const request=vi.fn();
  render(<EnquiryInbox enquiries={[first,second]} admin onReload={vi.fn()} request={request}/>);
  selectFirst();editNotes();selectSecond();
  fireEvent.click(screen.getByRole('button',{name:'Discard changes and switch'}));
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Second saved notes');
  expect(screen.getByRole('button',{name:/Fictional Villa Buyer/})).toHaveAttribute('aria-pressed','true');
  expect(request).not.toHaveBeenCalled();
});

it('allows unchanged and reverted drafts to switch without prompting',()=>{
  render(<EnquiryInbox enquiries={[first,second]} admin onReload={vi.fn()}/>);
  selectFirst();selectSecond();selectFirst();editNotes();
  fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value:first.notes}});
  selectSecond();
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Second saved notes');
});

it('does not prompt when the already selected row is clicked',()=>{
  render(<EnquiryInbox enquiries={[first,second]} admin onReload={vi.fn()}/>);
  selectFirst();editNotes();selectFirst();
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Keep this unsaved draft');
});

it.each(['status','assignment'])('protects an unsaved %s change',(field)=>{
  render(<EnquiryInbox enquiries={[first,second]} admin agents={[{id:'c'.repeat(32),name:'Fictional Agent',email:'agent@example.com'}]} onReload={vi.fn()}/>);
  selectFirst();
  fireEvent.change(screen.getByLabelText(field==='status'?'Enquiry status':'Assign approved agent'),{target:{value:field==='status'?'Closed':'c'.repeat(32)}});
  selectSecond();
  expect(screen.getByRole('dialog',{name:'Unsaved enquiry changes'})).toBeVisible();
});

it('protects a retained client-brief draft after its dialog is cancelled',()=>{
  render(<EnquiryInbox enquiries={[{...first,status:'Assigned'},second]} onReload={vi.fn()}/>);
  selectFirst();
  fireEvent.click(screen.getByRole('button',{name:'Create client brief'}));
  fireEvent.change(screen.getByLabelText('Community keyword'),{target:{value:'Fictional Marina'}});
  fireEvent.click(screen.getByRole('button',{name:'Cancel'}));
  selectSecond();
  fireEvent.click(screen.getByRole('button',{name:'Keep editing'}));
  fireEvent.click(screen.getByRole('button',{name:'Create client brief'}));
  expect(screen.getByLabelText('Community keyword')).toHaveValue('Fictional Marina');
});

it('blocks switching and refresh during save, then permits switching after acknowledgement',async()=>{
  let resolve!: (value:unknown)=>void;
  const request=vi.fn(()=>new Promise(resolveRequest=>{resolve=resolveRequest;})),reload=vi.fn();
  render(<EnquiryInbox enquiries={[first,second]} admin onReload={reload} request={request}/>);
  selectFirst();editNotes();
  fireEvent.submit(screen.getByRole('button',{name:'Save enquiry'}).closest('form')!);
  expect(screen.getByRole('button',{name:/Fictional Villa Buyer/})).toBeDisabled();
  expect(screen.getByRole('button',{name:'Refresh enquiries'})).toBeDisabled();
  selectSecond();expect(screen.getByLabelText('Internal review notes')).toHaveValue('Keep this unsaved draft');
  resolve({});
  await waitFor(()=>expect(screen.getByRole('button',{name:/Fictional Villa Buyer/})).toBeEnabled());
  expect(request).toHaveBeenCalledExactlyOnceWith('enquiries/'+first.id,'PATCH',{version:3,enquiry:{assignedTo:'',status:'New',notes:'Keep this unsaved draft'}});
  selectSecond();expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(reload).toHaveBeenCalledOnce();
});

it('retains the guard after a rejected save',async()=>{
  const request=vi.fn().mockRejectedValue(new Error('Fictional save conflict'));
  render(<EnquiryInbox enquiries={[first,second]} admin onReload={vi.fn()} request={request}/>);
  selectFirst();editNotes();fireEvent.submit(screen.getByRole('button',{name:'Save enquiry'}).closest('form')!);
  await screen.findByText('Fictional save conflict');selectSecond();
  expect(screen.getByRole('dialog',{name:'Unsaved enquiry changes'})).toBeVisible();
});

it('protects edits made after an acknowledged save',async()=>{
  render(<EnquiryInbox enquiries={[first,second]} admin onReload={vi.fn()} request={vi.fn().mockResolvedValue({})}/>);
  selectFirst();editNotes();fireEvent.submit(screen.getByRole('button',{name:'Save enquiry'}).closest('form')!);
  await screen.findByText('Review details saved. No message sent.');
  fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value:'Later edit'}});selectSecond();
  expect(screen.getByRole('dialog',{name:'Unsaved enquiry changes'})).toBeVisible();
});

it('Escape keeps the draft and returns focus to the switch trigger',()=>{
  render(<EnquiryInbox enquiries={[first,second]} admin onReload={vi.fn()}/>);
  selectFirst();editNotes();
  const target=screen.getByRole('button',{name:/Fictional Villa Buyer/});target.focus();selectSecond();
  fireEvent.keyDown(document,{key:'Escape'});
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Keep this unsaved draft');
  expect(target).toHaveFocus();
});

it('drops a pending switch when its target disappears and does not reopen it on reappearance',()=>{
  const props={admin:true,onReload:vi.fn()};
  const view=render(<EnquiryInbox {...props} enquiries={[first,second]}/>);
  selectFirst();editNotes();selectSecond();
  view.rerender(<EnquiryInbox {...props} enquiries={[first]}/>);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  view.rerender(<EnquiryInbox {...props} enquiries={[first,second]}/>);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Keep this unsaved draft');
});

it('invalidates the prompt when a server revision replaces the selected editor',()=>{
  const props={admin:true,onReload:vi.fn()};
  const view=render(<EnquiryInbox {...props} enquiries={[first,second]}/>);
  selectFirst();editNotes();selectSecond();
  view.rerender(<EnquiryInbox {...props} enquiries={[{...first,version:4,notes:'New server version'},second]}/>);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('New server version');
  selectSecond();expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});
