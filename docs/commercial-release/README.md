# First commercial release: scope and acceptance

Audit date: 10 December 2026. Baseline PR #87: `2714c2e94a11972ec2a67f8a07d05f76ccb0561f`;
main: `4a8f674d4460caaaa7eb58ffc2059e64f3bf6a25`. Both were rechecked through GitHub.
PR #87 remains open and unmerged. Its 11 CI jobs and dependency review passed at that
baseline, including the frontend build. Green jobs do not turn skipped or expected-failure
tests into passes. Other open PRs #88–#93 are dependency updates; no merge is assumed.

This commercial target supersedes the earlier local-only *development target*, not its
historical evidence. No production deployment or customer activation is accepted here.
The user has confirmed that approved provider sandbox accounts are not available yet.
Continue with isolated synthetic data and labelled mocks; retain external acceptance gates.

## Bounded release

M1 development has started with the [membership/invitation storage foundation](MEMBERSHIP-FOUNDATION.md).
It is a staged repository/migration slice, not enabled onboarding, identity binding or automatic role migration.
The next slice adds [reviewed organization/first-owner setup](ORGANIZATION-SETUP.md), using
explicit platform review and existing approval records; no onboarding endpoint is enabled.
The [M1c session boundary](MEMBERSHIP-SESSIONS.md) pins verified identity mappings and membership
versions, with privileged MFA freshness checks. Provider verification and legacy cutover remain pending.
The [M1d initial enrollment service](IDENTITY-ENROLLMENT.md) joins an explicit account review to
fresh subject proof. It remains unregistered; the shared legacy sign-in paths must be gated before activation.
The [M1e ID-token verifier](OIDC-VERIFICATION.md) checks real signatures using local signed fixtures
and a mandatory one-time-state contract. No real provider, browser callback or MFA policy is enabled.
The [M1f login-attempt store](OIDC-LOGIN-ATTEMPTS.md) adds durable tenant/browser/provider-bound
state, encrypted PKCE and one-shot exchange/consume.
The [M1g mock callback](OIDC-MOCK-CALLBACK.md) adds opt-in development/test HTTP routes and a one-shot
mock code exchange through signed-token verification to existing membership sessions. Real sign-in remains disabled.
The [M1h mock key lifecycle and cutover guard](OIDC-MOCK-KEYS-AND-CUTOVER.md) adds a controlled JWKS lifecycle
and tests preventing either installer order from mixing legacy and membership modes.
The [M1i mock membership transport](MEMBERSHIP-MOCK-TRANSPORT.md) adds explicitly enabled current-session
reads, session-bound CSRF, scoped revocation/logout and dependencies for future protected business routes.
The [M1j mock staff-management surface](MEMBERSHIP-MOCK-MANAGEMENT.md) reuses current session policy
inside membership transactions for owner-only invitations, roster and versioned role/status changes.
Onboarding status is readable; public recipient redemption and creation remain disabled.
The [M1k controlled redemption rehearsal](INVITATION-CONTROLLED-REDEMPTION.md) adds signed recipient-email
proof bound to server organization/client and one reviewed transaction for invitation, membership and
identity enrollment. It has no public endpoint; current operator approval is required.
The [M1l protected recipient transport](RECIPIENT-MOCK-ACCEPTANCE.md) adds durable purpose-bound
intent and explicit same-origin acceptance for development/test mocks only. The callback grants no
access; success requires fresh normal member sign-in. Public activation remains pending.
The [M1m local review page](RECIPIENT-REVIEW-UI.md) adds an explicit opt-in HTML confirmation UI
with actual Chromium desktop/mobile checks using labelled memory/fake persistence. A combined durable
database/browser/member-sign-in acceptance is recorded separately below.
The [M1n durable browser journey](RECIPIENT-DURABLE-BROWSER.md) joins actual Chromium, disposable
PostgreSQL, controlled recipient redemption and fresh owned member sessions for two organizations.
Its provider and operator MFA remain synthetic; public activation and real provider acceptance remain pending.
The [M1o durable access cases](RECIPIENT-DURABLE-ACCESS.md) verify owner invitation revocation,
membership suspension/reactivation and interrupted HTTP acknowledgement after real commit. Five
exact browser cases are now required in CI; operator reconciliation remains test-side inspection.
The [M1p protected operator review](INVITATION-OUTCOME-REVIEW.md) adds an allowlisted,
fresh-authenticated and audited outcome inspection API/page for local mocks. Six exact browser
cases are now required in CI. It never retries acceptance or issues a member session.
The [M1q local operator authentication contract](OPERATOR-LOCAL-AUTHENTICATION.md) replaces
static test-cookie authentication with bounded, expiring and revocable synthetic sessions.
The real browser review now verifies denial and hidden results after session revocation.
The [M1r durable operator-session foundation](OPERATOR-DURABLE-SESSIONS.md) adds reviewed,
tenant-scoped PostgreSQL sessions with atomic issue/revoke audits and an empty staged migration.
It is not selected by application startup or the existing browser fixtures.
The [M1s durable operator review browser acceptance](OPERATOR-DURABLE-REVIEW-BROWSER.md) adds an
explicit local installer and verifies the actual page with PostgreSQL operator sessions,
cross-organization denial, revocation and exact expiry. Seven named browser cases are required in CI.
The [M1t reviewed operator replacement controls](OPERATOR-REAUTHENTICATION-RECOVERY.md) add
fresh-proof reauthentication and separately reviewed expired/revoked-session recovery, with
one-use durable receipts and atomic audits. No public recovery or credential-issuance endpoint is enabled.

Serve agencies and developer sales teams with separately authorized organizations and brands.
The release must complete one traceable journey in each of two organizations:

onboarding → published property → enquiry and permission → qualification and assignment →
one reconciled CRM lead → reviewed follow-up → property-linked viewing → outcome report.

Include organization owner/admin, sales manager, sales agent and read-only auditor;
platform operations has separately audited authority. Public enquirers can view published
properties and submit enquiries without acquiring staff access. See the
[authority/permission contract](AUTHORITY-AND-PERMISSIONS.md).

Exclude purchases, deposits, contractual property reservations, investment guarantees,
unreviewed autonomous outreach and additional channels/agents introduced only for feature count.
SaaS subscription payments are separate from property transactions. Arabic/English supplied
knowledge and RTL verification are release criteria, not claims about the present UI.

## Capability and acceptance matrix

V = implemented and verified within the stated evidence scope; U = implemented but awaiting
the named verification; S = mock/local reference/sandbox only; M = missing; A = requires
customer access, accountable ownership or approval. A row can have separate local and external states.

| Capability | State | Actual baseline and remaining acceptance |
| --- | --- | --- |
| Website intake, receipt replay and listing snapshot | V, local | `PublicEnquiryForm`, `agentPropertyStore`, `ConnectedEnquiries` and publication tests; no cross-store production intake contract yet. |
| Contact permission and assigned brief | V, local | Portal enquiry retains source, permission and owner; staff approval, optimistic versions and brief conversion have local tests. This is not a channel/purpose event ledger. |
| Property draft/review/publish/archive/media | V, local; U, commercial | `PropertyManager`, publication store/tests; first-release decimal currency, bilingual fields, advert permits and shared-database migration remain unaccepted. |
| Two brands in one portal process | V, local | `portalOrganization.ts`, `SaasSharedDeployment`, `SaasBrandStoreBoundary`; host selects a configured namespace and sessions are checked there. Requires trusted ingress, one instance and private files. |
| Self-service organization lifecycle | M for self-service; U for staged setup | M1a membership/invitation storage and M1b reviewed organization/first-owner services are in review, with separate local/CI evidence. No onboarding route, production identity/MFA binding, full legacy-account import, controlled deletion or suspension of all queued work is enabled. |
| Six-role commercial authorization | M | Portal has owner/member/operator access; Python has its own role vocabulary. They do not implement the complete commercial matrix. |
| Production identity, privileged MFA and recovery | U/A | Staged membership sessions, reviewed enrollment, signed-token verification, durable browser-bound PKCE/state and M1g opt-in mock-only callback routes with M1h mock key refresh/invalidation, a symmetric installer guard and M1i scoped session/CSRF/logout transport with M1j staff management and M1k server-only reviewed recipient redemption. Hosted provider/MFA/key acceptance, platform enrollment/recovery and legacy/session/request/job cutover remain pending. Legacy sessions are not converted. |
| Durable Python lead and workflow history | V, repository tests; U, release | PostgreSQL repositories/migrations exist. M0 below closes unsafe configuration/startup; it does not make all other stores durable. |
| Durable portal production storage | M | Per-brand JSON stores and single-process locks remain a local reference. No shared transactional customer database is wired to these routes. |
| CRM reconciliation | S/A | EspoCRM adapter and stable pilot source key/attempt marker have simulated lost-response/concurrency tests. Native Windows refuses unsupported directory durability. No approved provider acceptance. |
| Reviewed communication | S/A | Gateway approvals/permission tests and pilot capture receipts exist. A captured pilot email receipt sends no message. Real delivery and authoritative uncertain-send reconciliation remain pending. |
| Durable job publication | U | Encrypted transactional outbox, dispatcher and authenticated PostgreSQL processor exist, but the running worker does not compose them. Do not introduce a second outbox. |
| Recovery fencing/publication gap | M, release blocker | Four recorded expected-failure recovery cases remain visible. `test_recovery_publication_gap.py` demonstrates PostgreSQL takeover before Redis generation publication. Isolated Redis fencing is not a complete protocol. |
| Viewing confirmation and collision checks | V/S, local | Pilot holds enquiry/agent/time/location; agent overlap and duplicate confirmation tested. It lacks a mandatory property FK, atomic reschedule, reminders and full outcome history. |
| Operational exception queue and linked reporting | M | Separate logs/statuses exist; no unified tenant-scoped actionable queue and complete journey report. |
| Subscriptions and entitlements | M/A | No commercial plan/trial/seat/usage/cancellation state machine or signed payment webhook projection is wired. |
| Supplied-source answers/citations/abstention | V, local | Assigned-source retrieval and separate evaluations; lexical extraction and optional ranking are distinct from actual model generation. No general production model-quality certification. |
| Reviewed AI summaries/drafts | S/U | Existing deterministic/agent workflows and approval gates; frozen Arabic/English model/corpus/prompt/usage/latency acceptance remains required. |
| Cross-tenant privacy surfaces | V on tested paths; U overall | Existing source, approval, export and record boundary tests; no blanket claim for files, jobs, caches, search or all production routes. |
| Export, deletion and retention | U/M | Local owner/source exports and snapshot rehearsals exist; complete commercial subject requests, retention enforcement and controlled organization deletion are missing. |
| Responsive/accessible product UI | V on historical checks; U overall | Existing local screenshot/mobile evidence; anonymous Admin sign-in and demo guide were inspected during this audit. No new signed-in journey, screen-reader or complete RTL acceptance. |
| Backups, migrations and restore | V, synthetic/local; U/A, production | Existing native two-brand migration and backup rehearsals. Shared-database migration, independent encrypted key recovery, deployed rollback and real reconciliation remain gates. |
| Infrastructure and operations | U/A | Docker/Compose/Caddy, health and CI exist. No current approved staging host, cost/region/data-location decision, SLO measurement, alert ownership or final image/deployment record. |
| Actual adoption/customer outcomes | A | Existing scorecard is intentionally pending. Agree cohort/targets/owners before measuring real response, conversion or adoption. No savings or outcomes invented. |

The primary inspected sources are `apps/dashboard/src/lib/{agentPropertyStore,portalOrganization,
pilotCrm,pilotFollowUp,pilotViewing}.ts`, `workflows/runtime.py`, `core/config/settings.py`,
`core/security`, `database/models`, migrations `0001`–`0010`, worker/outbox/recovery code,
`.github/workflows/ci.yml`, focused tests and the existing [pilot acceptance](../saas-pilot/PILOT-ACCEPTANCE.md).
The older architecture document describes an earlier foundation and is not a current completion claim.

## Reviewable milestones and exit gates

| Milestone | Exit criteria |
| --- | --- |
| M0: release data-safety gate (this change) | API and worker reject memory lead/history stores or skipped dependency checks outside development/test. PostgreSQL and Redis must answer bounded startup probes before work; failures are sanitized, with no fallback. This is necessary, not sufficient for production. |
| M1: trusted organization onboarding | Durable organization/membership/invitation model and API; verified invitation redemption, revocation, suspension, privilege tests, MFA for privileged roles and audited platform operations. Bind verified issuer/subject to active internal membership; never trust a client organization ID or an email match. |
| M2: one authoritative property/enquiry journey | Rehearse portal→PostgreSQL mapping with source IDs, money/currency, permission events, owners and counts. Complete publication → enquiry → qualification → owned brief in two organizations. Client navigation protects unsaved work. No dual authoritative writes. |
| M3: durable, reviewed external work | Wire existing publisher/dispatcher/authenticated consumer only after crash, replay and fencing invariants pass. Resolve all release-critical xfails. Test CRM/messages with local contract doubles first, approved provider sandbox receipts later. Withdrawal blocks queued delivery. |
| M4: viewing and exceptions | Property/organization/enquiry/agent FKs, availability, atomic reschedule/cancel, collision tests, reminders/outcomes and an operator exception queue. Replays and partial provider failures remain actionable. |
| M5: subscriptions | Proposed plans/quotas approved by owner; durable entitlement state, trial/seat/usage/cancellation, hosted Stripe sandbox checkout, authenticated/deduplicated/out-of-order webhook handling and reconciliation. No live charging. |
| M6: release evidence and adoption | Frozen bilingual AI evaluation, accessibility/RTL, realistic load, observability/alerts, encrypted restore/key recovery, migration/rollback, and the full two-organization journey tied to one final revision/image/configuration. Actual environment and sign-off remain required. |

Proposed *test workload*, not a capacity or commercial promise: two organizations, ten staff each,
100 published properties and 500 synthetic enquiries per organization, then 10 read requests/second
for 15 minutes plus concurrent enquiry/booking writes. Proposed goals: p95 own-service reads under
750 ms and intake acknowledgement under 1.5 seconds, excluding provider delay; zero duplicate
accepted receipts, cross-tenant disclosures or double-confirmed agent slots. Agree targets before
running, report measured percentiles/errors/resources and revise limits from evidence. No results yet.

## Adoption and decision records

Reuse [pilot acceptance](../saas-pilot/PILOT-ACCEPTANCE.md),
[scorecard](../saas-pilot/PILOT-SCORECARD.md),
[migration rehearsal](../saas-pilot/MIGRATION-REHEARSAL.md),
[sign-off](../saas-pilot/PILOT-SIGNOFF.md) and
[transition/adoption](../saas-pilot/TRANSITION-AND-ADOPTION.md); do not replace their pending customer values.
Each milestone records exact tested revision, commands/results, failures/skips, evidence and next deliverable.

Next deliverable after M1t replacement controls: actual local browser acceptance of reviewed
replacement/recovery with fresh cookie and CSRF handling; external identity/MFA acceptance remains pending.
Provider/MFA acceptance, platform enrollment/recovery, legacy/session/request/job cutover, full reconciliation
and organization lifecycle acceptance remain gates.
External acceptance remains pending; implementation continues locally.
See [provider, configuration and operational decisions](FOUNDATION-DECISIONS.md).
