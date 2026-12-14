import {cleanup,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {FacilitiesAccess} from '@/features/facilities/FacilitiesAccess';
import {facilitiesEntryUrl} from '@/lib/facilitiesEntry';

afterEach(()=>cleanup());

it('builds only an opted-in exact HTTPS loopback entry on a distinct cookie host',()=>{
 expect(facilitiesEntryUrl('1','https://127.0.0.1:8443','localhost:3137')).toBe('https://127.0.0.1:8443/api/v1/membership-auth/facilities/entry');
});

it.each([
 [undefined,'https://127.0.0.1:8443','localhost:3137'],
 ['0','https://127.0.0.1:8443','localhost:3137'],
 ['1',undefined,'localhost:3137'],
 ['1','http://127.0.0.1:8443','localhost:3137'],
 ['1','https://example.com','localhost:3137'],
 ['1','https://127.0.0.1:8443/','localhost:3137'],
 ['1','https://127.0.0.1:8443?role=owner','localhost:3137'],
 ['1','https://127.0.0.1:8443#fragment','localhost:3137'],
 ['1','https://user:pass@127.0.0.1:8443','localhost:3137'],
 ['1','https://localhost:8443','localhost:3137'],
 ['1','https://127.0.0.1:8443','127.0.0.1:3137'],
 ['1','https://127.0.0.1:8443','example.com'],
 ['1','https://127.0.0.1:8443','evil@localhost:3137'],
 ['1','https://127.0.0.1:8443',null],
] as const)('does not offer a target for unsafe or incomplete configuration %s %s %s',(flag,origin,host)=>{
 expect(facilitiesEntryUrl(flag,origin,host)).toBeNull();
});

it('offers a plain isolated navigation link without sending a portal request',()=>{
 const fetch=vi.fn();vi.stubGlobal('fetch',fetch);
 try{
  const url=facilitiesEntryUrl('1','https://127.0.0.1:8443','localhost:3137');
  render(<FacilitiesAccess entryUrl={url}/>);
  const link=screen.getByRole('link',{name:/Open local Facilities access/});
  expect(link).toHaveAttribute('href',url);expect(link).toHaveAttribute('target','_blank');
  expect(link).toHaveAttribute('rel','noopener noreferrer');expect(fetch).not.toHaveBeenCalled();
  expect(screen.getByText(/preview personas below are simulations/)).toBeVisible();
 }finally{vi.unstubAllGlobals();}
});

it('keeps the preview usable and explains an unconfigured member connection',()=>{
 render(<FacilitiesAccess entryUrl={null}/>);
 expect(screen.queryByRole('link')).not.toBeInTheDocument();
 expect(screen.getByRole('status')).toHaveTextContent('not configured');
});
