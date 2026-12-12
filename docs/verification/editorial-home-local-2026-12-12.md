# Editorial homepage — local verification

12 December 2026. Base revision: `5099cc067c4d192d4bad38ed1f1dfe263803638a`.

The homepage is rebuilt around a split architectural hero, manually selected community imagery, editorial property cards, combined community/type filters, lifestyle photography, buyer and partner paths, and a mobile menu with account and enquiry routes. It retains the portal's navy, ivory and champagne palette. Other public routes and account logic are unchanged.

## References

[Zenith Developer](https://zenithdeveloper.com/) informed architectural presentation and collection structure; [Zenith Update](https://www.zenithupdate.com/) informed partner and workspace paths; [Emaar](https://www.emaar.com/en) informed community discovery and filtering; [Aldar](https://www.aldar.com/en) informed lifestyle presentation.

No third-party company statistics, pricing, project descriptions, payment plans or images were imported. Existing locally stored AI-created images are reused with disclosures. The platform does not claim ownership of the communities or verified live stock.

## Automated results — passed

From `apps/dashboard`:

```text
node --max-old-space-size=1024 node_modules/vitest/vitest.mjs run src/__tests__/EditorialHome.test.tsx src/__tests__/DevelopersWebsite.test.tsx src/__tests__/PortalWebsite.test.tsx src/__tests__/PublicCatalogueFilters.test.tsx src/__tests__/MobileNavigation.test.tsx --maxWorkers=1 --pool=threads
node node_modules/eslint/bin/eslint.js src/features/portal/PublicHome.tsx src/__tests__/EditorialHome.test.tsx
```

5 files / 29 tests passed; scoped ESLint passed. Three new regressions verify scene/enquiry consistency, combined filters and empty-result recovery, and mobile account routes with Escape focus return. Existing checks cover branding, illustrative disclosures, property filters, account boundaries and navigation.

An isolated production `next build` passed on the final source. The separate build copy used synthetic empty data and one build CPU; the user's local service was not restarted. Earlier full-suite counts are historical results for earlier revisions.

## Manual results — local browser

- Desktop hero, image selection and collection reviewed; selected scene and enquiry destination remained consistent.
- Villas + Dubai Marina produced zero results. Reset restored three communities.
- 390px and 320px layouts inspected. At 320px the document width was 305px (scrollbar excluded): no horizontal page overflow. Images above the fold loaded.
- Mobile menu exposed agent sign-in and enquiry. Escape closed it and returned focus to the menu button.
- Browse properties reached `/catalogue` with its existing heading visible.
- Final UTF-8 punctuation was verified after correcting a local text-encoding issue. Desktop viewport restored; homepage left open.

Preview: `http://localhost:3137/`. No credentials submitted, enquiries sent or business records modified.

## Remaining acceptance

Real-device, screen-reader, exhaustive accessibility and performance acceptance remain pending. Catalogue and enquiry layouts were not rebuilt in this increment. Verified inventory, approved project materials and external-provider acceptance remain separate milestones. No merge or deployment is included. Broader Facilities work remains incomplete and the saved operator checkpoint stays paused.
