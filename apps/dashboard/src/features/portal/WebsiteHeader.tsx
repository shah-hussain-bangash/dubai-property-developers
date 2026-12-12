
'use client';
import Link from 'next/link';
import {useRef,useState} from 'react';
import {Brand} from './Brand';
import s from './PublicHome.module.css';
export function WebsiteHeader({page='home'}:{page?:'home'|'offers'|'enquire'|'catalogue'}){
 const [open,setOpen]=useState(false);const toggle=useRef<HTMLButtonElement>(null);
 const section=(id:string)=>(page==='home'?'':'/')+'#'+id;
 return <header className={s.header} onKeyDown={e=>{if(e.key==='Escape'&&open){setOpen(false);toggle.current?.focus();}}}>
  <Brand/><button ref={toggle} type="button" className={s.menuToggle} aria-label="Toggle navigation" aria-expanded={open} aria-controls="public-website-menu" onClick={()=>setOpen(!open)}>{open?'Close −':'Menu +'}</button>
  <nav id="public-website-menu" aria-label="Website navigation" className={open?s.navigation+' '+s.open:s.navigation} onClick={e=>{if((e.target as HTMLElement).closest('a'))setOpen(false);}}>
   <Link href={section('featured')}>Discover Dubai</Link><Link href="/catalogue" aria-current={page==='catalogue'?'page':undefined}>Properties</Link><Link href={section('investor-guide')}>Investor guide</Link><Link href={section('collaboration')}>Partnerships</Link><Link href={section('about')}>Our approach</Link>
   <Link href="/login" className={s.mobileAccount}>Agent sign in <span aria-hidden="true">↗</span></Link><Link href="/enquire?source=home" className={s.mobileAccount}>Make an enquiry <span aria-hidden="true">↗</span></Link>
  </nav>
  <div className={s.accountLinks}><Link href="/login">Agent sign in <span aria-hidden="true">↗</span></Link><Link href="/enquire?source=home" className={s.gold} aria-current={page==='enquire'?'page':undefined}>Make an enquiry <span aria-hidden="true">↗</span></Link></div>
 </header>;
}
