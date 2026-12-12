type Endpoint='/api/public/enquiries'|'/api/saas-pilot/intake';

/** Cancellation covers both transport and response parsing, even if fetch ignores abort. */
export async function readEnquiryPreparation(endpoint:Endpoint,signal:AbortSignal):Promise<{ok:boolean;data:unknown}>{
  if(signal.aborted)throw Error('Enquiry preparation cancelled.');
  let rejectCancelled!:(reason:Error)=>void;
  const cancelled=new Promise<never>((_resolve,reject)=>{rejectCancelled=reject;});
  const onAbort=()=>rejectCancelled(Error('Enquiry preparation cancelled.'));
  signal.addEventListener('abort',onAbort,{once:true});
  try{
    const read=async()=>{
      const response=await fetch(endpoint,{cache:'no-store',credentials:'same-origin',signal});
      return {ok:response.ok,data:await response.json()};
    };
    return await Promise.race([read(),cancelled]);
  }finally{
    signal.removeEventListener('abort',onAbort);
  }
}
