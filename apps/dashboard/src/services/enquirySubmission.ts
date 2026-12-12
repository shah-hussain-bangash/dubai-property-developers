export type EnquirySubmission={endpoint:string;body:string};

/** Aborting the response does not establish whether the server saved the request. */
export async function sendEnquirySubmission(snapshot:EnquirySubmission,signal:AbortSignal):Promise<{ok:boolean;status:number;result:Record<string,unknown>}>{
  if(signal.aborted)throw Error('Enquiry response cancelled.');
  let rejectCancelled!:(reason:Error)=>void;
  const cancelled=new Promise<never>((_resolve,reject)=>{rejectCancelled=reject;});
  const onAbort=()=>rejectCancelled(Error('Enquiry response cancelled.'));
  signal.addEventListener('abort',onAbort,{once:true});
  try{
    const read=async()=>{
      const response=await fetch(snapshot.endpoint,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:snapshot.body,cache:'no-store',redirect:'error',signal});
      const data:unknown=await response.json();
      const result=data&&typeof data==='object'&&!Array.isArray(data)?data as Record<string,unknown>:{};
      return {ok:response.ok,status:response.status,result};
    };
    return await Promise.race([read(),cancelled]);
  }finally{
    signal.removeEventListener('abort',onAbort);
  }
}
