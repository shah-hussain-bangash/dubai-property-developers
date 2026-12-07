import { constants } from 'node:fs';
import { lstat, mkdir, mkdtemp, open, readdir, realpath, rename, rm, rmdir, writeFile } from 'node:fs/promises';
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from 'node:path';
import { pathToFileURL } from 'node:url';

const idPattern = /^[a-f0-9]{32}$/;
const transientMemberFields = ['sessions', 'emailLinks', 'emailRequests', 'emailConsumes',
  'loginAttempts', 'signupAttempts', 'securityAttempts'];

function assert(condition, message) {
  if (!condition) throw Error(message);
}

async function file(path, limit) {
  const handle = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const info = await handle.stat();
    assert(info.isFile() && info.size <= limit, 'A migration file is invalid or too large.');
    const bytes = Buffer.alloc(info.size + 1);
    let bytesRead = 0;
    while (bytesRead < bytes.length) {
      const chunk = await handle.read(bytes, bytesRead, bytes.length - bytesRead, bytesRead);
      if (!chunk.bytesRead) break;
      bytesRead += chunk.bytesRead;
    }
    assert(bytesRead === info.size, 'Source file changed during the read.');
    return bytes.subarray(0, bytesRead);
  } finally { await handle.close(); }
}

async function jsonFile(path, limit) {
  const bytes = await file(path, limit);
  try { return JSON.parse(bytes); } catch { throw Error('A source store contains invalid JSON.'); }
}

function indexed(rows = [], key = 'id') {
  assert(Array.isArray(rows) && rows.every(row => idPattern.test(row?.[key] ?? '')), 'A record ID is invalid.');
  const map = new Map(rows.map(row => [row[key], row]));
  assert(map.size === rows.length, 'Duplicate record IDs require reconciliation.');
  return map;
}

async function readBrand(source, id) {
  const entries = new Set(await readdir(source));
  for (const name of entries) {
    assert(['members.json', 'agent-portal.json', 'sessions.json', 'property-photos', 'crm-attempts'].includes(name),
      'Unexpected source entry or active lock. Stop the source service and review its inventory.');
  }
  const accounts = await jsonFile(join(source, 'members.json'), 1_500_000);
  const store = await jsonFile(join(source, 'agent-portal.json'), 6_000_000);
  assert(accounts?.version === 1 && Array.isArray(accounts.members) && store?.schema === 1 &&
    Array.isArray(store.enquiries) && Array.isArray(store.access), 'Expected native member and populated enquiry stores.');
  const members = indexed(accounts.members);
  const access = indexed(store.access, 'memberId');
  const enquiries = indexed(store.enquiries);
  const clients = indexed(store.clients);
  const followUps = indexed(store.pilotFollowUps, 'enquiryId');
  const viewings = indexed(store.pilotViewings);
  const references = new Set();
  for (const enquiry of enquiries.values()) {
    assert(typeof enquiry.reference === 'string' && enquiry.reference && !references.has(enquiry.reference) &&
      ['enquiry', 'unknown', 'opted_out'].includes(enquiry.permission), 'Duplicate reference or invalid contact permission.');
    references.add(enquiry.reference);
    assert(!enquiry.assignedTo || (members.has(enquiry.assignedTo) && access.has(enquiry.assignedTo)),
      'An enquiry owner is missing from the workspace.');
    assert(!enquiry.memberId || members.has(enquiry.memberId), 'An enquiry member is missing from the workspace.');
    assert(!enquiry.clientId || (clients.has(enquiry.clientId) &&
      clients.get(enquiry.clientId).agentId === enquiry.assignedTo), 'An enquiry client link or owner is inconsistent.');
  }
  assert([...access.keys()].every(id => members.has(id)) &&
    [...clients.values()].every(row => members.has(row.agentId)), 'A linked staff account is missing.');
  for (const row of [...followUps.values(), ...viewings.values()]) {
    assert(enquiries.has(row.enquiryId) && members.has(row.agentId), 'A follow-up or viewing link is missing.');
  }
  for (const field of transientMemberFields) accounts[field] = [];
  delete accounts.mailLast;
  store.tickets = [];
  store.intake = [];
  const output = new Map([
    ['members.json', Buffer.from(JSON.stringify(accounts))],
    ['agent-portal.json', Buffer.from(JSON.stringify(store))],
  ]);
  let total = 0;
  for (const directory of ['property-photos', 'crm-attempts']) {
    if (!entries.has(directory)) continue;
    const base = join(source, directory);
    assert((await lstat(base)).isDirectory(), 'A migration subdirectory is invalid.');
    for (const name of await readdir(base)) {
      assert(idPattern.test(name), 'Unexpected file name in a migration subdirectory.');
      if (directory === 'crm-attempts') {
        assert(basename(source) === id && basename(dirname(source)) === 'saas-pilot',
          'Preserve the original pilot brand ID and saas-pilot source layout for CRM attempts.');
        assert(enquiries.has(name), 'A CRM attempt has no source enquiry.');
      }
      const bytes = await file(join(base, name), directory === 'crm-attempts' ? 0 : 2_097_152);
      total += bytes.length;
      assert(total <= 64 * 1024 * 1024, 'The source exceeds the pilot migration size limit.');
      output.set(directory + '/' + name, bytes);
    }
  }
  for (const property of store.properties ?? []) {
    for (const photo of property.photos ?? []) {
      assert(output.get('property-photos/' + photo.id)?.length === photo.size, 'A referenced photo is missing or incomplete.');
    }
  }
  return { output, summary: { members: members.size, enquiries: enquiries.size, assigned: [...enquiries.values()]
    .filter(row => row.assignedTo).length, optedOut: [...enquiries.values()].filter(row => row.permission === 'opted_out').length,
  clients: clients.size, followUps: followUps.size, viewings: viewings.size,
  crmAttempts: [...output.keys()].filter(name => name.startsWith('crm-attempts/')).length } };
}

function inside(child, parent) {
  const path = relative(parent, child);
  return path === '' || (path !== '..' && !path.startsWith('..' + sep) && !isAbsolute(path));
}

export async function migratePilot(destination, mapping) {
  const target = join(await realpath(dirname(resolve(destination))), basename(resolve(destination)));
  assert(mapping.length === 2 && new Set(mapping.map(brand => brand.id)).size === 2,
    'Supply two different brand IDs.');
  const sources = await Promise.all(mapping.map(async brand => {
    assert(/^[a-z][a-z0-9-]{0,40}$/.test(brand.id) && (await lstat(brand.source)).isDirectory(),
      'Each brand requires a valid ID and a real source directory.');
    return { ...brand, source: await realpath(brand.source) };
  }));
  assert(!inside(sources[0].source, sources[1].source) && !inside(sources[1].source, sources[0].source) &&
    sources.every(brand => !inside(target, brand.source) && !inside(brand.source, target)),
    'Sources and destination must be distinct, non-nested directories.');
  const brands = await Promise.all(sources.map(async brand => ({ id: brand.id, ...await readBrand(brand.source, brand.id) })));
  await mkdir(target, { mode: 0o700 }); // Exclusive. Never write to an existing workspace.
  let temporary;
  let published = false;
  try {
    temporary = await mkdtemp(join(target, '.migration-'));
    for (const { id, output } of brands) {
      const base = join(temporary, id);
      for (const [name, bytes] of output) {
        const targetFile = join(base, name);
        await mkdir(dirname(targetFile), { recursive: true, mode: 0o700 });
        await writeFile(targetFile, bytes, { flag: 'wx', mode: 0o600 });
        assert(bytes.equals(await file(targetFile, bytes.length)), 'A staged file did not match the migration snapshot.');
      }
    }
    await rename(temporary, join(target, 'saas-pilot'));
    published = true;
  } finally {
    if (!published) {
      if (temporary) await rm(temporary, { recursive: true, force: true });
      await rmdir(target);
    }
  }
  return brands.map(({ id, summary }) => ({ id, ...summary }));
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    const [destination, ...args] = process.argv.slice(2);
    if (!destination || args.length !== 2 || args.some(arg => !arg.includes('='))) {
      throw Error('Usage: saas-pilot-migrate.mjs <new-root> <brand-id>=<source> <brand-id>=<source>');
    }
    const mapping = args.map(arg => ({ id: arg.slice(0, arg.indexOf('=')), source: arg.slice(arg.indexOf('=') + 1) }));
    console.log(JSON.stringify(await migratePilot(destination, mapping), null, 2));
  } catch (error) {
    console.error(error.code ? 'Migration filesystem operation failed (' + error.code + ').' : error.message);
    process.exitCode = 1;
  }
}
