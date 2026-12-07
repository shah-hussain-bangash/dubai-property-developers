# Two-brand migration rehearsal

The migration tool imports two stopped, native dashboard workspace snapshots into a new pilot data root. Each input is mapped explicitly to a configured brand ID. An existing destination, duplicate enquiry references, missing owners and inconsistent links stop the import.

## Prepare and verify the candidate

1. Have the data owner approve the source-to-brand mapping. Stop writes before taking the two consistent snapshots. Retain the original data roots independently.
2. Use an operator-controlled Linux directory with protected permissions. Each source needs native `members.json` and `agent-portal.json`. Preserve a pilot's existing `saas-pilot/<id>` directory layout and ID when it contains CRM attempt markers.
3. Create the candidate in a previously unused path. Use a private parent directory with space for both workspaces.

```sh
node apps/dashboard/scripts/saas-pilot-migrate.mjs /private/stage/candidate \
  cedar=/private/snapshots/cedar pearl=/private/snapshots/pearl
```

4. Review the per-brand counts for enquiries, assignments, opt-outs, clients, follow-ups, viewings and CRM attempts. Start only the isolated candidate with its own owner configuration and correct volume ownership. Check both brand exports and open sampled client links, follow-up receipts and bookings. Verify that old sessions are rejected and each brand can sign in again.
5. Keep the original route and snapshot available until the owner accepts the reconciliation. Record the switch time and track any records received after it. If rollback is needed, pause new intake on the candidate, reopen the original route, and reconcile those later records before reusing the candidate.

The tool preserves native member records and existing password hashes, access decisions, business records and linked references. It clears live sign-in sessions, temporary account links and enquiry tickets. The candidate therefore contains sensitive data and belongs in the same protected storage tier as the source. The tool is intended for native snapshots. Other CRM, CSV and external records need their own approved field and identity mapping.

## Local evidence

The Chromium rehearsal used two fictional brands, each with an enquiry, an assigned agent, a client brief, a local email follow-up receipt and a confirmed viewing. Both imported workspaces reopened with their original enquiry references, follow-up receipts and viewing references. Old owner sessions were rejected and new sign-ins succeeded. The rehearsal then disabled pilot intake and reopened the original volume, where both source enquiry references were still present.

The migration script tests separately covered opt-outs, CRM attempt markers, transient access removal, duplicate IDs, missing ownership, brand-ID changes with existing CRM markers and protection against overwriting an existing destination.

Customer migration acceptance still needs an approved staging copy, owner-reviewed mappings and a cutover window.

[Staging rollout](STAGING-READINESS.md) · [Pilot acceptance](PILOT-ACCEPTANCE.md)
