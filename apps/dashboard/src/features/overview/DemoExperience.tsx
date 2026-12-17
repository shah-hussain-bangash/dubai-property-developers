'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import s from './DemoExperience.module.css';

const stops = [
  { title: 'Choose the right workspace', body: 'Admin uses the configured owner account. Members use Agent sign-in and request operator approval. AI agent identities are separate knowledge workspaces.', href: '/admin/login', link: 'Open Admin workspace' },
  { title: 'Capture with consent', body: 'Use fictional contact details on the enquiry form. Select consent only after reading it, and keep the source receipt.', href: '/enquire', link: 'Open enquiry form' },
  { title: 'Keep the owner and source', body: 'Admin approves an operator and assigns the enquiry. That operator creates its client brief. Verify both the source receipt and owner; another operator should not see it.', href: '/enquiries', link: 'Open enquiries workspace' },
  { title: 'Give each AI agent its own evidence', body: 'Choose one agent on Knowledge, add its sources and inspect citations. Separate saved checks evaluate answers; they never become source knowledge.', href: '/knowledge', link: 'Open Knowledge workspace' },
  { title: 'Review before sharing', body: 'Keep external delivery mocked or disconnected. Review drafts, citations and permissions. The practice below resets only its own fictional sample; saved operations require their normal review controls.', href: '/workflows', link: 'Open workflows workspace' },
];

export function DemoExperience() {
  const [step, setStep] = useState(0);
  const [name, setName] = useState('Fictional Demo Visitor');
  const [consent, setConsent] = useState(false);
  const [captured, setCaptured] = useState(false);
  const [approved, setApproved] = useState(false);
  const [assigned, setAssigned] = useState(false);
  const [brief, setBrief] = useState(false);
  const [notice, setNotice] = useState('Ready to practise with fictional sample data.');
  const heading = useRef<HTMLHeadingElement>(null);
  const moveFocus = useRef(false);

  useEffect(() => {
    if (moveFocus.current) { heading.current?.focus(); moveFocus.current = false; }
  }, [step]);

  function navigate(next: number) { moveFocus.current = true; setStep(next); }
  function reset() {
    setName('Fictional Demo Visitor'); setConsent(false); setCaptured(false);
    setApproved(false); setAssigned(false); setBrief(false);
    setNotice('Practice reset. Fictional sample restored; saved workspace data is unchanged.');
  }
  const stop = stops[step];

  return <div className={s.experience}>
    <section className={s.card} aria-labelledby="tour-title">
      <h2 id="tour-title">Take a five-step tour</h2>
      <p>Explore in order or go back at any time. Workspace links may require sign-in. Following a link does not perform the action for you.</p>
      <p className={s.progress} aria-live="polite" aria-atomic="true">Step {step + 1} of {stops.length}</p>
      <progress max={stops.length} value={step + 1} aria-label="Tour progress" />
      <h3 ref={heading} tabIndex={-1}>{stop.title}</h3>
      <p>{stop.body}</p>
      <Link href={stop.href}>{stop.link}</Link>
      <div className={s.actions}>
        <button type="button" onClick={() => navigate(step - 1)} disabled={step === 0}>Previous step</button>
        <button type="button" onClick={() => navigate(step + 1)} disabled={step === stops.length - 1}>Next step</button>
        <button type="button" onClick={() => navigate(0)} disabled={step === 0}>Restart tour</button>
      </div>
    </section>

    <section className={s.card} aria-labelledby="practice-title">
      <div className={s.header}><h2 id="practice-title">Try a resettable practice</h2><span className={s.badge}>Fictional sample · browser memory only</span></div>
      <p>This small practice explains the handoff. It creates no account, enquiry, brief or knowledge source in the application. Reloading or leaving the page clears it. Use the real workspace links above to test the connected journey.</p>
      <div className={s.practice}>
        <article><h3>1. Capture</h3>
          <label htmlFor="practice-name">Fictional visitor name</label>
          <input id="practice-name" maxLength={80} value={name} disabled={captured} onChange={e => setName(e.target.value)} />
          <p className={s.hint}>Use an invented name; no contact details are needed.</p>
          <label className={s.check}><input type="checkbox" checked={consent} disabled={captured} onChange={e => setConsent(e.target.checked)} />I consent to this fictional enquiry practice.</label>
          <button type="button" disabled={captured || !consent || !name.trim()} onClick={() => { if (!consent || !name.trim()) return; setCaptured(true); setNotice('Practice enquiry captured with consent. Receipt PRACTICE-001.'); }}>Capture practice enquiry</button>
          <p>{captured ? 'PRACTICE-001 · Consent recorded for this practice.' : 'Select consent and enter an invented name to continue.'}</p>
        </article>
        <article><h3>2. Assign</h3>
          <p>Operator: Fictional Operator A</p>
          <button type="button" disabled={!captured || approved} onClick={() => { if (!captured) return; setApproved(true); setNotice('Fictional Operator A is approved in this practice.'); }}>Approve practice operator</button>
          <button type="button" disabled={!captured || !approved || assigned} onClick={() => { if (!captured || !approved) return; setAssigned(true); setNotice('Practice enquiry assigned to Fictional Operator A.'); }}>Assign practice enquiry</button>
          <p>{assigned ? 'Owner: Fictional Operator A' : !captured ? 'Capture the practice enquiry first.' : approved ? 'Approved; ready to assign.' : 'Approve the fictional operator before assignment.'}</p>
        </article>
        <article><h3>3. Retain the brief</h3>
          <button type="button" disabled={!assigned || brief} onClick={() => { if (!assigned) return; setBrief(true); setNotice('Practice brief created with its source enquiry and owner.'); }}>Create practice brief</button>
          {brief ? <dl><dt>Visitor</dt><dd>{name.trim()}</dd><dt>Source enquiry</dt><dd>PRACTICE-001</dd><dt>Owner</dt><dd>Fictional Operator A</dd><dt>Consent</dt><dd>Recorded in practice</dd></dl> : <p>Assign the practice enquiry before creating its brief.</p>}
        </article>
      </div>
      <div className={s.actions}><button type="button" onClick={reset}>Reset practice sample</button></div>
      <p role="status" aria-atomic="true" className={s.notice}>{notice}</p>
    </section>
  </div>;
}
