import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {EnquiryInbox} from '@/features/enquiries/EnquiryInbox';
import type {PortalEnquiry} from '@/lib/enquiryWorkflow';

const lead:PortalEnquiry={id:'a'.repeat(32),reference:'DPD-E-AAAAAAAA',name:'Fictional Buyer',email:'fictional@example.com',phone:'',interest:'Marina apartment',message:'Fictional enquiry only.',purpose:'Sale',budgetMax:2000000,preference:'Email',permission:'enquiry',page:'home',source:'website',sourceLabel:'Website enquiry',assignedTo:'',clientId:'',status:'New',notes:'',version:3,createdAt:1,updatedAt:1};
afterEach(cleanup);
function select(){fireEvent.click(screen.getByRole('button',{name:/^Fictional Buyer/}));}
function editNotes(value='Fictional review draft'){fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value}});}
function save(){fireEvent.submit(screen.getByRole('button',{name:'Save enquiry'}).closest('form')!);}

it('replaces the saved notice with an unsaved status after further edits',async()=>{
  render(<EnquiryInbox enquiries={[lead]} admin onReload={vi.fn()} request={vi.fn().mockResolvedValue({})}/>);
  select();editNotes();save();await screen.findByText('Review details saved. No message sent.');
  editNotes('Later unsaved draft');
  expect(screen.queryByText('Review details saved. No message sent.')).not.toBeInTheDocument();
  expect(screen.getByRole('status')).toHaveTextContent('Unsaved review details.');
});

it('does not invent unsaved changes for a clean or reverted editor',()=>{
  render(<EnquiryInbox enquiries={[lead]} admin onReload={vi.fn()}/>);select();
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
  editNotes();expect(screen.getByRole('status')).toHaveTextContent('Unsaved review details.');
  editNotes('');expect(screen.queryByRole('status')).not.toBeInTheDocument();
});

it.each(['status','assignment'])('labels unsaved %s as review details',(field)=>{
  render(<EnquiryInbox enquiries={[lead]} admin agents={[{id:'b'.repeat(32),name:'Fictional Agent',email:'agent@example.com'}]} onReload={vi.fn()}/>);select();
  fireEvent.change(screen.getByLabelText(field==='status'?'Enquiry status':'Assign approved agent'),{target:{value:field==='status'?'Closed':'b'.repeat(32)}});
  expect(screen.getByRole('status')).toHaveTextContent('Unsaved review details.');
});

it('labels a retained cancelled client-brief draft separately',()=>{
  render(<EnquiryInbox enquiries={[{...lead,status:'Assigned'}]} onReload={vi.fn()}/>);select();
  fireEvent.click(screen.getByRole('button',{name:'Create client brief'}));
  fireEvent.change(screen.getByLabelText('Community keyword'),{target:{value:'Fictional Marina'}});
  fireEvent.click(screen.getByRole('button',{name:'Cancel'}));
  expect(screen.getByRole('status')).toHaveTextContent('Unsaved client brief.');
});

it('does not imply a review save also saved the client-brief draft',async()=>{
  render(<EnquiryInbox enquiries={[{...lead,status:'Assigned'}]} onReload={vi.fn()} request={vi.fn().mockResolvedValue({})}/>);select();editNotes();
  fireEvent.click(screen.getByRole('button',{name:'Create client brief'}));
  fireEvent.change(screen.getByLabelText('Community keyword'),{target:{value:'Fictional Marina'}});
  fireEvent.click(screen.getByRole('button',{name:'Cancel'}));
  expect(screen.getByRole('status')).toHaveTextContent('Unsaved review details and client brief.');
  save();await screen.findByText('Unsaved client brief.');
  expect(screen.getByText('Review details saved. No message sent.')).toBeVisible();
});

it('does not imply conversion also saved the review notes',async()=>{
  render(<EnquiryInbox enquiries={[{...lead,status:'Assigned'}]} onReload={vi.fn()} request={vi.fn().mockResolvedValue({})}/>);select();editNotes();
  fireEvent.click(screen.getByRole('button',{name:'Create client brief'}));
  fireEvent.change(screen.getByLabelText('Community keyword'),{target:{value:'Fictional Marina'}});
  fireEvent.submit(screen.getByRole('button',{name:'Confirm client brief'}).closest('form')!);
  await screen.findByText('Unsaved review details.');
  expect(screen.getByText('Client brief created from this enquiry.')).toBeVisible();
});

it('retains the unsaved indicator after a rejected save',async()=>{
  render(<EnquiryInbox enquiries={[lead]} admin onReload={vi.fn()} request={vi.fn().mockRejectedValue(new Error('Fictional conflict'))}/>);select();editNotes();save();
  await screen.findByRole('alert');
  expect(screen.getByRole('status')).toHaveTextContent('Unsaved review details.');
});

it('hides an earlier success while a subsequent unchanged save is pending or fails',async()=>{
  let reject!:(reason:Error)=>void;
  const request=vi.fn().mockResolvedValueOnce({}).mockImplementationOnce(()=>new Promise((_,fail)=>{reject=fail;}));
  render(<EnquiryInbox enquiries={[lead]} admin onReload={vi.fn()} request={request}/>);select();save();
  await screen.findByText('Review details saved. No message sent.');save();
  expect(screen.queryByText('Review details saved. No message sent.')).not.toBeInTheDocument();
  reject(new Error('Fictional second-save failure'));await screen.findByRole('alert');
  expect(screen.queryByText('Review details saved. No message sent.')).not.toBeInTheDocument();
});

it('removes the old draft status when the server replaces the editor version',()=>{
  const props={admin:true,onReload:vi.fn()};
  const view=render(<EnquiryInbox {...props} enquiries={[lead]}/>);select();editNotes();
  view.rerender(<EnquiryInbox {...props} enquiries={[{...lead,version:4,notes:'Server replacement'}]}/>);
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Server replacement');
});
