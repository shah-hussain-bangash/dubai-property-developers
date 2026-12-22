# Assigned fictional repair discovery — local verification

17 December 2026. Base revision `9f0be2513851b5753f45836901118d09b61a640e`; [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Connected behavior

F28 adds **Your assigned fictional repairs** to the existing explicitly enabled repair workspace. The list loads after access refresh. A technician can open an eligible record directly, without copying its report reference. Each button shows its current report version, repair state and minimal reference; read-only records are labelled accordingly. The original manual-reference path remains available for a supervisor with explicit review permission. This is a technician list, not a new supervisor-wide inbox.

`GET /api/v1/membership-auth/facilities/repairs/assigned` is installed only by the existing repair opt-in and cipher configuration. It is a private GET-only, no-store read. Each request reuses durable member-session authority and organization isolation. The query requires the actor to be the saved assignee with the original membership version, an active version-matching original work grant covering the active location hierarchy, and the current report version. Every candidate then reuses the same transaction-local authenticated receipt and repair-view checks as opening its record. Grant revocation/version changes, inactive locations and outdated report/assignment versions exclude records. A sales/owner role or another organization's session cannot list someone else's jobs.

The existing shared location-policy SQL helper now also supports internal work-grant queries. The existing directory HTTP permission parser is unchanged. Current view assembly is extracted into a private transaction-local helper to avoid nested organization-lock transactions. Existing report/reviewer read restrictions and submit/verify checks remain intact.

The response contains only organization context, incident/work-order IDs, report version, repair state, whether fictional notes may currently be submitted and a continuation cursor. It contains no repair narrative, evidence note, review reason, receipt ID, resident description, contact details, input digest or action text. Opening a button performs the full scoped record read again; the list itself never submits, verifies or dispatches anything. Existing note submission, lost-response recovery, independent rejection/resubmission and verification remain separate.

## Paging and recovery

The page size is bounded from 1 to 10 (default 10), ordered by work-order UUID with an `after` cursor. SQL candidates are already scoped to the actor's current assignment/work permissions. The cursor advances across examined candidates; an assignment without an authenticated fictional receipt is omitted. A page can therefore have no eligible items yet still offer **Read next page**. Tests created two genuine synthetic report/approval/draft/assignment journeys and checked both with/without a second receipt: both pages were visited, eligible jobs were retained once, and list reads added no receiver calls. There is no total-job count or fixed historical snapshot. New assignments inserted before the current cursor require refreshing from the beginning.

Loading, unavailable, empty and continuation states are explicit. The client validates actor/organization, references, versions, state labels, booleans, bounded item counts, duplicate items and cursor progression before displaying results. A list response for a different actor or organization clears the list **and open private notes/verdicts**, disables writes and requires an access refresh. List state is also cleared on refresh, access denial and page departure. New-job selection asks before replacing a pending command, entered repair notes or a review reason. These client checks supplement server authority; they do not grant access.

## Observed checks

- **74 focused unit checks passed**: bounded queries, continuation after an unavailable receipt, minimal actor-bound GET projection, no unit-store writes, repair transport/composition, contracts and existing location/lifecycle boundaries.
- **140 database/browser checks passed**, zero skips/failures, including all **23 named browser journeys**. This includes actual two-record paging, an unreceived draft, empty supervisor/other-organization lists, grant/version/location/report exclusions, invalid/duplicate query/body denials, and existing directory/repair/delivery/outbox regressions.
- After tightening mismatched-context clearing in JavaScript, the full repair HTTP group and extended repair browser journey were rerun: **24 passed**, zero skips/failures. These overlap the 140-case run and are not extra independent cases. Focused unit/CSP checks were also rerun against the final script. Python application source did not change after the broad run started.
- Real Chromium/TLS/PostgreSQL verified automatic assignment discovery, direct open, technician notes, injected lost-response recovery, supervisor rejection, technician resubmission and separate verification. A deliberately substituted wrong-actor list response cleared cached entries and open private notes; access refresh recovered. Desktop and Arabic RTL 320px layouts were visually inspected; no horizontal overflow or browser runtime exception was observed. [Final trace](assets/facilities-assigned-repairs-2026-12-17/repair-browser-report.json).
- Default backend: **3821 passed, 730 skipped, 4 existing expected failures, 10 warnings; 80.64% line coverage**. Skips and the known Redis/PostgreSQL recovery/fencing expected failures remain separate from passes.
- Whole backend mypy passed for 415 modules with CI dependency versions. Repository Ruff/check/format (1012 files), JavaScript syntax and exact-whitelist redacted credential scan passed. No exceptions were added. The unchanged workflow's exact 23-name/no-skip assertion passed against the actual browser subset.
- Existing empty migration downgrade/re-upgrade passed in both owned database runs; no new migration was introduced. Owned databases and browser servers were stopped. Existing services, stores, website and global palette were preserved. No new Next.js build is claimed for this API-served HTML/JS increment.

## Reproduce

Use the [F27 explicit local member/repair configuration](facilities-repair-forms-local-2026-12-17.md): existing saved receipt cipher, Facilities routes and `facilities_repairs_enabled=True`. In **Fictional repair workspace**, refresh access as the assigned technician. The assigned list loads automatically. Open its button, confirm the report binding, then follow the existing fictional notes/review journey. Refresh the list after changes. A valid supervisor without a technician assignment has an empty personal list; explicit review access still permits the manual-reference path.

```powershell
python -m pytest tests/unit/test_facilities_assigned_repairs.py tests/unit/test_facilities_repair_http.py tests/unit/test_facilities_http_composition.py tests/unit/test_facilities_repairs.py tests/unit/test_facilities_repair_contracts.py tests/unit/test_facilities_directory_contracts.py -q
node --check apps/api/app/facilities_assets/repairs.js
python -m ruff check .
python -m ruff format --check .
python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term
```

For database/browser reproduction use a **new disposable** local PostgreSQL/pgvector store and the existing fictional fixtures, never a primary user database. Set `ENVIRONMENT=test`, `DATABASE_URL` for that fixture, `RUN_INTEGRATION_TESTS=1`, `RUN_RECIPIENT_DB_BROWSER_TESTS=1`, `RECIPIENT_BROWSER_DISPOSABLE_DB=1`, an existing Chromium executable in `RECIPIENT_BROWSER_EXECUTABLE` and a new owned `RECIPIENT_BROWSER_OUTPUT`. The existing local guard requires database `dpd_recipient_browser`; CI's fixture is allowed separately. Apply existing migrations/seeds only there.

```powershell
python -m pytest tests/browser tests/integration/test_facilities_repair_http.py tests/integration/test_facilities_repairs.py tests/integration/test_facilities_directory.py tests/integration/test_facilities_reference_action.py tests/integration/test_facilities_reference_tracking.py tests/integration/test_facilities_reference_delivery.py tests/integration/test_facilities_reference_intents.py tests/integration/test_postgres_job_outbox_store.py -q
```

The browser's wrong-actor response and lost acknowledgement are injected test controls. Underlying authorized records, receipt validation and saved-read recovery use genuine local fixture storage. This is not external identity/maintenance acceptance, a physical-device test or a real network-outage claim.

## Screenshots

![Assigned fictional repairs — desktop](assets/facilities-assigned-repairs-2026-12-17/repair-assigned-desktop.png)

![Assigned fictional repairs — Arabic mobile](assets/facilities-assigned-repairs-2026-12-17/repair-assigned-arabic-mobile.png)

## Remaining scope

Private file/photo uploads, supervisor-wide discovery, reassignment/unavailability, closure/reopening, historical investigation, operational approval consumption, notifications/webhooks, retention/read auditing and provider/domain acceptance remain pending. The conservative current-approval requirement still governs repair writes. A fictional verified note is not evidence of a physical repair or incident closure. Facilities remains incomplete; the saved operator-authentication checkpoint stays paused.

Parent [CI](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/50002493656) and [Dependency Review](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/50002493647) passed. New-head checks are separate. No real dispatch, customer message, account/data reset, paid provisioning, merge or deployment occurred.

[Machine-readable results](facilities-assigned-repairs-local-2026-12-17.json) · [Source hashes](facilities-assigned-repairs-source-manifest-2026-12-17.json).
