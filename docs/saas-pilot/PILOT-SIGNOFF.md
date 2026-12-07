# Hosted pilot sign-off

**Decision status: pending.** The repository records a two-brand local rehearsal and synthetic migration through commit `da37fb3`. The proposed customer rollout starts with one brand after both staging workspaces have been verified and the sponsor has approved the scope.

## Evidence and approvals

Use the exact staging revision and run date for every acceptance check. Link the redacted evidence and record the accountable approver. Roles below are proposed until the sponsor assigns them.

| Gate | Local evidence | Hosted evidence required | Proposed approver | Status |
| --- | --- | --- | --- | --- |
| Deployment and tenant isolation | Both fictional brands completed the browser workflow. The pilot passed local Caddy HTTPS checks. | Approved staging host and two dedicated DNS names. Save the successful preflight for the deployed revision. Verify both staff roles, host and record boundaries, and any extra surfaces enabled for the rollout. | Platform and security leads | Pending |
| CRM reconciliation, if enabled | A simulated lost response recovered the original lead ID. Concurrent requests created one lead per brand. | An authorized sandbox per tested brand. Compare counts, exact enquiry references and recovered lead IDs after retries. | CRM owner | Pending |
| Reviewed email, if enabled | A post-approval opt-out blocked local capture. Repeated capture returned one receipt. | An authorized email sandbox and delivery integration. Record the provider receipt for an approved test message and prove that an opt-out before send blocks delivery. | Sales operations and privacy reviewer | Pending |
| Viewing calendar, if enabled | Each brand preserved its local booking reference across retries and restore. | An authorized booking sandbox and calendar integration. Verify one linked provider event per local booking reference, including cancellation. | Sales operations | Pending |
| Data migration and rollback | Both synthetic native snapshots restored. Old sessions were rejected. Rollback reopened the source workspaces. | Approved staging copy and brand mappings, count and link reconciliation, rollback duration, and a record of any writes made during the switch. | Data owner and release owner | Pending |
| Measurement and support | The scorecard definitions are ready. | Approved scope, baseline window, thresholds, support owner and rollback decision owner. | Business sponsor | Pending |

For an integration marked out of scope by the sponsor, record the exclusion and verify its customer-facing workflow stays disabled before opening intake.

## Decision record

| Field | Entry |
| --- | --- |
| Decision | Pending |
| First customer brand and approved channels | Pending |
| Staging hostnames and tested revision | Pending |
| Approved provider scope | Pending |
| Sponsor, release owner and rollback owner | Pending |
| Start date and review date | Pending |
| Hosted evidence and exceptions | Pending |

Record one decision after reviewing the gates. **Approve** opens the agreed brand and channels. **Hold** records the blocking evidence and its owner. **Rollback** pauses pilot intake, reopens the prior route and reconciles writes from the pilot period. A confirmed cross-brand exposure or unauthorized outreach triggers a pause and investigation.

[Acceptance criteria](PILOT-ACCEPTANCE.md) · [Staging runbook](STAGING-READINESS.md) · [Migration rehearsal](MIGRATION-REHEARSAL.md) · [Measurement worksheet](PILOT-SCORECARD.md)
