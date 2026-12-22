import {afterEach, expect, it, vi} from 'vitest';
import {getReadiness} from '@/services/api';

const ready = {status:'ready', checks:[{name:'postgres',status:'ok'},{name:'redis',status:'ok'}], agents_registered:13};
afterEach(()=>vi.unstubAllGlobals());
function response(body:unknown,status=200){vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify(body),{status})));}

it('accepts completed service checks and skips without treating skips as ready',async()=>{
  response(ready);expect(await getReadiness({baseUrl:'http://api.test'})).toEqual(ready);
  const skipped={...ready,status:'degraded',checks:[{name:'postgres',status:'skipped'}]};
  response(skipped);expect(await getReadiness()).toEqual(skipped);
});
it('reads a valid unavailable response even when the server returns HTTP 503',async()=>{
  const unavailable={...ready,status:'not_ready',checks:[{name:'redis',status:'unavailable'}]};
  response(unavailable,503);expect(await getReadiness()).toEqual(unavailable);
});
it.each([
  [{error:'private upstream details'},503],
  [ready,503],
  [{...ready,status:'not_ready'},200],
  [{...ready,checks:[]},200],
  [{...ready,checks:[{name:'redis',status:'skipped'}]},200],
  [{...ready,status:'degraded'},200],
  [{...ready,agents_registered:-1},200],
  [{...ready,agents_registered:1.5},200],
  [{...ready,checks:[{name:'redis',status:'ok'},{name:'redis',status:'ok'}]},200],
])('refuses inconsistent or malformed checks (%j)',async(body,status)=>{
  response(body,Number(status));await expect(getReadiness()).rejects.toMatchObject({kind:'invalid_response'});
});
it('does not reinterpret authentication failures as service readiness',async()=>{
  response({error:'Sign in again'},401);await expect(getReadiness()).rejects.toMatchObject({kind:'http',status:401});
});
it('keeps the existing timeout and cancellation behavior',async()=>{
  vi.stubGlobal('fetch',vi.fn((_url,init)=>new Promise((_resolve,reject)=>init.signal.addEventListener('abort',()=>reject(new Error('abort'))))));
  await expect(getReadiness({timeoutMs:10})).rejects.toMatchObject({kind:'timeout'});
  const controller=new AbortController();const pending=getReadiness({signal:controller.signal});controller.abort();
  await expect(pending).rejects.toMatchObject({kind:'aborted'});
});
