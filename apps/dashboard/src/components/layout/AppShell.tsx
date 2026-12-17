'use client';

import { usePathname } from 'next/navigation';
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';
import styles from './AppShell.module.css';

const NAV_ID = 'primary-navigation';

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname() ?? '/';
  const [navOpen, setNavOpen] = useState(false);
  const [mobile, setMobile] = useState(false);
  const panelRef = useRef<HTMLElement>(null);
  const mainRef = useRef<HTMLDivElement>(null);
  const skipRef = useRef<HTMLAnchorElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const closeNav = useCallback(() => setNavOpen(false), []);
  const toggleNav = useCallback(() => setNavOpen((open) => !open), []);

  // Close the drawer after navigating.
  useEffect(() => {
    setNavOpen(false);
  }, [pathname]);

  // A desktop sidebar is not a modal. Resizing must release any mobile trap.
  useEffect(() => {
    const query = window.matchMedia('(max-width: 1023px)');
    const update = () => {
      setMobile(query.matches);
      if (!query.matches) setNavOpen(false);
    };
    update();
    query.addEventListener('change', update);
    return () => query.removeEventListener('change', update);
  }, []);

  // The drawer covers the page: move focus inside, make the background inert,
  // wrap keyboard focus, and restore the trigger when the drawer closes.
  useEffect(() => {
    if (!navOpen || !mobile) return;
    const panel = panelRef.current;
    const main = mainRef.current;
    const trigger = menuButtonRef.current;
    const background = [main, skipRef.current].filter((el): el is HTMLDivElement | HTMLAnchorElement => !!el);
    const previous = background.map(el => ({el, inert: el.inert, hidden: el.getAttribute('aria-hidden')}));
    const overflow = document.body.style.overflow;
    closeButtonRef.current?.focus();
    for (const el of background) {
      el.inert = true;
      el.setAttribute('aria-hidden', 'true');
    }
    document.body.style.overflow = 'hidden';
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setNavOpen(false);
      }
      if (event.key !== 'Tab' || !panel) return;
      const items = Array.from(panel.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),input:not([disabled])'));
      const first = items[0], last = items[items.length - 1];
      if (!first || !last) return;
      if (!panel.contains(document.activeElement) || (event.shiftKey && document.activeElement === first)
        || (!event.shiftKey && document.activeElement === last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      for (const {el, inert, hidden} of previous) {
        el.inert = inert;
        if (hidden === null) el.removeAttribute('aria-hidden');
        else el.setAttribute('aria-hidden', hidden);
      }
      document.body.style.overflow = overflow;
      if (window.matchMedia('(max-width: 1023px)').matches) {
        if (trigger?.isConnected) trigger.focus();
      } else if (main?.isConnected) main.querySelector<HTMLElement>('main')?.focus();
    };
  }, [navOpen, mobile]);

  return (
    <div className={styles.shell}>
      <a ref={skipRef} href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <Sidebar id={NAV_ID} pathname={pathname} open={navOpen} modal={navOpen && mobile} panelRef={panelRef} closeButtonRef={closeButtonRef} onClose={closeNav} />
      {navOpen ? <div className={styles.backdrop} onClick={closeNav} aria-hidden="true" /> : null}
      <div ref={mainRef} className={styles.main}>
        <TopBar navId={NAV_ID} navOpen={navOpen} onToggleNav={toggleNav} menuButtonRef={menuButtonRef} />
        <main id="main-content" className={styles.content} tabIndex={-1}>
          {children}
        </main>
      </div>
    </div>
  );
}
