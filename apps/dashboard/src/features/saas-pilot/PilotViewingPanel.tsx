'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { enquiryRequest } from '@/features/enquiries/enquiryClient';
import type { PilotViewing, ViewingAction } from '@/lib/pilotViewing';
import styles from '@/app/saas-pilot/pilot.module.css';

type ViewingState = { viewings: PilotViewing[]; permitted: boolean };
const dubaiTime = new Intl.DateTimeFormat('en-GB', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Dubai',
});

export function PilotViewingPanel({ enquiryId, owner }: { enquiryId: string; owner: boolean }) {
  const [data, setData] = useState<ViewingState | null>(null);
  const [start, setStart] = useState('');
  const [location, setLocation] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const endpoint = 'saas-pilot/enquiries/' + enquiryId + '/viewings';

  useEffect(() => {
    let active = true;
    setError('');
    enquiryRequest(endpoint).then(result => {
      if (active) setData(result);
    }).catch(err => {
      if (active) setError((err as Error).message);
    });
    return () => { active = false; };
  }, [endpoint, refresh]);

  async function act(action: ViewingAction, bookingId?: string) {
    setBusy(true);
    setError('');
    try {
      setData(await enquiryRequest(endpoint, 'POST', action === 'propose' ? { action, start, location }
        : { action, bookingId }));
      if (action === 'propose') {
        setStart('');
        setLocation('');
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void act('propose');
  }

  const records = data?.viewings ?? [];
  const active = records.find(booking => booking.status !== 'cancelled');
  return <section className={styles.panel}>
    <h3>Property viewings</h3>
    <p>30-minute slots in Dubai time. Confirmation is recorded in this pilot workspace.</p>
    {error && <div>
      <p role="alert">{error}</p>
      <button type="button" onClick={() => setRefresh(value => value + 1)}>Refresh viewings</button>
    </div>}
    {data && !data.permitted && <p>Current permission or assignment blocks new bookings.</p>}
    {data && !records.length && <p>No viewing booked for this enquiry.</p>}
    {records.length > 0 && <ul>{records.map(booking => <li key={booking.id}>
      <p><strong>{booking.location}</strong> · {dubaiTime.format(booking.startsAt)} Dubai</p>
      <p>Viewing {booking.status} · <code>DPD-V-{booking.id}</code></p>
      {owner && booking.status === 'proposed' && data?.permitted &&
        <button type="button" disabled={busy} onClick={() => void act('confirm', booking.id)}>Confirm pilot viewing</button>}
      {owner && booking.status !== 'cancelled' &&
        <button type="button" disabled={busy} onClick={() => void act('cancel', booking.id)}>Cancel viewing</button>}
    </li>)}</ul>}
    {!owner && data?.permitted && !active && <form className={styles.followUpForm} onSubmit={submit}>
      <label>Viewing time (Dubai)<input type="datetime-local" required value={start}
        onChange={event => setStart(event.target.value)} disabled={busy} /></label>
      <label>Viewing location<input required maxLength={160} value={location}
        onChange={event => setLocation(event.target.value)} disabled={busy} /></label>
      <button type="submit" disabled={busy}>Propose viewing</button>
    </form>}
  </section>;
}
