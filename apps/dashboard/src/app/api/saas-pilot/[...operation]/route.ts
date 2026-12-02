import { POST as logIn } from '@/app/api/portal-auth/login/route';
import { POST as logOut } from '@/app/api/portal-auth/logout/route';
import { POST as signUp } from '@/app/api/portal-auth/signup/route';
import { agentApi } from '@/lib/agentPortalApi';
import { enquiryApi, publicEnquiryApi } from '@/lib/enquiryApi';
import { privateJson, sameLocalOrigin } from '@/lib/portalAuth';
import { withPilotOrganization } from '@/lib/portalOrganization';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

type Context = { params: Promise<{ operation: string[] }> };

async function handle(request: Request, context: Context): Promise<Response> {
  return withPilotOrganization(request, async () => {
    const { operation } = await context.params;
    const [area, id, action] = operation;
    const method = request.method;
    if (method !== 'GET' && !sameLocalOrigin(request)) {
      return privateJson({ error: 'Request origin is not allowed.' }, 403);
    }
    if (operation.length === 1) {
      if (area === 'intake' && (method === 'GET' || method === 'POST')) return publicEnquiryApi(request);
      if (area === 'signup' && method === 'POST') return signUp(request);
      if (area === 'login' && method === 'POST') return logIn(request);
      if (area === 'logout' && method === 'POST') return logOut(request);
      if (area === 'enquiries' && method === 'GET') return enquiryApi(request, 'admin');
      if (area === 'workspace' && method === 'GET') return agentApi(request, 'workspace');
    }
    if (operation.length === 2 && area === 'agents') {
      if (id === 'admin' && method === 'GET') return agentApi(request, 'admin');
      if (id === 'access' && method === 'POST') return agentApi(request, 'request');
      if (id && method === 'PATCH') return agentApi(request, 'access', id);
    }
    if (operation.length === 2 && area === 'enquiries' && method === 'PATCH') {
      return enquiryApi(request, 'update', id);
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
