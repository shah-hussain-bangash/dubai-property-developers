# Investor website — local results

12 December 2026. Base revision: `b95746cad47fcbeabdc802c1ce337d29e7d7e4c7`. Research decisions: [investor website research](../design/INVESTOR-WEBSITE-RESEARCH-2026-12-12.md).

## Automated checks on this increment

From `apps/dashboard`:

```text
node --max-old-space-size=1024 node_modules/vitest/vitest.mjs run src/__tests__/InvestorGuide.test.tsx src/__tests__/EditorialHome.test.tsx src/__tests__/DevelopersWebsite.test.tsx src/__tests__/PortalWebsite.test.tsx src/__tests__/PublicCatalogueFilters.test.tsx src/__tests__/PublicCatalogueSorting.test.tsx src/__tests__/PublicEnquiryPreparation.test.tsx src/__tests__/PublicEnquirySubmissionRecovery.test.tsx --maxWorkers=1 --pool=threads
node node_modules/eslint/bin/eslint.js src/features/portal/PublicHome.tsx src/features/portal/InvestorGuide.tsx src/features/portal/InvestorOverview.tsx src/features/portal/WebsiteHeader.tsx src/__tests__/InvestorGuide.test.tsx src/app/page.tsx
```

- 8 test files / 53 tests passed. Three new tests cover investment-route/enquiry consistency, review-list updates/reset and local download/official-resource links.
- Scoped ESLint passed.
- Isolated production `next build` passed with the final application source in a separate build copy, one build CPU and an empty synthetic data directory. Existing running services and business data were not restarted or replaced.
- The local checklist URL returned HTTP 200; its 3,357 bytes matched the committed source file. SHA-256: `f78ad0a24457029619f22967b112672e024f4434ed494a66e0d5fcf13ee77af7`.

## Manual browser checks — local

- Desktop investor section, route comparison and explanatory copy visually reviewed.
- Off-plan route selected; the enquiry URL carried the route context and the enquiry form displayed `Investor brief: off-plan property`. No form was submitted.
- Two review topics selected; progress displayed 2 of 5. Reset restored 0 of 5.
- Development partnership selected successfully at 390px.
- 390px and 320px layouts had no document-level horizontal overflow. At 320px, document width was 305px excluding the scrollbar.
- Mobile investor-guide menu link visible; Escape closed the menu and restored trigger focus.
- The investor enquiry FAQ expanded and its answer was visible. Desktop viewport restored and homepage left open.
- The first anchor click immediately after a development reload did not navigate; the subsequent stable-page click reached the correct section. Captured console errors were from the development CSS hot-reload layer (`removeChild`), not the completed production build. No production-runtime acceptance is claimed.

Preview: `http://localhost:3137/`; guide: `http://localhost:3137/#investor-guide`.

## Limits and planned acceptance

Real-device touch, screen-reader, exhaustive accessibility, performance and live conversion testing remain pending. Real approved project inventory, company credentials and production contact delivery are not supplied by this content change. Sources are reviewed information, not a live market feed. All earlier full-suite results belong to earlier revisions. No merge/deployment or live CRM, email, messaging or payment action occurred. Broader Facilities implementation and external-provider acceptance remain unfinished; the saved operator checkpoint stays paused.
