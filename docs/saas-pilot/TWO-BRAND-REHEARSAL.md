# Two-brand enquiry rehearsal

The disposable check ran against application revision [`03e157a`](https://github.com/shah-hussain-bangash/dubai-property-developers/commit/03e157ac3b784cc1bce94605cf9519e4d471f701). It used two fictional brands with separate `DUBAI_PORTAL_DATA_DIR` directories, the same synthetic agent ID and the same fictional customer email. Each brand submitted a property enquiry, retained enquiry-only permission, assigned the enquiry to its agent, and converted it to an owned client brief.

| Check | Result |
| --- | --- |
| Enquiry-to-brief in both configured stores | Passed |
| Admin intake in each configured store | Returned only that store's enquiry |
| Agent view in each configured store | Returned only that store's enquiry and client brief |
| Focused suites | 37 passed across three files, including the new rehearsal |
| Dashboard TypeScript check | Passed |

Run from `apps/dashboard` after installing locked dependencies:

```bash
npm test -- src/__tests__/SaasBrandStoreBoundary.test.ts src/__tests__/ConnectedEnquiries.test.ts src/__tests__/ConnectedEnquiryViews.test.tsx
npm run typecheck
```

## Shared SaaS boundary

The current [public enquiry handler](../../apps/dashboard/src/lib/enquiryApi.ts) validates the origin and submission, then sends it to the configured portal store. The [enquiry record](../../apps/dashboard/src/lib/enquiryWorkflow.ts) has no organization identifier. The [portal store](../../apps/dashboard/src/lib/agentPropertyStore.ts) gives the admin an inbox for the configured store and scopes the agent view to assignments within it. The [PostgreSQL lead repository](../../database/repositories/postgres_lead_store.py) scopes its own operations by organization. Treat that as a separate persistence path until there is evidence connecting it to website intake.

The test changes directories in a single process. It verifies storage separation, and leaves shared deployment, host routing, identity binding and provider calls untested. A shared pilot requires organization identity derived from trusted website configuration at intake and authenticated membership for staff. Carry that scope through enquiry, receipt, brief and audit writes, then verify positive and negative read/write cases for two organizations using one deployment. CRM synchronization, booking, and workplace measurements still need their own checks.
