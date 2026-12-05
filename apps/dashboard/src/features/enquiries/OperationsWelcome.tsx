import Image from 'next/image';
import Link from 'next/link';
import {NavIcon} from '@/components/layout/NavIcon';
import s from './OperationsWelcome.module.css';

export function OperationsWelcome({unassigned,requests,overdue,onRefresh}:{unassigned:number;requests:number;overdue:number;onRefresh:()=>void}) {
  return <>
    <section className={s.hero} aria-labelledby="operations-title">
      <Image src="/images/developers/dubai-waterfront-hero.webp" alt="Dubai waterfront skyline at sunset" fill priority sizes="(max-width: 1023px) 100vw, 80vw" className={s.image}/>
      <div className={s.shade}/>
      <div className={s.copy}>
        <p className={s.eyebrow}>DUBAI PROPERTY DEVELOPERS · ADMIN WORKSPACE</p>
        <h1 id="operations-title">Your business.<br/>A clearer view.</h1>
        <p className={s.intro}>From the first enquiry to the next viewing, keep your team and property operations moving together.</p>
        <div className={s.actions}><Link className={s.primary} href="/enquiries"><NavIcon name="leads"/>Review enquiries</Link><Link className={s.secondary} href="/agent-management"><NavIcon name="team"/>Manage agents</Link></div>
        <p className={s.note}>Your workspace, your saved records. No sample totals.</p>
      </div>
      <button className={s.refresh} onClick={onRefresh}>Refresh operations</button>
    </section>
    <section className={s.attention} aria-label="Work needing attention">
      <div className={s.attentionTitle}><span className={s.icon}><NavIcon name="overview"/></span><div><h2>Focus for today</h2><p>Pick up where your team needs you.</p></div></div>
      <Link href="/enquiries"><strong>{unassigned}</strong><span>awaiting assignment</span></Link>
      <Link href="/agent-management"><strong>{requests}</strong><span>agent access requests</span></Link>
      <Link href="/agent-management"><strong>{overdue}</strong><span>overdue team tasks</span></Link>
    </section>
  </>;
}
