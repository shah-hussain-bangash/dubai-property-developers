// @vitest-environment node
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {randomBytes} from 'node:crypto';
import {portalProxy} from '@/lib/portalProxy';
vi.mock('@/lib/portalAuth',()=>({ownerSession:vi.fn(async()=>({id:'owner'})),readSessionCookie:vi.fn(()=> 'fixture'),sameLocalOrigin:vi.fn(()=>true),privateJson:(body:unknown,status=200)=>new Response(JSON.stringify(body),{status})}));
import {ownerSession} from '@/lib/portalAuth';
import {GET} from '@/app/ready/route';
const request=()=>new Request('http://localhost:3000/ready');
beforeEach(()=>{vi.stubEnv('DUBAI_PORTAL_API_ORIGIN','http://api:8000');vi.stubEnv('DUBAI_PORTAL_API_TOKEN',randomBytes(32).toString('hex'));vi.mocked(ownerSession).mockResolvedValue({id:'owner'} as never);});
afterEach(()=>{vi.unstubAllEnvs();vi.unstubAllGlobals();});
it('preserves service failure status and forwards the credential only to the fixed backend',async()=>{
  const body={status:'not_ready',checks:[{name:'redis',status:'unavailable'}],agents_registered:13};
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify(body),{status:503})));
  const response=await GET(request());expect(response.status).toBe(503);expect(await response.json()).toEqual(body);
  expect(response.headers.get('Cache-Control')).toContain('no-store');expect(fetch).toHaveBeenCalledTimes(1);
  const [url,options]=vi.mocked(fetch).mock.calls[0];expect(url).toBe('http://api:8000/ready');
  expect((options!.headers as Record<string,string>).Authorization).toBe('Bearer '+process.env.DUBAI_PORTAL_API_TOKEN);
});
it('requires an owner session before checking services',async()=>{
  vi.mocked(ownerSession).mockResolvedValue(null);vi.stubGlobal('fetch',vi.fn());
  expect((await GET(request())).status).toBe(401);expect(fetch).not.toHaveBeenCalled();
});
it('keeps the existing health gateway fail-closed when required checks fail',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>new Response('{}',{status:503})));
  expect((await portalProxy(request(),[],true)).status).toBe(503);
  expect(vi.mocked(fetch).mock.calls.map(([url])=>url)).not.toContain('http://api:8000/health');
});
it('rejects redirects and invalid origins without exposing configuration',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(null,{status:302})));
  expect((await GET(request())).status).toBe(502);
  vi.mocked(fetch).mockClear();vi.stubEnv('DUBAI_PORTAL_API_ORIGIN','https://other.example');
  expect((await GET(request())).status).toBe(503);expect(fetch).not.toHaveBeenCalled();
});
