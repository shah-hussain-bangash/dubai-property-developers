# Public website gaps — local portfolio resolution

12 December 2026 (Asia/Dubai). Base revision: ef44f394707f42e3c460d0701c26519cb67f04d4. Preview: http://localhost:3137/. Global palette source is byte-for-byte unchanged; final browser values remained #031329 navy and #D7A64D gold. New styles reuse existing colour tokens.

## Delivery against the review

| Reviewed gap | Result for the local portfolio |
| --- | --- |
| Hidden investor-guide target | Initial hash, cross-page and same-page navigation reveal enclosing disclosures and scroll to the target. |
| Empty catalogue | Six clearly fictional examples have search, purpose/type filters, detail pages, illustrative amenities/prices and contextual enquiry links. They never enter the approved publication store. Actual approved inventory remains honestly empty. |
| Different public navigation | Homepage, catalogue, approved detail pages, opportunities, enquiry and new information pages reuse one header/footer, including direct Properties, Agent and Admin links. |
| Missing company/contact information | About explains the portfolio, role boundaries and scope. Contact provides a real local intake path and account support. No staff biographies, licences, office, telephone or company track record were invented. Approved business identity/contact material remains an owner-supplied requirement for business use. |
| Fictional testimonials | Active homepage now shows documented software case studies with dated evidence links, not sample customer reviews. Historical reports retain their original dates/revisions. |
| Public data-use information | Privacy and portfolio usage pages describe actual local intake, consent, sessions, retention/backup limitations and a manual correction/removal request route. Linked beside enquiry consent and in the footer. No automatic erase or legal-compliance certification is claimed. |
| Search/share setup | Fixed duplicated catalogue titles, added canonical metadata and a generated PNG sharing image, robots and a public-only sitemap. Local portfolio intentionally remains noindex/nofollow; no production indexing enabled. DUBAI_PUBLIC_SITE_URL accepts an HTTPS origin only and otherwise uses localhost:3137. |
| Current browser journey | One fictional enquiry completed intake, admin assignment, operator client-brief creation, source retention and other-operator isolation through the actual browser. |
| Accessibility/performance measurements | Public main landmarks include the page heading; skip links focus main content. Checked keyboard menu/Escape, 390px and 320px layouts and header/action colours. Corrected observed faint client-brief labels using the existing readable brand text tokens. HTTP structure, metadata, response timings and decoded HTML sizes were measured. Physical devices, screen readers, other browser engines and Core Web Vitals are not certified. |

## Automated validation

- Final focused frontend group: **21 files / 181 tests passed**. Command from apps/dashboard: `node --max-old-space-size=1024 node_modules/vitest/vitest.mjs run WebsiteGaps WebsitePhases InvestorConversion InvestorGuide EditorialHome OpportunitiesJourney DevelopersWebsite PortalWebsite PublicEnquiry PublicCatalogue PropertyPublication PropertyGallerySelection ConnectedEnquiryViews MobileNavigation --maxWorkers=1 --pool=threads`.
- Five new tests cover nested disclosure reveal/reopen, composed fictional filters/reset, example enquiry context without a fake listing id, canonical input validation and private-route/indexing boundaries. The obsolete sample-review assertion now checks documented case-study boundaries.
- Scoped ESLint and final isolated production build passed. JSX copy apostrophes found by the first lint/build were corrected; no lint rules were disabled. Existing unrelated raw-image lint warnings remain. Deployment packaging is not certified.
- Fourteen local HTTP checks passed: ten public pages each have one main landmark, one h1 inside main, header/footer, description, canonical link and noindex; robots, sitemap, share PNG and checklist returned 200. An unknown fictional detail returned 404. Missing fictional-detail canonical metadata and the catalogue heading landmark were corrected before the final audit.
- Scoped redacted credential scan passed. Current source/mirror and palette checks are recorded in the manifest.

## Browser acceptance

Fictional receipt **DPD-E-05842A5B** was created from the homepage form, with consent unchecked until the explicit test action. Admin reviewed Website / home context and About this enquiry only permission, assigned approved Fictional Operator Alpha, then Alpha created and opened the client brief containing the same receipt and source message. Fictional Operator Beta saw zero assigned enquiries and zero clients. The brief form correctly required a budget; an explicit fictional AED 2,500,000 budget was entered for the brief while the original enquiry budget stayed unspecified. Two eligible operators were prepared by API fixture setup before browser acceptance; no user accounts were changed.

[Browser trace with HTTP corroboration](website-gaps-browser-local-2026-12-12.json). The same synthetic store retained that linkage after the owned server restarted. A separate disposable HTTP rehearsal passed duplicate protection, isolation, restart and quiesced-backup restore: [HTTP trace](website-gaps-http-local-2026-12-12.json). Neither path used real messaging or CRM delivery. The separate AI backend status showed offline; this does not prevent the local portal route workflow and is not represented as backend-agent acceptance.

Manual public checks covered example filters/reset, detail-to-enquiry fictional prefill, cross-page guide disclosure, About and Privacy links, shared header colours, 390px menu Tab/Escape and 320px catalogue. Skip-to-content focused main-content with the heading inside it. Operator brief labels measured rgb(75,96,120), 13px on rgb(246,248,250), using the unchanged brand-muted token. Desktop and mobile viewport settings were restored. No browser enquiry was submitted to the user's localhost:3137 store.

Development first-navigation waits and exact wrapped-select labels required locator refinement; final built-route browser checks used stable page state. Browser checks used CUA interactions; no separate browser script or screenshot files were created.

## Performance and limits

[Measured HTTP audit](website-gaps-public-audit-local-2026-12-12.json) records three sequential total response times and decoded HTML sizes per page. These are local loopback measurements, not TTFB, LCP, CLS, INP, Lighthouse scores, transfer sizes or real-user results. Local page median response times ranged from 4.69 to 18.13 ms in this run.

Physical-device and screen-reader sessions and another browser engine have not been exercised; those acceptance steps require the corresponding environment and remain explicit verification limits. Approved real company identity, contact details, inventory and customer feedback are not available in this task; the portfolio uses clear scope information, fictional examples and documented software evidence instead. Real-provider/hosting acceptance remains outside local-only scope. No merge, deployment, paid service, live payment or external contact delivery. Broader Facilities work remains open and its saved operator checkpoint stays paused.

## Editable content

Shared navigation/footer: WebsiteHeader.tsx and PublicWebsiteFooter.tsx. Fictional property data: portfolioProperties.ts; its filter UI: PortfolioExamples.tsx; details: app/demo-properties/[slug]/page.tsx. Information copy: app/about, contact, privacy, terms and case-study. Canonical/share behaviour: publicWebsiteMetadata.ts, app/robots.ts, sitemap.ts and opengraph-image.tsx. Use approved source material when replacing fictional content; preserve the separate publication workflow and disclosure labels.
