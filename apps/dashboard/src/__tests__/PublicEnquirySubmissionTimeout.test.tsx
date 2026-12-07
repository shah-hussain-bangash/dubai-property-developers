import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicEnquiryForm} from '@/features/enquiries/PublicEnquiryForm';
import {sendEnquirySubmission} from '@/services/enquirySubmission';

const ticket='t'.repeat(43);
afterEach(()=>{cleanup();vi.useRealTimers();vi.unstubAllGlobals();});

it('offers original-request recovery when a submission has not settled after 30 seconds',async()=>{
  vi.useFakeTimers();const fetch=vi.fn().mockResolvedValueOnce(Response.json({ticket})).mockReturnValueOnce(new Promise(()=>{}));vi.stubGlobal('fetch',fetch);
  await act(async()=>{render(<PublicEnquiryForm interest="Fictional apartment"/>);});
  fireEvent.submit(screen.getByRole('button',{name:/Submit property enquiry/}).closest('form')!);
  await act(async()=>{await vi.advanceTimersByTimeAsync(30000);});
  expect(screen.getByRole('button',{name:'Retry original enquiry'})).toBeEnabled();
  expect(screen.getByRole('alert')).toHaveTextContent(/took too long to confirm/);
  expect(fetch).toHaveBeenCalledTimes(2);
});

it.each([
  [false,'fetch'],[false,'body'],[true,'fetch'],[true,'body'],
])('preserves the original request after a stalled response with pilot=%s and stage=%s',async(pilot,stage)=>{
  vi.useFakeTimers();let finishOld!:(value:unknown)=>void,finishRetry!:(value:Response)=>void;
  const old=new Promise(resolve=>{finishOld=resolve;});
  const fetch=vi.fn().mockResolvedValueOnce(Response.json({ticket}))
    .mockReturnValueOnce(stage==='fetch'?old:Promise.resolve({ok:true,status:201,json:()=>old}))
    .mockReturnValueOnce(new Promise<Response>(resolve=>{finishRetry=resolve;}));vi.stubGlobal('fetch',fetch);
  await act(async()=>{render(<PublicEnquiryForm interest="Fictional apartment" pilot={Boolean(pilot)}/>);});
  fireEvent.change(screen.getByLabelText('Full name'),{target:{value:'Fictional Visitor'}});
  fireEvent.change(screen.getByLabelText('Email address'),{target:{value:'fictional@example.com'}});
  fireEvent.change(screen.getByLabelText('Your enquiry'),{target:{value:'Fictional submission deadline check.'}});
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.submit(screen.getByRole('button',{name:/Submit property enquiry/}).closest('form')!);
  await act(async()=>{await vi.advanceTimersByTimeAsync(29999);});
  expect(screen.getByRole('button',{name:'Saving your enquiry…'})).toBeDisabled();
  expect(screen.queryByRole('button',{name:'Retry original enquiry'})).toBeNull();
  await act(async()=>{await vi.advanceTimersByTimeAsync(1);});
  expect(fetch.mock.calls[1][1].signal.aborted).toBe(true);
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(screen.getByLabelText('Full name')).toHaveValue('Fictional Visitor');
  expect(screen.getByRole('checkbox')).toBeChecked();
  fireEvent.click(screen.getByRole('button',{name:'Retry original enquiry'}));
  await act(async()=>{finishOld(stage==='fetch'?Response.json({reference:'DPD-E-BBBBBBBB'}):{reference:'DPD-E-BBBBBBBB'});});
  expect(screen.getByRole('button',{name:'Saving your enquiry…'})).toBeDisabled();
  expect(screen.queryByText('DPD-E-BBBBBBBB')).toBeNull();
  await act(async()=>{finishRetry(Response.json({reference:'DPD-E-AAAAAAAA',duplicate:true}));});
  expect(screen.getByText('DPD-E-AAAAAAAA')).toBeVisible();
  expect(fetch.mock.calls[2][1].body).toBe(fetch.mock.calls[1][1].body);
  expect(fetch.mock.calls[2][0]).toBe(pilot?'/api/saas-pilot/intake':'/api/public/enquiries');
  expect(fetch).toHaveBeenCalledTimes(3);
});

it('aborts a pending response on unmount without starting another submission',async()=>{
  vi.useFakeTimers();const fetch=vi.fn().mockResolvedValueOnce(Response.json({ticket})).mockReturnValueOnce(new Promise(()=>{}));vi.stubGlobal('fetch',fetch);
  let view!:ReturnType<typeof render>;
  await act(async()=>{view=render(<PublicEnquiryForm/>);});
  fireEvent.submit(screen.getByRole('button',{name:/Submit property enquiry/}).closest('form')!);
  const signal=fetch.mock.calls[1][1].signal;
  await act(async()=>{view.unmount();});
  expect(signal.aborted).toBe(true);
  await act(async()=>{await vi.advanceTimersByTimeAsync(60000);});
  expect(fetch).toHaveBeenCalledTimes(2);
});

it('clears the deadline after a quick confirmed submission',async()=>{
  vi.useFakeTimers();const fetch=vi.fn().mockResolvedValueOnce(Response.json({ticket})).mockResolvedValueOnce(Response.json({reference:'DPD-E-AAAAAAAA'}));vi.stubGlobal('fetch',fetch);
  await act(async()=>{render(<PublicEnquiryForm/>);});
  await act(async()=>{fireEvent.submit(screen.getByRole('button',{name:/Submit property enquiry/}).closest('form')!);});
  expect(screen.getByText('DPD-E-AAAAAAAA')).toBeVisible();
  await act(async()=>{await vi.advanceTimersByTimeAsync(60000);});
  expect(fetch.mock.calls[1][1].signal.aborted).toBe(false);
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole('alert')).toBeNull();
});

it('does not send an already cancelled submission',async()=>{
  const fetch=vi.fn();vi.stubGlobal('fetch',fetch);const controller=new AbortController();controller.abort();
  await expect(sendEnquirySubmission({endpoint:'/api/public/enquiries',body:'{}'},controller.signal)).rejects.toThrow('cancelled');
  expect(fetch).not.toHaveBeenCalled();
});
