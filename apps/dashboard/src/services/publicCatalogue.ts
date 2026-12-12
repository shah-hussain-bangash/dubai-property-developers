import type {PublicListing} from '@/lib/propertyPublication';

const object=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object'&&!Array.isArray(value);
const id=(value:unknown):value is string=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
const text=(value:unknown,max:number):value is string=>typeof value==='string'&&value.trim().length>0&&value.length<=max;
const number=(value:unknown,min:number,max:number):value is number=>typeof value==='number'&&Number.isFinite(value)&&value>=min&&value<=max;
const version=(value:unknown)=>Number.isSafeInteger(value)&&number(value,1,Number.MAX_SAFE_INTEGER);
const count=(value:unknown)=>Number.isInteger(value)&&number(value,0,30);

/** Validate a complete refresh before replacing the last displayed public snapshot. */
export function readPublicCatalogue(value:unknown):PublicListing[]{
  if(!object(value)||!Array.isArray(value.listings)||value.listings.length>500)throw Error('Invalid catalogue response.');
  const rows=value.listings;
  if(!rows.every((row:unknown)=>{
    if(!object(row))return false;
    return id(row.id)&&typeof row.reference==='string'&&/^DPD-[A-F0-9]{8}$/.test(row.reference)
      &&version(row.version)&&version(row.sourceVersion)
      &&text(row.title,120)&&text(row.location,120)&&text(row.description,4000)
      &&typeof row.type==='string'&&['Apartment','Villa','Townhouse','Penthouse','Commercial','Land'].includes(row.type)
      &&(row.purpose==='Sale'||row.purpose==='Rent')
      &&number(row.price,1,10000000000)&&number(row.area,1,10000000)&&count(row.beds)&&count(row.baths)
      &&number(row.publishedAt,0,Number.MAX_SAFE_INTEGER)&&number(row.updatedAt,0,Number.MAX_SAFE_INTEGER)
      &&Array.isArray(row.photoIds)&&row.photoIds.length>0&&row.photoIds.length<=6
      &&row.photoIds.every(id)&&new Set(row.photoIds).size===row.photoIds.length;
  })||new Set(rows.map(row=>row.id)).size!==rows.length)throw Error('Invalid catalogue response.');
  return rows as PublicListing[];
}

/** Race the complete read against cancellation, including a stalled JSON body. */
export async function loadPublicCatalogue(signal:AbortSignal):Promise<PublicListing[]>{
  if(signal.aborted)throw Error('Catalogue refresh cancelled.');
  let cancel!:(reason:Error)=>void;
  const cancelled=new Promise<never>((_resolve,reject)=>{cancel=reject;});
  const onAbort=()=>cancel(Error('Catalogue refresh cancelled.'));
  signal.addEventListener('abort',onAbort,{once:true});
  try{
    const read=async()=>{
      const response=await fetch('/api/public/listings',{cache:'no-store',credentials:'omit',signal});
      if(!response.ok)throw Error('Catalogue refresh failed.');
      return readPublicCatalogue(await response.json());
    };
    return await Promise.race([read(),cancelled]);
  }finally{
    signal.removeEventListener('abort',onAbort);
  }
}
