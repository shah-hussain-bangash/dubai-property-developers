# Two-brand browser and rollout rehearsal

The standalone Next.js build ran behind a loopback HTTPS proxy with two fictional hostnames. Each brand used the same deployed code, its own staff sessions and a separate data namespace. Open `/saas-pilot` on a configured hostname to use the enquiry form and staff portal. The pilot page and APIs are off by default.

## Verified results

| Check | Evidence |
| --- | --- |
| Customer enquiry | Cedar and Pearl each received a confirmation reference. The owner export showed one website enquiry with enquiry-only contact permission for each brand. |
| Staff approval and assignment | Each test agent registered, requested access and was approved by their own owner. The owner assigned the corresponding enquiry and the agent created a client brief through the UI. |
| Knowledge and downloads | Each approved agent saw their brand's configured playbook. The owner downloaded their brand's enquiry JSON. An agent requesting that export received HTTP 403. API tests also reject cross-brand owner and agent sessions. |
| Synthetic restoration | The stopped pilot volume was copied to a fresh directory. Both owners signed in again. Both exports reconciled one record, its enquiry reference, assignment, contact permission, client link and viewing reference. |
| Route withdrawal | Restarting with an empty pilot configuration returned HTTP 404 for intake on both hostnames. The original test volume was retained through the rehearsal. |
| Provider foundations | The existing Python adapter and workflow suite passed locally. It covers mock CRM replay, calendar event creation, an EspoCRM HTTP test transport and approval-gated follow-up. Dashboard tests cover opt-out enforcement in the existing outreach flow. |

## Repeat the browser check

From `apps/dashboard`, install the dashboard dependencies and make Playwright with Chromium available. Run `npm run test:pilot-local` to build the dashboard, run the preflight and migration tests, rehearse both brands in Chromium, and run the dashboard regression suite.

To include the staging ingress rules in the same run, install Caddy and set `PILOT_CADDY_BINARY` to its executable path. This mode runs the HTTPS preflight and the full browser journey through the repository's Caddy routing rules on loopback. The rehearsal uses a temporary TLS certificate and fictional data. Both brands passed this run, including CRM replay, access denial, migration and rollback.

The browser script accepts `PILOT_PLAYWRIGHT_MODULE` and `PILOT_CHROMIUM_MODULE` for separately installed test dependencies. It requires Node.js and OpenSSL. It stops its servers and removes its temporary volumes on exit.

The route suite can be run separately with `npm test -- SaasSharedDeployment SaasPilotPortal`. Existing website pages retain their established URLs and routes.

The browser script uses separate loopback HTTPS CRM fixtures to rehearse a lost response, CRM replay after migration and opt-out enforcement. [CRM reconciliation evidence](CRM-RECONCILIATION.md)

## Browser access checks

| Staff scenario | Result in each fictional brand |
| --- | --- |
| Owner session used on the other brand hostname | Workspace access returned HTTP 401. |
| Signed-in owner requested the other brand's enquiry by reference | Follow-up, viewing and CRM routes returned HTTP 404. The CRM fixture received no request. |
| Agent awaiting approval | The workspace returned no enquiries or client briefs. |
| Approved agent with no assignment | The agent could read their own brand playbook. Enquiries and briefs were empty. Direct follow-up and viewing reads and writes returned HTTP 404. Owner-only CRM and export actions returned HTTP 403. |

The rehearsal checked that denied responses were marked as non-cacheable and contained no values from the protected record.

## Remaining customer-pilot checks

| Check | What is still needed |
| --- | --- |
| Hosted browser rehearsal | Run the [staging stack and HTTPS preflight](STAGING-READINESS.md) on an approved host with two dedicated domains, then repeat the browser check. |
| CRM reconciliation | The [owner sync and reconciliation flow](CRM-RECONCILIATION.md) passed with a simulated provider. Configure an authorized EspoCRM sandbox per brand, then verify the exact reference, record count and replay on staging. |
| Reviewed follow-up and confirmed viewing | An authorized messaging sandbox and booking provider. The [reviewed email flow](REVIEWED-FOLLOW-UP.md) captures a local receipt and blocks capture after opt-out. The [viewing flow](VIEWING-BOOKINGS.md) confirms a local 30-minute slot and reconciles retries against the original enquiry. Add outbound delivery, recheck permission at send time, and verify delivery and calendar receipts in the respective sandboxes. |
| Wider isolation and customer migration | The pilot covers its playbook, enquiry export and agent enrolment approvals. Additional knowledge, exports and workflow approvals need separate checks if enabled for customers. The [native migration rehearsal](MIGRATION-REHEARSAL.md) passed with fictional data. Repeat it against an approved staging copy with the agreed mapping and pilot-period reconciliation. |

[Shared-deployment configuration](SHARED-DEPLOYMENT-PILOT.md) · [Acceptance criteria](PILOT-ACCEPTANCE.md)
