# Six-phase website — local verification

12 December 2026. Base: `987762442aea0d265c61d3461c2d6495ac793324` plus this increment's scoped application changes. [Phase/content guide](../design/SIX-PHASE-WEBSITE.md). [Actual local route results](six-phase-journey-local-2026-12-12.json).

## Automated checks

From `apps/dashboard`:

```text
node --max-old-space-size=1024 node_modules/vitest/vitest.mjs run WebsitePhases InvestorConversion InvestorGuide EditorialHome OpportunitiesJourney DevelopersWebsite PortalWebsite PublicEnquiry --maxWorkers=1 --pool=threads
node node_modules/eslint/bin/eslint.js src/features/portal/PublicHome.tsx src/features/portal/WebsitePhases.tsx src/features/portal/referenceContent.ts src/features/portal/WebsiteHeader.tsx src/features/portal/InvestorGuide.tsx src/__tests__/WebsitePhases.test.tsx src/__tests__/InvestorConversion.test.tsx src/__tests__/EditorialHome.test.tsx src/__tests__/DevelopersWebsite.test.tsx
```

- Final result: 11 files / 69 tests passed. The initial new inline-form test ambiguously selected checklist checkboxes; it was corrected to target the named consent control, and the full focused group passed.
- New tests check section order, eight official project links, source/sample-review labels and explicit inline consent/submission with source retention. Existing filter regressions were updated to the requested project collection, retaining combined filtering, empty-state recovery and disclosure checks.
- Scoped ESLint passed. Isolated final production build passed using the existing separate build copy and synthetic data location.
- Existing real-route acceptance helper passed on that build: intake `DPD-E-0766487E`, consent/source recording, eligible operator assignment, owned brief, duplicate protection, other-operator isolation, restart and backup restore. See JSON for actual fictional identifiers. This used its own temporary loopback server and store, not the user's workspace. Zero external actions.

Reproduction from the repository root with the development Python environment:

```text
python -m scripts.maintenance.check_portal_journey --dashboard <isolated-built-dashboard> --output journey.json
```

The helper stops and removes its own disposable environment. No backend AI-agent or live-provider integration is implied by this HTTP rehearsal.

## Manual browser checks — local

- Ordered sections, source labelling, sample-perspective cards and inline form visually reviewed on desktop.
- Partnership category + JVC location produced zero results. Reset restored all eight reference projects.
- Inline form prepared and submit control became enabled; consent remained unchecked. No browser submission was made.
- At 320px document width was 305px excluding the scrollbar; mobile menu open/Escape close checked. Desktop viewport restored and homepage left open.
- Development anchor navigation needed a repeated stable-page click after a reload; no claim of production browser acceptance is made.

## Limits

This is a dated reference collection, not live stock, and sample testimonials are fictional layout content. Replace with approved data before public use. Live contact delivery, backend-agent acceptance, real-device touch, screen-reader, exhaustive accessibility/performance and conversion measurement remain pending. Existing business data and accounts were preserved. Historical whole-suite counts belong to older revisions. No merge, deployment or production writes.
