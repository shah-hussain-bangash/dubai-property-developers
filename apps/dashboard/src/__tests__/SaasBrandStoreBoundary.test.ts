// @vitest-environment node
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, it, vi } from 'vitest';
import {
  adminEnquiryWorkspace, agentWorkspace, convertPortalEnquiry, issueEnquiryTicket,
  setAgentAccess, submitWebsiteEnquiry, updatePortalEnquiry, type Actor,
} from '@/lib/agentPropertyStore';

const admin: Actor = { kind: 'admin', id: 'admin' };
const owner: Actor = { kind: 'member', id: 'a'.repeat(32) };

it('keeps two fictional brand journeys in their separately configured stores', async () => {
  const root = await mkdtemp(join(tmpdir(), 'dpd-brand-boundary-'));
  try {
    const brands = ['Cedar', 'Pearl'];
    const journeys = [];
    for (const name of brands) {
      const directory = join(root, name);
      vi.stubEnv('DUBAI_PORTAL_DATA_DIR', directory);
      await setAgentAccess(admin, owner.id, 'approved');
      const lead = {
        name: `${name} Example`, email: 'synthetic@example.com', phone: '',
        interest: 'Fictional apartment', message: 'Synthetic brand rehearsal.',
        purpose: 'Sale', budgetMax: 900000, preference: 'Email', permission: 'unknown',
        page: 'home',
      };
      const submitted = await submitWebsiteEnquiry(lead, await issueEnquiryTicket());
      const [enquiry] = (await adminEnquiryWorkspace(admin)).enquiries;
      expect(enquiry.reference).toBe(submitted.reference);
      expect(enquiry.permission).toBe('enquiry');
      const assigned = await updatePortalEnquiry(admin, enquiry.id, enquiry.version, {
        assignedTo: owner.id, status: 'Assigned', notes: '',
      });
      const result = await convertPortalEnquiry(owner, enquiry.id, assigned.version, {
        name: lead.name, email: lead.email, phone: '', purpose: 'Sale',
        budgetMin: 0, budgetMax: 900000, community: 'Dubai Marina',
        type: 'Apartment', minBeds: 2, stage: 'New', notes: 'Synthetic rehearsal.',
      });
      journeys.push({ directory, enquiryId: enquiry.id, clientId: result.client.id });
    }
    expect(journeys[0].enquiryId).not.toBe(journeys[1].enquiryId);
    for (const journey of journeys) {
      vi.stubEnv('DUBAI_PORTAL_DATA_DIR', journey.directory);
      const team = await adminEnquiryWorkspace(admin);
      const workspace = await agentWorkspace(owner);
      expect(team.enquiries.map(item => item.id)).toEqual([journey.enquiryId]);
      expect(workspace.enquiries.map(item => item.id)).toEqual([journey.enquiryId]);
      expect(workspace.clients.map(item => item.id)).toEqual([journey.clientId]);
    }
  } finally {
    vi.unstubAllEnvs();
    await rm(root, { recursive: true, force: true });
  }
});
