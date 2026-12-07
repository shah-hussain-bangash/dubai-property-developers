import { headers } from 'next/headers';
import { notFound } from 'next/navigation';
import { PilotPortal } from '@/features/saas-pilot/PilotPortal';
import { pilotCrmAvailable } from '@/lib/pilotCrm';
import { pilotWorkspaceId } from '@/lib/portalOrganization';
import styles from './pilot.module.css';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Property Enquiries | SaaS Pilot', robots: { index: false, follow: false } };

export default async function PilotPage() {
  const host = (await headers()).get('host') ?? '';
  const workspaceId = pilotWorkspaceId(host);
  if (!workspaceId) notFound();
  const brand = workspaceId.split('-').map(word => word.charAt(0).toUpperCase() + word.slice(1)).join(' ');
  return <main className={styles.portal}>
    <header>
      <p>PROPERTY ENQUIRIES</p>
      <h1>{brand} workspace</h1>
      <p>Submit a property enquiry or open your staff workspace.</p>
    </header>
    <PilotPortal crmEnabled={pilotCrmAvailable(workspaceId)} />
  </main>;
}
