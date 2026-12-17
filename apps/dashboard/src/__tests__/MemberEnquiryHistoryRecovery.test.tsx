import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {MemberEnquiryHistory} from '@/features/enquiries/PublicEnquiryForm';
import {parseMemberEnquiryHistory} from '@/services/memberEnquiryHistory';

const row={reference:'DPD-E-AAAAAAAA',interest:'Fictional Marina apartment',status:'Assigned',createdAt:1};
const other={...row,reference:'DPD-E-BBBBBBBB',interest:'Fictional Hills villa'};
const response=(enquiries:unknown)=>Response.json({enquiries});
afterEach(()=>{cleanup();vi.useRealTimers();vi.unstubAllGlobals();});
it('shows loading rather than claiming the member has no enquiries before the read completes',()=>{
  vi.stubGlobal('fetch',vi.fn(()=>new Promise(()=>{})));
  render(<MemberEnquiryHistory/>);
  expect(screen.getByRole('status')).toHaveTextContent('Loading your enquiries');
  expect(screen.queryByText('No linked enquiries yet.')).toBeNull();
});

it('shows an empty state only after an explicitly empty successful response',async()=>{
  const fetch=vi.fn().mockResolvedValue(response([]));vi.stubGlobal('fetch',fetch);
  render(<MemberEnquiryHistory/>);
  expect(await screen.findByText('No linked enquiries yet.')).toBeVisible();
  expect(screen.getByRole('status')).toHaveTextContent('0 linked enquiries loaded.');
  expect(fetch).toHaveBeenCalledWith('/api/enquiries/mine',{credentials:'same-origin',cache:'no-store',redirect:'error',signal:expect.any(AbortSignal)});
});

it.each(['network','http','json'])('does not claim an empty history after a %s error and permits retry',async mode=>{
  const fetch=vi.fn();
  if(mode==='network')fetch.mockRejectedValueOnce(new TypeError('Network unavailable'));
  if(mode==='http')fetch.mockResolvedValueOnce({ok:false,status:503});
  if(mode==='json')fetch.mockResolvedValueOnce({ok:true,status:200,json:async()=>{throw new SyntaxError('Invalid JSON');}});
  fetch.mockResolvedValueOnce(response([row]));vi.stubGlobal('fetch',fetch);
  render(<MemberEnquiryHistory/>);
  expect(await screen.findByRole('alert')).toHaveTextContent(/could not be loaded/);
  expect(screen.queryByText('No linked enquiries yet.')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Refresh enquiry history'}));
  expect(await screen.findByText(row.interest)).toBeVisible();
  expect(screen.queryByRole('alert')).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(2);
});

it('retains the previous snapshot on invalid refresh and clears it after a valid empty refresh',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(response([row])).mockResolvedValueOnce(response([other,{...row,interest:42}])).mockResolvedValueOnce(response([])));
  render(<MemberEnquiryHistory/>);await screen.findByText(row.interest);
  fireEvent.click(screen.getByRole('button',{name:'Refresh enquiry history'}));
  await screen.findByRole('alert');
  expect(screen.getByText(row.interest)).toBeVisible();
  expect(screen.queryByText(other.interest)).toBeNull();
  expect(screen.getByText(/Previously loaded enquiries/)).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'Refresh enquiry history'}));
  expect(await screen.findByText('No linked enquiries yet.')).toBeVisible();
  expect(screen.queryByText(row.interest)).toBeNull();
  expect(screen.queryByRole('alert')).toBeNull();
});

it.each([401,403])('clears displayed records and offers sign-in after status %s without parsing an error body',async status=>{
  const json=vi.fn().mockRejectedValue(new SyntaxError('Unparseable auth response'));
  vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(response([row])).mockResolvedValueOnce({ok:false,status,json}).mockResolvedValueOnce(response([other])));
  render(<MemberEnquiryHistory/>);await screen.findByText(row.interest);
  fireEvent.click(screen.getByRole('button',{name:'Refresh enquiry history'}));
  expect(await screen.findByRole('alert')).toHaveTextContent(/Sign in again/);
  expect(screen.queryByText(row.interest)).toBeNull();
  expect(screen.queryByText('No linked enquiries yet.')).toBeNull();
  expect(screen.getByRole('link',{name:/Sign in again/})).toHaveAttribute('href','/login');
  expect(json).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Refresh enquiry history'}));
  await screen.findByText(other.interest);
  expect(screen.queryByRole('link',{name:/Sign in again/})).toBeNull();
});

it.each(['fetch','body'])('recovers a stalled %s after 15 seconds and ignores its late result',async stage=>{
  vi.useFakeTimers();let finish!:(value:unknown)=>void;
  const pending=new Promise(resolve=>{finish=resolve;});
  const fetch=vi.fn().mockReturnValueOnce(stage==='fetch'?pending:Promise.resolve({ok:true,status:200,json:()=>pending})).mockResolvedValueOnce(response([other]));
  vi.stubGlobal('fetch',fetch);render(<MemberEnquiryHistory/>);
  await act(async()=>{await vi.advanceTimersByTimeAsync(14999);});
  expect(screen.getByRole('status')).toHaveTextContent('Loading your enquiries');
  expect(screen.queryByRole('alert')).toBeNull();
  await act(async()=>{await vi.advanceTimersByTimeAsync(1);});
  expect(screen.getByRole('alert')).toHaveTextContent(/took too long/);
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(true);
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'Refresh enquiry history'}));});
  expect(screen.getByText(other.interest)).toBeVisible();
  await act(async()=>{finish(stage==='fetch'?response([row]):{enquiries:[row]});});
  expect(screen.queryByText(row.interest)).toBeNull();
  expect(screen.getByText(other.interest)).toBeVisible();
});

it('remounting for another member clears prior records and cancels its pending refresh',async()=>{
  let finish!:(value:Response)=>void;
  const fetch=vi.fn().mockResolvedValueOnce(response([row])).mockReturnValueOnce(new Promise<Response>(resolve=>{finish=resolve;})).mockResolvedValueOnce(response([other]));
  vi.stubGlobal('fetch',fetch);const view=render(<MemberEnquiryHistory key="member-a"/>);
  await screen.findByText(row.interest);
  fireEvent.click(screen.getByRole('button',{name:'Refresh enquiry history'}));
  view.rerender(<MemberEnquiryHistory key="member-b"/>);
  expect(screen.queryByText(row.interest)).toBeNull();
  expect(fetch.mock.calls[1][1].signal.aborted).toBe(true);
  await screen.findByText(other.interest);
  await act(async()=>{finish(response([row]));});
  expect(screen.queryByText(row.interest)).toBeNull();
  expect(screen.getByText(other.interest)).toBeVisible();
});

it('clears a completed read deadline instead of generating a later error',async()=>{
  vi.useFakeTimers();const fetch=vi.fn().mockResolvedValue(response([row]));vi.stubGlobal('fetch',fetch);
  await act(async()=>{render(<MemberEnquiryHistory/>);});
  await act(async()=>{await vi.advanceTimersByTimeAsync(30000);});
  expect(screen.getByText(row.interest)).toBeVisible();
  expect(screen.queryByRole('alert')).toBeNull();
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(false);
  expect(fetch).toHaveBeenCalledOnce();
});

it.each([
  null,{}, {enquiries:{}}, {enquiries:[null]}, {enquiries:[{...row,reference:'invalid'}]},
  {enquiries:[{...row,interest:42}]}, {enquiries:[{...row,interest:' '}]},
  {enquiries:[{...row,interest:'x'.repeat(161)}]}, {enquiries:[{...row,status:'Unknown'}]},
  {enquiries:[{...row,createdAt:'today'}]}, {enquiries:[{...row,createdAt:NaN}]},
  {enquiries:[{...row,createdAt:8640000000000001}]}, {enquiries:[row,row]},
  {enquiries:Array(1001).fill(row)},
])('rejects malformed history data before it can replace the snapshot: %j',data=>{
  expect(()=>parseMemberEnquiryHistory(data)).toThrow(/could not be loaded/);
});

it('keeps only the member history DTO fields and accepts the allowed status values',()=>{
  const data=parseMemberEnquiryHistory({enquiries:[{...row,email:'fictional@example.com',notes:'Synthetic internal field'}]});
  expect(data).toEqual([row]);
  for(const status of ['New','Assigned','In progress','Closed','Spam'])expect(parseMemberEnquiryHistory({enquiries:[{...row,status}]})).toEqual([{...row,status}]);
  expect(parseMemberEnquiryHistory({enquiries:[]})).toEqual([]);
});
