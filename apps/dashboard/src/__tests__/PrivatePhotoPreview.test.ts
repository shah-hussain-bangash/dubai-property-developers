// @vitest-environment node
import {mkdtemp,readFile,rm} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {scryptSync} from 'node:crypto';
import sharp from 'sharp';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {privatePhotoPreview} from '@/lib/privatePhotoPreview';
import {propertyPhotoApi} from '@/lib/agentPortalApi';
import {addPropertyPhoto,createAgentProperty,readPropertyPhoto,removePropertyPhoto,setAgentAccess,type Actor} from '@/lib/agentPropertyStore';
import {memberSignup,MEMBER_COOKIE} from '@/lib/portalMembers';
import {ownerSignIn,SESSION_COOKIE} from '@/lib/portalAuth';

let dir:string;
const admin:Actor={kind:'admin',id:'admin'};
const password='Fixture'.repeat(3)+'-2026';
const email='fictional.owner@example.test';
const input={title:'Fictional photo apartment',location:'Dubai Marina',type:'Apartment',purpose:'Sale',price:2000000,beds:2,baths:2,area:1200,description:'Fictional photo preview fixture.',cover:'marina',status:'Draft'};
const imagePath=fileURLToPath(new URL('../../public/images/developers/villa.webp',import.meta.url));

beforeEach(async()=>{
  dir=await mkdtemp(path.join(os.tmpdir(),'dubai-private-preview-'));
  vi.stubEnv('DUBAI_PORTAL_DATA_DIR',dir);vi.stubEnv('DUBAI_PORTAL_ADMIN_EMAIL',email);
  const salt=Buffer.alloc(16,3);const hash=scryptSync(password,salt,64,{N:32768,r:8,p:3,maxmem:64*1024*1024});
  vi.stubEnv('DUBAI_PORTAL_PASSWORD_HASH',['scrypt','32768','8','3',salt.toString('hex'),hash.toString('hex')].join('$'));
});
afterEach(async()=>{
  vi.unstubAllEnvs();
  if(path.dirname(path.resolve(dir))!==path.resolve(os.tmpdir())||!path.basename(dir).startsWith('dubai-private-preview-'))throw Error('Unexpected fixture path');
  await rm(dir,{recursive:true,force:true});
});
async function fixture(image?:Buffer){
  const member=await memberSignup({name:'Fictional photo agent',email:'fictional.agent@example.test',password,company:'Example',role:'agent',interest:'Dubai',consent:true});
  const actor:Actor={kind:'member',id:member.member.id};await setAgentAccess(admin,actor.id,'approved');
  let property=await createAgentProperty(actor,input);const bytes=image||await readFile(imagePath);
  property=await addPropertyPhoto(actor,property.id,property.version,bytes);
  return {actor,property,bytes,cookie:MEMBER_COOKIE+'='+member.token,photo:property.photos![0].id};
}
const request=(id:string,photo:string,query='',cookie='')=>new Request(`http://127.0.0.1:3139/api/agent-portal/properties/${id}/photos/${photo}${query}`,{headers:{Cookie:cookie}});

it('returns a bounded WebP preview without mutating private bytes',async()=>{
  const f=await fixture();const r=await propertyPhotoApi(request(f.property.id,f.photo,'?preview=320',f.cookie),f.property.id,f.photo);
  expect(r.status).toBe(200);expect(r.headers.get('content-type')).toBe('image/webp');expect(r.headers.get('x-photo-variant')).toBe('preview-320');
  expect(r.headers.get('cache-control')).toBe('private, no-store');expect(r.headers.get('x-content-type-options')).toBe('nosniff');expect(r.headers.get('content-security-policy')).toContain('sandbox');
  const bytes=Buffer.from(await r.arrayBuffer());const metadata=await sharp(bytes).metadata();
  expect(metadata.width).toBeLessThanOrEqual(320);expect(metadata.height).toBeLessThanOrEqual(320);expect(bytes.length).toBeLessThan(f.bytes.length);
  expect((await readPropertyPhoto(f.actor,f.property.id,f.photo)).bytes.equals(f.bytes)).toBe(true);
});
it('retains the original no-query API for the owner and Admin',async()=>{
  const f=await fixture();const owner=await ownerSignIn(email,password);
  for(const cookie of [f.cookie,SESSION_COOKIE+'='+owner!.token]){
    const r=await propertyPhotoApi(request(f.property.id,f.photo,'',cookie),f.property.id,f.photo);
    expect(r.status).toBe(200);expect(r.headers.get('x-photo-variant')).toBe('original');expect(Buffer.from(await r.arrayBuffer()).equals(f.bytes)).toBe(true);
  }
});
it('refuses anonymous and foreign-agent previews before disclosing any image',async()=>{
  const f=await fixture();const other=await memberSignup({name:'Other fictional agent',email:'other.agent@example.test',password,company:'Example',role:'agent',interest:'Dubai',consent:true});
  await setAgentAccess(admin,other.member.id,'approved');
  const anonymous=await propertyPhotoApi(request(f.property.id,f.photo,'?preview=320'),f.property.id,f.photo);expect(anonymous.status).toBe(401);
  const foreign=await propertyPhotoApi(request(f.property.id,f.photo,'?preview=320',MEMBER_COOKIE+'='+other.token),f.property.id,f.photo);expect(foreign.status).toBe(404);expect(foreign.headers.get('content-type')).toContain('json');
});
it('rechecks approval and removal after a successful preview',async()=>{
  const f=await fixture();const get=()=>propertyPhotoApi(request(f.property.id,f.photo,'?preview=160',f.cookie),f.property.id,f.photo);
  expect((await get()).status).toBe(200);await setAgentAccess(admin,f.actor.id,'revoked');expect((await get()).status).toBe(403);
  await setAgentAccess(admin,f.actor.id,'approved');await removePropertyPhoto(f.actor,f.property.id,f.photo,f.property.version);expect((await get()).status).toBe(404);
});
it('rejects unbounded, noncanonical and duplicate preview widths',async()=>{
  const f=await fixture();
  for(const query of ['?preview=0','?preview=99999','?preview=0320','?preview=320&preview=640','?preview=320.0','?preview=']){
    const r=await propertyPhotoApi(request(f.property.id,f.photo,query,f.cookie),f.property.id,f.photo);expect(r.status).toBe(400);expect(r.headers.get('cache-control')).toContain('no-store');expect(r.headers.get('cache-control')).toContain('private');
  }
});
it('strips output metadata and does not enlarge tiny images',async()=>{
  const original=await sharp({create:{width:20,height:10,channels:3,background:'#234567'}}).withMetadata({exif:{IFD0:{ImageDescription:'Fictional private note'}}}).png().toBuffer();
  expect((await sharp(original).metadata()).exif).toBeDefined();
  const preview=await privatePhotoPreview(original,320);expect(preview).not.toBeNull();const metadata=await sharp(preview!).metadata();
  expect(metadata.width).toBe(20);expect(metadata.height).toBe(10);expect(metadata.exif).toBeUndefined();expect(metadata.icc).toBeUndefined();
});
it('declines corrupt data and oversized decoding while preserving the original option',async()=>{
  expect(await privatePhotoPreview(Buffer.from('<svg>not a raster</svg>'),320)).toBeNull();
  const large=await sharp({create:{width:5000,height:4000,channels:3,background:'#234567'}}).png({compressionLevel:1}).toBuffer();
  expect(await privatePhotoPreview(large,320)).toBeNull();
});
it('does not queue concurrent conversions and becomes available after completion',async()=>{
  const bytes=await readFile(imagePath);const first=privatePhotoPreview(bytes,320);
  expect(await privatePhotoPreview(bytes,160)).toBeNull();expect(await first).not.toBeNull();
  expect(await privatePhotoPreview(bytes,160)).not.toBeNull();
});
it('serves the authorized original when a valid upload exceeds the preview pixel budget',async()=>{
  const image=await sharp({create:{width:5000,height:4000,channels:3,background:'#234567'}}).png({compressionLevel:1}).toBuffer();
  const f=await fixture(image);const r=await propertyPhotoApi(request(f.property.id,f.photo,'?preview=640',f.cookie),f.property.id,f.photo);
  expect(r.status).toBe(200);expect(r.headers.get('x-photo-variant')).toBe('original');expect(r.headers.get('content-type')).toBe('image/png');
  expect(r.headers.get('cache-control')).toBe('private, no-store');expect(Buffer.from(await r.arrayBuffer()).equals(image)).toBe(true);
});
