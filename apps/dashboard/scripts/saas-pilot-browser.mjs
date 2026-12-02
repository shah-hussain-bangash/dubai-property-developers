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
const workspaces = new Map();
let app;
let ingress;
let browser;

function listen(server) {
  return new Promise((resolve, reject) => {
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => resolve(server.address().port));
  });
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
      DUBAI_PORTAL_SAAS_PILOT: JSON.stringify(config), DUBAI_PORTAL_DATA_DIR: dataPath },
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

  await page.getByRole('button', { name: 'Register as agent' }).click();
  await page.getByLabel('Full name').fill(agent);
  await page.getByLabel('Email address').fill(agentEmail);
  await page.getByLabel('Create password').fill(agentPassword);
  await page.getByLabel('Confirm password').fill(agentPassword);
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: /create member account/i }).click();
  await page.getByRole('button', { name: 'Request agent access' }).click();
  await page.getByText('Waiting for owner approval.').waitFor();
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
  await page.getByRole('button', { name: 'Sign out' }).click();

  await page.getByRole('button', { name: 'Agent sign-in' }).click();
  await page.getByLabel('Email address').fill(agentEmail);
  await page.getByLabel('Password', { exact: true }).fill(agentPassword);
  await page.getByRole('button', { name: /sign in to agent portal/i }).click();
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
  return { ...record, bookingReference, followUpReceipt, ownerSession };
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
    '-subj', '/CN=cedar.localhost', '-addext', 'subjectAltName=DNS:cedar.localhost,DNS:pearl.localhost',
    '-keyout', key, '-out', cert], { stdio: 'ignore' });
  ingress = createServer({ key: await readFile(key), cert: await readFile(cert) }, (incoming, response) => {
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
  const ingressPort = await listen(ingress);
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
  const config = definitions.map(brand => brand.config);
  // Next's standalone output omits static assets by design.
  await mkdir('.next/standalone/.next', { recursive: true });
  await cp('.next/static', '.next/standalone/.next/static', { recursive: true });
  await startApp(appPort, config, source);
  browser = await chromium.launch({ ...launch, headless: true });
  const records = [];
  // Test-only certificate on loopback. Each brand gets a fresh browser context.
  for (const brand of definitions) {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, acceptDownloads: true });
    try { records.push(await brandJourney(context, brand)); }
    finally { await context.close(); }
  }

  // Import each stopped brand store into a fresh shared pilot root.
  await stopApp();
  const migrated = await migratePilot(restored, brands.map(id => ({ id, source: join(source, 'saas-pilot', id) })));
  assert.deepEqual(migrated.map(({ enquiries, assigned, viewings }) => [enquiries, assigned, viewings]),
    [[1, 1, 1], [1, 1, 1]]);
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
    } finally { await context.close(); }
  }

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
  console.log('Both brand imports reconciled counts, owners, consent, client links, follow-up receipts and bookings. Former sessions were rejected. Disabled pilot routes returned 404 and the original volume reopened with both source references.');
} finally {
  await browser?.close();
  if (ingress) await new Promise(resolve => ingress.close(resolve));
  await stopApp();
  await rm(root, { recursive: true, force: true });
}
