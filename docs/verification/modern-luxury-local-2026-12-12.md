# Modern luxury public website — local verification

12 December 2026. Base: `473cef40642ec0f2dbed392463f6f05a9cec9e48`.

User selected modern luxury: bold imagery, clean typography, navy and gold. The homepage now uses full-width fictional architecture, clean sans-serif headings and larger photography. Catalogue, listing details and enquiry surfaces share this direction. A single website header replaces the separate homepage header, retaining buyer, agent and account routes with active-page cues and mobile Escape focus return.

New image: `apps/dashboard/public/images/developers/luxury-waterfront-concept.webp`, generated using the built-in image tool, then encoded as WebP with Sharp (291,930 bytes). It is fictional architecture, not an actual development or listing. Existing disclosures remain visible. The original generation prompt is recorded in the adjacent provenance file.

## Automated checks — this revision

From `apps/dashboard`:

```text
node --max-old-space-size=1024 node_modules/vitest/vitest.mjs run src/__tests__/EditorialHome.test.tsx src/__tests__/DevelopersWebsite.test.tsx src/__tests__/PortalWebsite.test.tsx src/__tests__/PublicCatalogueFilters.test.tsx src/__tests__/PublicCatalogueSorting.test.tsx src/__tests__/PublicEnquiryPreparation.test.tsx src/__tests__/PublicEnquirySubmissionRecovery.test.tsx --maxWorkers=1 --pool=threads
node node_modules/eslint/bin/eslint.js src/features/portal/PublicHome.tsx src/features/portal/WebsiteHeader.tsx
```

7 files / 50 tests passed. Scoped ESLint passed. Final isolated production `next build` passed in a separate build directory using an empty synthetic data location. The user's local service was not restarted. Historical full-suite results refer to earlier revisions.

## Manual browser verification — local only

- Desktop homepage, catalogue empty state and enquiry form visually reviewed at localhost:3137.
- 390px homepage/enquiry and 320px homepage checked without horizontal overflow. The 320px document measured 305px excluding the scrollbar.
- Desktop community-image selection worked. An invisible mobile content layer initially blocked pointer selection. Its pointer hit area was corrected; keyboard activation and subsequent pointer selection across scenes were verified. A first post-reload click did not update selection; the later visible-scene pointer checks succeeded. Touch hardware acceptance remains pending.
- Mobile menu closed with Escape and returned focus to its trigger.
- Catalogue header gold action initially inherited white text; fixed and measured final colours: foreground rgb(12,28,46), background rgb(216,183,126).
- Catalogue route and enquiry form were opened without entering credentials or submitting an enquiry. Existing catalogue had zero approved listings; no sample inventory was inserted.
- Viewport reset and homepage left open. Existing user records and account logic were preserved.

## Remaining acceptance

Real-device touch, screen-reader, exhaustive accessibility and performance acceptance remain pending. Listing-detail presentation uses the revised stylesheet but was not visually accepted with an approved listing because none existed in the local catalogue; catalogue filtering, sorting and enquiry recovery are covered by the focused tests, while populated-gallery visual acceptance remains pending. No merge or deployment. Broader Facilities work and external-provider acceptance remain separate, unfinished milestones; saved operator checkpoint remains paused.
