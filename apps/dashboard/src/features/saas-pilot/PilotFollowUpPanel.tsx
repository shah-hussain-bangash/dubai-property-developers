'use client';

import { useEffect, useState, type FormEvent } from 'react';
import type { FollowUpAction, PilotFollowUp } from '@/lib/pilotFollowUp';
import { enquiryRequest } from '@/features/enquiries/enquiryClient';
import styles from '@/app/saas-pilot/pilot.module.css';

type FollowUpView = { followUp: PilotFollowUp | null; permitted: boolean };

export function PilotFollowUpPanel({ enquiryId, owner, optedOut, onOptOut }: {
  enquiryId: string;
  owner: boolean;
  optedOut: boolean;
  onOptOut?: () => void;
}) {
  const [view, setView] = useState<FollowUpView | null>(null);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const endpoint = 'saas-pilot/enquiries/' + enquiryId + '/follow-up';

  useEffect(() => {
    let active = true;
    setError('');
    enquiryRequest(endpoint).then(data => {
      if (active) setView(data);
    }).catch(err => {
      if (active) setError((err as Error).message);
    });
    return () => { active = false; };
  }, [endpoint, refresh]);

  async function act(action: FollowUpAction) {
    setBusy(true);
    setError('');
    try {
      const version = view?.followUp?.version ?? 0;
      const body = action === 'opt-out' ? { action }
        : action === 'draft' ? { action, version, message } : { action, version };
      setView(await enquiryRequest(endpoint, 'POST', body));
      if (action === 'draft') setMessage('');
      if (action === 'opt-out') onOptOut?.();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void act('draft');
  }

  const followUp = view?.followUp;
  const canDraft = !owner && view?.permitted && (!followUp || followUp.status === 'declined');
  return <section className={styles.panel}>
    <h3>Reviewed email follow-up</h3>
    <p>Pilot capture records a local receipt. It does not send email.</p>
    {error && <div>
      <p role="alert">{error}</p>
      <button type="button" onClick={() => setRefresh(value => value + 1)}>Refresh follow-up</button>
    </div>}
    {view && !view.permitted && <p role="status">Current contact permission or assignment blocks follow-up.</p>}
    {followUp && <>
      <p>Review status: {followUp.status === 'captured' ? 'Captured locally' : followUp.status}</p>
      <p><strong>Recipient:</strong> {followUp.recipient}</p>
      <p style={{ whiteSpace: 'pre-wrap' }}>{followUp.message}</p>
      {followUp.receipt && <p role="status">Local receipt {followUp.receipt}</p>}
      {owner && followUp.status === 'pending' && view?.permitted &&
        <button type="button" disabled={busy} onClick={() => void act('approve')}>Approve draft</button>}
      {owner && (followUp.status === 'pending' || followUp.status === 'approved') &&
        <button type="button" disabled={busy} onClick={() => void act('decline')}>Decline draft</button>}
      {owner && followUp.status === 'approved' && view?.permitted &&
        <button type="button" disabled={busy} onClick={() => void act('capture')}>Capture approved follow-up</button>}
    </>}
    {canDraft && <form className={styles.followUpForm} onSubmit={submit}>
      <label>Follow-up message<textarea required maxLength={1200} rows={4} value={message}
        onChange={e => setMessage(e.target.value)} disabled={busy} /></label>
      <button type="submit" disabled={busy}>Submit for review</button>
    </form>}
    {owner && view && !optedOut && <button type="button" disabled={busy}
      onClick={() => void act('opt-out')}>Record contact opt-out</button>}
  </section>;
}
