import {act,cleanup,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {ApiStatusIndicator} from '@/components/layout/ApiStatusIndicator';

const health={status:'ok',service:'Fictional API',version:'0.1.0',environment:'test'};
const ready={status:'ready',checks:[{name:'postgres',status:'ok'},{name:'redis',status:'ok'}],agents_registered:13};
function setup(body:unknown,status=200){
  vi.stubGlobal('fetch',vi.fn(async(url)=>new Response(JSON.stringify(String(url).endsWith('/health')?health:body),{status:String(url).endsWith('/health')?200:status})));
}
afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.useRealTimers();});

it.each([
  [ready,200,'Services checked','success'],
  [{...ready,status:'degraded',checks:[{name:'redis',status:'skipped'}]},200,'Checks skipped','warning'],
  [{...ready,status:'not_ready',checks:[{name:'redis',status:'unavailable'}]},503,'Service issue','danger'],
  [{error:'private upstream failure'},503,'Checks unavailable','warning'],
])('shows liveness separately from service checks (%s)',async(body,status,label,tone)=>{
  setup(body,Number(status));render(<ApiStatusIndicator/>);
  const badge=await screen.findByText(String(label));expect(badge).toHaveAttribute('data-tone',tone);
  expect(screen.getByText('API online Â· v0.1.0')).toBeVisible();
  expect(screen.getByRole('status')).toHaveAttribute('aria-atomic','true');
  expect(screen.queryByText(/private upstream failure/)).not.toBeInTheDocument();
});
it('does not show a successful service badge when liveness is unavailable',async()=>{
  vi.stubGlobal('fetch',vi.fn(async(url)=>String(url).endsWith('/health')?new Response('{}',{status:503}):new Response(JSON.stringify(ready))));
  render(<ApiStatusIndicator/>);await screen.findByText('API offline');
  expect(screen.queryByText('Services checked')).not.toBeInTheDocument();
});
it('replaces an earlier successful check when the next poll fails and can recover',async()=>{
  vi.useFakeTimers();setup(ready);render(<ApiStatusIndicator/>);await act(async()=>{});
  expect(screen.getByText('Services checked')).toBeVisible();setup({error:'unavailable'},503);
  await act(async()=>{await vi.advanceTimersByTimeAsync(30000);});
  expect(screen.getByText('Checks unavailable')).toBeVisible();expect(screen.queryByText('Services checked')).not.toBeInTheDocument();
  setup(ready);await act(async()=>{await vi.advanceTimersByTimeAsync(30000);});
  expect(screen.getByText('Services checked')).toBeVisible();
});
it('aborts both probes when the indicator unmounts',async()=>{
  const signals:AbortSignal[]=[];
  vi.stubGlobal('fetch',vi.fn((_url,init)=>new Promise((_resolve,reject)=>{signals.push(init.signal);init.signal.addEventListener('abort',()=>reject(new Error('abort')));}))); 
  const view=render(<ApiStatusIndicator/>);await waitFor(()=>expect(signals).toHaveLength(2));view.unmount();
  expect(signals.every(signal=>signal.aborted)).toBe(true);
});
