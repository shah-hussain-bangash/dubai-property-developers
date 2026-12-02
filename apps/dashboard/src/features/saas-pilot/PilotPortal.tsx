'use client';

import { useCallback, useEffect, useState } from 'react';
import { LoginForm } from '@/features/auth/LoginForm';
import { SignupForm } from '@/features/auth/SignupForm';
import { EnquiryInbox, type ApprovedAgent } from '@/features/enquiries/EnquiryInbox';
import { enquiryRequest } from '@/features/enquiries/enquiryClient';
import { PublicEnquiryForm } from '@/features/enquiries/PublicEnquiryForm';
import { PilotViewingPanel } from './PilotViewingPanel';
import { PilotFollowUpPanel } from './PilotFollowUpPanel';
import type { AgentClient } from '@/lib/agentWorkflow';
import type { PortalEnquiry } from '@/lib/enquiryWorkflow';
import styles from '@/app/saas-pilot/pilot.module.css';

type Role = 'owner' | 'agent';
type View = 'enquiry' | 'signup' | Role;
type Team = {
  enquiries: PortalEnquiry[];
  agents: ApprovedAgent[];
  members: { id: string; name: string; role: string }[];
  access: { memberId: string; status: string }[];
};
type Workspace = { enquiries: PortalEnquiry[]; clients: AgentClient[]; access: string };
type StaffData = { role: 'owner'; team: Team } | { role: 'agent'; workspace: Workspace };

function pilotRequest(path: string, method = 'GET', body?: unknown) {
  return enquiryRequest('saas-pilot/' + path, method, body);
}

function CrmReconciliation({ enquiryId }: { enquiryId: string }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState('');
  const [error, setError] = useState('');
  async function reconcile() {
    setBusy(true);
    setError('');
    setResult('');
    try {
      const lead = await pilotRequest('enquiries/' + enquiryId + '/crm', 'POST');
      setResult('CRM lead linked · ' + lead.crmLeadId);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <section className={styles.panel}>
    <h3>CRM reconciliation</h3>
    <button type="button" disabled={busy} onClick={() => void reconcile()}>
      {busy ? 'Checking CRM…' : 'Sync or check CRM lead'}
    </button>
    {result && <p role="status">{result}</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}

function StaffWorkspace({ role, onSignOut, crmEnabled }: { role: Role; onSignOut: () => void; crmEnabled: boolean }) {
  const [data, setData] = useState<StaffData | null>(null);
  const [error, setError] = useState('');
  const [playbook, setPlaybook] = useState<{ title: string; text: string }[] | null>(null);
  const [busy, setBusy] = useState(false);
  const reload = useCallback(async () => {
    try {
      if (role === 'owner') {
        const [inbox, roster] = await Promise.all([pilotRequest('enquiries'), pilotRequest('agents/admin')]);
        setData({ role, team: { ...inbox, members: roster.members, access: roster.access } });
      } else {
        setData({ role, workspace: await pilotRequest('workspace') });
      }
      setError('');
    } catch (err) {
      setData(null);
      setPlaybook(null);
      setError((err as Error).message);
    }
  }, [role]);

  useEffect(() => { void reload(); }, [reload]);

  async function act(path: string, method: string, body?: object) {
    setBusy(true);
    setError('');
    try {
      await pilotRequest(path, method, body);
      if (path === 'logout') onSignOut();
      else await reload();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function loadPlaybook() {
    setError('');
    try {
      setPlaybook((await pilotRequest('playbook')).entries);
    } catch (err) {
      setPlaybook(null);
      setError((err as Error).message);
    }
  }

  return <>
    <section className={styles.panel}>
      <h2>{role === 'owner' ? 'Owner workspace' : 'Agent workspace'}</h2>
      <button type="button" disabled={busy} onClick={() => void act('logout', 'POST')}>Sign out</button>
      {data?.role === 'owner' && <p><a href="/api/saas-pilot/enquiries/export" download>Download enquiries (JSON)</a></p>}
      {(data?.role === 'owner' || data?.workspace.access === 'approved') &&
        <button type="button" onClick={() => void loadPlaybook()}>Open staff playbook</button>}
      {playbook && <div>
        <h3>Staff playbook</h3>
        {playbook.length ? playbook.map((entry, index) =>
          <article key={index}><h4>{entry.title}</h4><p>{entry.text}</p></article>)
          : <p>No playbook entries configured.</p>}
      </div>}
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">Loading workspace…</p>}
    </section>
    {data?.role === 'owner' && <>
      <section className={styles.panel}>
        <h2>Agent approvals</h2>
        <ul>{data.team.members.filter(member => member.role === 'agent').map(member => {
          const status = data.team.access.find(entry => entry.memberId === member.id)?.status ?? 'not requested';
          return <li key={member.id}>{member.name} · {status}
            {status === 'pending' && <button type="button" disabled={busy}
              onClick={() => void act('agents/' + member.id, 'PATCH', { status: 'approved' })}>
              Approve {member.name}
            </button>}
          </li>;
        })}</ul>
      </section>
      <EnquiryInbox admin enquiries={data.team.enquiries} agents={data.team.agents}
        request={pilotRequest} onReload={() => void reload()}
        renderEnquiryAction={enquiry => <>
          {crmEnabled && <CrmReconciliation enquiryId={enquiry.id} />}
          <PilotFollowUpPanel enquiryId={enquiry.id} owner optedOut={enquiry.permission === 'opted_out'}
            onOptOut={() => void reload()} />
          <PilotViewingPanel enquiryId={enquiry.id} owner />
        </>} />
    </>}
    {data?.role === 'agent' && (data.workspace.access === 'approved' ? <>
      <EnquiryInbox enquiries={data.workspace.enquiries} request={pilotRequest} onReload={() => void reload()}
        renderEnquiryAction={enquiry => <>
          <PilotFollowUpPanel enquiryId={enquiry.id} owner={false} optedOut={enquiry.permission === 'opted_out'} />
          <PilotViewingPanel enquiryId={enquiry.id} owner={false} />
        </>} />
      <section className={styles.panel}>
        <h2>Client briefs</h2>
        {data.workspace.clients.length ? <ul>{data.workspace.clients.map(client =>
          <li key={client.id}>{client.name} · {client.stage}</li>)}</ul> : <p>No client briefs yet.</p>}
      </section>
    </> : <section className={styles.panel}>
      <h2>Agent access</h2>
      <p role="status">{data.workspace.access === 'pending' ? 'Waiting for owner approval.' : 'Request approval to see assigned enquiries.'}</p>
      {data.workspace.access !== 'pending' && <button type="button" disabled={busy}
        onClick={() => void act('agents/access', 'POST', {})}>Request agent access</button>}
      <button type="button" disabled={busy} onClick={() => void reload()}>Refresh access</button>
    </section>)}
  </>;
}

const views: { id: View; name: string }[] = [
  { id: 'enquiry', name: 'Property enquiry' },
  { id: 'signup', name: 'Register as agent' },
  { id: 'owner', name: 'Owner sign-in' },
  { id: 'agent', name: 'Agent sign-in' },
];

export function PilotPortal({ crmEnabled = false }: { crmEnabled?: boolean } = {}) {
  const [view, setView] = useState<View>('enquiry');
  const [session, setSession] = useState<Role | null>(null);
  const role = view === 'owner' || view === 'agent' ? view : null;
  return <>
    <nav aria-label="Pilot workspace" className={styles.nav}>
      {views.filter(item => item.id !== 'signup' || !session).map(item =>
        <button key={item.id} type="button" aria-pressed={view === item.id} onClick={() => setView(item.id)}>
          {item.name}
        </button>)}
    </nav>
    {view === 'enquiry' && <PublicEnquiryForm pilot />}
    {view === 'signup' && <section className={styles.auth}>
      <h2>Register as an agent</h2>
      <SignupForm initialRole="agent" onPilotSignup={() => { setSession('agent'); setView('agent'); }} />
    </section>}
    {role && (session === role
      ? <StaffWorkspace key={role} role={role} crmEnabled={crmEnabled} onSignOut={() => setSession(null)} />
      : <section className={styles.auth}>
        <h2>{role === 'owner' ? 'Owner sign-in' : 'Agent sign-in'}</h2>
        <LoginForm key={role} portal={role === 'owner' ? 'admin' : 'agent'} onPilotSignIn={() => setSession(role)} />
      </section>)}
  </>;
}
