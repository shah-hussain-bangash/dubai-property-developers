# Facilities dashboard capability map — local verification

17 December 2026. Base revision `180c8c5d661a283dffa3b3ef03528e5dd4b731bc`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

The Facilities overview now exposes 13 areas from the supplied capability images: water leaks, work orders/delivery, repair/verification/reopening, AC faults, recurring faults, contractors, preventive maintenance, warranty, residents, utilities, portfolio reporting, urgent escalation and private evidence/procedures. Each card describes the reviewed local foundation, what remains to connect, and a button opening the corresponding existing preview section. Three foundations are labelled **Partly connected locally**; the other ten are **Preview only**. These are implementation labels, not live health, production readiness or operational KPIs.

The existing screen/persona policy controls which preview buttons are enabled. Opening a card reuses current navigation and heading-focus behavior; it does not grant access. A status filter separates partial foundations and previews. The priority panel shows the report-to-repair journey, explicitly identifying delivery and repair lifecycle as pending. A separate expandable acceptance checklist includes owner/pilot review, private-evidence/recovery/monitoring acceptance and optional hosted sales/CRM and website reliability work.

Saved reports still use the separate authorized local member entry above the preview. These cards do not activate held intents, send jobs/messages, save preview records or complete the missing backend workflows. No new endpoint, worker, role/account change or provider integration was added. The existing palette and public website are unchanged. The same component appears in the dashboard Facilities overview and isolated Facilities UI preview, with English/Arabic labels and existing RTL handling.

## Observed validation

- Six focused Facilities test files: **37 passed**, no failures. New checks verify status filtering, accurate remaining-work labels, Arabic names, persona-scoped buttons and actual work-order navigation/focus with no network call or bypass of approval.
- Whole frontend TypeScript passed; ESLint passed for the three changed TSX files.
- Isolated production build passed. No existing preview build directory or application store was replaced. This is local build acceptance, not hosted or standalone deployment certification.
- Actual temporary Chromium against an isolated loopback preview passed: 13 cards; filter reduced to three partial foundations; work-order navigation moved focus and retained the dispatch gate; Arabic RTL at 320px had no document overflow; no observed runtime exceptions. Desktop 1440px and Arabic 320px screenshots were inspected. Navigation back to overview was not included in the final browser acceptance; the page was reloaded before the Arabic check.
- Credential scan passed using existing rules without new exceptions.

Initial new-test assertions included an aria-hidden arrow in the accessible name and expected a dispatch action before approval. Corrected assertions check the real accessible name and absence of an unauthorized dispatch action. Early browser rehearsals encountered local browser restrictions, hydration timing and a malformed test expression; the final fresh-profile run passed. No product approval guard was relaxed. Existing Vite configuration and browser-helper dependency deprecation warnings remain.

No backend tests were rerun for these frontend-only changes. F20's backend/database results and earlier broader browser results are historical, not acceptance of new operational workflows. Parent [CI](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49752799973) and [Dependency Review](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49752800049) passed; new-head checks belong to their own revision.

## Reproduce

Open **Facilities → Facilities overview** in the local admin dashboard, or use the explicitly enabled isolated `/facilities-preview` page. Locate “What works today. What comes next.” Filter to “Partly connected locally”; three cards should remain. Open Work orders & delivery: focus moves to its heading, without manufacturing an approval or sending a job. Other persona restrictions remain in effect. On a fresh overview, switch to Arabic and inspect at 320px width. Expand “Acceptance still pending” for the remaining acceptance work. The preview is in-memory; reload resets synthetic state.

From `apps/dashboard`:

```powershell
node node_modules/vitest/vitest.mjs run src/__tests__/FacilitiesCapabilities.test.tsx src/__tests__/FacilitiesWorkspace.test.tsx src/__tests__/FacilitiesAccess.test.tsx src/__tests__/FacilitiesCalendar.test.tsx src/__tests__/FacilitiesDirectory.test.tsx src/__tests__/FacilitiesModel.test.ts --maxWorkers=2
node node_modules/typescript/bin/tsc --noEmit
node node_modules/eslint/bin/eslint.js src/features/facilities/FacilitiesCapabilities.tsx src/features/facilities/FacilitiesWorkspace.tsx src/__tests__/FacilitiesCapabilities.test.tsx
npm run build
```

The local verification build used a separate source copy with one build CPU and private synthetic data directory; the repository's build configuration was not changed. The isolated preview URL is a temporary local link recorded in the companion browser report, not a deployed environment.

## Screenshots

![Desktop capability overview](assets/facilities-capabilities-2026-12-17/capabilities-desktop.png)

![Arabic mobile capability overview](assets/facilities-capabilities-2026-12-17/capabilities-arabic-mobile.png)

## Remaining implementation

Actual delivery attempts/receipts and authority/approval consumption, technician access and saved repair verification/closure/reopening remain the next connected workflow. AC, recurring faults, contractor metrics, schedules, warranty, complete resident updates, meter histories, reconciled reports, urgent notifications and approved Facilities retrieval still need their durable connections. Broad Facilities completion remains false; owner/domain/provider acceptance and the paused operator checkpoint remain pending. No merge or deployment occurred.

[Machine-readable checks](facilities-capabilities-local-2026-12-17.json) · [Browser report](assets/facilities-capabilities-2026-12-17/browser-report.json) · [Source hashes](facilities-capabilities-source-manifest-2026-12-17.json).
