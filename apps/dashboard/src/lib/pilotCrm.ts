import { mkdir, open } from 'node:fs/promises';
import { join } from 'node:path';
import { adminEnquiryWorkspace, AgentError, type Actor } from './agentPropertyStore';
import type { PortalEnquiry } from './enquiryWorkflow';
import { pilotOrganizationId, portalDataDirectory } from './portalOrganization';

const referenceField = 'cPilotEnquiryKey';
type Destination = { origin: string; apiKey: string };

export function pilotCrmConfig(organizationId: string): Destination | undefined {
  try {
    const value: unknown = JSON.parse(process.env.DUBAI_PORTAL_SAAS_CRM || '{}');
    if (!value || typeof value !== 'object' || Array.isArray(value)) return;
    const entries = Object.entries(value);
    if (entries.length > 20) return;
    const origins = new Set<string>();
    const keys = new Set<string>();
    let selected: Destination | undefined;
    for (const [id, entry] of entries) {
      if (!/^[a-z][a-z0-9-]{0,40}$/.test(id) || !entry || typeof entry !== 'object') return;
      const { origin, apiKey } = entry;
      if (typeof origin !== 'string' || typeof apiKey !== 'string' || !/^[!-~]{8,512}$/.test(apiKey)) return;
      const destination = new URL(origin);
      if (destination.protocol !== 'https:' || destination.origin !== origin ||
          origins.has(origin) || keys.has(apiKey)) return;
      origins.add(origin);
      keys.add(apiKey);
      if (id === organizationId) selected = { origin, apiKey };
    }
    return selected;
  } catch {
    return undefined;
  }
}

export function pilotCrmAvailable(organizationId: string): boolean {
  return Boolean(pilotCrmConfig(organizationId));
}

function request(destination: Destination, suffix = '', body?: object): Promise<Response> {
  return fetch(destination.origin + '/api/v1/Lead' + suffix, {
    method: body ? 'POST' : 'GET',
    headers: { 'X-Api-Key': destination.apiKey, Accept: 'application/json',
      ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(5000),
    redirect: 'error',
    cache: 'no-store',
  });
}

function recordId(value: unknown): value is string {
  return typeof value === 'string' && /^[a-zA-Z0-9_-]{1,100}$/.test(value);
}

async function findLead(destination: Destination, key: string): Promise<string | null> {
  let result: { total: number; list: Record<string, unknown>[] };
  try {
    const query = new URLSearchParams({
      'where[0][type]': 'equals', 'where[0][attribute]': referenceField, 'where[0][value]': key,
      select: 'id,' + referenceField, maxSize: '2',
    });
    const response = await request(destination, '?' + query);
    if (!response.ok) throw Error('Lookup failed');
    result = await response.json();
    if (!Number.isSafeInteger(result?.total) || result.total < 0 || !Array.isArray(result.list) ||
        result.list.some(row => !row || row[referenceField] !== key || !recordId(row.id))) {
      throw Error('Invalid lookup result');
    }
    if (result.total <= 1 && result.total !== result.list.length) throw Error('Incomplete lookup result');
  } catch {
    throw new AgentError('CRM lookup is temporarily unavailable. No lead was created by this request.', 503);
  }
  if (result.total > 1 || result.list.length > 1) {
    throw new AgentError('Multiple CRM leads match this enquiry. Review the records before continuing.', 409);
  }
  return (result.list[0]?.id as string | undefined) ?? null;
}

async function syncDirectory(path: string) {
  try {
    const handle = await open(path, 'r');
    try { await handle.sync(); } finally { await handle.close(); }
  } catch {
    throw new AgentError('CRM sync requires storage that supports durable directory writes. No CRM create request was sent.', 503);
  }
}

// An existing attempt permits lookup only. Keep the marker after a timeout or rollback.
async function reserveCreate(enquiryId: string): Promise<boolean> {
  const root = portalDataDirectory();
  const directory = join(root, 'crm-attempts');
  await mkdir(directory, { recursive: true, mode: 0o700 });
  await syncDirectory(root);
  try {
    const marker = await open(join(directory, enquiryId), 'wx', 0o600);
    try { await marker.sync(); } finally { await marker.close(); }
    await syncDirectory(directory);
    return true;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') return false;
    throw error;
  }
}

async function eligibleEnquiry(actor: Actor, enquiryId: string): Promise<PortalEnquiry> {
  const { enquiries } = await adminEnquiryWorkspace(actor);
  const lead = enquiries.find(enquiry => enquiry.id === enquiryId);
  if (!lead) throw new AgentError('Enquiry not found.', 404);
  if (lead.source !== 'website' || lead.permission !== 'enquiry' ||
      !lead.assignedTo || !['Assigned', 'In progress'].includes(lead.status)) {
    throw new AgentError('CRM sync requires an assigned website enquiry with current contact permission.', 409);
  }
  return lead;
}

export async function reconcilePilotCrm(actor: Actor, enquiryId: string) {
  if (actor.kind !== 'admin') throw new AgentError('Owner access is required.', 403);
  if (!/^[a-f0-9]{32}$/.test(enquiryId)) throw new AgentError('Enquiry not found.', 404);
  const organization = pilotOrganizationId();
  const destination = organization && pilotCrmConfig(organization);
  if (!destination) throw new AgentError('CRM is unavailable for this pilot workspace.', 404);

  await eligibleEnquiry(actor, enquiryId);
  const key = `dpd-${organization}-${enquiryId}`;
  const matched = await findLead(destination, key);
  if (matched) {
    await reserveCreate(enquiryId);
    return { status: 'linked', key, crmLeadId: matched };
  }

  const lead = await eligibleEnquiry(actor, enquiryId);
  if (await reserveCreate(enquiryId)) {
    try {
      const response = await request(destination, '', {
        [referenceField]: key,
        lastName: lead.name,
        ...(lead.preference === 'Email' && lead.email ? { emailAddress: lead.email } : {}),
        ...(lead.preference !== 'Email' && lead.phone ? { phoneNumber: lead.phone } : {}),
      });
      if (response.ok) {
        const payload = await response.json();
        if (payload?.[referenceField] === key && recordId(payload.id)) {
          return { status: 'created', key, crmLeadId: payload.id };
        }
      }
    } catch {
      // The provider may have committed even though this process received no response.
    }
    try {
      const recovered = await findLead(destination, key);
      if (recovered) return { status: 'linked', key, crmLeadId: recovered };
    } catch (error) {
      if (error instanceof AgentError && error.status === 409) throw error;
      // An unavailable lookup after a create is an uncertain outcome.
    }
  }
  throw new AgentError('CRM create outcome is pending. Retry to look up the same reference without creating another lead.', 409);
}
