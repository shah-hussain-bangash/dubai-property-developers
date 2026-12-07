import { AsyncLocalStorage } from 'node:async_hooks';
import { join } from 'node:path';

const passwordHash = /^scrypt\$32768\$8\$3\$[a-f0-9]{32}\$[a-f0-9]{128}$/;
type PlaybookEntry = { title: string; text: string };
type Organization = {
  id: string;
  origin: string;
  adminEmail: string;
  adminPasswordHash: string;
  playbook?: PlaybookEntry[];
};
const currentOrganization = new AsyncLocalStorage<Organization>();

export function pilotOrganizationId(): string | undefined {
  return currentOrganization.getStore()?.id;
}

export function organizationOrigin(): string | undefined {
  return currentOrganization.getStore()?.origin;
}

export function pilotPlaybook(): PlaybookEntry[] {
  return currentOrganization.getStore()?.playbook ?? [];
}

export function portalSessionCookieScope(request: Request): { secure: boolean; path: string } {
  if (currentOrganization.getStore()) return { secure: true, path: '/api/saas-pilot' };
  return { secure: new URL(request.url).protocol === 'https:', path: '/' };
}

export function portalDataDirectory(): string {
  const root = process.env.DUBAI_PORTAL_DATA_DIR || '/app/portal-data';
  const organization = currentOrganization.getStore();
  return organization ? join(root, 'saas-pilot', organization.id) : root;
}

export function portalAdminEmail(): string {
  return (currentOrganization.getStore()?.adminEmail ?? process.env.DUBAI_PORTAL_ADMIN_EMAIL ?? '')
    .trim().toLowerCase();
}

export function portalAdminPasswordHash(): string {
  return currentOrganization.getStore()?.adminPasswordHash ?? process.env.DUBAI_PORTAL_PASSWORD_HASH ?? '';
}

function parseOrganization(value: unknown): Organization | null {
  if (!value || typeof value !== 'object') return null;
  const { id, origin, adminEmail, adminPasswordHash, playbook } = value as Partial<Organization>;
  if (typeof id !== 'string' || !/^[a-z][a-z0-9-]{0,40}$/.test(id)
      || typeof origin !== 'string' || typeof adminEmail !== 'string'
      || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(adminEmail) || adminEmail.length > 254
      || typeof adminPasswordHash !== 'string' || !passwordHash.test(adminPasswordHash)) return null;
  const url = new URL(origin);
  if (url.protocol !== 'https:' || origin !== url.origin) return null;
  if (playbook !== undefined && (!Array.isArray(playbook) || playbook.length > 20 ||
    playbook.some(entry => !entry || typeof entry.title !== 'string' || !entry.title.trim() || entry.title.length > 120 ||
      typeof entry.text !== 'string' || !entry.text.trim() || entry.text.length > 3000))) return null;
  return { id, origin, adminEmail: adminEmail.toLowerCase(), adminPasswordHash,
    playbook: playbook?.map(({ title, text }) => ({ title, text })) };
}

function findOrganization(host: string): Organization | undefined {
  let selected: Organization | undefined;
  try {
    const raw: unknown = JSON.parse(process.env.DUBAI_PORTAL_SAAS_PILOT || '[]');
    if (!Array.isArray(raw) || raw.length > 20) return undefined;
    const hosts = new Set<string>();
    const ids = new Set<string>();
    const owners = new Set<string>();
    const hashes = new Set<string>();
    for (const value of raw) {
      const organization = parseOrganization(value);
      if (!organization) return undefined;
      const organizationHost = new URL(organization.origin).host;
      if (hosts.has(organizationHost) || ids.has(organization.id)
          || owners.has(organization.adminEmail) || hashes.has(organization.adminPasswordHash)) {
        return undefined;
      }
      hosts.add(organizationHost);
      ids.add(organization.id);
      owners.add(organization.adminEmail);
      hashes.add(organization.adminPasswordHash);
      if (organizationHost === host) selected = organization;
    }
  } catch {
    return undefined;
  }
  return selected;
}

export function pilotWorkspaceId(host: string): string | undefined {
  return findOrganization(host)?.id;
}

export function withPilotOrganization(request: Request, run: () => Promise<Response>): Promise<Response> {
  const organization = findOrganization(request.headers.get('host') || new URL(request.url).host);
  return organization ? currentOrganization.run(organization, run) : Promise.resolve(
    Response.json({ error: 'Pilot workspace unavailable.' }, {
      status: 404, headers: { 'Cache-Control': 'no-store, private' },
    }),
  );
}
