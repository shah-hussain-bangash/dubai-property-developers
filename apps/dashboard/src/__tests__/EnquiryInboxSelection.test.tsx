import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {EnquiryInbox} from '@/features/enquiries/EnquiryInbox';
import type {PortalEnquiry} from '@/lib/enquiryWorkflow';

const lead:PortalEnquiry={id:'a'.repeat(32),reference:'DPD-E-AAAAAAAA',name:'Fictional Marina Buyer',email:'fictional@example.com',phone:'',interest:'Marina apartment',message:'Fictional enquiry only.',purpose:'Sale',budgetMax:2000000,preference:'Email',permission:'enquiry',page:'home',source:'website',sourceLabel:'Website enquiry',assignedTo:'',clientId:'',status:'New',notes:'',version:3,createdAt:1,updatedAt:1};
afterEach(cleanup);
it('explains why the selected editor remains open when its row is hidden by filters',()=>{
  render(<EnquiryInbox enquiries={[lead]} admin onReload={vi.fn()}/>);
  fireEvent.click(screen.getByRole('button',{name:/Fictional Marina Buyer/}));
  fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value:'Unsaved fictional review draft'}});
  fireEvent.change(screen.getByLabelText('Search enquiries'),{target:{value:'unmatched'}});
  expect(screen.getByText('The selected enquiry is outside the current filters.')).toHaveAttribute('role','status');
  expect(screen.getByRole('button',{name:'Show selected enquiry'})).toBeEnabled();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Unsaved fictional review draft');
});

it.each([
  ['Search enquiries','unmatched'],
  ['Enquiry source','crm'],
  ['Filter enquiry status','Closed'],
])('recovers a hidden selection after changing %s without losing drafts or making requests',(label,value)=>{
  const reload=vi.fn(),request=vi.fn();
  render(<EnquiryInbox enquiries={[lead]} admin onReload={reload} request={request}/>);
  fireEvent.click(screen.getByRole('button',{name:/Fictional Marina Buyer/}));
  fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value:'Keep my draft'}});
  fireEvent.change(screen.getByLabelText(label),{target:{value}});
  fireEvent.click(screen.getByRole('button',{name:'Show selected enquiry'}));
  expect(screen.getByLabelText('Search enquiries')).toHaveValue('');
  expect(screen.getByLabelText('Enquiry source')).toHaveValue('All sources');
  expect(screen.getByLabelText('Filter enquiry status')).toHaveValue('All statuses');
  expect(screen.getByRole('button',{name:/Fictional Marina Buyer/})).toHaveAttribute('aria-pressed','true');
  expect(screen.queryByText('The selected enquiry is outside the current filters.')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Keep my draft');
  expect(reload).not.toHaveBeenCalled();
  expect(request).not.toHaveBeenCalled();
});

it('switches editors to the selected record and closes an editor removed by refresh',()=>{
  const other={...lead,id:'b'.repeat(32),reference:'DPD-E-BBBBBBBB',name:'Fictional Villa Buyer',notes:'Other record notes'};
  const props={admin:true,onReload:vi.fn()};
  const view=render(<EnquiryInbox {...props} enquiries={[lead,other]}/>);
  fireEvent.click(screen.getByRole('button',{name:/Fictional Marina Buyer/}));
  fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value:'First draft'}});
  fireEvent.change(screen.getByLabelText('Search enquiries'),{target:{value:'Villa'}});
  fireEvent.click(screen.getByRole('button',{name:/Fictional Villa Buyer/}));
  fireEvent.click(screen.getByRole('button',{name:'Discard changes and switch'}));
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Other record notes');
  expect(screen.queryByText('The selected enquiry is outside the current filters.')).not.toBeInTheDocument();
  expect(screen.getByRole('button',{name:/Fictional Villa Buyer/})).toHaveAttribute('aria-pressed','true');
  view.rerender(<EnquiryInbox {...props} enquiries={[lead]}/>);
  expect(screen.queryByLabelText('Internal review notes')).not.toBeInTheDocument();
  expect(screen.queryByRole('button',{name:'Show selected enquiry'})).not.toBeInTheDocument();
});

it('replaces the draft with the server record after a version change',()=>{
  const props={admin:true,onReload:vi.fn()};
  const view=render(<EnquiryInbox {...props} enquiries={[lead]}/>);
  fireEvent.click(screen.getByRole('button',{name:/Fictional Marina Buyer/}));
  fireEvent.change(screen.getByLabelText('Internal review notes'),{target:{value:'Old draft'}});
  view.rerender(<EnquiryInbox {...props} enquiries={[{...lead,version:4,notes:'Current saved notes'}]}/>);
  expect(screen.getByLabelText('Internal review notes')).toHaveValue('Current saved notes');
});
