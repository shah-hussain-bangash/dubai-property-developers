# Public website imagery and palette — local verification

Date: 12 December 2026 (Asia/Dubai). Base revision: cf31c1cb71b236b9ed9fb2924b8d46d31cce5be9. Scope: seven public presentation/content files and three new image assets. Preview: http://localhost:3137/.

## Changes

The reference site's observed navy (#031329), gold (#D7A64D), white and black informed the public website palette. No investment claims were imported. Introduction now pairs copy with a planning image; ten offers use labelled illustrative image cards and varied featured layouts. Project cards, sample testimonial cards, inline enquiry panel and photographic footer invitation use the coordinated style. Catalogue, opportunities and public enquiry surfaces share the public palette. Existing global portal tokens, account data, permissions and enquiry logic are unchanged.

Three original fictional planning, construction and interior images are compressed locally as WebP. Exact prompts, paths and sizes are in [image provenance](public-visual-image-provenance-2026-12-12.json). Reference project facts and fictional testimonial labels are retained.

## Automated checks

- Focused frontend: 11 files / 69 tests passed. Command from apps/dashboard: node --max-old-space-size=1024 node_modules/vitest/vitest.mjs run WebsitePhases InvestorConversion InvestorGuide EditorialHome OpportunitiesJourney DevelopersWebsite PortalWebsite PublicEnquiry --maxWorkers=1 --pool=threads
- Scoped ESLint passed: node node_modules/eslint/bin/eslint.js src/features/portal/WebsitePhases.tsx src/features/portal/referenceContent.ts
- Isolated production build passed (next build, separate source/build/data copy; user service was not restarted).
- Scoped credential scan: see publication verification; no runtime stores or uploaded material included.

## Manual browser checks

Inspected the introduction image/copy split, navy offer section and white image cards, reference collection, sample testimonial cards, enquiry panel and photographic footer. All ten offer images loaded. Keyboard focus ring was visible on an offer action. Footer invitation reached the inline enquiry section. At 390px and 320px the document had no horizontal overflow (375px and 305px content width respectively, excluding scrollbar). At 320px the form used readable stacked fields and visible focus. Restored the browser viewport and left the homepage open. No enquiry was submitted and no customer records changed.

A guessed Privacy footer locator did not exist; actual footer controls were then inspected. Development anchor scrolling was observed after navigation; no production browser or exhaustive accessibility acceptance is claimed.

## Limits

This increment is presentation-only local acceptance. Earlier HTTP enquiry-to-owned-brief receipts are historical and were not re-run for these visual changes. Real-device touch, screen-reader, exhaustive contrast/performance and investor conversion measurement remain pending. Images are fictional concepts; sample testimonials are not real reviews. No merge, deployment or external provider actions. Broader Facilities work remains open and the operator checkpoint stays paused.
