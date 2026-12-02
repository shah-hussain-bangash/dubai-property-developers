import { constants } from 'node:fs';
import { access } from 'node:fs/promises';
import { dirname } from 'node:path';
import { POST as logIn } from '@/app/api/portal-auth/login/route';
import { POST as logOut } from '@/app/api/portal-auth/logout/route';
import { POST as signUp } from '@/app/api/portal-auth/signup/route';
import { agentApi, portalActor } from '@/lib/agentPortalApi';
import { adminEnquiryWorkspace, agentAccess, AgentError } from '@/lib/agentPropertyStore';
import { enquiryApi, pilotFollowUpApi, pilotViewingApi, publicEnquiryApi } from '@/lib/enquiryApi';
import { reconcilePilotCrm } from '@/lib/pilotCrm';
import { privateJson, sameLocalOrigin } from '@/lib/portalAuth';
import { pilotOrganizationId, pilotPlaybook, portalDataDirectory, withPilotOrganization } from '@/lib/portalOrganization';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

type Context = { params: Promise<{ operation: string[] }> };

async function staffResource(request: Request, resource: 'playbook' | 'export'): Promise<Response> {
  try {
    const actor = await portalActor(request);
    if (resource === 'playbook') {
      if (actor.kind !== 'admin' && await agentAccess(actor.id) !== 'approved') {
        return privateJson({ error: 'Approved staff access is required.' }, 403);
      }
      return privateJson({ entries: pilotPlaybook() });
    }
    const { enquiries } = await adminEnquiryWorkspace(actor);
    return Response.json({ enquiries }, { headers: {
      'Cache-Control': 'no-store, private',
      'Content-Disposition': 'attachment; filename="pilot-enquiries.json"',
      'X-Content-Type-Options': 'nosniff',
    } });
  } catch (error) {
    return privateJson({ error: error instanceof AgentError ? error.message : 'Staff resource unavailable.' },
      error instanceof AgentError ? error.status : 503);
  }
}

async function readiness(): Promise<Response> {
  const directory = portalDataDirectory();
  try {
    // The workspace directory is created on its first use. Check the nearest existing parent.
    for (const path of [directory, dirname(directory), dirname(dirname(directory))]) {
      try {
        await access(path, constants.R_OK | constants.W_OK | constants.X_OK);
        const revision = process.env.DUBAI_PILOT_REVISION;
        return privateJson({ ready: true, workspace: pilotOrganizationId(),
          revision: revision && /^[a-f0-9]{40}$/.test(revision) ? revision : null });
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
      }
    }
  } catch {
    return privateJson({ ready: false }, 503);
  }
  return privateJson({ ready: false }, 503);
}

async function handle(request: Request, context: Context): Promise<Response> {
  return withPilotOrganization(request, async () => {
    const { operation } = await context.params;
    const [area, id, action] = operation;
    const method = request.method;
    if (method !== 'GET' && !sameLocalOrigin(request)) {
      return privateJson({ error: 'Request origin is not allowed.' }, 403);
    }
    if (operation.length === 1) {
      if (area === 'ready' && method === 'GET') return readiness();
      if (area === 'intake' && (method === 'GET' || method === 'POST')) return publicEnquiryApi(request);
      if (area === 'signup' && method === 'POST') return signUp(request);
      if (area === 'login' && method === 'POST') return logIn(request);
      if (area === 'logout' && method === 'POST') return logOut(request);
      if (area === 'enquiries' && method === 'GET') return enquiryApi(request, 'admin');
      if (area === 'playbook' && method === 'GET') return staffResource(request, 'playbook');
      if (area === 'workspace' && method === 'GET') return agentApi(request, 'workspace');
    }
    if (operation.length === 2 && area === 'agents') {
      if (id === 'admin' && method === 'GET') return agentApi(request, 'admin');
      if (id === 'access' && method === 'POST') return agentApi(request, 'request');
      if (id && method === 'PATCH') return agentApi(request, 'access', id);
    }
    if (operation.length === 2 && area === 'enquiries' && id === 'export' && method === 'GET') {
      return staffResource(request, 'export');
    }
    if (operation.length === 2 && area === 'enquiries' && method === 'PATCH') {
      return enquiryApi(request, 'update', id);
    }
    if (operation.length === 3 && area === 'enquiries' && action === 'viewings' &&
      (method === 'GET' || method === 'POST')) return pilotViewingApi(request, id);
    if (operation.length === 3 && area === 'enquiries' && action === 'follow-up' &&
      (method === 'GET' || method === 'POST')) return pilotFollowUpApi(request, id);
    if (operation.length === 3 && area === 'enquiries' && action === 'crm' && method === 'POST') {
      try {
        return privateJson(await reconcilePilotCrm(await portalActor(request), id));
      } catch (error) {
        return privateJson({ error: error instanceof AgentError ? error.message : 'CRM sync is temporarily unavailable.' },
          error instanceof AgentError ? error.status : 503);
      }
    }
    if (operation.length === 3 && area === 'enquiries' && action === 'convert' && method === 'POST') {
      return enquiryApi(request, 'convert', id);
    }
    return privateJson({ error: 'Pilot operation unavailable.' }, 404);
  });
}

export const GET = handle;
export const POST = handle;
export const PATCH = handle;
