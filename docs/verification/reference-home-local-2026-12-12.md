# Reference-matched public homepage — local verification

Date: 12 December 2026 (Asia/Dubai). Base revision: b41d2fbe82eda6d29a888d7942de32d744cbb88d. Local preview: http://localhost:3137/.

## Design and scope

Rebuilt the homepage composition against https://whatarethebestinvestment.com/ as requested: black 88px header; full-width 480px skyline hero; serif Dubai display; navy/gold icon strip; daytime skyline and five white reason cards; five photographic opportunity cards; six strengths; six process steps; three sample perspectives; FAQ/contact split; dark two-column enquiry and three-column black footer. The six observed reference images are bundled locally; [asset URLs and hashes](reference-home-assets-2026-12-12.json) record their provenance. Colours #031329 and #D7A64D, Arial body and Georgia display type match the inspected reference.

This is a close visual reproduction, not a certified pixel-identical clone. Deliberate adaptations retain Dubai Property Developers branding, original project text, working local enquiry/login routes and required explicit contact consent. Reference company experience/project counts, affiliations, phone numbers and financial claims are not represented as this portfolio's credentials. Icons are local SVGs. No fake language selector was added. Previously requested eight attributed projects and investor checklist remain accessible in an expandable collection; filters and sources remain intact. The old rotating editorial scene was replaced by the requested fixed skyline hero. Prior evidence remains historical.

## Automated checks

Focused command from apps/dashboard: `node --max-old-space-size=1024 node_modules/vitest/vitest.mjs run WebsitePhases InvestorConversion InvestorGuide EditorialHome OpportunitiesJourney DevelopersWebsite PortalWebsite PublicEnquiry --maxWorkers=1 --pool=threads`.

Final result recorded at publication: 11 files / 69 tests passed. The first run had one outdated menu URL assertion expecting no interest prefill; corrected it to expect the retained Investor brief value, then reran the same group. FAQ expanded/hidden state replaces the obsolete scene-switch assertion. Existing reference filtering, explicit-consent intake/receipt, source context, login and contact-channel checks remain covered. Scoped ESLint and isolated production build passed. Scoped redacted credential scan passed. Build uses a separate owned source/output/store copy; the user service was not restarted. Standalone deployment packaging is not certified by this build.

## Manual local browser observations

- Compared the complete reference and local desktop pages, including the six main image placements. Hero and five offer images loaded.
- Opportunity action reached the section. Expanded reference collection, selected JVC and observed one reference project. Closed collection afterward.
- Opened the returns FAQ and observed its answer; accessible expanded/hidden state changed correctly.
- At 390px: hero and controls fit; menu opened, Escape closed it. At 320px: form fields stacked, focus ring visible, consent unchecked and submit prepared. Document widths were 375px and 305px respectively, excluding the scrollbar, with no horizontal overflow.
- Restored viewport and left the desktop homepage open. No enquiry submitted, no authentication performed and no customer data changed.

## Limits

No automated screenshot-difference score, physical-device touch, screen-reader, exhaustive accessibility/performance or investor-conversion acceptance. This presentation change does not rerun or supersede historical HTTP enquiry-to-owned-brief receipts. Reference imagery is illustrative, not verified inventory; perspectives are fictional samples. Live messaging, CRM, identity and payment providers remain outside local acceptance. No merge or deployment. Broader Facilities work remains open; saved operator checkpoint remains paused.
