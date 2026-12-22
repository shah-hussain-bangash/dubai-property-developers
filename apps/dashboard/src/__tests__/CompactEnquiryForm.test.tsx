import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicEnquiryForm} from '@/features/enquiries/PublicEnquiryForm';

const ticket='t'.repeat(43);
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it('presents the six reference fields with accessible names and explicit unchecked consent',async()=>{
 vi.stubGlobal('fetch',vi.fn().mockResolvedValue(Response.json({ticket})));
 render(<PublicEnquiryForm compact page="home"/>);
 expect(await screen.findByRole('button',{name:'Send'})).toBeEnabled();
 for(const [placeholder,name] of [['Name','Full name'],['Email','Email address'],['Phone (optional)','Phone / WhatsApp number'],['Budget (AED, optional)','Maximum budget (AED, optional)'],['Area preference','Community, project or area of interest'],['Message','Your enquiry']]){
  expect(screen.getByPlaceholderText(placeholder)).toBe(screen.getByLabelText(name));
 }
 expect(screen.getByLabelText('Full name')).toBeRequired();
 expect(screen.getByLabelText('Email address')).toBeRequired();
 expect(screen.getByLabelText('Phone / WhatsApp number')).not.toBeRequired();
 expect(screen.getByRole('checkbox')).toBeRequired();
 expect(screen.getByRole('checkbox')).not.toBeChecked();
 expect(screen.getByText('Contact & property preferences').closest('details')).not.toHaveAttribute('open');
 expect(screen.getByRole('link',{name:'privacy and data-use information'})).toHaveAttribute('href','/privacy');
});

it('retains channel validation, home source, property purpose and a real acknowledgement contract',async()=>{
 const fetch=vi.fn().mockResolvedValueOnce(Response.json({ticket})).mockResolvedValueOnce(Response.json({reference:'DPD-E-ABCDEF12'}));
 vi.stubGlobal('fetch',fetch);
 render(<PublicEnquiryForm compact page="home"/>);
 const send=await screen.findByRole('button',{name:'Send'});
 fireEvent.click(screen.getByText('Contact & property preferences'));
 fireEvent.change(screen.getByLabelText('Preferred contact method'),{target:{value:'Phone'}});
 expect(screen.getByLabelText('Phone / WhatsApp number')).toBeRequired();
 expect(screen.getByLabelText('Email address')).not.toBeRequired();
 fireEvent.change(screen.getByLabelText('I am interested in'),{target:{value:'Partnership'}});
 fireEvent.change(screen.getByLabelText('Full name'),{target:{value:'Fictional Compact Visitor'}});
 fireEvent.change(screen.getByLabelText('Phone / WhatsApp number'),{target:{value:'+971500000000'}});
 fireEvent.change(screen.getByLabelText('Community, project or area of interest'),{target:{value:'Fictional Marina brief'}});
 fireEvent.change(screen.getByLabelText('Your enquiry'),{target:{value:'Synthetic compact-form test only.'}});
 fireEvent.click(screen.getByRole('checkbox'));
 await act(async()=>{fireEvent.submit(send.closest('form')!);});
 expect(await screen.findByText('DPD-E-ABCDEF12')).toBeVisible();
 const body=JSON.parse(fetch.mock.calls[1][1].body);
 expect(body).toMatchObject({ticket,name:'Fictional Compact Visitor',phone:'+971500000000',page:'home',purpose:'Partnership',preference:'Phone',consent:true,interest:'Fictional Marina brief',budgetMax:0});
 expect(fetch.mock.calls[1][0]).toBe('/api/public/enquiries');
});

it('keeps compact input locked after an uncertain result and retries the identical request',async()=>{
 const fetch=vi.fn().mockResolvedValueOnce(Response.json({ticket})).mockRejectedValueOnce(new TypeError('Synthetic lost response')).mockResolvedValueOnce(Response.json({reference:'DPD-E-ABCDEF12'}));
 vi.stubGlobal('fetch',fetch);
 render(<PublicEnquiryForm compact page="home" interest="Fictional area"/>);
 const send=await screen.findByRole('button',{name:'Send'});
 fireEvent.change(screen.getByLabelText('Full name'),{target:{value:'Fictional Visitor'}});
 fireEvent.change(screen.getByLabelText('Email address'),{target:{value:'fictional@example.test'}});
 fireEvent.change(screen.getByLabelText('Your enquiry'),{target:{value:'Fictional enquiry'}});
 fireEvent.click(screen.getByRole('checkbox'));
 fireEvent.submit(send.closest('form')!);
 const retry=await screen.findByRole('button',{name:'Retry original enquiry'});
 expect(screen.getByLabelText('Full name')).toBeDisabled();
 fireEvent.click(retry);
 expect(await screen.findByText('DPD-E-ABCDEF12')).toBeVisible();
 expect(fetch.mock.calls[2][1].body).toBe(fetch.mock.calls[1][1].body);
});
