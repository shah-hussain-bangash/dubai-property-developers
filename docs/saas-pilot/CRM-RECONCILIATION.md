# Pilot CRM reconciliation

An owner can open an assigned website enquiry in the pilot portal and select **Sync or check CRM lead**. The operation uses the configured brand's EspoCRM destination. It requires an open assignment and enquiry-only contact permission. It sends the customer name, the available preferred contact detail, and a stable external reference. Free-text messages, internal notes and budgets stay in the portal. This operation does not send follow-up.

## Set up a sandbox

1. Use a separate EspoCRM sandbox HTTPS origin and restricted API user for each pilot organization. Allow that user to list and create Lead records and read the external reference. Use synthetic contacts for this rehearsal. Verify the destination has no outbound automation for these records.
2. Create a Lead text attribute named `cPilotEnquiryKey` with at least 78 characters, with exact lookup and a unique database index on that attribute alone. Leave record counting enabled on Lead. Verify the index and the API user's field visibility on the sandbox. [Lead REST operations](https://docs.espocrm.com/development/api/crud/) · [Database indexes](https://docs.espocrm.com/development/db-indexes/)
3. Set server-only `DUBAI_PORTAL_SAAS_CRM` as an object keyed by the IDs in `DUBAI_PORTAL_SAAS_PILOT`; each entry needs `origin` and `apiKey`. An origin is a canonical HTTPS origin without a path or trailing slash. Store real keys in the deployment's secret configuration. Omit the setting to keep the feature off.
4. On the pilot page, sign in as the owner and sync an eligible synthetic enquiry. Verify that the sandbox shows one Lead with the matching external reference. Repeat the action and record the resulting CRM ID and count. Repeat for the second brand and check that the lead and reference appear only in its own sandbox.

## Retry and rollback

The stable reference is `dpd-<organization-id>-<enquiry-id>`. The portal looks up that exact reference first. It writes a durable attempt marker on the pilot volume before its one create request. If a transport error occurs or the response is inconclusive, it looks up the same reference again. Later requests for that enquiry only reconcile. Duplicate matches stop for operator review.

The pilot volume must support synchronizing directories as well as files. Native
Windows directory synchronization can return `EPERM`; CRM creation is not supported
on that storage. The owner receives an explicit storage error before a CRM create
request is sent. Run this optional integration on a supported Linux/container volume
and verify its durability behavior before a provider rehearsal. Do not bypass the
directory synchronization requirement to make a demo pass. A failed marker flush
retains the attempt so a later retry cannot create another lead.

Automated route checks probe the disposable test volume: supported storage runs
the complete create/reconcile scenario, while unsupported storage must return the
storage error with zero creates for both organizations. Both paths continue the
ownership, viewing, follow-up and opt-out checks. Separate injected-failure tests
exercise the durability refusal on every platform. A passing unsupported-storage
check is evidence of safe refusal, not working Windows CRM synchronization.

A pending outcome can also mean the provider never committed. Review the exact reference in the sandbox and investigate the original request before creating anything manually. Preserve the `crm-attempts` directory with the organization data during volume restores and rollback. If restoring a pre-sync snapshot, reconcile against the sandbox and restore the later attempt markers before re-enabling CRM. Retain the provider unique index across restores.

## Evidence

The local route test used the real pilot sessions, two isolated organizations and a simulated EspoCRM HTTP transport. Cedar's simulated lead committed before the response was lost, and became visible on the next retry. Pearl received simultaneous requests. Each brand issued exactly one create and reconciled to its own lead ID. The test also rejected a cross-brand enquiry ID, an agent session, a closed enquiry, and multiple matching provider records.

The local Chromium rehearsal also used two separate loopback HTTPS CRM fixtures. The Cedar fixture stored the lead, dropped the connection and delayed lookup visibility. The portal displayed a pending outcome, then recovered the original lead on retry. Both fixtures kept one lead after the pilot stores were migrated and the CRM action was replayed. An opt-out on the migrated Pearl enquiry blocked the next CRM action before any provider request.

Live sandbox acceptance remains pending.

[Back to pilot acceptance](PILOT-ACCEPTANCE.md)
