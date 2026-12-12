
'use client';
import Link from 'next/link';
import {useRef,useState} from 'react';
import {Brand} from './Brand';
import {revealWebsiteSection} from './revealWebsiteSection';
import s from './ReferenceHome.module.css';
export function WebsiteHeader({page='home'}:{page?:'home'|'offers'|'enquire'|'catalogue'|'info'}){
 const [open,setOpen]=useState(false);const toggle=useRef<HTMLButtonElement>(null);
 const section=(id:string)=>(page==='home'?'':'/')+'#'+id;
 return <><a href="#main-content" className={s.skip}>Skip to content</a><header className={s.header} onKeyDown={e=>{if(e.key==='Escape'&&open){setOpen(false);toggle.current?.focus();}}}>
  <Brand/><button ref={toggle} type="button" className={s.menuToggle} aria-label="Toggle navigation" aria-expanded={open} aria-controls="public-website-menu" onClick={()=>setOpen(!open)}>{open?'Close −':'Menu +'}</button>
  <nav id="public-website-menu" aria-label="Website navigation" className={open?s.navigation+' '+s.open:s.navigation} onClick={e=>{const link=(e.target as HTMLElement).closest('a');if(link){setOpen(false);const url=new URL(link.href,location.href);if(url.origin===location.origin&&url.pathname===location.pathname)revealWebsiteSection(url.hash);}}}>
   <Link href="/">Home</Link><Link href="/catalogue" aria-current={page==='catalogue'?'page':undefined}>Properties</Link><Link href={section('about')}>Property investment</Link><Link href="/current-offers" aria-current={page==='offers'?'page':undefined}>Current offers</Link><Link href="/about">About us</Link><Link href={section('investor-guide')}>Investor guide</Link>
   <Link href="/login" className={s.agent}>Agent sign in ↗</Link><Link href="/admin/login" className={s.admin}>Admin sign in</Link><Link href="/enquire?source=home&interest=Investor%20brief" className={s.mobileContact}>Make an enquiry</Link>
  </nav>
 </header></>;
}
