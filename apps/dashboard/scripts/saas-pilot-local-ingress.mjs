import { spawn } from 'node:child_process';
import { readFile, writeFile } from 'node:fs/promises';
import { request } from 'node:https';
import { createServer } from 'node:net';
import { join } from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';

async function freePort() {
  const server = createServer();
  try {
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(0, '127.0.0.1', resolve);
    });
    return server.address().port;
  } finally {
    if (server.listening) await new Promise(resolve => server.close(resolve));
  }
}

export async function startLocalPilotIngress({ binary, root, key, cert, appPort, brands }) {
  const port = await freePort();
  const ca = await readFile(cert);
  const config = await readFile(new URL('../../../infra/saas-pilot/Caddyfile', import.meta.url), 'utf8');
  const localConfig = config
    .replace('admin off', `admin off\n\thttps_port ${port}\n\tauto_https disable_redirects`)
    .replace('@pilot path', `bind 127.0.0.1\n\ttls ${JSON.stringify(cert)} ${JSON.stringify(key)}\n\t@pilot path`)
    .replace('dashboard:3000', '127.0.0.1:' + appPort);
  const path = join(root, 'Caddyfile');
  await writeFile(path, localConfig, { mode: 0o600 });
  const child = spawn(binary, ['run', '--adapter', 'caddyfile', '--config', path], {
    stdio: 'inherit',
    env: { ...process.env, PILOT_HOST_A: brands[0] + '.localhost', PILOT_HOST_B: brands[1] + '.localhost',
      XDG_DATA_HOME: join(root, 'caddy-data'), XDG_CONFIG_HOME: join(root, 'caddy-config') },
  });
  let startError;
  child.once('error', error => { startError = error; });

  function fetchLocal(url, options = {}) {
    const address = new URL(url);
    if (address.protocol !== 'https:' || address.port !== String(port) ||
        !brands.some(brand => address.hostname === brand + '.localhost')) {
      return Promise.reject(Error('Unexpected local HTTPS target.'));
    }
    return new Promise((resolve, reject) => {
      const call = request({ hostname: '127.0.0.1', port, servername: address.hostname, ca,
        path: address.pathname + address.search, method: options.method ?? 'GET',
        signal: options.signal ?? AbortSignal.timeout(2000), headers: { ...options.headers, Host: address.host },
      }, response => {
        const chunks = [];
        response.on('data', chunk => chunks.push(chunk));
        response.on('error', reject);
        response.on('end', () => resolve(new Response(Buffer.concat(chunks), {
          status: response.statusCode, headers: response.headers,
        })));
      });
      call.on('error', reject);
      call.end();
    });
  }

  async function stop() {
    if (child.pid && child.exitCode === null && child.signalCode === null) {
      const exited = new Promise(resolve => child.once('exit', resolve));
      child.kill();
      await exited;
    }
  }

  const url = `https://${brands[0]}.localhost:${port}/__local_ingress_check__`;
  try {
    for (let attempt = 0; attempt < 30; attempt++) {
      if (startError) throw startError;
      if (child.exitCode !== null || child.signalCode !== null) throw Error('Local Caddy exited.');
      try {
        if ((await fetchLocal(url)).status === 404) return { port, fetchLocal, stop };
      } catch {}
      await wait(250);
    }
    throw Error('Local Caddy HTTPS did not become ready.');
  } catch (error) {
    await stop();
    throw error;
  }
}
