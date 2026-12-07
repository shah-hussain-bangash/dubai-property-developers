import assert from 'node:assert/strict';
import test from 'node:test';
import { checkStaging, parseStagingTargets } from './saas-pilot-preflight.mjs';

const revision = 'a'.repeat(40);
const args = [revision, 'cedar=https://cedar.example', 'pearl=https://pearl.example'];

function stagingResponse(url, options, changes = {}) {
  const target = new URL(url);
  const id = target.hostname.split('.')[0];
  assert.equal(options.redirect, 'manual');
  switch (target.pathname) {
    case '/api/saas-pilot/ready':
      assert.notEqual(new Headers(options.headers).get('x-forwarded-host'), target.host);
      return Response.json({ ready: true, workspace: id, revision, ...changes },
        { headers: { 'Cache-Control': 'no-store, private' } });
    case '/saas-pilot':
      return new Response('Pilot portal');
    case '/api/saas-pilot/enquiries':
    case '/api/saas-pilot/enquiries/export':
    case '/api/saas-pilot/playbook':
      return new Response(null, { status: 401 });
    case '/api/saas-pilot/intake':
      assert.equal(options.method, 'POST');
      assert.notEqual(new Headers(options.headers).get('origin'), target.origin);
      assert.equal(options.body, undefined);
      return new Response(null, { status: 403 });
    default:
      return new Response(null, { status: 404 });
  }
}

test('checks both staging brands and their protected and unrouted paths', async () => {
  const results = await checkStaging(parseStagingTargets(args), async (url, options) => stagingResponse(url, options));
  assert.deepEqual(results.map(result => result.id), ['cedar', 'pearl']);
});

test('rejects a mismatched revision, brand or redirected portal', async () => {
  for (const changes of [{ revision: 'b'.repeat(40) }, { workspace: 'wrong' }]) {
    await assert.rejects(checkStaging(parseStagingTargets(args),
      async (url, options) => stagingResponse(url, options, changes)), /readiness did not match/);
  }
  await assert.rejects(checkStaging(parseStagingTargets(args), async (url, options) =>
    new URL(url).pathname === '/saas-pilot' ? Response.redirect('https://other.example')
      : stagingResponse(url, options)), /returned 302; expected 200/);
});

test('rejects duplicate or non-HTTPS targets before probing', () => {
  assert.throws(() => parseStagingTargets([revision, args[1], args[1]]), /distinct/);
  assert.throws(() => parseStagingTargets([revision, args[1], 'pearl=http://pearl.example']), /HTTPS/);
});
