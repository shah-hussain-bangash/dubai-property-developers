// @vitest-environment node
import { randomBytes, scryptSync } from 'node:crypto';
import { mkdtemp, open, readdir, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, it, vi } from 'vitest';
import { GET, PATCH, POST } from '@/app/api/saas-pilot/[...operation]/route';
import { SESSION_COOKIE } from '@/lib/portalAuth';
import { MEMBER_COOKIE } from '@/lib/portalMembers';

function brand(id: string) {
  const password = randomBytes(18).toString('hex');
  const salt = randomBytes(16);
  const key = scryptSync(password, salt, 64, { N: 32768, r: 8, p: 3, maxmem: 64 * 1024 * 1024 });
  return {
    password,
    config: { id, origin: `https://${id}.example`, adminEmail: `owner@${id}.example`,
      adminPasswordHash: ['scrypt', 32768, 8, 3, salt.toString('hex'), key.toString('hex')].join('$'),
      playbook: [{ title: id + ' handbook', text: 'Only for this fictional team.' }] },
  };
}

type Method = 'GET' | 'POST' | 'PATCH';

function api(origin: string, method: Method, operation: string, options: {
  body?: object; cookie?: string; headers?: Record<string, string>;
} = {}) {
  const headers = new Headers(options.headers);
  if (method !== 'GET' && !headers.has('origin')) headers.set('origin', origin);
  if (options.cookie) headers.set('cookie', options.cookie);
  if (options.body) headers.set('content-type', 'application/json');
  return { GET, POST, PATCH }[method](new Request(`${origin}/api/saas-pilot/${operation}`, {
    method, headers, body: options.body ? JSON.stringify(options.body) : undefined,
  }), { params: Promise.resolve({ operation: operation.split('/') }) });
}

async function data(response: Response, status = 200) {
  const body = await response.json();
  expect(response.status, JSON.stringify(body)).toBe(status);
  expect(response.headers.get('cache-control')).toContain('no-store');
  return body;
}

function cookie(response: Response, name: string) {
  const header = response.headers.getSetCookie().find(value => value.startsWith(name + '='));
  expect(header).toContain('HttpOnly');
  expect(header).toContain('Secure');
  expect(header).toContain('Path=/api/saas-pilot');
  expect(header).not.toContain('Domain=');
  return header!.split(';')[0];
}

async function supportsDirectorySync(directory: string) {
  let handle;
  try {
    handle = await open(directory, 'r');
    await handle.sync();
    return true;
  } catch {
    return false;
  } finally {
    if (handle) await handle.close();
  }
}

it('scopes two simultaneous brand journeys and denies access outside the selected workspace', async () => {
  const root = await mkdtemp(join(tmpdir(), 'dpd-shared-pilot-'));
  try {
    const cedar = brand('cedar');
    const pearl = brand('pearl');
    vi.stubEnv('DUBAI_PORTAL_DATA_DIR', root);
    vi.stubEnv('DUBAI_PORTAL_SAAS_PILOT', JSON.stringify([cedar.config, pearl.config]));
    const revision = 'a'.repeat(40);
    vi.stubEnv('DUBAI_PILOT_REVISION', revision);
    for (const { config } of [cedar, pearl]) {
      expect(await data(await api(config.origin, 'GET', 'ready'))).toEqual({
        ready: true, revision, workspace: config.id,
      });
    }
    expect(await readdir(root)).toEqual([]);
    vi.stubEnv('DUBAI_PORTAL_DATA_DIR', join(root, 'missing-volume'));
    expect(await data(await api(cedar.config.origin, 'GET', 'ready'), 503)).toEqual({ ready: false });
    vi.stubEnv('DUBAI_PORTAL_DATA_DIR', root);

    const agentEmail = 'agent@example.com';

    const [a, b] = await Promise.all([cedar, pearl].map(async ({ config, password }) => {
      const { id, origin, adminEmail } = config;
      const signup = await api(origin, 'POST', 'signup', { body: {
        name: `${id} Agent`, email: agentEmail, password, company: 'Example Realty',
        role: 'agent', interest: '', consent: true,
      } });
      await data(signup, 201);
      const agent = cookie(signup, MEMBER_COOKIE);
      const login = await api(origin, 'POST', 'login', { body: { email: adminEmail, password, portal: 'admin' } });
      await data(login);
      const owner = cookie(login, SESSION_COOKIE);
      const { members } = await data(await api(origin, 'GET', 'agents/admin', { cookie: owner }));
      expect(members.map((member: {name: string}) => member.name)).toEqual([`${id} Agent`]);
      const [{ id: memberId }] = members;
      await data(await api(origin, 'GET', 'playbook', { cookie: agent }), 403);
      await data(await api(origin, 'PATCH', `agents/${memberId}`, { cookie: owner, body: { status: 'approved' } }));
      const playbook = await data(await api(origin, 'GET', 'playbook', { cookie: agent }));
      expect(playbook.entries.map((entry: { title: string }) => entry.title)).toEqual([id + ' handbook']);
      await data(await api(origin, 'GET', 'enquiries/export', { cookie: agent }), 403);
      const { ticket } = await data(await api(origin, 'GET', 'intake'));
      const name = `${id} Example`;
      const email = 'synthetic@example.com';
      const receipt = await data(await api(origin, 'POST', 'intake', { body: {
        ticket, consent: true, website: '', name, email, phone: '', interest: 'Fictional apartment',
        message: 'Synthetic enquiry.', purpose: 'Sale', budgetMax: 900000, preference: 'Email', page: 'home',
      } }), 201);
      const { enquiries } = await data(await api(origin, 'GET', 'enquiries', { cookie: owner }));
      expect(enquiries).toHaveLength(1);
      const download = await api(origin, 'GET', 'enquiries/export', { cookie: owner });
      expect(download.headers.get('content-disposition')).toBe('attachment; filename="pilot-enquiries.json"');
      expect((await data(download)).enquiries).toEqual(enquiries);
      const [enquiry] = enquiries;
      expect(enquiry).toMatchObject({ name, reference: receipt.reference, permission: 'enquiry' });
      const { enquiry: assigned } = await data(await api(origin, 'PATCH', `enquiries/${enquiry.id}`, {
        cookie: owner, body: { version: enquiry.version, enquiry: { assignedTo: memberId, status: 'Assigned', notes: '' } },
      }));
      const client = { name, email, phone: '', purpose: 'Sale', budgetMin: 0, budgetMax: 900000,
        community: 'Dubai Marina', type: 'Apartment', minBeds: 2, stage: 'New', notes: 'Synthetic rehearsal.' };
      const converted = await data(await api(origin, 'POST', `enquiries/${enquiry.id}/convert`, {
        cookie: agent, body: { version: assigned.version, client },
      }));
      const workspace = await data(await api(origin, 'GET', 'workspace', { cookie: agent }));
      expect(workspace.clients.map((record: {id: string}) => record.id)).toEqual([converted.client.id]);
      return { brandId: id, origin, owner, agent, enquiryId: enquiry.id, memberId, client, version: assigned.version };
    }));

    const denied = await Promise.all([
      api(b.origin, 'GET', 'enquiries', { cookie: a.owner }),
      api(b.origin, 'GET', 'enquiries/export', { cookie: a.owner }),
      api(a.origin, 'GET', 'playbook', { cookie: b.agent }),
      api(a.origin, 'GET', 'workspace', { cookie: b.agent }),
      api(b.origin, 'POST', 'login', { body: {
        email: cedar.config.adminEmail, password: cedar.password, portal: 'admin',
      } }),
      api(b.origin, 'PATCH', `enquiries/${a.enquiryId}`, { cookie: b.owner,
        body: { version: a.version, enquiry: { status: 'Assigned', assignedTo: b.memberId, notes: '' } } }),
      api(a.origin, 'POST', `enquiries/${b.enquiryId}/convert`, { cookie: a.agent,
        body: { version: b.version, client: b.client } }),
      api(b.origin, 'PATCH', `agents/${a.memberId}`, { cookie: b.owner,
        body: { status: 'approved' } }),
      api(b.origin, 'POST', 'logout', { cookie: b.owner, headers: { origin: a.origin } }),
      api('https://unlisted.example', 'GET', 'intake', { headers: { 'x-forwarded-host': 'pearl.example' } }),
    ]);
    expect(denied.map(result => result.status)).toEqual([401, 401, 401, 401, 401, 404, 404, 404, 403, 404]);
    vi.stubEnv('DUBAI_PORTAL_SAAS_CRM', JSON.stringify({
      cedar: { origin: 'https://cedar-crm.example', apiKey: 'fictional-cedar-key' },
      pearl: { origin: 'https://pearl-crm.example', apiKey: 'fictional-pearl-key' },
    }));
    const records = new Map<string, { id: string; cPilotEnquiryKey: string }>();
    const creates: string[] = [];
    let delayCedarVisibility = false;
    let returnDuplicate = false;
    const provider = vi.fn(async (input: string, options: RequestInit) => {
      const url = new URL(input);
      const brandId = url.hostname.split('-')[0];
      expect(url.pathname).toBe('/api/v1/Lead');
      expect(new Headers(options.headers).get('x-api-key')).toBe(`fictional-${brandId}-key`);
      expect(options.redirect).toBe('error');
      if (options.method === 'POST') {
        const payload = JSON.parse(String(options.body));
        expect(payload).toEqual({
          lastName: `${brandId} Example`, emailAddress: 'synthetic@example.com',
          cPilotEnquiryKey: expect.stringMatching(new RegExp(`^dpd-${brandId}-[a-f0-9]{32}$`)),
        });
        const row = { id: brandId + '-lead', cPilotEnquiryKey: payload.cPilotEnquiryKey };
        creates.push(brandId);
        records.set(url.origin, row);
        if (brandId === 'cedar') {
          delayCedarVisibility = true;
          throw Error('Fictional response lost after commit');
        }
        return Response.json(row, { status: 201 });
      }
      expect(url.searchParams.get('where[0][attribute]')).toBe('cPilotEnquiryKey');
      const row = records.get(url.origin);
      if (brandId === 'cedar' && delayCedarVisibility) {
        delayCedarVisibility = false;
        return Response.json({ total: 0, list: [] });
      }
      const list = row && row.cPilotEnquiryKey === url.searchParams.get('where[0][value]') ? [row] : [];
      if (row && returnDuplicate) list.push({ ...row, id: 'duplicate' });
      return Response.json({ total: list.length, list });
    });
    vi.stubGlobal('fetch', provider);
    const sync = (journey: typeof a, credentials = journey.owner, enquiryId = journey.enquiryId) =>
      api(journey.origin, 'POST', `enquiries/${enquiryId}/crm`, { cookie: credentials });
    await data(await sync(a, a.agent), 403);
    await data(await sync(b, b.owner, a.enquiryId), 404);
    expect(provider).not.toHaveBeenCalled();
    if (await supportsDirectorySync(join(root, 'saas-pilot', 'cedar'))) {
      expect((await data(await sync(a), 409)).error).toContain('pending');
      expect((await data(await sync(a))).crmLeadId).toBe('cedar-lead');
      const simultaneous = await Promise.all([sync(b), sync(b)]);
      expect(simultaneous.some(response => response.status === 200)).toBe(true);
      expect(simultaneous.every(response => [200, 409].includes(response.status))).toBe(true);
      expect((await data(await sync(b))).crmLeadId).toBe('pearl-lead');
      expect(creates.sort()).toEqual(['cedar', 'pearl']);
      expect(await readdir(join(root, 'saas-pilot', 'cedar', 'crm-attempts'))).toEqual([a.enquiryId]);
      returnDuplicate = true;
      expect((await data(await sync(a), 409)).error).toContain('Multiple CRM leads');
      expect(creates).toHaveLength(2);
    } else {
      for (const journey of [a, b]) {
        expect((await data(await sync(journey), 503)).error).toContain('storage that supports durable directory writes');
        expect(await readdir(join(root, 'saas-pilot', journey.brandId, 'crm-attempts'))).toEqual([]);
      }
      expect(creates).toEqual([]);
      expect(records.size).toBe(0);
      expect(provider.mock.calls.every(([, options]) => options.method === 'GET')).toBe(true);
    }
    const view = (journey: typeof a, actor: string, body?: object, id = journey.enquiryId) =>
      api(journey.origin, body ? 'POST' : 'GET', `enquiries/${id}/viewings`, { cookie: actor, body });
    const start = new Date(Date.now() + 28 * 3600_000).toISOString().slice(0, 16);
    const proposal = { action: 'propose', start, location: 'Fictional Dubai Marina lobby' };
    await data(await view(a, a.agent, { ...proposal, start: '2099-02-30T15:00' }), 400);
    await data(await view(a, a.owner, proposal), 403);
    await data(await view(b, b.owner, undefined, a.enquiryId), 404);
    const bookings = await Promise.all([a, b].map(async journey => {
      const result = await data(await view(journey, journey.agent, proposal));
      const [booking] = result.viewings;
      expect(booking).toMatchObject({ enquiryId: journey.enquiryId, agentId: journey.memberId,
        startsAt: Date.parse(start + ':00+04:00'), status: 'proposed' });
      expect((await data(await view(journey, journey.agent, proposal))).viewings).toEqual([booking]);
      const confirmation = { action: 'confirm', bookingId: booking.id };
      await data(await view(journey, journey.agent, confirmation), 403);
      const [first, replay] = await Promise.all([1, 2].map(async () =>
        data(await view(journey, journey.owner, confirmation))));
      expect(first.viewings).toHaveLength(1);
      expect(first.viewings[0]).toMatchObject({ id: booking.id, status: 'confirmed', confirmedAt: expect.any(Number) });
      expect(replay.viewings).toEqual(first.viewings);
      return first.viewings[0];
    }));
    expect(bookings[0].id).not.toBe(bookings[1].id);
    await data(await view(b, b.owner, { action: 'confirm', bookingId: bookings[0].id }), 404);
    await data(await view(b, b.owner, { action: 'cancel', bookingId: bookings[1].id }));
    const { viewings: [replacement, cancelled] } = await data(await view(b, b.agent, proposal));
    expect(replacement.id).not.toBe(bookings[1].id);
    expect(cancelled).toMatchObject({ id: bookings[1].id, status: 'cancelled', confirmedAt: bookings[1].confirmedAt });

    const { ticket: overlappingTicket } = await data(await api(a.origin, 'GET', 'intake'));
    const overlap = await data(await api(a.origin, 'POST', 'intake', { body: {
      ticket: overlappingTicket, consent: true, website: '', name: 'Second Cedar Buyer',
      email: 'second@example.com', phone: '', interest: 'Fictional apartment', message: 'Synthetic enquiry.',
      purpose: 'Sale', budgetMax: 900000, preference: 'Email', page: 'home',
    } }), 201);
    const getEnquiries = async () => (await data(await api(a.origin, 'GET', 'enquiries', { cookie: a.owner }))).enquiries;
    const second = (await getEnquiries()).find((row: { reference: string }) => row.reference === overlap.reference);
    await data(await api(a.origin, 'PATCH', `enquiries/${second.id}`, {
      cookie: a.owner, body: { version: second.version, enquiry: { assignedTo: a.memberId, status: 'Assigned', notes: '' } },
    }));
    const { viewings: [secondBooking] } = await data(await view(a, a.agent, proposal, second.id));
    expect((await data(await view(a, a.owner, { action: 'confirm', bookingId: secondBooking.id }, second.id), 409)).error)
      .toContain('already has a confirmed viewing');
    const followUp = (journey: typeof a, actor: string, body?: object, id = journey.enquiryId) =>
      api(journey.origin, body ? 'POST' : 'GET', `enquiries/${id}/follow-up`, { cookie: actor, body });
    const message = 'Thank you for your enquiry. Would you like details about the apartment?';
    const submitted = await Promise.all([a, b].map(async journey => {
      const draft = await data(await followUp(journey, journey.agent, { action: 'draft', version: 0, message }));
      expect(draft.followUp).toMatchObject({ message, version: 1, status: 'pending', receipt: null });
      await data(await followUp(journey, journey.agent, { action: 'approve', version: 1 }), 403);
      await data(await followUp(journey, journey.owner, { action: 'capture', version: 1 }), 409);
      const approval = await data(await followUp(journey, journey.owner, { action: 'approve', version: 1 }));
      expect(approval.followUp).toMatchObject({ status: 'approved', version: 2 });
      return approval.followUp;
    }));
    await data(await followUp(b, b.owner, undefined, a.enquiryId), 404);
    await data(await followUp(b, a.owner), 401);
    await data(await followUp(b, b.owner, { action: 'opt-out' }));
    await data(await view(b, b.owner, { action: 'confirm', bookingId: replacement.id }), 409);
    const blocked = await data(await followUp(b, b.owner, { action: 'capture', version: submitted[1].version }), 409);
    expect(blocked.error).toContain('current permission');
    expect((await data(await followUp(b, b.owner))).followUp.receipt).toBeNull();

    const replays = await Promise.all([1, 2].map(async () =>
      data(await followUp(a, a.owner, { action: 'capture', version: submitted[0].version }))));
    expect(replays[0].followUp).toMatchObject({ status: 'captured', version: 3, receipt: expect.stringMatching(/^[a-f0-9]{32}$/) });
    expect(replays[1].followUp).toEqual(replays[0].followUp);
    expect((await data(await followUp(a, a.agent))).followUp).toEqual(replays[0].followUp);
    const current = (await getEnquiries()).find((row: { id: string }) => row.id === a.enquiryId);
    await data(await api(a.origin, 'PATCH', `enquiries/${a.enquiryId}`, { cookie: a.owner,
      body: { version: current.version, enquiry: { assignedTo: a.memberId, status: 'Closed', notes: '' } },
    }));
    provider.mockClear();
    expect((await data(await sync(a), 409)).error).toContain('assigned website enquiry');
    expect(provider).not.toHaveBeenCalled();
    const logout = await api(b.origin, 'POST', 'logout', { cookie: b.owner });
    await data(logout);
    expect(cookie(logout, SESSION_COOKIE)).toBe(SESSION_COOKIE + '=');
    await data(await api(b.origin, 'GET', 'enquiries', { cookie: b.owner }), 401);
    await data(await api(a.origin, 'GET', 'enquiries', { cookie: a.owner }));
    expect((await readdir(root)).sort()).toEqual(['saas-pilot']);
    expect((await readdir(join(root, 'saas-pilot'))).sort()).toEqual(['cedar', 'pearl']);
  } finally {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    await rm(root, { recursive: true, force: true });
  }
}, 20000);

it('fails closed with the pilot disabled or ambiguous organization IDs', async () => {
  const root = await mkdtemp(join(tmpdir(), 'dpd-unconfigured-pilot-'));
  try {
    const cedar = brand('cedar');
    const pearl = brand('pearl');
    vi.stubEnv('DUBAI_PORTAL_DATA_DIR', root);
    vi.stubEnv('DUBAI_PORTAL_SAAS_PILOT', '');
    await data(await api(cedar.config.origin, 'GET', 'ready'), 404);
    await data(await api(cedar.config.origin, 'GET', 'intake'), 404);
    vi.stubEnv('DUBAI_PORTAL_SAAS_PILOT', JSON.stringify([cedar.config, { ...pearl.config, id: 'cedar' }]));
    await data(await api(cedar.config.origin, 'GET', 'intake'), 404);
    expect(await readdir(root)).toEqual([]);
  } finally {
    vi.unstubAllEnvs();
    await rm(root, { recursive: true, force: true });
  }
});
