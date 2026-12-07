# SaaS pilot acceptance and measurements

[Executive brief](EXECUTIVE-BRIEF.md) · [Transition and adoption](TRANSITION-AND-ADOPTION.md) · [Hosted sign-off](PILOT-SIGNOFF.md) · [Scorecard worksheet](PILOT-SCORECARD.md)

Use two fictional organizations with separate users in a disposable environment. Pin the application revision and record the active storage and provider modes. Start with local fixtures, then request access to a CRM and booking sandbox for the external integration checks. The [verified local run](../verification/website-operations-local-2026-11-24.md) provides the baseline for an enquiry through assignment and brief creation. [Integration setup and provider limits](../development/integrations.md)

| Check | Pass condition | Evidence to retain |
| --- | --- | --- |
| Trusted brand intake | Each website submits into its intended organization. The saved enquiry retains source and permission. | Two receipts and corresponding scoped records. |
| Organization isolation | Authorized users can open their own records. Users in the other organization have no access to those enquiries, briefs, knowledge, exports or approvals. Test list and detail access where each surface exists. | Per-surface results including any untested paths. |
| CRM sync and reconciliation | An eligible enquiry creates one lead in its assigned sandbox scope. A repeated submission or retry after an uncertain response reconciles to the same external lead. | Stable source reference and before/after counts with redacted IDs. |
| Reviewed follow-up | The workflow checks current permission before delivery. Opt-out blocks further outreach. | Agent decision and sandbox receipt or recorded refusal. |
| Viewing booking | A confirmed test viewing links back to the original enquiry and owner. A duplicate confirmation counts once. | Booking reference, linked enquiry and state history. |
| Migration and rollback | Imports reconcile by count, owner and permission. Operators can return to the former route and account for pilot-period records. | Reconciliation, elapsed rollback time and accountable owner. |

Record each outcome as passed, failed or pending with the tested revision and evidence link. Existing mock and local checks are supporting evidence. The [separate-store rehearsal](TWO-BRAND-REHEARSAL.md) passed. The [shared-deployment API rehearsal](SHARED-DEPLOYMENT-PILOT.md) passed for consented intake, staff access, assignment and client brief conversion. The [two-brand browser rehearsal](BROWSER-AND-ROLLOUT-REHEARSAL.md) passed locally for the same journey, the staff playbook, the owner export and synthetic volume restore. The [CRM reconciliation rehearsal](CRM-RECONCILIATION.md) passed locally with a simulated provider for delayed visibility after a lost response, concurrent retries and brand separation. The [reviewed email follow-up](REVIEWED-FOLLOW-UP.md) passed locally for owner approval, receipt replay and opt-out enforcement at capture. The [viewing booking rehearsal](VIEWING-BOOKINGS.md) passed locally for scoped confirmation, duplicate retries, collision checks and snapshot recovery. The [staging rollout and HTTPS preflight](STAGING-READINESS.md) passed through local Caddy with two brands. The [migration rehearsal](MIGRATION-REHEARSAL.md) imported both synthetic native workspaces, rejected old sessions and reopened the original volume during rollback. Wider isolation surfaces, hosted ingress, customer migration and provider sandbox checks remain pending.

## Workplace scorecard

Use comparable baseline and pilot windows with the same channels, operating hours and follow-up period. Agree on the target before collecting results. Record the cohort size, exclusions, data source and accountable owner. Publish approved aggregate results.

| Measure | Definition |
| --- | --- |
| First-response time | Median and 90th percentile from enquiry receipt to first human-reviewed response. Show unanswered leads separately. |
| Booking conversion | Unique eligible enquiries with a confirmed viewing divided by unique eligible enquiries. |
| Agent adoption | Assigned agents who complete at least one eligible workflow step divided by all assigned pilot agents. |
| CRM reconciliation | Eligible enquiries linked to exactly one correct CRM lead divided by all eligible enquiries. Separate missing and duplicate outcomes. |
| Contact-permission exceptions | Count blocked attempts and report confirmed outreach after opt-out separately. Investigate any confirmed violation before expansion. |
