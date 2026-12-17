'use client';

import Link from 'next/link';
import {useEffect,useState,type RefObject} from 'react';
import { cx } from '@/lib/cx';
import { NAV_SECTIONS, isNavItemActive } from '@/lib/navigation';
import { BrandMark } from './BrandMark';
import { NavIcon } from './NavIcon';
import styles from './Sidebar.module.css';

export interface SidebarProps {
  id: string;
  pathname: string;
  open: boolean;
  onClose: () => void;
  panelRef?: RefObject<HTMLElement>;
  closeButtonRef?: RefObject<HTMLButtonElement>;
  modal?: boolean;
}

export function Sidebar({ id, pathname, open, onClose, panelRef, closeButtonRef, modal = false }: SidebarProps) {
  const [query,setQuery]=useState('');
  useEffect(()=>setQuery(''),[pathname]);
  const term=query.trim().toLocaleLowerCase();
  const sections=NAV_SECTIONS.map(section=>({...section,items:section.items.filter(item=>(section.title+' '+item.label).toLocaleLowerCase().includes(term))})).filter(section=>section.items.length);
  const count=sections.reduce((total,section)=>total+section.items.length,0);
  return (
    <aside ref={panelRef} id={id} className={cx(styles.sidebar, open && styles.open)} role={modal ? 'dialog' : undefined} aria-modal={modal ? true : undefined} aria-label={modal ? 'Main navigation menu' : 'Primary'}>
      <div className={styles.brandRow}>
        <Link href="/overview" className={styles.brandLink} aria-label="Dubai Property Developers — Overview" onClick={onClose}>
          <BrandMark />
        </Link>
        <button ref={closeButtonRef} type="button" className={cx('btn btn-ghost', styles.closeButton)} onClick={onClose} aria-label="Close navigation">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" strokeLinecap="round" />
          </svg>
        </button>
      </div>

      <div className={styles.search}>
        <label htmlFor="navigation-search" className="visually-hidden">Find a workspace</label>
        <input id="navigation-search" type="search" value={query} maxLength={80} onChange={event=>setQuery(event.target.value)} placeholder="Find a workspace…"/>
        {query&&<button type="button" onClick={()=>setQuery('')} aria-label="Clear navigation search">Clear</button>}
      </div>
      {term&&<p role="status" className={styles.searchStatus}>{count ? `${count} workspaces found` : 'No matching workspaces. Try another name.'}</p>}
      <nav className={styles.nav} aria-label="Main navigation">
        {sections.map((section) => (
          <div key={section.title} className={styles.section}>
            <p className={styles.sectionTitle}>{section.title}</p>
            <ul className={styles.list}>
              {section.items.map((item) => {
                const active = !item.planned && isNavItemActive(item.href, pathname);
                return (
                  <li key={item.href}>
                    {item.planned ? (
                      <span className={cx(styles.link, styles.planned)} aria-disabled="true" title="Planned feature — development coming later">
                        <span className={styles.iconTile}><NavIcon name={item.icon} /></span>
                        <span className={styles.plannedLabel}>{item.label}</span>
                        <span className={styles.plannedBadge}>Planned</span>
                      </span>
                    ) : (
                    <Link
                      href={item.href}
                      className={cx(styles.link, active && styles.active)}
                      aria-current={active ? 'page' : undefined}
                      onClick={onClose}
                    >
                      <span className={styles.iconTile}><NavIcon name={item.icon} /></span>
                      <span>{item.label}</span>
                    </Link>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className={styles.footer}>
        <p className={styles.footerTitle}>Admin workspace</p>
        <p className={styles.footerText}>Saved research. Human review.</p>
      </div>
    </aside>
  );
}
