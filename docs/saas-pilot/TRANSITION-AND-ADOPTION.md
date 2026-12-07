# SaaS transition and adoption plan

[Executive brief](EXECUTIVE-BRIEF.md) · [Pilot acceptance](PILOT-ACCEPTANCE.md)

## Current and target states

The current diagram follows the verified local workflow. During discovery, map which system owns each record, including the portal enquiry store and the API lead store.

```mermaid
flowchart TD
  A["Website enquiry"] --> B["Receipt and contact permission"]
  B --> C["Admin assignment"]
  C --> D["Agent-owned client brief"]
```

The proposed target extends this workflow with organization-scoped intake and a measurable booking outcome.

```mermaid
flowchart TD
  A["Brand websites"] --> B["Organization-scoped intake"]
  B --> C["Agent workspace and permission record"]
  C --> D["CRM sync and reviewed follow-up"]
  D --> E["Viewing outcome and reconciliation"]
```

| Phase | Work | Evidence and proposed owner |
| --- | --- | --- |
| Discover | Inventory sites, fields, permissions, duplicates, ownership and baseline volumes. Set migration and adoption thresholds. | Source-to-target map and agreed scope. Business sponsor and architect. |
| Rehearse | Use two fictional brands. Import a representative synthetic sample. Test duplicate and conflicting rows, permission retention, and rollback. | Reconciled counts and an independently reviewed access matrix. CRM and security owners. |
| Pilot | Route an approved portion of one brand's traffic. Train the agents and review exceptions daily. Keep the original process available. | Outcome scorecard, exception ownership and sponsor review. Sales operations. |
| Cut over | Switch routing after pilot approval. Account for in-flight enquiries. Recheck permission and assignment on the new path. | Signed decision, agreed support ownership and rollback evidence. Sponsor and operations. |
| Retire | After the agreed stabilization window and retention approval, archive required records, remove old routing and revoke obsolete access. | Archived records remain retrievable and no new enquiries depend on the retired route. Operations and records owners. |

Pause the new route if permissions, ownership or counts fail to reconcile. Resume the previous intake path, record records received during the interruption, and resume sync only after the accountable owner approves reconciliation. Preserve stable references and permission history if records are reprocessed.

Maintain an architecture decision register with the decision, alternatives, rationale, owner, approval date, evidence link and reassessment trigger. Start with organization identity, portal-to-CRM ownership, and migration rollback. [Existing architecture](../../ARCHITECTURE.md) · [Recovery notes](../portal_encrypted_recovery.txt)

## ADKAR adoption plan

| Stage | Pilot activity |
| --- | --- |
| Awareness | Have the sponsor explain why enquiry ownership and contact permission are changing. |
| Desire | Ask agents to identify handoff problems and select a pilot champion. |
| Knowledge | Train agents on assignment, permission-aware follow-up, booking and escalation. |
| Ability | Observe agents carrying out the workflow and resolving a sync or opt-out case. |
| Reinforcement | Review the scorecard and exceptions weekly. Assign fixes and report progress to agents. |
