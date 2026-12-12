# Website development phases

Implemented locally on 12 December 2026 in the requested order. The user's repeated Phase 5 is treated as Phase 5 (form) and Phase 6 (footer).

| Phase | Local implementation | Content to maintain |
| --- | --- | --- |
| 1 — Introduction and hero | Existing full-width fictional architecture, prominent enquiry/browse actions, brand statement and a clearer introduction | Approved company identity and description can replace the portfolio introduction |
| 2 — Offers | Ten attributed enquiry categories informed by Zenith Update, each with a relevant subject/purpose | Confirm which services this project is authorised to offer before removing the reference boundary |
| 3 — Properties | All eight projects shown on the reviewed Zenith index; category/location filters; source-reported stage and price/entry labels; official links and enquiry context | These are third-party reference snapshots, separate from locally approved inventory at `/catalogue` |
| 4 — Testimonials | Three attractive sample-perspective cards, each explicitly labelled not a real review | Replace with genuine approved feedback and permission before public use; no fake names, ratings or verified-customer claims |
| 5 — Form | Existing real enquiry intake component directly on the homepage, with contact preference, consent, recovery and receipt behaviour | Live outbound delivery remains unconfigured; no new transport or marketing subscription was added |
| 6 — Footer | Brand, offer/project/enquiry anchors, investor resources and separate workspace routes | Add only approved contact/legal details; third-party contact details were not copied as this platform's own |

## Editing locations

- `apps/dashboard/src/features/portal/referenceContent.ts`: offer topics, reference project names, locations, source-reported stage/amount labels and official project slugs.
- `apps/dashboard/src/features/portal/WebsitePhases.tsx`: introduction, sample testimonials, form presentation and footer.
- `apps/dashboard/src/features/portal/WebsitePhases.module.css`: responsive section styling.
- `apps/dashboard/src/features/portal/PublicHome.tsx`: hero and ordered composition.
- `apps/dashboard/src/features/enquiries/PublicEnquiryForm.tsx`: shared intake behaviour, reused unchanged in this increment.

## Reference provenance

Reviewed [Zenith Update](https://www.zenithupdate.com/) and its [eight-project index](https://www.zenithupdate.com/dubai-property-projects-for-agents) on 12 December 2026. The index supplied names, locations, categories, stages and starting prices or investment entry amounts. These distinct amount labels are preserved; an investment entry is not presented as a unit price.

Individual pages retrieved: [J1](https://www.zenithupdate.com/projects/j1), [Armas](https://www.zenithupdate.com/projects/armas), [Manarina](https://www.zenithupdate.com/projects/manarina), [D1](https://www.zenithupdate.com/projects/d1) and [D3](https://www.zenithupdate.com/projects/d3). D5, D7 and A3 individual pages were not retrievable by the research tool; their displayed facts come from the index, not inferred detail pages. Their official links were exposed by that index.

The home page and index differed in how J1 progress was described. The local cards consistently use the index's stage wording and do not infer a percentage. Pricing and stages are dated reference information, not a live availability feed. Return projections, buy-back claims, payment/financing offers, company delivery figures and contact details were not imported as this platform's promises.

All card imagery is existing locally generated architectural inspiration, expressly labelled as not an actual photograph of the referenced project. No third-party project photographs were downloaded or hotlinked. The source/provider is identified directly on the collection and every card links to its official details.

## Scope

These six website sections are implemented for local portfolio review. Approved own inventory, real testimonials, company credentials and production/provider acceptance are separate requirements for public commercial use. Real-device, exhaustive accessibility and conversion performance testing remain pending. No merge or deployment is included. Broader Facilities work remains unfinished and the saved operator checkpoint remains paused.
