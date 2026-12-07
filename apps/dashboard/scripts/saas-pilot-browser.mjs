import { startLocalPilotIngress } from './saas-pilot-local-ingress.mjs';
import { checkStaging } from './saas-pilot-preflight.mjs';
import { migratePilot } from './saas-pilot-migrate.mjs';
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { randomBytes, scryptSync } from 'node:crypto';
import { cp, mkdir, mkdtemp, readFile, rm } from 'node:fs/promises';
import { request } from 'node:http';
import { createServer } from 'node:https';
import { createServer as reservePort } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';

const root = await mkdtemp(join(tmpdir(), 'saas-pilot-browser-'));
const brands = ['cedar', 'pearl'];
const fixtureRevision = 'a'.repeat(40);
const workspaces = new Map();
const crmProviders = new Map();
let app;
let ingress;
let caddy;
let browser;

function listen(server) {
  return new Promise((resolve, reject) => {
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => resolve(server.address().port));
  });
}

async function fixtureCrm(brand, tls) {
  const apiKey = randomBytes(18).toString('hex');
  const records = new Map();
  let creates = 0;
  let lookups = 0;
  let hideNextLookup = false;
  function respond(response, status, value) {
    response.writeHead(status, { 'Content-Type': 'application/json' }).end(JSON.stringify(value));
  }
  async function handle(request, response) {
    const url = new URL(request.url, 'https://127.0.0.1');
    if (url.pathname !== '/api/v1/Lead' || request.headers['x-api-key'] !== apiKey) {
      return respond(response, 404, {});
    }
    if (request.method === 'GET') {
      lookups++;
      const key = url.searchParams.get('where[0][value]');
      const matching = records.get(key);
      const list = matching && !hideNextLookup ? [matching] : [];
      hideNextLookup = false;
      return respond(response, 200, { list, total: list.length });
    }
    if (request.method !== 'POST') return respond(response, 405, {});
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    const payload = JSON.parse(Buffer.concat(chunks));
    const key = payload.cPilotEnquiryKey;
    creates++;
    if (typeof key !== 'string' || !key.startsWith(`dpd-${brand}-`)) return respond(response, 400, {});
    if (records.has(key)) return respond(response, 409, {});
    const row = { id: brand + '-sandbox-lead', cPilotEnquiryKey: key };
    records.set(key, row);
    if (brand === 'cedar') {
      hideNextLookup = true;
      response.destroy();
      return;
    }
    respond(response, 201, row);
  }
  const server = createServer(tls, (request, response) => {
    void handle(request, response).catch(() => respond(response, 400, {}));
  });
  const port = await listen(server);
  return { server, config: { origin: `https://127.0.0.1:${port}`, apiKey },
    records, get creates() { return creates; }, get lookups() { return lookups; } };
}

async function stopApp() {
  if (app && app.exitCode === null && app.signalCode === null) {
    const exited = new Promise(resolve => app.once('exit', resolve));
    app.kill();
    await exited;
  }
}

async function startApp(port, config, dataPath) {
  await stopApp();
  app = spawn(process.execPath, ['.next/standalone/server.js'], {
    env: { ...process.env, PORT: String(port), HOSTNAME: '127.0.0.1',
      DUBAI_PORTAL_SAAS_PILOT: JSON.stringify(config), DUBAI_PORTAL_DATA_DIR: dataPath,
      DUBAI_PORTAL_SAAS_CRM: JSON.stringify(Object.fromEntries(
        config.map(({ id }) => [id, crmProviders.get(id).config]))),
      NODE_EXTRA_CA_CERTS: join(root, 'loopback.pem'), DUBAI_PILOT_REVISION: fixtureRevision },
    stdio: 'inherit',
  });
  for (let attempt = 0; attempt < 40; attempt++) {
    if (app.exitCode !== null || app.signalCode) throw Error('Local dashboard exited.');
    try {
      await fetch(`http://127.0.0.1:${port}/health`);
      return;
    } catch {
      await wait(250);
    }
  }
  throw Error('Local dashboard did not start.');
}

async function registerAgent(page, name, email, password) {
  await page.getByRole('button', { name: 'Register as agent' }).click();
  await page.getByLabel('Full name').fill(name);
  await page.getByLabel('Email address').fill(email);
  await page.getByLabel('Create password').fill(password);
  await page.getByLabel('Confirm password').fill(password);
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: /create member account/i }).click();
  await page.getByRole('button', { name: 'Request agent access' }).click();
  await page.getByText('Waiting for owner approval.').waitFor();
}

async function agentSignIn(page, email, password) {
  await page.getByRole('button', { name: 'Agent sign-in' }).click();
  await page.getByLabel('Email address').fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: /sign in to agent portal/i }).click();
}

async function browserApi(page, path, method = 'GET', body) {
  return page.evaluate(async ({ path, method, body }) => {
    const response = await fetch('/api/saas-pilot/' + path, {
      method, cache: 'no-store',
      ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
    });
    return { status: response.status, cache: response.headers.get('cache-control'), data: await response.json() };
  }, { path, method, body });
}

function verifyDenial(result, status, protectedValues) {
  assert.equal(result.status, status);
  assert.match(result.cache ?? '', /no-store/);
  const body = JSON.stringify(result.data);
  for (const value of protectedValues) assert(!body.includes(value), 'A denial included a protected record value.');
}

async function verifyBrandBoundary(context, brand, otherBrandRecord) {
  const page = await context.newPage();
  await page.goto(brand.config.origin + '/saas-pilot');
  const session = otherBrandRecord.ownerSession;
  await context.addCookies([{ name: session.name, value: session.value,
    domain: new URL(brand.config.origin).hostname, path: session.path, secure: true, httpOnly: true }]);
  assert((await context.cookies(brand.config.origin + '/api/saas-pilot/enquiries'))
    .some(cookie => cookie.name === session.name && cookie.value === session.value));
  verifyDenial(await browserApi(page, 'enquiries'), 401, [otherBrandRecord.name, otherBrandRecord.id]);
  await context.clearCookies();

  await ownerSignIn(page, brand);
  const protectedValues = [otherBrandRecord.name, otherBrandRecord.id, otherBrandRecord.bookingReference];
  const recordPath = 'enquiries/' + otherBrandRecord.id;
  verifyDenial(await browserApi(page, recordPath + '/follow-up'), 404, protectedValues);
  verifyDenial(await browserApi(page, recordPath + '/viewings'), 404, protectedValues);
  const provider = crmProviders.get(brand.config.id);
  const previous = [provider.lookups, provider.creates];
  verifyDenial(await browserApi(page, recordPath + '/crm', 'POST'), 404, protectedValues);
  assert.deepEqual([provider.lookups, provider.creates], previous);
}

async function verifyUnassignedAgent(context, brand, record) {
  const page = await context.newPage();
  const name = brand.label + ' Unassigned Agent';
  const email = 'unassigned@example.com';
  const password = randomBytes(18).toString('hex');
  await page.goto(brand.config.origin + '/saas-pilot');
  await registerAgent(page, name, email, password);
  const pending = await browserApi(page, 'workspace');
  assert.equal(pending.status, 200);
  assert.equal(pending.data.access, 'pending');
  assert.deepEqual(pending.data.enquiries, []);
  assert.deepEqual(pending.data.clients, []);
  await page.getByRole('button', { name: 'Sign out' }).click();

  await ownerSignIn(page, brand);
  await page.getByRole('button', { name: 'Approve ' + name }).click();
  await page.getByText(name + ' · approved').waitFor();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await agentSignIn(page, email, password);
  await page.getByRole('heading', { name: 'Assigned to you · 0' }).waitFor();
  await page.getByText('No client briefs yet.').waitFor();

  const allowed = await browserApi(page, 'playbook');
  assert.equal(allowed.status, 200);
  assert.deepEqual(allowed.data.entries.map(entry => entry.title), [brand.label + ' playbook']);
  const protectedValues = [record.name, record.id, record.bookingReference];
  const path = 'enquiries/' + record.id;
  verifyDenial(await browserApi(page, path + '/follow-up'), 404, protectedValues);
  verifyDenial(await browserApi(page, path + '/viewings'), 404, protectedValues);
  verifyDenial(await browserApi(page, path + '/follow-up', 'POST',
    { action: 'draft', version: 0, message: 'Synthetic access check.' }), 404, protectedValues);
  verifyDenial(await browserApi(page, path + '/viewings', 'POST',
    { action: 'propose', start: '2090-03-02T14:00', location: 'Synthetic access check' }), 404, protectedValues);
  verifyDenial(await browserApi(page, path + '/crm', 'POST'), 403, protectedValues);
  verifyDenial(await browserApi(page, 'enquiries/export'), 403, protectedValues);
}

async function brandJourney(context, brand) {
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  page.on('pageerror', error => console.error('Pilot browser error:', error.message));
  const portal = brand.config.origin + '/saas-pilot';
  const buyer = `${brand.label} Buyer`;
  const agent = `${brand.label} Agent`;
  const agentEmail = 'agent@example.com';
  const agentPassword = randomBytes(18).toString('hex');
  await page.goto(portal);
  await page.getByRole('heading', { name: `${brand.label} workspace` }).waitFor();
  await page.getByLabel('Full name').fill(buyer);
  await page.getByLabel('Email address').fill('buyer@example.com');
  await page.getByLabel(/maximum budget/i).fill('900000');
  await page.getByLabel(/community, project/i).fill('Dubai Marina');
  await page.getByLabel('Your enquiry').fill('A fictional two-bedroom property enquiry.');
  await page.getByRole('checkbox').check();
  const intake = page.waitForResponse(res => res.url().endsWith('/api/saas-pilot/intake') &&
    res.request().method() === 'POST');
  await page.getByRole('button', { name: /submit property enquiry/i }).click();
  const submitted = await intake;
  assert.equal(submitted.status(), 201, JSON.stringify({ body: await submitted.text(), origin: submitted.request().headers().origin, url: submitted.url() }));
  await page.getByText('Your enquiry has a place to begin.').waitFor();

  await registerAgent(page, agent, agentEmail, agentPassword);
  await page.getByRole('button', { name: 'Sign out' }).click();
  await ownerSignIn(page, brand);
  await page.getByRole('button', { name: `Approve ${agent}` }).click();
  await page.getByText(`${agent} · approved`).waitFor();
  assert.equal(await page.getByText(/· approved$/).count(), 1);
  await page.getByRole('button', { name: new RegExp(buyer) }).click();
  await page.getByLabel('Assign approved agent').selectOption({ label: agent });
  await page.getByRole('button', { name: 'Save enquiry' }).click();
  await page.getByRole('button', { name: new RegExp(buyer + '.*Assigned') }).waitFor();
  const record = await readExport(page, brand);
  const crmSync = page.getByRole('button', { name: 'Sync or check CRM lead' });
  await crmSync.click();
  if (brand.config.id === 'cedar') {
    await page.getByText(/CRM create outcome is pending/).waitFor();
    await crmSync.click();
  }
  const crmLead = 'CRM lead linked · ' + brand.config.id + '-sandbox-lead';
  await page.getByText(crmLead, { exact: true }).waitFor();
  const provider = crmProviders.get(brand.config.id);
  assert.equal(provider.creates, 1);
  assert.deepEqual([...provider.records.keys()], [`dpd-${brand.config.id}-${record.id}`]);
  await page.getByRole('button', { name: 'Sign out' }).click();

  await agentSignIn(page, agentEmail, agentPassword);
  await page.getByRole('button', { name: new RegExp(buyer) }).click();
  await page.getByRole('button', { name: 'Create client brief' }).click();
  await page.getByRole('button', { name: 'Confirm client brief' }).click();
  await page.getByText(`${buyer} · New`).waitFor();
  await page.getByRole('button', { name: 'Open staff playbook' }).click();
  await page.getByRole('heading', { name: `${brand.label} playbook` }).waitFor();
  assert.equal(await page.getByRole('heading', { name: /^(Cedar|Pearl) playbook$/ }).count(), 1);
  const agentExportStatus = await page.evaluate(async () => (await fetch('/api/saas-pilot/enquiries/export')).status);
  assert.equal(agentExportStatus, 403);
  assert.equal(await page.getByRole('link', { name: /download enquiries/i }).count(), 0);
  const staffCookies = await context.cookies(brand.config.origin + '/api/saas-pilot/workspace');
  assert(staffCookies.some(cookie => cookie.secure && cookie.httpOnly && cookie.path === '/api/saas-pilot'));
  await page.getByLabel('Follow-up message').fill('Thank you for the enquiry. Would you like more property details?');
  await page.getByRole('button', { name: 'Submit for review' }).click();
  await page.getByText('Review status: pending').waitFor();
  const viewingTime = new Date(Date.now() + 28 * 3600_000).toISOString().slice(0, 16);
  await page.getByLabel('Viewing time (Dubai)').fill(viewingTime);
  await page.getByLabel('Viewing location').fill('Fictional Dubai Marina lobby');
  await page.getByRole('button', { name: 'Propose viewing' }).click();
  await page.getByText(/Viewing proposed/).waitFor();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await ownerSignIn(page, brand);
  await page.getByRole('button', { name: new RegExp(buyer) }).click();
  await page.getByRole('button', { name: 'Approve draft' }).click();
  await page.getByRole('button', { name: 'Capture approved follow-up' }).click();
  const followUpReceipt = await page.getByText(/^Local receipt [a-f0-9]{32}$/).textContent();
  await page.getByRole('button', { name: 'Confirm pilot viewing' }).click();
  await page.getByText(/Viewing confirmed/).waitFor();
  const bookingReference = await page.getByText(/^DPD-V-[a-f0-9]{32}$/).textContent();
  console.log(`${brand.label}: browser enquiry, assignment, client brief, playbook, export, follow-up and viewing passed.`);
  const ownerSession = (await context.cookies(brand.config.origin + '/api/saas-pilot/enquiries'))
    .find(cookie => cookie.name === 'dubai_portal_session');
  assert(ownerSession);
  return { ...record, bookingReference, followUpReceipt, ownerSession, crmLead };
}

async function ownerSignIn(page, brand) {
  await page.getByRole('button', { name: 'Owner sign-in' }).click();
  await page.getByLabel('Email address').fill(brand.config.adminEmail);
  await page.getByLabel('Password', { exact: true }).fill(brand.password);
  await page.getByRole('button', { name: /sign in as admin/i }).click();
  await page.getByRole('heading', { name: 'Agent approvals' }).waitFor();
}

async function readExport(page, brand) {
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Download enquiries (JSON)' }).click();
  const download = await downloadPromise;
  assert.equal(download.suggestedFilename(), 'pilot-enquiries.json');
  const { enquiries } = JSON.parse(await readFile(await download.path(), 'utf8'));
  assert.equal(enquiries.length, 1);
  const [record] = enquiries;
  assert.equal(record.name, brand.label + ' Buyer');
  assert.equal(record.permission, 'enquiry');
  assert.equal(record.source, 'website');
  assert.match(record.assignedTo, /^[a-f0-9]{32}$/);
  return record;
}

try {
  const { chromium } = await import(process.env.PILOT_PLAYWRIGHT_MODULE || 'playwright');
  let launch = {};
  if (process.env.PILOT_CHROMIUM_MODULE) {
    const { default: chromiumBundle } = await import(process.env.PILOT_CHROMIUM_MODULE);
    launch = { executablePath: await chromiumBundle.executablePath() };
  }
  const portReservation = reservePort();
  const appPort = await listen(portReservation);
  await new Promise(resolve => portReservation.close(resolve));
  const key = join(root, 'loopback.key');
  const cert = join(root, 'loopback.pem');
  execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
    '-subj', '/CN=cedar.localhost', '-addext', 'subjectAltName=DNS:cedar.localhost,DNS:pearl.localhost,IP:127.0.0.1',
    '-keyout', key, '-out', cert], { stdio: 'ignore' });
  const tls = { key: await readFile(key), cert: await readFile(cert) };
  for (const id of brands) crmProviders.set(id, await fixtureCrm(id, tls));
  let ingressPort;
  if (process.env.PILOT_CADDY_BINARY) {
    caddy = await startLocalPilotIngress({ binary: process.env.PILOT_CADDY_BINARY, root, key, cert, appPort, brands });
    ingressPort = caddy.port;
  } else {
    ingress = createServer(tls, (incoming, response) => {
      if (!workspaces.has(incoming.headers.host)) {
        response.writeHead(421).end();
        return;
      }
      const upstream = request({ host: '127.0.0.1', port: appPort, path: incoming.url,
        method: incoming.method, headers: { ...incoming.headers,
          'x-forwarded-proto': 'https', 'x-forwarded-host': incoming.headers.host,
        } }, result => {
        response.writeHead(result.statusCode, result.headers);
        result.pipe(response);
      });
      upstream.on('error', () => response.writeHead(502).end());
      incoming.pipe(upstream);
    });
    ingressPort = await listen(ingress);
  }
  const definitions = brands.map(id => {
    const origin = `https://${id}.localhost:${ingressPort}`;
    const label = id[0].toUpperCase() + id.slice(1);
    const password = randomBytes(18).toString('hex');
    const salt = randomBytes(16);
    const hash = scryptSync(password, salt, 64, { N: 32768, r: 8, p: 3, maxmem: 64 * 1024 * 1024 });
    const adminPasswordHash = ['scrypt', '32768', '8', '3', salt.toString('hex'), hash.toString('hex')].join('$');
    const config = { id, origin, adminEmail: `owner@${id}.example`, adminPasswordHash,
      playbook: [{ title: label + ' playbook', text: 'Review contact permission before follow-up.' }] };
    workspaces.set(new URL(origin).host, id);
    return { config, label, password };
  });
  const source = join(root, 'source');
  const restored = join(root, 'restored');
  await mkdir(source, { mode: 0o700 });
  const config = definitions.map(brand => brand.config);
  // Next's standalone output omits static assets by design.
  await mkdir('.next/standalone/.next', { recursive: true });
  await cp('.next/static', '.next/standalone/.next/static', { recursive: true });
  await startApp(appPort, config, source);
  if (caddy) {
    const results = await checkStaging({ revision: fixtureRevision,
      brands: config.map(({ id, origin }) => ({ id, origin })) }, caddy.fetchLocal);
    assert.deepEqual(results.map(row => row.id), brands);
    console.log('HTTPS preflight passed through local Caddy for both brands.');
  }
  browser = await chromium.launch({ ...launch, headless: true });
  const records = [];
  // Test-only certificate on loopback. Each brand gets a fresh browser context.
  for (const brand of definitions) {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, acceptDownloads: true });
    try { records.push(await brandJourney(context, brand)); }
    finally { await context.close(); }
  }

  for (const [index, brand] of definitions.entries()) {
    const context = await browser.newContext({ ignoreHTTPSErrors: true });
    try { await verifyBrandBoundary(context, brand, records[1 - index]); }
    finally { await context.close(); }
  }

  // Import each stopped brand store into a fresh shared pilot root.
  await stopApp();
  const migrated = await migratePilot(restored, brands.map(id => ({ id, source: join(source, 'saas-pilot', id) })));
  assert.deepEqual(migrated.map(({ enquiries, assigned, viewings, crmAttempts }) => [enquiries, assigned, viewings, crmAttempts]),
    [[1, 1, 1, 1], [1, 1, 1, 1]]);
  await startApp(appPort, config, restored);
  for (const [index, brand] of definitions.entries()) {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, acceptDownloads: true });
    try {
      const page = await context.newPage();
      await page.goto(brand.config.origin + '/saas-pilot');
      await context.addCookies([records[index].ownerSession]);
      assert.equal(await page.evaluate(async () => (await fetch('/api/saas-pilot/enquiries')).status), 401);
      await ownerSignIn(page, brand);
      const restoredLead = await readExport(page, brand);
      for (const field of ['id', 'reference', 'permission', 'assignedTo']) {
        assert.equal(restoredLead[field], records[index][field]);
      }
      assert.match(restoredLead.clientId, /^[a-f0-9]{32}$/);
      await page.getByRole('button', { name: new RegExp(brand.label + ' Buyer') }).click();
      await page.getByText(records[index].bookingReference, { exact: true }).waitFor();
      await page.getByText(records[index].followUpReceipt, { exact: true }).waitFor();
      await page.getByRole('button', { name: 'Sync or check CRM lead' }).click();
      await page.getByText(records[index].crmLead, { exact: true }).waitFor();
      const provider = crmProviders.get(brand.config.id);
      assert.equal(provider.creates, 1);
      if (brand.config.id === 'pearl') {
        const lookupsBeforeOptOut = provider.lookups;
        await page.getByRole('button', { name: 'Record contact opt-out' }).click();
        await page.getByText('Current contact permission or assignment blocks follow-up.').waitFor();
        await page.getByRole('button', { name: 'Sync or check CRM lead' }).click();
        await page.getByText(/CRM sync requires an assigned website enquiry with current contact permission/).waitFor();
        assert.equal(provider.lookups, lookupsBeforeOptOut);
        assert.equal(provider.creates, 1);
      }
    } finally { await context.close(); }
  }

  for (const [index, brand] of definitions.entries()) {
    const context = await browser.newContext({ ignoreHTTPSErrors: true });
    try { await verifyUnassignedAgent(context, brand, records[index]); }
    finally { await context.close(); }
  }
  console.log('Both brands rejected cross-brand sessions and record requests. Unassigned agents saw only their own playbook.');

  // Simulate withdrawal of the pilot route while retaining the former volume.
  await startApp(appPort, [], source);
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  try {
    for (const brand of definitions) {
      const page = await context.newPage();
      const disabled = await page.goto(brand.config.origin + '/api/saas-pilot/intake');
      assert.equal(disabled?.status(), 404);
      await page.close();
    }
  } finally { await context.close(); }
  await startApp(appPort, config, source);
  for (const [index, brand] of definitions.entries()) {
    const rollback = await browser.newContext({ ignoreHTTPSErrors: true, acceptDownloads: true });
    try {
      const page = await rollback.newPage();
      await page.goto(brand.config.origin + '/saas-pilot');
      await ownerSignIn(page, brand);
      assert.equal((await readExport(page, brand)).reference, records[index].reference);
    } finally { await rollback.close(); }
  }
  console.log('Both CRM fixtures retained one lead after browser replay and migration. An opt-out blocked further CRM requests for Pearl.');
  console.log('Both brand imports reconciled counts, owners, consent, client links, follow-up receipts and bookings. Former sessions were rejected. Disabled pilot routes returned 404 and the original volume reopened with both source references.');
} finally {
  await browser?.close();
  if (ingress) await new Promise(resolve => ingress.close(resolve));
  await caddy?.stop();
  await stopApp();
  await Promise.all([...crmProviders.values()].map(({ server }) => new Promise(resolve => server.close(resolve))));
  await rm(root, { recursive: true, force: true });
}
