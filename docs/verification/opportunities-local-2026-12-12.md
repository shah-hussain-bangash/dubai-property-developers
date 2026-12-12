# Current opportunities and enquiry purpose — local evidence

12 December 2026. Base revision: `c060adf9108a8a2920ddedae4ae70965d3c48f69`.

The current-opportunities page now shares the modern luxury visual system and explains the difference between published listings and illustrative investment routes. Ready property, off-plan property and development partnership cards each describe what to prepare, what to review and the next enquiry action. Links to the existing catalogue, investor guide and checklist are retained. No stock, prices, financing or delivery claims were added.

A route mismatch was identified: a partnership brief could open with the default buying purpose. Opportunity links now carry an explicit allowed purpose, and the enquiry page accepts Sale, Rent or Partnership hints. Unknown values fall back to Sale. A valid linked listing's actual purpose takes precedence over a conflicting hint. The investor guide's partnership link also retains the purpose. This changes initial form selection only; normal user choice, consent and submission validation remain in place.

## Automated checks

From `apps/dashboard`:

```text
node --max-old-space-size=1024 node_modules/vitest/vitest.mjs run src/__tests__/OpportunitiesJourney.test.tsx src/__tests__/InvestorGuide.test.tsx src/__tests__/DevelopersWebsite.test.tsx src/__tests__/PublicEnquiryPreparation.test.tsx src/__tests__/PublicEnquirySubmissionRecovery.test.tsx --maxWorkers=1 --pool=threads
node node_modules/eslint/bin/eslint.js src/features/portal/OffersPage.tsx src/features/portal/InvestorGuide.tsx src/app/enquire/page.tsx src/__tests__/OpportunitiesJourney.test.tsx src/__tests__/InvestorGuide.test.tsx
```

5 files / 39 tests passed. Six new cases cover concept/listing separation, three allowed purposes, unsupported purpose fallback and linked-listing precedence. The existing investor-guide regression also checks the partnership purpose in its link. Scoped ESLint passed. A final isolated production build was run with the same separate, synthetic-data build setup used by the preceding redesign; its completion is recorded in the publication receipt. Historical full-suite counts belong to earlier revisions.

## Manual browser checks

- Desktop opportunities hero and catalogue/route distinction visually reviewed.
- Clicking Discuss development partnership reached the enquiry with source `current-offers`, selected purpose `Partnership` and subject `Investor brief: development partnership`.
- 320px page had no horizontal document overflow: document width 305px excluding the scrollbar. Ready-property action remained visible.
- Desktop viewport restored and opportunities page left open.
- No enquiry submitted, account changed or live contact action taken.

Preview: `http://localhost:3137/current-offers`.

## Remaining acceptance

Real-device, screen-reader and exhaustive accessibility/performance acceptance remain pending. Approved inventory and real developer/project materials are still required for a verified commercial offering. This local portfolio does not send real messages or reserve property. No merge/deployment, live CRM/email writes or paid services. Broader Facilities work and external-provider acceptance remain open; saved operator checkpoint stays paused.
