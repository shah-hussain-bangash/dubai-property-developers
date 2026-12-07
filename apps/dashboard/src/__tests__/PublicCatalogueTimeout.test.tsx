import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicCatalogue} from '@/features/publications/PublicCatalogue';
import type {PublicListing} from '@/lib/propertyPublication';
import {loadPublicCatalogue} from '@/services/publicCatalogue';

const listing:PublicListing={id:'a'.repeat(32),reference:'DPD-AAAAAAAA',version:2,sourceVersion:2,title:'Fictional Marina apartment',location:'Dubai Marina',type:'Apartment',purpose:'Sale',price:2300000,beds:2,baths:2,area:1200,description:'Fictional public property.',photoIds:['b'.repeat(32)],publishedAt:1,updatedAt:1};
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.useRealTimers();vi.unstubAllGlobals();});
const trackDeadlines=()=>{
  const timers=vi.spyOn(globalThis,'setTimeout'),cleared=vi.spyOn(globalThis,'clearTimeout');
  return ()=>{
    const handles=timers.mock.calls.flatMap(([,delay],index)=>delay===15000?[timers.mock.results[index].value]:[]);
    expect(handles.length).toBeGreaterThan(0);
    for(const handle of handles)expect(cleared).toHaveBeenCalledWith(handle);
  };
};

it('releases a stalled refresh after 15 seconds and retains the displayed snapshot',async()=>{
  vi.useFakeTimers();
  vi.stubGlobal('fetch',vi.fn(()=>new Promise(()=>{})));
  render(<PublicCatalogue initial={[listing]}/>);
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  expect(screen.getByRole('button',{name:'Refreshing…'})).toBeDisabled();
  await act(async()=>{await vi.advanceTimersByTimeAsync(15000);});
  expect(screen.getByRole('button',{name:'Refresh availability'})).toBeEnabled();
  expect(screen.getByRole('alert')).toHaveTextContent(/availability has not been updated/);
  expect(screen.getByRole('heading',{name:listing.title})).toBeVisible();
});

it.each(['fetch','body'])('ignores a late %s response after timeout and a successful retry',async stage=>{
  vi.useFakeTimers();
  const expectCleared=trackDeadlines();
  let finish!:(value:unknown)=>void;
  const pending=new Promise(resolve=>{finish=resolve;});
  const fetch=vi.fn()
    .mockResolvedValueOnce(stage==='body'?{ok:true,json:()=>pending}:undefined)
    .mockResolvedValueOnce({ok:true,json:async()=>({listings:[]})});
  if(stage==='fetch')fetch.mockReset().mockReturnValueOnce(pending).mockResolvedValueOnce({ok:true,json:async()=>({listings:[]})});
  vi.stubGlobal('fetch',fetch);
  render(<PublicCatalogue initial={[listing]}/>);
  fireEvent.change(screen.getByLabelText('Search location or property'),{target:{value:'Marina'}});
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  await act(async()=>{await vi.advanceTimersByTimeAsync(15000);});
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(true);
  expect(screen.getByLabelText('Search location or property')).toHaveValue('Marina');
  expect(screen.getByRole('heading',{name:listing.title})).toBeVisible();
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));});
  expect(screen.getByText('0 published properties')).toBeVisible();
  expect(screen.queryByRole('alert')).toBeNull();
  await act(async()=>{finish(stage==='fetch'?{ok:true,json:async()=>({listings:[listing]})}:{listings:[listing]});});
  expect(screen.getByText('0 published properties')).toBeVisible();
  expect(screen.queryByRole('heading',{name:listing.title})).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(2);
  expectCleared();
});

it('aborts a pending read on unmount and does not disturb the remounted catalogue',async()=>{
  vi.useFakeTimers();
  let finish!:(value:unknown)=>void;
  const fetch=vi.fn(()=>new Promise(resolve=>{finish=resolve;}));vi.stubGlobal('fetch',fetch);
  const view=render(<PublicCatalogue initial={[listing]}/>);
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  const signal=(fetch.mock.calls[0] as unknown as [string,{signal:AbortSignal}])[1].signal;
  await act(async()=>{view.unmount();});
  expect(signal.aborted).toBe(true);
  expect(vi.getTimerCount()).toBe(0);
  render(<PublicCatalogue initial={[]}/>);
  await act(async()=>{finish({ok:true,json:async()=>({listings:[listing]})});});
  expect(screen.getByText('0 published properties')).toBeVisible();
  expect(screen.queryByRole('alert')).toBeNull();
});

it('clears the deadline after a quick successful refresh',async()=>{
  vi.useFakeTimers();const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({listings:[]})});vi.stubGlobal('fetch',fetch);
  const expectCleared=trackDeadlines();
  render(<PublicCatalogue initial={[listing]}/>);
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));});
  expect(screen.getByText('0 published properties')).toBeVisible();
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(false);
  expectCleared();
  await act(async()=>{await vi.advanceTimersByTimeAsync(15000);});
  expect(screen.queryByRole('alert')).toBeNull();
});

it('does not start a read for an already cancelled signal',async()=>{
  const fetch=vi.fn();vi.stubGlobal('fetch',fetch);
  const controller=new AbortController();controller.abort();
  await expect(loadPublicCatalogue(controller.signal)).rejects.toThrow('cancelled');
  expect(fetch).not.toHaveBeenCalled();
});

it('removes the abort listener after a rejected network read',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockRejectedValue(new Error('Network unavailable')));
  const controller=new AbortController();
  const remove=vi.spyOn(controller.signal,'removeEventListener');
  await expect(loadPublicCatalogue(controller.signal)).rejects.toThrow('Network unavailable');
  expect(remove).toHaveBeenCalledWith('abort',expect.any(Function));
});
