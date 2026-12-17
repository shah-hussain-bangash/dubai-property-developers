'use client';
import {useCallback,useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {MemberEnquiryHistoryError,readMemberEnquiryHistory,type MemberEnquiryRow} from '@/services/memberEnquiryHistory';
import s from './Enquiries.module.css';

export function MemberEnquiryHistory(){
  const [rows,setRows]=useState<MemberEnquiryRow[]>([]),[busy,setBusy]=useState(true),[loaded,setLoaded]=useState(false),[error,setError]=useState(''),[signIn,setSignIn]=useState(false);
  const active=useRef<AbortController|null>(null);
  const load=useCallback(async()=>{
    if(active.current)return;
    const controller=new AbortController();active.current=controller;
    let timedOut=false;
    const timeout=setTimeout(()=>{timedOut=true;controller.abort();},15000);
    setBusy(true);setError('');
    try{
      const data=await readMemberEnquiryHistory(controller.signal);
      if(active.current!==controller||controller.signal.aborted)return;
      setRows(data);setLoaded(true);setSignIn(false);
    }catch(reason){
      if(active.current!==controller)return;
      const sessionRejected=reason instanceof MemberEnquiryHistoryError&&(reason.status===401||reason.status===403);
      if(sessionRejected){setRows([]);setLoaded(false);setSignIn(true);}
      setError(sessionRejected?'Sign in again to view your enquiry history.':timedOut?'Your enquiry history took too long to load. Please try again.':'Your enquiry history could not be loaded. Please try again.');
    }finally{
      clearTimeout(timeout);
      if(active.current===controller){active.current=null;setBusy(false);}
    }
  },[]);
  useEffect(()=>{void load();return()=>{active.current?.abort();active.current=null;};},[load]);
  return <section className={s.memberHistory} aria-busy={busy}>
    <h2>Your website enquiries</h2>
    <p>Enquiries submitted while signed in to this member account appear here. Anonymous enquiries are not linked by email address.</p>
    <div className={s.actions}><button type="button" className={s.secondary} disabled={busy} onClick={()=>void load()}>{busy?'Loading enquiries…':'Refresh enquiry history'}</button>{signIn&&<Link href="/login" className={s.primary}>Sign in again →</Link>}</div>
    <p role="status">{busy?'Loading your enquiries…':error?'':loaded?`${rows.length} linked ${rows.length===1?'enquiry':'enquiries'} loaded.`:''}</p>
    {error&&<p role="alert" className={s.error}>{error}</p>}
    {error&&rows.length>0&&<p>Previously loaded enquiries are shown and may be out of date.</p>}
    {rows.map(enquiry=><article key={enquiry.reference}><strong>{enquiry.interest}</strong><span>{enquiry.status}</span><small>{enquiry.reference} · {new Date(enquiry.createdAt).toLocaleDateString('en-GB')}</small></article>)}
    {loaded&&!busy&&!error&&rows.length===0&&<p>No linked enquiries yet.</p>}
    <Link href="/enquire" className={s.primary}>Make a property enquiry →</Link>
  </section>;
}
