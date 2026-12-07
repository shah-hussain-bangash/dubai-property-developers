import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicEnquiryForm} from '@/features/enquiries/PublicEnquiryForm';

const response=(data:unknown)=>({ok:true,json:async()=>data});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it('offers recovery instead of getting stuck when preparation returns no ticket',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue(response({})));
  render(<PublicEnquiryForm/>);
  expect(await screen.findByRole('alert')).toHaveTextContent(/could not be prepared/);
  expect(screen.getByRole('button',{name:'Refresh form'})).toBeEnabled();
  expect(screen.getByRole('button',{name:'Preparing form…'})).toBeDisabled();
});

it.each([null,[],{ticket:42},{ticket:''},{ticket:'t'.repeat(42)},{ticket:'t'.repeat(44)},{ticket:'+'.repeat(43)}])('rejects invalid preparation data %j without enabling submission',async data=>{
  const fetch=vi.fn().mockResolvedValue(response(data));vi.stubGlobal('fetch',fetch);
  render(<PublicEnquiryForm/>);
  expect(await screen.findByRole('alert')).toHaveTextContent('The enquiry form could not be prepared. Please try again.');
  fireEvent.submit(screen.getByRole('button',{name:'Preparing form…'}).closest('form')!);
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole('button',{name:/Submit property enquiry/})).toBeNull();
});

it('recovers from invalid preparation while preserving entered details and consent',async()=>{
  const ticket='t'.repeat(43);
  const fetch=vi.fn().mockResolvedValueOnce(response({})).mockResolvedValueOnce(response({ticket})).mockResolvedValueOnce(response({reference:'DPD-E-AAAAAAAA'}));vi.stubGlobal('fetch',fetch);
  render(<PublicEnquiryForm interest="Fictional Marina apartment"/>);
  await screen.findByRole('alert');
  fireEvent.change(screen.getByLabelText('Full name'),{target:{value:'Fictional Visitor'}});
  fireEvent.change(screen.getByLabelText('Email address'),{target:{value:'fictional@example.com'}});
  fireEvent.change(screen.getByLabelText('Your enquiry'),{target:{value:'Fictional portfolio check only.'}});
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.click(screen.getByRole('button',{name:'Refresh form'}));
  const submit=await screen.findByRole('button',{name:/Submit property enquiry/});
  expect(submit).toBeEnabled();expect(screen.queryByRole('alert')).toBeNull();
  expect(screen.getByLabelText('Full name')).toHaveValue('Fictional Visitor');
  expect(screen.getByRole('checkbox')).toBeChecked();
  fireEvent.submit(submit.closest('form')!);
  expect(await screen.findByText('DPD-E-AAAAAAAA')).toBeVisible();
  expect(JSON.parse(fetch.mock.calls[2][1].body)).toMatchObject({ticket,name:'Fictional Visitor',email:'fictional@example.com',message:'Fictional portfolio check only.',consent:true});
  expect(fetch.mock.calls.slice(0,2).every(call=>call[1].method===undefined)).toBe(true);
});

it.each(['invalid-json','network','malformed-error'])('shows a readable retry for %s preparation failure',async mode=>{
  const fetch=vi.fn();
  if(mode==='invalid-json')fetch.mockResolvedValue({ok:true,json:async()=>{throw new SyntaxError('Raw parser detail');}});
  if(mode==='network')fetch.mockRejectedValue(new TypeError('Raw network detail'));
  if(mode==='malformed-error')fetch.mockResolvedValue({ok:false,json:async()=>({error:{message:'not a public string'}})});
  vi.stubGlobal('fetch',fetch);render(<PublicEnquiryForm/>);
  expect(await screen.findByRole('alert')).toHaveTextContent('The enquiry form could not be prepared. Please try again.');
  expect(screen.getByRole('button',{name:'Refresh form'})).toBeEnabled();
});

it('retains a useful server preparation error rather than replacing it with a generic message',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:false,json:async()=>({error:'Please wait before preparing another enquiry.'})}));
  render(<PublicEnquiryForm/>);
  expect(await screen.findByRole('alert')).toHaveTextContent('Please wait before preparing another enquiry.');
});

it.each([false,true])('uses validated preparation and recovery at the correct endpoint for pilot=%s',async pilot=>{
  const fetch=vi.fn().mockResolvedValueOnce(response({ticket:'invalid'})).mockResolvedValueOnce(response({ticket:'t'.repeat(43)}));
  vi.stubGlobal('fetch',fetch);render(<PublicEnquiryForm pilot={pilot}/>);
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button',{name:'Refresh form'}));
  expect(await screen.findByRole('button',{name:/Submit property enquiry/})).toBeEnabled();
  const endpoint=pilot?'/api/saas-pilot/intake':'/api/public/enquiries';
  expect(fetch.mock.calls.map(call=>call[0])).toEqual([endpoint,endpoint]);
  expect(fetch.mock.calls.every(call=>call[1].method===undefined)).toBe(true);
});
