import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { PortalEnquiry } from '@/lib/enquiryWorkflow';
import { PilotPortal } from '@/features/saas-pilot/PilotPortal';


function change(name: string, value: string) {
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
}

function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole('button', { name }));
}

afterEach(() => vi.unstubAllGlobals());

it('uses the scoped enquiry route for the form and receipt', async () => {
  const fetch = vi.fn().mockImplementation(async (_url, options) => options.method === 'POST'
    ? Response.json({ reference: 'DPD-E-AAAAAAAA' }, { status: 201 })
    : Response.json({ ticket: 't'.repeat(43) }));
  vi.stubGlobal('fetch', fetch);
  render(<PilotPortal />);
  const submit = await screen.findByRole('button', { name: /submit property enquiry/i });
  change('Full name', 'Cedar Buyer');
  change('Email address', 'buyer@example.com');
  change('Community, project or area of interest', 'Dubai Marina');
  change('Your enquiry', 'Looking for a two-bedroom apartment.');
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.submit(submit.closest('form')!);
  expect(await screen.findByText('DPD-E-AAAAAAAA')).toBeInTheDocument();
  expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/saas-pilot/intake', '/api/saas-pilot/intake']);
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({ consent: true, name: 'Cedar Buyer' });
  expect(screen.queryByRole('link', { name: /member account/i })).toBeNull();
});

it('keeps sign-in, approval, CRM reconciliation and sign-out inside the brand portal', async () => {
  let approved = false;
  const lead: PortalEnquiry = {
    id: 'cedar-enquiry', name: 'Cedar Buyer', email: 'buyer@example.com', phone: '',
    interest: 'Dubai Marina apartment', message: 'Fictional enquiry', purpose: 'Sale',
    budgetMax: 900000, preference: 'Email', permission: 'enquiry', page: 'home', reference: 'DPD-E-AAAAAAAA',
    source: 'website', sourceLabel: 'Website enquiry', assignedTo: 'cedar-agent', clientId: '',
    status: 'Assigned', notes: '', version: 2, createdAt: 1000, updatedAt: 2000,
  };
  const fetch = vi.fn().mockImplementation(async (url, options) => {
    if (url === '/api/saas-pilot/login') return Response.json({ destination: '/overview' });
    if (url === '/api/saas-pilot/enquiries') return Response.json({ enquiries: [lead], agents: [] });
    if (url === '/api/saas-pilot/agents/admin') return Response.json({
      members: [{ id: 'cedar-agent', role: 'agent', name: 'Cedar Agent' }],
      access: [{ memberId: 'cedar-agent', status: approved ? 'approved' : 'pending' }],
    });
    if (url === '/api/saas-pilot/agents/cedar-agent' && options.method === 'PATCH') {
      approved = true;
      return Response.json({ access: 'approved' });
    }
    if (url === '/api/saas-pilot/enquiries/cedar-enquiry/viewings') {
      return Response.json({ viewings: [], permitted: true });
    }
    if (url === '/api/saas-pilot/enquiries/cedar-enquiry/follow-up') {
      return Response.json({ followUp: null, permitted: true });
    }
    if (url === '/api/saas-pilot/enquiries/cedar-enquiry/crm' && options.method === 'POST') {
      return Response.json({ status: 'linked', crmLeadId: 'cedar-lead' });
    }
    if (url === '/api/saas-pilot/logout') return Response.json({ signed_out: true });
    return Response.json({ error: 'Unexpected request' }, { status: 404 });
  });
  vi.stubGlobal('fetch', fetch);
  render(<PilotPortal crmEnabled />);
  click('Owner sign-in');
  change('Email address', 'owner@cedar.example');
  change('Password', 'fictional password');
  click(/sign in as admin/i);
  fireEvent.click(await screen.findByRole('button', { name: 'Approve Cedar Agent' }));
  expect(await screen.findByText(/Cedar Agent · approved/)).toBeInTheDocument();
  click(/Cedar Buyer/);
  click('Sync or check CRM lead');
  expect(await screen.findByText('CRM lead linked · cedar-lead')).toBeInTheDocument();
  const workspace = screen.getByRole('heading', { name: 'Owner workspace' }).closest('section')!;
  fireEvent.click(within(workspace).getByRole('button', { name: 'Sign out' }));
  await waitFor(() => expect(screen.queryByRole('heading', { name: 'Owner workspace' })).toBeNull());
  expect(screen.getByRole('heading', { name: 'Owner sign-in' })).toBeInTheDocument();
  expect(fetch.mock.calls.every(([url]) => String(url).startsWith('/api/saas-pilot/'))).toBe(true);
});
