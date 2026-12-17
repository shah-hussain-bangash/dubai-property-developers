# Authority and data contracts

10 December 2026. This is the target commercial contract, not a statement that its
roles, migrations or shared data paths are already deployed. The [matrix](README.md)
distinguishes existing evidence from release gaps.

## Current authorities and migration target

| Record | Existing local authority | Commercial contract / migration gate |
| --- | --- | --- |
| Organization and membership | Pilot host configuration, per-brand `members.json` and access records; separate Python organizations/users/roles | PostgreSQL organization/membership is authoritative after an approved cutover. Host identifies brand, not authorization. Verified issuer/subject maps to active membership on every request. |
| Published property/media | Portal property/publication records and private photo directory; separate Python property catalog/models | Organization-scoped property/publication IDs and private object references. Decimal monetary amount plus explicit AED currency. Published snapshots retain version/source. |
| Enquiry | Portal `agent-portal.json` enquiry/receipt; separate Python lead repository | Immutable organization/source/enquiry ID and receipt key; unique `(organization, source, receipt)`. Qualification is a versioned projection, not a second customer identity. |
| Permission | Portal enquiry permission plus pilot email-wide checks; separate tool/workflow snapshots | Append-only purpose/channel/source/time events linked to the organization/contact/enquiry, with current projection. Service-response permission is not marketing permission. Withdrawals fence queued work before delivery. |
| Assignment and brief | Portal enquiry owner/client link and agent-scoped brief | Tenant-scoped assignment history and brief with source-enquiry FK. Versioned writes; no orphan or cross-tenant owner. |
| CRM record | Provider owns its external lead; pilot keeps stable source key/attempt marker | App owns intent/receipt/reconciliation state; provider owns external status. Unique tenant+provider+source key. Unknown outcomes reconcile before any repeated create. |
| Booking | Pilot viewing array; separate agent task planner and calendar provider | One app booking aggregate with tenant/property/enquiry/agent FKs, version and history. Tasks/reminders reference it; provider events are projections. |
| Follow-up/delivery | Pilot local capture; Python approvals/actions and providers | Explicit reviewed intent and durable delivery/outcome, current permission/version gate, stable idempotency key, authoritative provider status on uncertainty. A capture is never a send. |
| Audit/exports/reporting | Portal audit entries and Python audit/execution surfaces | Tenant-scoped, actor-attributed events and permission-limited snapshots; redacted logs. Reports read canonical IDs and timestamps, not invented dashboard totals. |
| Subscription/entitlement | Missing | App entitlement projection per organization, versioned from verified provider events. Provider owns payments; no card details or property transactions in app storage. |

Do not synchronize these stores bidirectionally or auto-link contacts/accounts by matching email.
Before cutover, freeze the source snapshot, map organization/source IDs explicitly, reconcile
counts/ownership/permission/duplicates, import into an isolated candidate and invalidate old sessions.
Retain originals and rollback mapping; reconcile records received during the pilot window before
resuming an old snapshot. The existing native migration tool moves portal files between isolated
roots; it is **not** the proposed PostgreSQL migration. No primary data migration was run here.

## Target role permissions

All staff access below is to an active membership in the selected organization. Agent access is
additionally assignment/ownership-scoped. The application verifies this on reads, writes, exports,
files, knowledge, search, approvals and queued execution; UI hiding is not authorization.

| Actor | Allowed critical journeys | Explicit boundary |
| --- | --- | --- |
| Platform operator | Provision/suspend organizations, inspect operational metadata, audited recovery | No default customer content, tenant impersonation or outreach. Break-glass access needs explicit scope, expiry, reason and audit. |
| Organization owner/admin | Onboard brand, verified staff invitations/roles, publication review, assignment, approved integrations, subscription, controlled export/deletion | Own organization only; cannot grant platform authority or self-certify provider/legal acceptance. |
| Sales manager | Review/publish properties, qualify/assign leads, review follow-up, manage bookings/exceptions and aggregate outcomes | No billing/identity/security-policy administration or unrestricted organization deletion. |
| Sales agent | Maintain own properties, submit publication, work assigned enquiries/briefs, draft follow-up, propose/reschedule assigned viewings | No self-approval of gated outreach, staff role grants, cross-agent records or hidden/stale source use. |
| Read-only auditor | Approved own-organization audit/outcome views and authorized redacted exports | No state changes, delivery, approval decisions, private-secret access or automatic bulk PII access. |
| Public enquirer | Read published property snapshots, submit permissioned enquiry, receive an opaque receipt | Cannot select a tenant by payload, enumerate receipts or obtain staff/client records. Authenticated history uses server identity. |

The existing Python `Role.ADMIN` is not automatically a platform operator; `VIEWER` is not yet
the specified auditor. The portal's owner/member/operator vocabulary is not a six-role commercial
implementation. A permission migration must explicitly map both vocabularies and default unknown
memberships/roles to refusal. Never import role choices from invitation redemption input.

## Required contract tests before cutover

- Two organizations with repeated email/source IDs must remain distinct across every surface.
- Invitation issuer/recipient/role/org/expiry/revocation/single use are bound server-side.
- Membership suspension/revocation fences sessions, exports, queued approvals and background jobs.
- Tenant-qualified FKs and uniqueness protect assignment, bookings, knowledge and provider records.
- Concurrent updates reject stale versions; replay returns the original outcome, not a second record.
- Frozen migration snapshots reconcile all record counts, links, permissions and duplicate decisions;
  a rollback rehearsal accounts for pilot-period records and encrypted key recovery.

These are release acceptance criteria; unimplemented tests are not reported as passing.
