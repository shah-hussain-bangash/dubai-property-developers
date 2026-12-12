# Footer social rows · 12 December 2026

Follow-up to `a6210da37d46aae021ba6655b1dd89fb72fd53e1`.

Added the missing Facebook, Instagram, LinkedIn and YouTube rows below the second and third footer headings, matching the supplied reference’s circular brand-colour icons. Kept the navy-to-black surface, aligned white information cards and existing project content/navigation. Added explicit Dubai Property Development / Zenith Group labels so reference profiles are not silently presented as the portfolio’s own accounts. No private account configuration, external message or provider activation is involved.

## Sources and behaviour

Observed all eight anchor destinations in the actual rendered footer at [pool-investment.com](https://pool-investment.com/) through the connected browser on 12 December 2026. The `FooterSocialLinks.tsx` source contains those exact URLs grouped by brand. No profile URLs were guessed. This confirms what the reference links to; it does not independently verify account ownership, profile availability or a commercial affiliation. No third-party page text, company statistics or investment claims were copied.

Icons are inline SVGs with no new dependency or remote image/tracking request. Links use keyboard-accessible anchors, brand/platform accessible names, a new-tab announcement and `noopener noreferrer`. Focus styling remains visible; reduced-motion preferences suppress the small hover lift. Icon circles are 34px within 40×44px anchor areas. Footer rows were given additional height to keep icons clear of the white cards.

## Checks

- **10 frontend tests in three files passed:** `FooterSocialLinks.test.tsx`, `EditorialHome.test.tsx`, `WebsiteGaps.test.tsx`. The two new tests cover all eight exact destinations, correct brand groups, accessible names, SVG decoration, external-link attributes and retained enquiry/account/case-study/privacy navigation. Existing FAQ/navigation/property-boundary checks passed alongside them.
- Scoped ESLint passed on both footer components and the new test file.
- Final isolated production build passed with the complete final source, including the spacing refinement. Framework type validation passed within the build.
- Actual browser: eight correctly labelled links rendered above the cards; desktop homepage had no horizontal overflow. The shared catalogue footer retained all eight links at 320px with no horizontal overflow. Viewport override reset afterward. No external social profile login or interaction was performed.
- [Current screenshot](assets/current-ui-2026-12-12/website-footer-socials.jpg), with hash and environment in the [manifest](assets/current-ui-2026-12-12/manifest.json). README now displays this image; preceding captures remain historical.

Commands from `apps/dashboard`:

```text
node --max-old-space-size=1536 node_modules/vitest/vitest.mjs run src/__tests__/FooterSocialLinks.test.tsx src/__tests__/EditorialHome.test.tsx src/__tests__/WebsiteGaps.test.tsx --maxWorkers=1 --pool=threads
node node_modules/eslint/bin/eslint.js src/features/portal/FooterSocialLinks.tsx src/features/portal/PublicWebsiteFooter.tsx src/__tests__/FooterSocialLinks.test.tsx
node node_modules/next/dist/bin/next build
```

Vite emitted the existing native-config-loader future-compatibility warning; tests passed. These are focused local results. New-head GitHub CI remains separate. No merge or deployment, no enquiry/customer-data write and no global palette-token change. Broader Facilities development remains open.
