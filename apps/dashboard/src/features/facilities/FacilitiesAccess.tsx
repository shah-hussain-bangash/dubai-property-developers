import {NavIcon} from '@/components/layout/NavIcon';
import s from './FacilitiesAccess.module.css';

export function FacilitiesAccess({entryUrl}: {entryUrl: string | null}) {
  return <section className={s.panel} aria-labelledby="facilities-access-title">
    <div className={s.heading}><NavIcon name="shield"/><div><p className={s.eyebrow}>FACILITIES · WORKSPACE ACCESS</p><h2 id="facilities-access-title">Open your saved Facilities reports</h2></div></div>
    <p>Use your authorized member session to report an issue, read saved reports and respond to requests for details. Your reporting and review access is checked for each location.</p>
    {entryUrl ? <a className="btn btn-primary" href={entryUrl} target="_blank" rel="noopener noreferrer">Open local Facilities access <span aria-hidden="true">↗</span></a> : <p className={s.notice} role="status">The local saved-report connection is not configured. The Facilities UI preview remains available below.</p>}
    <p className={s.hint}>The connected workspace opens in a separate local member sign-in context. The preview personas below are simulations and do not grant access to saved records.</p>
  </section>;
}
