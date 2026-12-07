# Shared deployment SaaS pilot

The dashboard can run two fictional real estate brands in one Next.js process. Each brand has its own website origin, owner account, staff memberships, sessions, enquiries and client briefs. The new endpoints sit under `/api/saas-pilot` and are disabled by default.

## Configure a rehearsal

Set `DUBAI_PORTAL_SAAS_PILOT` on the server as a JSON array. Each object needs a stable lowercase `id`, a dedicated canonical HTTPS `origin` such as `https://cedar.example`, an `adminEmail`, and an `adminPasswordHash`. Use the portal's existing scrypt format and generate a separate credential for each owner. Keep password hashes in the deployment's secret configuration. For a private staff playbook, each organization can also define up to 20 `playbook` entries with `title` and `text` fields. Use dedicated pilot hostnames distinct from the legacy portal host.

Terminate TLS at trusted ingress, restrict accepted hostnames to the configured origins, preserve the validated `Host`, and keep the application origin private. The API uses the exact configured host to select the organization. Organization IDs in request data and forwarded host headers cannot select the workspace. Writes require the matching browser origin. The configured organization ID determines the storage namespace under `DUBAI_PORTAL_DATA_DIR/saas-pilot/`; authentication reads the session and membership from that same namespace. Session cookies are host-only, Secure and scoped to the pilot API path. Run the rehearsal on a single application instance with a writable volume.

## Evidence from the local route tests

| Check | Result |
| --- | --- |
| Two simultaneous website submissions | Both passed. Each owner received only their own brand's consented enquiry. |
| Staff signup, owner approval and assignment | Both passed. The same test email could register independently in each workspace. |
| Agent conversion and workspace | Both passed. Each agent workspace returned its corresponding client brief. |
| Cross-brand sessions, credentials and record IDs | Rejected. This covered owner and agent sessions, owner sign-in, enquiry assignment, conversion and staff approval. |
| Cross-origin write, unknown host and ambiguous setup | Rejected. A forwarded host was ignored, and disabled or duplicate-ID configuration created no files. |

Run `npm test -- SaasSharedDeployment SaasBrandStoreBoundary` from `apps/dashboard` to repeat the route and storage rehearsals.

## Remaining acceptance checks

The [browser and rollout rehearsal](BROWSER-AND-ROLLOUT-REHEARSAL.md) covers the pilot page, staff playbook, owner export and a synthetic volume restore. Hosted ingress, production migration, wider workflow approvals, CRM sync and confirmed viewing booking are tracked in the [acceptance criteria](PILOT-ACCEPTANCE.md).
