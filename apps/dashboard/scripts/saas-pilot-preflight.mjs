import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

export function parseStagingTargets(args) {
  const [revision, ...targets] = args;
  if (!/^[a-f0-9]{40}$/.test(revision ?? '') || targets.length !== 2) {
    throw Error('Usage: saas-pilot-preflight.mjs <40-character commit> <brand-id>=<https-origin> <brand-id>=<https-origin>');
  }
  const brands = targets.map(target => {
    const [id, origin, extra] = target.split('=');
    let url;
    try { url = new URL(origin); } catch { throw Error('Enter two canonical HTTPS origins.'); }
    if (!/^[a-z][a-z0-9-]{0,40}$/.test(id) || extra !== undefined ||
        url.protocol !== 'https:' || url.origin !== origin) {
      throw Error('Enter a valid brand ID and canonical HTTPS origin for each target.');
    }
    return { id, origin };
  });
  if (brands[0].id === brands[1].id || brands[0].origin === brands[1].origin) {
    throw Error('The two staging brands require distinct IDs and origins.');
  }
  return { revision, brands };
}

export async function checkStaging({ revision, brands }, request = fetch) {
  await Promise.all(brands.map(async (brand, index) => {
    async function probe(path, status, options = {}) {
      const response = await request(brand.origin + path, {
        ...options, redirect: 'manual', signal: AbortSignal.timeout(8000),
      }).catch(() => { throw Error(`${brand.id}: TLS or network request failed for ${path}.`); });
      if (response.status !== status) {
        await response.body?.cancel();
        throw Error(`${brand.id}: ${path} returned ${response.status}; expected ${status}.`);
      }
      return response;
    }
    const other = brands[1 - index];
    const readiness = await probe('/api/saas-pilot/ready', 200,
      { headers: { 'x-forwarded-host': new URL(other.origin).host } });
    const ready = await readiness.json().catch(() => null);
    if (ready?.ready !== true || ready.workspace !== brand.id || ready.revision !== revision ||
        !readiness.headers.get('cache-control')?.includes('no-store')) {
      throw Error(`${brand.id}: readiness did not match the workspace, revision and cache policy.`);
    }
    const page = await probe('/saas-pilot', 200);
    await page.body?.cancel();
    for (const path of ['/api/saas-pilot/enquiries', '/api/saas-pilot/enquiries/export', '/api/saas-pilot/playbook']) {
      const denied = await probe(path, 401);
      await denied.body?.cancel();
    }
    // A request from the other brand is denied before enquiry ticket or body processing.
    const denied = await probe('/api/saas-pilot/intake', 403, {
      method: 'POST', headers: { Origin: other.origin },
    });
    await denied.body?.cancel();
    for (const path of ['/overview', '/api/public/enquiries']) {
      const unavailable = await probe(path, 404);
      await unavailable.body?.cancel();
    }
  }));
  return brands.map(({ id, origin }) => ({ id, origin, revision, ready: true }));
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    const result = await checkStaging(parseStagingTargets(process.argv.slice(2)));
    console.log(JSON.stringify(result, null, 2));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
