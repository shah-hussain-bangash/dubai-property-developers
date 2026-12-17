# Investor conversion and local end-to-end acceptance

12 December 2026. Application base: `330b94ce8708ea8126c16e542e845b44e1a6c344` plus the scoped public conversion changes in this increment. [Machine-readable journey evidence](investor-lead-journey-local-2026-12-12.json).

## What changed

The homepage's primary action starts an investment enquiry; property browsing remains available as a secondary action. A persistent mobile action provides an enquiry route while visitors scroll. Near the hero action, visitors are told that no account is needed and enquiry consent is separate from marketing. Homepage partnership links preserve the Partnership purpose.

The enquiry form requires email for the Email preference or a phone number for Phone/WhatsApp. Switching preference preserves entered values. Budget remains optional and consent remains unchecked until the visitor acts. Existing submission, duplicate recovery and server validation are preserved. This improves the path to an enquiry; it does not establish a conversion-rate improvement without measured visitor testing.

## Automated application checks

From `apps/dashboard`:

```text
node --max-old-space-size=1024 node_modules/vitest/vitest.mjs run InvestorConversion InvestorGuide EditorialHome OpportunitiesJourney DevelopersWebsite PortalWebsite PublicEnquiry --maxWorkers=1 --pool=threads
node node_modules/eslint/bin/eslint.js src/features/portal/PublicHome.tsx src/features/enquiries/PublicEnquiryForm.tsx src/__tests__/InvestorConversion.test.tsx
```

10 files / 67 focused tests passed. Scoped ESLint and the isolated production build passed. The new conversion assertions cover direct investor entry, retained browsing and partnership context, selected-channel requirements, preserved values, optional budget and unchecked consent. The source-aware submission and recovery suites also ran. Earlier whole-suite results belong to earlier revisions.

## Actual local route rehearsal

From the repository root, using a separately built dashboard and the repository's Python development environment:

```text
python -m scripts.maintenance.check_portal_journey --dashboard <isolated-built-dashboard> --output journey.json --check-accounts --check-photos
```

This existing acceptance helper creates its own loopback server, empty private store and fictional accounts. It uses real Next.js routes, not mocked responses. It stops its own server and removes temporary account files at the end. The user's existing portal was not reset, restarted or used as the acceptance data store.

| Stage | Observed result |
| --- | --- |
| Intake | Receipt `DPD-E-F844D611`; enquiry `f844d61139eb351428b877fea1f9a01f` |
| Consent/source | `permission=enquiry`, `source=website`, `page=home` |
| Eligible assignment | Approved fictional operator `eef186ced5b116fcff442eaa60ee6fe1` |
| Client brief | `16129eaf2e60088dadfd98c70f24d10d`, with the same operator ownership |
| Source trace | Enquiry/client linkage and original receipt/message retained |
| Duplicate retry | Same receipt, no extra enquiry |
| Isolation | Other operator had zero enquiries and zero briefs |
| Persistence | Restart and quiesced backup restore passed |
| Accounts | Session revocation, password/session rotation, suspension/reactivation, cross-origin refusal and admin reauthentication checks passed |
| Private photos | Owner/admin access, other-operator refusal, original-byte retention, preview validation and restore checks passed |
| External actions | Zero; no provider credentials inherited |

## Manual browser checks

- The primary homepage action reached the enquiry with `Investor brief` prefilled.
- Email was required initially; choosing Phone required the phone field. Contact consent remained unchecked.
- At 320px, document width was 305px excluding the scrollbar. The persistent enquiry button was inside the viewport (top 743.61px, bottom 788px in an 800px viewport).
- Desktop viewport restored and homepage left open. The browser review did not submit an enquiry; the separate HTTP rehearsal submitted the fictional trace above.

## What is complete and what is not

The tested local portfolio flow is website entry → enquiry → consent/source recording → approved operator assignment → owned client brief → restart/restore. This is automated HTTP acceptance plus manual browser entry/form review, not full browser automation of the operations workflow.

Live CRM/email/WhatsApp/voice delivery, external identity/payment acceptance, deployed production operation and actual lead-acquisition performance are not verified. The route rehearsal explicitly reports that backend AI-agent integration was not tested. Email recovery without configuration correctly returned 503 and no delivery was claimed. Real approved developer/project material, privacy/production review, real-device touch and comprehensive accessibility/performance acceptance remain separate milestones. Broader Facilities work remains unfinished; the saved operator checkpoint is still paused. No paid services, merge or deployment were performed.
