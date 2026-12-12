# Facilities Operations — local UI milestone

11 December 2026. **Local synthetic UI gate passed.** The complete Facilities request is
still in progress. This is not backend-connected, external-provider or production acceptance.
The [delivery matrix](DELIVERY-MATRIX.json) preserves all ten capability areas and remaining gates.

## Illustrative Facilities header — 12 December 2026

Added a decorative fictional Dubai courtyard image with a dark reading overlay and bilingual illustrative-image label. The image is bundled locally as an optimized 205,342-byte WebP and served through Next Image; no remote image provider is contacted. Desktop admin-shell, 390px English mobile and 320px Arabic RTL views were inspected in the user's existing local portal. TypeScript, scoped ESLint and 17 focused tests passed. The temporary viewport override and language were restored.

See [artwork provenance and prompt](evidence/header-image.json) and [header-specific observed checks/source hashes](evidence/header-image-local.json). The older browser-local report and source manifest remain historical to the preceding theme increment. The complete Facilities request remains in progress.

## Admin theme alignment

The follow-up to initial UI revision `00e4b3d3a6cca71226bdfa2d30fc6d77e70d8303`
replaces Facilities-specific brand colours with the existing admin portal's shared variables:
navy surfaces, blue actions, gold navigation/focus accents, readable text and Manrope typography.
The preview background now follows the same shared background token. Touch targets remain at
least 44px. Semantic warning/error treatments remain distinct.

This styling increment passed 17 focused tests, scoped ESLint and the eight local Chromium check
groups, including rendered contrast, desktop/mobile/RTL inspection and the existing incident journey.
The browser report, six selected captures and source manifest have been refreshed for this increment.
The full-suite/build results in the initial milestone table below are historical to that UI delivery;
new GitHub results must be checked at the new PR head.

## Implemented UI

Seventeen workspaces cover intake, directory, evidence/procedures, supervisor decisions,
delivery/reconciliation, technician repair, verification/reopening, recurring faults,
contractors, maintenance dates, warranty, residents, utility import, reports, audit and settings.
Five personas demonstrate separate handoffs. Organization staff editors support multiple
explicit grant labels. Neither control changes a real account or grants server authority.

The existing owner-protected dashboard hosts `/facilities`. An explicitly enabled,
credential-free local route `/facilities-preview` provides the same fictional exercise.
The built application returns 404 for that preview when its flag is absent, and redirects
unauthenticated `/facilities` requests to the existing `/admin/login` route.
See [observed route checks](evidence/route-guards-local.json).

All actions use browser memory. Refreshing resets them. Files stay in the browser; they are
not persistent private uploads. AI, maintenance delivery and urgent notifications are labelled
simulations. There are no Facilities API requests, messages, jobs or model runs in this milestone.

Directory buildings, units and category-linked assets feed incident intake. Residents see
their fixture scope only. Maintenance weekly/monthly/quarterly dates can be inspected by month
and selected date; individual occurrence processing is not connected. Utility CSV validation
requires consistent units, valid contiguous daily dates and enough history before showing a
descriptive comparison. It never presents a prediction. Contractor/report measures explicitly
explain missing timestamps, periods and exclusions rather than manufacture operational results.

## Observed checks

| Check | Observed result | Limit |
| --- | --- | --- |
| Facilities component/model tests | 17 passed in four files | Synthetic UI and pure transitions; no real permissions or database |
| Full dashboard tests | 1,529 passed in 151 files | Before the final calendar CSS spacing adjustment; final focused tests, build and browser check cover that adjustment |
| TypeScript and scoped ESLint | Passed | Application build also checks types/lint |
| Isolated production build | Passed | Credential-free copy, one build worker and owned temporary folder; existing unrelated image lint warnings remain |
| Real Chromium UI regression | Eight check groups passed; 28 captures | Headless local browser; seven journey/layout groups plus representative contrast measurements |
| Built route guards | Preview 404; protected route 307 to sign-in | No account/session was created |
| Scoped Python Ruff | Passed | Browser verification script only |

The [browser report](evidence/browser-local.json) records the browser version, exact normalized
UI file hashes, checks and measured contrast ratios. The [source manifest](evidence/source-manifest.json)
also covers tests and the verification script. Compare these hashes against the published commit;
the initial UI base revision was `7ebc8c7b301609622e657384c294778d30f21cd9` and the theme
increment's base is `00e4b3d3a6cca71226bdfa2d30fc6d77e70d8303`. GitHub checks for the operator base are
historical operator-work results, not Facilities results.

## UI acceptance checklist

- [x] Traceable fictional water report: manual assessment → version-bound approval → receipt
  reconciliation → technician evidence → rejected repair/rework → supervisor closure → resident
  reopening → supervisor review. Delivery and verified closure remain distinct.
- [x] Expired approval blocked; material edit requires review; uncertain delivery offers
  reconciliation instead of redispatch. Urgent acknowledgement remains available with AI offline.
- [x] Missing details, rejection reasons, related reports, unavailable/reassigned technicians and
  resident/technician fixture scope have component/model coverage.
- [x] New directory relationships feed intake; another resident fixture cannot select or see them.
- [x] All seventeen screens have automated navigation/state checks. Loading, empty, pending,
  failed, stale and access-denied states have labelled recovery actions.
- [x] Keyboard focus reaches screen headings. The draft dialog traps Tab/Shift+Tab, retains
  drafts on cancellation and guards workspace, actor, record and data-state changes.
- [x] Actual Chromium checked desktop, English mobile, Arabic RTL tablet and 320px mobile,
  plus 200%-equivalent reflow. No document-level horizontal overflow was observed.
- [x] Five representative rendered text/surface pairs measured at least 4.5:1. The final
  inspected view has named buttons, links, textboxes and selectors in Chrome's accessibility tree.
- [x] Captures of overview, uncertain delivery, technician mobile, directory, maintenance and
  Arabic utility layouts were visually reviewed. This is not manual review of every possible state.
- [ ] Native browser zoom, real assistive-technology sessions, physical devices and facilities-domain
  usability acceptance remain pending. Equivalent reflow is not native-zoom certification.
- [ ] Actual authorization, disabled/revoked identities, durable records and protected attachment
  access remain functional implementation requirements. The persona exercise does not verify them.

## Reproduce locally

Use a disposable local checkout/configuration with no provider credentials or customer data.
From `apps/dashboard`, enable `DUBAI_FACILITIES_UI_PREVIEW=1`, then run:

```powershell
npm run dev -- --hostname 127.0.0.1 --port 62788
```

Open [the local Facilities preview](http://127.0.0.1:62788/facilities-preview). The flag is absent
by default. Do not enable the standalone preview in a deployed environment.

Start as Facilities supervisor and open Supervisor review. Simulate AI unavailable, acknowledge
the urgent sample, assess, approve and expire the approval. Attempt dispatch and observe denial.
Change the report with a reason, reassess/reapprove, dispatch and simulate a lost response.
Reconcile it, switch to the assigned technician, add fictional image/PDF evidence and notes,
then submit. Switch back for incomplete repair/rework and verified closure. The matching resident
can leave feedback or request reopening. These handoffs are exercises, not real authorization.

Automated commands from `apps/dashboard`:

```powershell
npm test -- --maxWorkers=1 --pool=threads
npm run typecheck
npm run lint
```

Focused tests: `src/__tests__/FacilitiesModel.test.ts`, `FacilitiesWorkspace.test.tsx`,
`FacilitiesCalendar.test.tsx` and `FacilitiesDirectory.test.tsx`.
From the repository root, with the local preview running:

```powershell
python -m scripts.maintenance.check_facilities_ui --url http://127.0.0.1:62788/facilities-preview --browser "C:\path\to\chromium\chrome.exe" --output "C:\new\owned-evidence-folder"
```

The browser command requires a new output folder, rejects non-loopback targets and uses a fresh
temporary profile. It creates one fictional repair image, not a real document. Windows must allow
the installed browser's child processes. The test does not reuse a personal browser session.

## Evidence and remaining work

Six selected synthetic captures are published:
[overview](evidence/screenshots/01-overview-desktop.png),
[uncertain delivery](evidence/screenshots/02-uncertain-delivery-desktop.png),
[technician mobile](evidence/screenshots/03-technician-mobile.png),
[calendar](evidence/screenshots/06-maintenance-desktop.png),
[Arabic tablet](evidence/screenshots/09-arabic-tablet.png), and
[Arabic mobile](evidence/screenshots/10-arabic-small-mobile.png).

Earlier attempts encountered Windows browser-process access errors, shared-temporary-folder
build tracing errors and one hot-reload hydration timeout. Fresh-profile runs and an isolated
temporary build folder produced the passing results above. A driver key-modifier error and an
ambiguous test assertion were corrected. Interrupted test runs have no passing-result claim.

Next: implement durable water reporting and work orders using existing organization membership,
authentication, audit, upload and outbox boundaries. Then connect AC and the other capabilities
one at a time. Server isolation, migrations, concurrency, recovery, approved procedures/model
evaluation and operational measures remain planned. Approved external accounts, maintenance
provider acceptance, escalation policy/ownership, human/domain review and authorized release
environment remain dependencies. No merge, deployment or real dispatch is authorized.

After the full attached Facilities request is finished, deliver the saved reminder in
[DELIVERY-STATE.json](DELIVERY-STATE.json). Do not resume the operator recovery checkpoint yet.
