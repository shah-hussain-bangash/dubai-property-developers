import {enquiryStatuses} from '@/lib/enquiryWorkflow';

export type MemberEnquiryRow={reference:string;interest:string;status:string;createdAt:number};
export class MemberEnquiryHistoryError extends Error {
  constructor(message:string,public status=0){super(message);}
}
const failure='Your enquiry history could not be loaded. Please try again.';
const record=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object'&&!Array.isArray(value);
const row=(value:unknown):value is MemberEnquiryRow=>record(value)
  &&typeof value.reference==='string'&&/^DPD-E-[A-F0-9]{8}$/.test(value.reference)
  &&typeof value.interest==='string'&&value.interest.trim().length>0&&value.interest.length<=160
  &&typeof value.status==='string'&&enquiryStatuses.includes(value.status)
  &&typeof value.createdAt==='number'&&Number.isFinite(value.createdAt)&&value.createdAt>=0&&value.createdAt<=8640000000000000;

export function parseMemberEnquiryHistory(data:unknown):MemberEnquiryRow[]{
  if(!record(data)||!Array.isArray(data.enquiries)||data.enquiries.length>1000||!data.enquiries.every(row))throw new MemberEnquiryHistoryError(failure);
  const rows=data.enquiries;
  if(new Set(rows.map(entry=>entry.reference)).size!==rows.length)throw new MemberEnquiryHistoryError(failure);
  return rows.map(({reference,interest,status,createdAt})=>({reference,interest,status,createdAt}));
}

export async function readMemberEnquiryHistory(signal:AbortSignal):Promise<MemberEnquiryRow[]>{
  if(signal.aborted)throw new MemberEnquiryHistoryError(failure);
  let rejectCancelled!:(reason:Error)=>void;
  const cancelled=new Promise<never>((_resolve,reject)=>{rejectCancelled=reject;});
  const onAbort=()=>rejectCancelled(new MemberEnquiryHistoryError(failure));
  signal.addEventListener('abort',onAbort,{once:true});
  try{
    const read=async()=>{
      const response=await fetch('/api/enquiries/mine',{credentials:'same-origin',cache:'no-store',redirect:'error',signal});
      if(response.status===401||response.status===403)throw new MemberEnquiryHistoryError('Sign in again to view your enquiry history.',response.status);
      if(!response.ok)throw new MemberEnquiryHistoryError(failure,response.status);
      return parseMemberEnquiryHistory(await response.json());
    };
    return await Promise.race([read(),cancelled]);
  }finally{signal.removeEventListener('abort',onAbort);}
}
