
'use client';import {useCallback,useEffect,useRef,useState,type FormEvent} from 'react';import Link from 'next/link';import {readEnquiryPreparation} from '@/services/enquiryPreparationRead';import {sendEnquirySubmission,type EnquirySubmission} from '@/services/enquirySubmission';import s from './Enquiries.module.css';
export function PublicEnquiryForm({interest='',page='enquire',listingId='',listingVersion=0,listingPurpose='Sale',pilot=false,compact=false}:{interest?:string;page?:string;listingId?:string;listingVersion?:number;listingPurpose?:string;pilot?:boolean;compact?:boolean}){const [contactPreference,setContactPreference]=useState('Email');const [prepared,setPrepared]=useState({endpoint:'',ticket:''}),[preparing,setPreparing]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(''),[reference,setReference]=useState(''),[pending,setPending]=useState<EnquirySubmission|null>(null);const endpoint=pilot?'/api/saas-pilot/intake':'/api/public/enquiries';const currentEndpoint=useRef(endpoint);currentEndpoint.current=endpoint;const activeSubmission=useRef<AbortController|null>(null);const uncertain=!!pending&&!busy;const ticket=prepared.endpoint===endpoint?prepared.ticket:'';const activePreparation=useRef<AbortController|null>(null);
const prepare=useCallback(async()=>{
  activePreparation.current?.abort();
  const controller=new AbortController();activePreparation.current=controller;
  let timedOut=false;
  const timeout=setTimeout(()=>{timedOut=true;controller.abort();},15000);
  setPreparing(true);setError('');
  const failure='The enquiry form could not be prepared. Please try again.';
  try{
    const {ok,data}=await readEnquiryPreparation(endpoint,controller.signal);
    if(activePreparation.current!==controller||controller.signal.aborted)return;
    if(!ok){setError(data&&typeof data==='object'&&'error' in data&&typeof data.error==='string'&&data.error.trim()?data.error:failure);return;}
    if(!data||typeof data!=='object'||Array.isArray(data)||!('ticket' in data)||typeof data.ticket!=='string'||!/^[A-Za-z0-9_-]{43}$/.test(data.ticket))throw Error(failure);
    setPrepared({endpoint,ticket:data.ticket});
  }catch{
    if(activePreparation.current===controller)setError(timedOut?'The enquiry form took too long to prepare. Please try again.':failure);
  }finally{
    clearTimeout(timeout);
    if(activePreparation.current===controller){activePreparation.current=null;setPreparing(false);}
  }
},[endpoint]);
useEffect(()=>{void prepare();return()=>{activePreparation.current?.abort();activePreparation.current=null;};},[prepare]);useEffect(()=>()=>{activeSubmission.current?.abort();activeSubmission.current=null;},[]);
useEffect(()=>{if(pending&&pending.endpoint!==endpoint)activeSubmission.current?.abort();},[endpoint,pending]);
async function sendSubmission(snapshot:EnquirySubmission){
  if(activeSubmission.current||snapshot.endpoint!==currentEndpoint.current)return;
  const controller=new AbortController();activeSubmission.current=controller;
  let timedOut=false;
  const timeout=setTimeout(()=>{timedOut=true;controller.abort();},30000);
  setPending(snapshot);setBusy(true);setError('');
  try{
    const {ok,status,result}=await sendEnquirySubmission(snapshot,controller.signal);
    if(activeSubmission.current!==controller||controller.signal.aborted||snapshot.endpoint!==currentEndpoint.current)return;
    const message=typeof result.error==='string'&&result.error.trim()?result.error:'';
    if(ok&&typeof result.reference==='string'&&/^DPD-E-[A-F0-9]{8}$/.test(result.reference)){
      setReference(result.reference);setPending(null);
    }else if(!ok&&status>=400&&status<500&&message){
      setPending(null);setError(message);
    }else{
      setError(message||'The enquiry reference could not be confirmed.');
    }
  }catch{
    if(activeSubmission.current===controller)setError(timedOut?'The enquiry response took too long to confirm.':'The enquiry response could not be confirmed.');
  }finally{
    clearTimeout(timeout);
    if(activeSubmission.current===controller){activeSubmission.current=null;setBusy(false);}
  }
}
async function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault();if(busy||preparing||!ticket||pending||activeSubmission.current)return;
  const data=new FormData(e.currentTarget);
  const body=JSON.stringify({ticket,website:data.get('website'),consent:data.get('consent')==='on',name:data.get('name'),email:data.get('email'),phone:data.get('phone'),interest:data.get('interest'),message:data.get('message'),purpose:data.get('purpose'),budgetMax:Number(data.get('budgetMax')||0),preference:data.get('preference'),page,...(listingId?{listingId,listingVersion}:{})});
  await sendSubmission({endpoint,body});
}
if(reference)return <section className={s.receipt} role="status"><span>✓</span><h2>Your enquiry has a place to begin.</h2><p>Your details were saved for the property team to review. This is a local acknowledgement; no email or message has been sent.</p><strong>{reference}</strong><p>Keep this reference for your conversation with the team.</p>{!pilot&&<><Link href="/account">Open member account →</Link><Link href="/">Back to the website</Link></>}</section>;
return <form className={`${s.form} ${compact?s.compact:''}`} onSubmit={submit}>{!compact&&<div className={s.formHeading}><span>START A CONVERSATION</span><h2>Tell us what matters to you.</h2><p>No account is required. Share your brief and a contact method; the property team reviews and assigns your enquiry.</p>{listingId&&<p>Linked to the property and asking price shown when you submit. Availability and final terms need confirmation.</p>}</div>}{(error||uncertain)&&<p role="alert" className={s.error}>{uncertain?<>{error&&<>{error} </>}Your enquiry may already be saved. Keep this page open. Retry the original enquiry to recover its reference or save it once if it was not saved. {pending?.endpoint!==endpoint&&<>Return to the original form before retrying. </>}<button type="button" disabled={busy||pending?.endpoint!==endpoint} onClick={()=>{if(pending)void sendSubmission(pending);}}>Retry original enquiry</button></>:<>{error} <button type="button" onClick={()=>void prepare()}>Refresh form</button></>}</p>}<fieldset disabled={busy||!!pending}>{compact?(<><div className={s.formGrid}>
<label><span className={s.srLabel}>Full name</span><input name="name" required maxLength={100} autoComplete="name" placeholder="Name"/></label>
<label><span className={s.srLabel}>Email address</span><input name="email" required={contactPreference==='Email'} type="email" maxLength={254} autoComplete="email" placeholder={contactPreference==='Email'?'Email':'Email (optional)'}/></label>
<label><span className={s.srLabel}>Phone / WhatsApp number</span><input name="phone" required={contactPreference!=='Email'} type="tel" maxLength={40} autoComplete="tel" placeholder={contactPreference==='Email'?'Phone (optional)':'Phone / WhatsApp'}/></label>
<label><span className={s.srLabel}>Maximum budget (AED, optional)</span><input name="budgetMax" type="number" min={0} max={10000000000} placeholder="Budget (AED, optional)"/></label>
<label className={s.full}><span className={s.srLabel}>Community, project or area of interest</span><input name="interest" required maxLength={160} defaultValue={interest} readOnly={!!listingId} placeholder="Area preference"/></label>
<label className={s.full}><span className={s.srLabel}>Your enquiry</span><textarea name="message" required maxLength={1500} rows={4} placeholder="Message"/></label>
</div><details className={s.compactPreferences}><summary>Contact &amp; property preferences</summary><div className={s.formGrid}>
<label>Preferred contact method<select name="preference" value={contactPreference} onChange={e=>setContactPreference(e.target.value)}><option>Email</option><option>Phone</option><option>WhatsApp</option></select></label>
<label>I am interested in<select name="purpose" defaultValue={listingPurpose}><option value="Sale">Buying property</option><option value="Rent">Renting property</option><option value="Partnership">Developer collaboration</option></select></label>
</div></details></>):(<div className={s.formGrid}><label>Full name<input name="name" required maxLength={100} autoComplete="name"/></label><label>Preferred contact method<select name="preference" value={contactPreference} onChange={e=>setContactPreference(e.target.value)}><option>Email</option><option>Phone</option><option>WhatsApp</option></select></label><label>Email address<input name="email" required={contactPreference==='Email'} type="email" maxLength={254} autoComplete="email"/></label><label>Phone / WhatsApp number<input name="phone" required={contactPreference!=='Email'} type="tel" maxLength={40} autoComplete="tel" placeholder="Include country code"/></label><label>I am interested in<select name="purpose" defaultValue={listingPurpose}><option value="Sale">Buying property</option><option value="Rent">Renting property</option><option value="Partnership">Developer collaboration</option></select></label><label>Maximum budget (AED, optional)<input name="budgetMax" type="number" min={0} max={10000000000} placeholder="Annual budget for rentals"/></label><label className={s.full}>Community, project or area of interest<input name="interest" required maxLength={160} defaultValue={interest} readOnly={!!listingId} placeholder="For example, Dubai Marina apartments"/></label><label className={s.full}>Your enquiry<textarea name="message" required maxLength={1500} rows={5} placeholder="Share your requirements and the best next step for this enquiry."/></label></div>)}<label className={s.honeypot} aria-hidden="true">Website<input name="website" tabIndex={-1} autoComplete="off" defaultValue=""/></label><label className={s.consent}><input name="consent" type="checkbox" required/><span>I agree that the property team may contact me about this enquiry using the details provided. This does not subscribe me to marketing.</span></label><p className={s.hint}>Read the <Link href="/privacy">privacy and data-use information</Link> and <Link href="/terms">portfolio terms</Link> before submitting. Use fictional details in this local demo.</p><p className={s.hint}>{compact?'Your enquiry is saved locally for review. No real email, call or message is sent.':'Required: your name, chosen contact detail, area or project of interest, enquiry and contact consent. Budget is optional. This local portfolio saves the brief for review; it does not send a real email, call or WhatsApp message.'}</p><button className={s.primary} disabled={busy||preparing||!ticket||!!pending}>{busy?'Saving your enquiry…':pending?'Submission not confirmed':preparing?'Preparing form…':ticket?(compact?'Send':'Submit property enquiry →'):'Form not ready'}</button></fieldset></form>;}
export {MemberEnquiryHistory} from './MemberEnquiryHistory';
