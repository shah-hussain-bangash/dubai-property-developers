import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {EnquiryInbox} from '@/features/enquiries/EnquiryInbox';
import type {PortalEnquiry} from '@/lib/enquiryWorkflow';

const lead:PortalEnquiry={id:'a'.repeat(32),reference:'DPD-E-AAAAAAAA',name:'Fictional Buyer',email:'fictional@example.com',phone:'',interest:'Marina apartment',message:'Fictional enquiry only.',purpose:'Sale',budgetMax:2000000,preference:'Email',permission:'enquiry',page:'home',source:'website',sourceLabel:'Website enquiry',assignedTo:'',clientId:'',status:'New',notes:'',version:3,createdAt:1,updatedAt:1};
afterEach(cleanup);
function select(){fireEvent.click(screen.getByRole('button',{name:/^Fictional Buyer/}));}
function edit(){fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value:'Unsaved fictional note'}});}
function refresh(){fireEvent.click(screen.getByRole('button',{name:'Refresh enquiries'}));}

it('requires a choice before refreshing a dirty enquiry and keeps the draft when cancelled',()=>{
  const reload=vi.fn(),request=vi.fn();
  render(<EnquiryInbox enquiries={[lead]} admin onReload={reload} request={request}/>);
  select();edit();refresh();
  expect(reload).not.toHaveBeenCalled();
  expect(screen.getByRole('dialog',{name:'Refresh with unsaved enquiry changes'})).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'Keep editing'}));
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Unsaved fictional note');
  expect(reload).not.toHaveBeenCalled();expect(request).not.toHaveBeenCalled();
});

it('refreshes an empty or clean editor immediately without a prompt',()=>{
  const reload=vi.fn();render(<EnquiryInbox enquiries={[lead]} admin onReload={reload}/>);
  refresh();select();refresh();
  expect(reload).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

it('refreshes once after confirmation without saving or preemptively clearing the draft',()=>{
  const reload=vi.fn(),request=vi.fn();
  render(<EnquiryInbox enquiries={[lead]} admin onReload={reload} request={request}/>);
  select();edit();refresh();fireEvent.click(screen.getByRole('button',{name:'Refresh without saving'}));
  expect(reload).toHaveBeenCalledExactlyOnceWith();
  expect(request).not.toHaveBeenCalled();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Unsaved fictional note');
  refresh();expect(screen.getByRole('dialog',{name:'Refresh with unsaved enquiry changes'})).toBeVisible();
});

it('retains the draft after an unchanged server snapshot but replaces it on a newer version',()=>{
  const props={admin:true,onReload:vi.fn()};
  const view=render(<EnquiryInbox {...props} enquiries={[lead]}/>);
  select();edit();refresh();fireEvent.click(screen.getByRole('button',{name:'Refresh without saving'}));
  view.rerender(<EnquiryInbox {...props} enquiries={[{...lead}]}/>);
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Unsaved fictional note');
  view.rerender(<EnquiryInbox {...props} enquiries={[{...lead,version:4,notes:'New server notes'}]}/>);
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('New server notes');
});

it('Escape keeps the draft and returns focus to Refresh enquiries',()=>{
  const reload=vi.fn();render(<EnquiryInbox enquiries={[lead]} admin onReload={reload}/>);
  select();edit();const trigger=screen.getByRole('button',{name:'Refresh enquiries'});trigger.focus();refresh();
  fireEvent.keyDown(document,{key:'Escape'});
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(trigger).toHaveFocus();expect(reload).not.toHaveBeenCalled();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Unsaved fictional note');
});

it.each(['status','assignment'])('protects unsaved %s before refresh',(field)=>{
  const reload=vi.fn();
  render(<EnquiryInbox enquiries={[lead]} admin agents={[{id:'b'.repeat(32),name:'Fictional Agent',email:'agent@example.com'}]} onReload={reload}/>);
  select();fireEvent.change(screen.getByLabelText(field==='status'?'Enquiry status':'Assign approved agent'),{target:{value:field==='status'?'Closed':'b'.repeat(32)}});refresh();
  expect(reload).not.toHaveBeenCalled();
  expect(screen.getByRole('dialog',{name:'Refresh with unsaved enquiry changes'})).toBeVisible();
});

it('protects a retained client brief and keeps it after cancelling refresh',()=>{
  render(<EnquiryInbox enquiries={[{...lead,status:'Assigned'}]} onReload={vi.fn()}/>);
  select();fireEvent.click(screen.getByRole('button',{name:'Create client brief'}));
  fireEvent.change(screen.getByLabelText('Community keyword'),{target:{value:'Fictional Marina'}});
  fireEvent.click(screen.getByRole('button',{name:'Cancel'}));refresh();
  fireEvent.click(screen.getByRole('button',{name:'Keep editing'}));
  fireEvent.click(screen.getByRole('button',{name:'Create client brief'}));
  expect(screen.getByLabelText('Community keyword')).toHaveValue('Fictional Marina');
});

it('invalidates refresh confirmation after record removal or a new server version',()=>{
  const props={admin:true,onReload:vi.fn()};
  const view=render(<EnquiryInbox {...props} enquiries={[lead]}/>);
  select();edit();refresh();
  view.rerender(<EnquiryInbox {...props} enquiries={[{...lead,version:4}]}/>);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  edit();refresh();view.rerender(<EnquiryInbox {...props} enquiries={[]}/>);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  view.rerender(<EnquiryInbox {...props} enquiries={[lead]}/>);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(props.onReload).not.toHaveBeenCalled();
});
