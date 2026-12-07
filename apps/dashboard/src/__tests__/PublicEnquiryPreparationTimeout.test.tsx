import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicEnquiryForm} from '@/features/enquiries/PublicEnquiryForm';
import {readEnquiryPreparation} from '@/services/enquiryPreparationRead';

const ticket='t'.repeat(43),newTicket='n'.repeat(43);
const response=(data:unknown)=>({ok:true,json:async()=>data});
const details=()=>{
  fireEvent.change(screen.getByLabelText('Full name'),{target:{value:'Fictional Visitor'}});
  fireEvent.change(screen.getByLabelText('Email address'),{target:{value:'fictional@example.com'}});
  fireEvent.change(screen.getByLabelText('Your enquiry'),{target:{value:'Fictional enquiry only.'}});
  fireEvent.click(screen.getByRole('checkbox'));
};

afterEach(()=>{cleanup();vi.useRealTimers();vi.unstubAllGlobals();});
it('offers preparation retry after a stalled read reaches 15 seconds',async()=>{
  vi.useFakeTimers();vi.stubGlobal('fetch',vi.fn(()=>new Promise(()=>{})));
  render(<PublicEnquiryForm/>);
  await act(async()=>{await vi.advanceTimersByTimeAsync(14999);});
  expect(screen.queryByRole('alert')).toBeNull();
  await act(async()=>{await vi.advanceTimersByTimeAsync(1);});
  expect(screen.getByRole('alert')).toHaveTextContent(/took too long to prepare/);
  expect(screen.getByRole('button',{name:'Refresh form'})).toBeEnabled();
  expect(screen.getByRole('button',{name:'Form not ready'})).toBeDisabled();
});

it.each(['fetch','body'])('ignores a late %s after timeout and retries using the newly prepared ticket',async stage=>{
  vi.useFakeTimers();let finish!:(value:unknown)=>void;
  const pending=new Promise(resolve=>{finish=resolve;});
  const fetch=vi.fn().mockReturnValueOnce(stage==='fetch'?pending:Promise.resolve({ok:true,json:()=>pending}))
    .mockResolvedValueOnce(response({ticket:newTicket})).mockResolvedValueOnce(response({reference:'DPD-E-AAAAAAAA'}));
  vi.stubGlobal('fetch',fetch);render(<PublicEnquiryForm interest="Fictional apartment"/>);details();
  await act(async()=>{await vi.advanceTimersByTimeAsync(15000);});
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(true);
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'Refresh form'}));});
  expect(screen.getByRole('button',{name:/Submit property enquiry/})).toBeEnabled();
  await act(async()=>{finish(stage==='fetch'?response({ticket}):{ticket});});
  expect(screen.getByLabelText('Full name')).toHaveValue('Fictional Visitor');
  expect(screen.getByRole('checkbox')).toBeChecked();
  await act(async()=>{fireEvent.submit(screen.getByRole('button',{name:/Submit property enquiry/}).closest('form')!);});
  expect(JSON.parse(fetch.mock.calls[2][1].body)).toMatchObject({ticket:newTicket,consent:true,name:'Fictional Visitor'});
  expect(screen.getByText('DPD-E-AAAAAAAA')).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(3);
});

it('aborts pending preparation on unmount without starting another read',async()=>{
  vi.useFakeTimers();const fetch=vi.fn().mockReturnValue(new Promise(()=>{}));vi.stubGlobal('fetch',fetch);
  const view=render(<PublicEnquiryForm/>);const signal=fetch.mock.calls[0][1].signal;
  await act(async()=>{view.unmount();});
  expect(signal.aborted).toBe(true);
  await act(async()=>{await vi.advanceTimersByTimeAsync(30000);});
  expect(fetch).toHaveBeenCalledOnce();
});

it('clears the deadline when preparation completes quickly',async()=>{
  vi.useFakeTimers();const fetch=vi.fn().mockResolvedValue(response({ticket}));vi.stubGlobal('fetch',fetch);
  await act(async()=>{render(<PublicEnquiryForm/>);});
  expect(screen.getByRole('button',{name:/Submit property enquiry/})).toBeEnabled();
  await act(async()=>{await vi.advanceTimersByTimeAsync(30000);});
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(false);
  expect(screen.queryByRole('alert')).toBeNull();
});

it('cancels an old endpoint read and never lets it replace the current pilot ticket',async()=>{
  vi.useFakeTimers();let finish!:(value:unknown)=>void;
  const fetch=vi.fn().mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}))
    .mockResolvedValueOnce(response({ticket:newTicket})).mockResolvedValueOnce(response({reference:'DPD-E-AAAAAAAA'}));
  vi.stubGlobal('fetch',fetch);const view=render(<PublicEnquiryForm/>);details();
  await act(async()=>{view.rerender(<PublicEnquiryForm pilot/>);});
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(true);
  await act(async()=>{finish(response({ticket}));});
  await act(async()=>{fireEvent.submit(screen.getByRole('button',{name:/Submit property enquiry/}).closest('form')!);});
  expect(fetch.mock.calls.map(call=>call[0])).toEqual(['/api/public/enquiries','/api/saas-pilot/intake','/api/saas-pilot/intake']);
  expect(JSON.parse(fetch.mock.calls[2][1].body).ticket).toBe(newTicket);
});

it('does not reuse a prepared default ticket if pilot preparation stalls',async()=>{
  vi.useFakeTimers();const fetch=vi.fn().mockResolvedValueOnce(response({ticket})).mockReturnValueOnce(new Promise(()=>{}));vi.stubGlobal('fetch',fetch);
  let view!:ReturnType<typeof render>;
  await act(async()=>{view=render(<PublicEnquiryForm/>);});
  await act(async()=>{view.rerender(<PublicEnquiryForm pilot/>);});
  await act(async()=>{await vi.advanceTimersByTimeAsync(15000);});
  const submit=screen.getByRole('button',{name:'Form not ready'});expect(submit).toBeDisabled();
  fireEvent.submit(submit.closest('form')!);
  expect(fetch).toHaveBeenCalledTimes(2);
});

it('blocks a submission while an explicit preparation refresh is pending',async()=>{
  vi.useFakeTimers();let finish!:(value:unknown)=>void;
  const fetch=vi.fn().mockResolvedValueOnce(response({ticket}))
    .mockResolvedValueOnce({ok:false,status:400,json:async()=>({error:'Check the required fields.'})})
    .mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
  vi.stubGlobal('fetch',fetch);await act(async()=>{render(<PublicEnquiryForm/>);});
  await act(async()=>{fireEvent.submit(screen.getByRole('button',{name:/Submit property enquiry/}).closest('form')!);});
  fireEvent.click(screen.getByRole('button',{name:'Refresh form'}));
  const submit=screen.getByRole('button',{name:'Preparing form…'});expect(submit).toBeDisabled();
  fireEvent.submit(submit.closest('form')!);expect(fetch).toHaveBeenCalledTimes(3);
  await act(async()=>{finish(response({ticket:newTicket}));});
  expect(screen.getByRole('button',{name:/Submit property enquiry/})).toBeEnabled();
});

it('does not apply the preparation deadline to a POST or automatically repeat it',async()=>{
  vi.useFakeTimers();const fetch=vi.fn().mockResolvedValueOnce(response({ticket})).mockReturnValueOnce(new Promise(()=>{}));vi.stubGlobal('fetch',fetch);
  await act(async()=>{render(<PublicEnquiryForm/>);});
  fireEvent.submit(screen.getByRole('button',{name:/Submit property enquiry/}).closest('form')!);
  await act(async()=>{await vi.advanceTimersByTimeAsync(15000);});
  expect(screen.getByRole('button',{name:'Saving your enquiry…'})).toBeDisabled();
  expect(fetch.mock.calls[1][1].method).toBe('POST');
  expect(fetch.mock.calls[1][1].signal.aborted).toBe(false);
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole('alert')).toBeNull();
});

it('does not start a read when its signal is already cancelled',async()=>{
  const fetch=vi.fn();vi.stubGlobal('fetch',fetch);const controller=new AbortController();controller.abort();
  await expect(readEnquiryPreparation('/api/public/enquiries',controller.signal)).rejects.toThrow('cancelled');
  expect(fetch).not.toHaveBeenCalled();
});
