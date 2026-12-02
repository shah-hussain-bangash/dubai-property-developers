import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { migratePilot } from './saas-pilot-migrate.mjs';

const agent = 'a'.repeat(32);
const enquiryId = 'b'.repeat(32);
const enquiry = { id: enquiryId, reference: 'EXAMPLE', permission: 'opted_out', assignedTo: agent };

async function fixture(run) {
  const root = await mkdtemp(join(tmpdir(), 'pilot-migration-test-'));
  try {
    const sources = await Promise.all(['cedar', 'pearl'].map(async id => {
      const source = join(root, 'saas-pilot', id);
      await mkdir(join(source, 'crm-attempts'), { recursive: true });
      await writeFile(join(source, 'crm-attempts', enquiryId), '');
      await writeFile(join(source, 'members.json'), JSON.stringify({
        version: 1, members: [{ id: agent }], sessions: [{ fictional: true }], emailLinks: ['test'],
      }));
      await writeFile(join(source, 'sessions.json'), '{}');
      await writeFile(join(source, 'agent-portal.json'), JSON.stringify({
        schema: 1, access: [{ memberId: agent }], enquiries: [enquiry], tickets: ['test'],
      }));
      return { id, source };
    }));
    await run(join(root, 'output'), sources);
  } finally { await rm(root, { recursive: true, force: true }); }
}

test('preserves scoped assignments, opt-outs and CRM attempts while clearing transient access', () => fixture(async (target, sources) => {
  const rows = await migratePilot(target, sources);
  assert.deepEqual(rows.map(row => [row.id, row.enquiries, row.optedOut, row.crmAttempts]), [
    ['cedar', 1, 1, 1], ['pearl', 1, 1, 1],
  ]);
  const brand = join(target, 'saas-pilot', 'cedar');
  assert.equal((await readFile(join(brand, 'crm-attempts', enquiryId))).length, 0);
  const accounts = JSON.parse(await readFile(join(brand, 'members.json')));
  assert.deepEqual(accounts.sessions, []);
  assert.deepEqual(accounts.emailLinks, []);
  assert.deepEqual(JSON.parse(await readFile(join(brand, 'agent-portal.json'))).enquiries, [enquiry]);
  await assert.rejects(readFile(join(brand, 'sessions.json')), { code: 'ENOENT' });
  await assert.rejects(migratePilot(target, sources), { code: 'EEXIST' });
  await assert.rejects(migratePilot(target + '-renamed', [{ ...sources[0], id: 'renamed' }, sources[1]]),
    /Preserve the original pilot brand ID/);
}));

test('rejects duplicate records and missing ownership without publishing a destination', () => fixture(async (target, sources) => {
  const store = join(sources[1].source, 'agent-portal.json');
  await writeFile(store, JSON.stringify({ schema: 1, access: [{ memberId: agent }], enquiries: [enquiry, enquiry] }));
  await assert.rejects(migratePilot(target, sources), /Duplicate record IDs/);
  await writeFile(store, JSON.stringify({ schema: 1, access: [], enquiries: [enquiry] }));
  await assert.rejects(migratePilot(target, sources), /owner is missing/);
  await assert.rejects(readFile(target), { code: 'ENOENT' });
}));
