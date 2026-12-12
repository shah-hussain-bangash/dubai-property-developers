# Shared website, portal and login palette — local verification

12 December 2026 (Asia/Dubai). Base: 3a213ff31a96e0822f5a693a1de5e705cd28bed9. Local website: http://localhost:3137/. Agent/member login: http://localhost:3137/login. Admin login: http://localhost:3137/admin/login.

## Change

Both login links are now visible beside each other in the public header and remain in mobile navigation. Shared global tokens use the reference website's #031329 navy, #D7A64D gold, black headers/sidebar and white content. Website root colours now reference these shared tokens. Both login pages use the same locally bundled skyline image as the homepage. Selected login tabs, focus treatments, account actions, admin navigation and agent hero/planner/client-desk accents follow the palette. Semantic status/error colours are retained.

No authentication, account, permission or intake logic changed. New admin-link assertion joins the existing mobile account-route/focus check. The isolated preview page used for inspection exists outside the repository checkout; it is not published or added to the installed website.

## Checks

- 17 focused frontend files / 98 tests passed: `node --max-old-space-size=1024 node_modules/vitest/vitest.mjs run WebsitePhases InvestorConversion InvestorGuide EditorialHome OpportunitiesJourney DevelopersWebsite PortalWebsite PublicEnquiry MobileNavigation NavigationSearch AgentPortalViews FacilitiesWorkspace FacilitiesDirectory FacilitiesCalendar --maxWorkers=1 --pool=threads` from apps/dashboard.
- Scoped ESLint passed for ReferenceHome, both sign-in routes and EditorialHome.test.tsx. Final isolated production build passed after colour refinements. Deployment packaging is not certified.
- Scoped redacted credential scan passed. Each mirrored presentation file was compared to its reviewed source; existing data, accounts and running services were preserved.
- Browser: followed header Admin sign in and switched to Agent sign in; inspected both desktop layouts and exact button colours (#D7A64D background, #031329 text). At 320px both logins had 305px document width excluding scrollbar and no horizontal overflow.
- Inspected actual admin navigation components and the real agent stylesheet using clearly labelled isolated synthetic layout previews. Found a pale sign-out button with white text; corrected its background to navy and verified white-on-navy. At 390px admin navigation opened and Escape closed it.

[Source hashes, contrast samples and limits](portal-palette-local-2026-12-12.json). Final pure-colour agent action refinements followed the focused tests and are included in the final build; behaviour is unchanged.

## Limits

No login submitted or authenticated portal journey run. The isolated preview API reports offline; no live backend or provider availability is claimed. Contrast samples do not replace exhaustive accessibility, screen-reader or physical-device acceptance. Historical enquiry/brief evidence is unchanged. No merge/deployment or external-provider writes. Broader Facilities work remains open; the saved operator checkpoint stays paused.
