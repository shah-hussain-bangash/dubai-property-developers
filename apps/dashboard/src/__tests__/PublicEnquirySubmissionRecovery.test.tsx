import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicEnquiryForm} from '@/features/enquiries/PublicEnquiryForm';

const ticket='t'.repeat(43),reference='DPD-E-AAAAAAAA';
const fill=()=>{
  fireEvent.change(screen.getByLabelText('Full name'),{target:{value:'Fictional Visitor'}});
  fireEvent.change(screen.getByLabelText('Email address'),{target:{value:'fictional@example.com'}});
  fireEvent.change(screen.getByLabelText('Your enquiry'),{target:{value:'Fictional portfolio enquiry.'}});
  fireEvent.click(screen.getByRole('checkbox'));
};
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it.each([false,true])('retries the exact original submission after a lost response with pilot=%s',async pilot=>{
  let stored=false,creates=0;
  const fetch=vi.fn(async(_url:unknown,options?:RequestInit)=>{
    if(options?.method!=='POST')return Response.json({ticket});
    if(!stored){stored=true;creates++;throw new TypeError('Fictional lost response after commit');}
    return Response.json({reference,duplicate:true});
  });vi.stubGlobal('fetch',fetch);
  render(<PublicEnquiryForm interest="Fictional Marina apartment" pilot={pilot}/>);
  const submit=await screen.findByRole('button',{name:/Submit property enquiry/});fill();
  fireEvent.submit(submit.closest('form')!);
  const retry=await screen.findByRole('button',{name:'Retry original enquiry'});
  expect(screen.getByLabelText('Full name')).toBeDisabled();
  expect(screen.getByRole('checkbox')).toBeChecked();
  expect(screen.queryByRole('button',{name:'Refresh form'})).toBeNull();
  fireEvent.click(retry);
  expect(await screen.findByText(reference)).toBeVisible();
  expect(fetch.mock.calls[2][1]?.body).toBe(fetch.mock.calls[1][1]?.body);
  expect(creates).toBe(1);
  expect(fetch).toHaveBeenCalledTimes(3);
  expect(fetch.mock.calls.map(call=>call[0])).toEqual(Array(3).fill(pilot?'/api/saas-pilot/intake':'/api/public/enquiries'));
});

it.each([null,{}, {reference:'invalid-reference'}])('does not invent success for an invalid acknowledgement %j',async result=>{
  const fetch=vi.fn().mockResolvedValueOnce(Response.json({ticket})).mockResolvedValueOnce(Response.json(result));vi.stubGlobal('fetch',fetch);
  render(<PublicEnquiryForm interest="Fictional apartment"/>);
  const submit=await screen.findByRole('button',{name:/Submit property enquiry/});fill();fireEvent.submit(submit.closest('form')!);
  expect(await screen.findByRole('button',{name:'Retry original enquiry'})).toBeEnabled();
  expect(screen.getByRole('alert')).toHaveTextContent(/may already be saved/);
  expect(screen.queryByRole('status')).toBeNull();
  expect(screen.getByLabelText('Full name')).toBeDisabled();
  expect(fetch).toHaveBeenCalledTimes(2);
});

it.each(['server-error','invalid-json'])('retains the original submission after %s without preparing another ticket',async mode=>{
  const fetch=vi.fn().mockResolvedValueOnce(Response.json({ticket}));
  if(mode==='server-error')fetch.mockResolvedValueOnce(Response.json({error:'Temporarily unavailable'},{status:503}));
  else fetch.mockResolvedValueOnce({ok:true,json:async()=>{throw new SyntaxError('Invalid JSON');}});
  fetch.mockResolvedValueOnce(Response.json({reference,duplicate:true}));vi.stubGlobal('fetch',fetch);
  render(<PublicEnquiryForm interest="Fictional apartment"/>);
  const submit=await screen.findByRole('button',{name:/Submit property enquiry/});fill();fireEvent.submit(submit.closest('form')!);
  fireEvent.click(await screen.findByRole('button',{name:'Retry original enquiry'}));
  await screen.findByText(reference);
  expect(fetch.mock.calls[2][1].body).toBe(fetch.mock.calls[1][1].body);
  expect(fetch.mock.calls.filter(call=>call[1]?.method!=='POST')).toHaveLength(1);
});

it('permits corrections after a confirmed validation rejection',async()=>{
  const fetch=vi.fn().mockResolvedValueOnce(Response.json({ticket}))
    .mockResolvedValueOnce(Response.json({error:'Check the contact details.'},{status:400}))
    .mockResolvedValueOnce(Response.json({reference},{status:201}));vi.stubGlobal('fetch',fetch);
  render(<PublicEnquiryForm interest="Fictional apartment"/>);
  const submit=await screen.findByRole('button',{name:/Submit property enquiry/});fill();fireEvent.submit(submit.closest('form')!);
  expect(await screen.findByRole('alert')).toHaveTextContent('Check the contact details.');
  expect(screen.getByLabelText('Full name')).toBeEnabled();
  expect(screen.queryByRole('button',{name:'Retry original enquiry'})).toBeNull();
  fireEvent.change(screen.getByLabelText('Full name'),{target:{value:'Corrected Fictional Visitor'}});
  fireEvent.submit(screen.getByRole('button',{name:/Submit property enquiry/}).closest('form')!);
  await screen.findByText(reference);
  expect(JSON.parse(fetch.mock.calls[2][1].body)).toMatchObject({ticket,name:'Corrected Fictional Visitor'});
});

it('prevents overlapping submissions before React updates the busy state',async()=>{
  const fetch=vi.fn().mockResolvedValueOnce(Response.json({ticket})).mockReturnValueOnce(new Promise(()=>{}));vi.stubGlobal('fetch',fetch);
  render(<PublicEnquiryForm interest="Fictional apartment"/>);
  const form=(await screen.findByRole('button',{name:/Submit property enquiry/})).closest('form')!;fill();
  act(()=>{fireEvent.submit(form);fireEvent.submit(form);});
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(screen.getByRole('button',{name:'Saving your enquiry…'})).toBeDisabled();
});

it('does not acknowledge or retry a default submission through a different endpoint',async()=>{
  let finish!:(value:Response)=>void,preparations=0,posts=0;
  const fetch=vi.fn((_url:unknown,options?:RequestInit)=>{
    if(options?.method!=='POST')return Promise.resolve(Response.json({ticket:[ticket,'n'.repeat(43),'k'.repeat(43)][preparations++]}));
    if(posts++===0)return new Promise<Response>(resolve=>{finish=resolve;});
    return Promise.resolve(Response.json({reference,duplicate:true}));
  });vi.stubGlobal('fetch',fetch);
  const view=render(<PublicEnquiryForm interest="Fictional apartment"/>);
  const submit=await screen.findByRole('button',{name:/Submit property enquiry/});fill();fireEvent.submit(submit.closest('form')!);
  view.rerender(<PublicEnquiryForm interest="Fictional apartment" pilot/>);
  await act(async()=>{finish(Response.json({reference},{status:201}));});
  expect(fetch.mock.calls[1][1]?.signal?.aborted).toBe(true);
  expect(screen.queryByText(reference)).toBeNull();
  expect(screen.getByRole('button',{name:'Retry original enquiry'})).toBeDisabled();
  expect(screen.getByRole('alert')).toHaveTextContent(/Return to the original form/);
  view.rerender(<PublicEnquiryForm interest="Fictional apartment"/>);
  await waitFor(()=>expect(screen.getByRole('button',{name:'Retry original enquiry'})).toBeEnabled());
  fireEvent.click(screen.getByRole('button',{name:'Retry original enquiry'}));
  await screen.findByText(reference);
  const postCalls=fetch.mock.calls.filter(call=>call[1]?.method==='POST');
  expect(postCalls).toHaveLength(2);
  expect(postCalls[1][0]).toBe('/api/public/enquiries');
  expect(postCalls[1][1]?.body).toBe(postCalls[0][1]?.body);
  expect(JSON.parse(String(postCalls[1][1]?.body)).ticket).toBe(ticket);
});
