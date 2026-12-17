# Connected Facilities intake — local browser verification, 14 December 2026

Base revision: `92adeda2250032a6155bb94b1b579c424b62f2af`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87). All 12 GitHub checks passed on that historical base. This increment's [results and trace references](facilities-workspace-local-2026-12-14.json) and [source manifest](facilities-workspace-source-manifest-2026-12-14.json) are recorded separately.

## Connected slice and access

The first saved-report screen is served at **`/api/v1/membership-auth/facilities/workspace`** on an explicitly configured local API origin. It reuses the existing durable member-session, organization, CSRF, scoped directory and incident services. `facilities_workspace_enabled=True` is an additional default-false setting; it requires the existing Facilities route opt-in. No normal entry point enables it. The original public website, Admin/Agent sign-in pages and full synthetic Facilities preview remain unchanged.

The screen discovers permitted reporting/review locations, creates a saved report, shows its receipt and accessible queue, reloads the persisted record, requests missing details where an explicit review grant permits it, and lets the original reporter save a new version. It uses the established navy/gold palette, readable labels and English/Arabic controls, with a 320px layout and RTL shell. Review controls depend on loaded permitted locations; more-location controls allow continued discovery. Server enforcement remains authoritative.

Known validation errors reopen the form for correction. An uncertain create response retains the exact request and body in page memory for an explicit same-request retry; no automatic business retry occurs. Confirmed creation stays confirmed even if a later queue read fails. Version conflicts keep the local edit draft and disable writes until the user explicitly reloads and reviews the saved record. Reloading a dirty edit asks before replacement. Unsaved/unconfirmed state has a before-unload warning; forced closure/reload does not provide durable draft or retry recovery. No report text is stored in localStorage or sessionStorage.

Lost access clears displayed private details and disables reporting. The page has private/no-store headers, no embedded session or CSRF credential, hash-based script/style CSP, blocked framing and text-only rendering of supplied content. The read/write APIs keep their existing protections. A narrowly opted-in exception allows **GET document navigation with `Sec-Fetch-Site: none` only to this workspace path**, using the same valid session; cross-site navigation and non-document/API requests remain rejected. External-provider return navigation is not certified by this local exercise.

## Actual evidence

- **171 combined checks passed**, including **all nine named browser regressions**, 88 PostgreSQL integration cases and 74 unit/contract cases, with two existing deprecation warnings and nine passing subtests.
- Two new Chromium journeys used a fresh loopback HTTPS server and owned temporary PostgreSQL database. An actual durable reporter session submitted a fictional report. A simulated lost acknowledgement occurred after commit; the UI did not retry automatically, and the explicit same-request retry produced exactly one report and one initial revision/audit. A browser reload rediscovered the same record and source reporter.
- A separate authorized reviewer session saved a missing-detail question. The reporter then saved version 3, retaining supplied Arabic text. Literal `<img>` text created no HTML image node. Independent SQL reads confirmed the reporter, exact revision count and report/detail-request audits.
- The stale-draft scenario independently saved version 4, then proved that a stale browser version 3 submission could not overwrite it. The local draft remained and further edits were disabled. The other scenario verified grant revocation, then durable session revocation, hiding records and clearing details.
- Desktop, 320px mobile and Arabic RTL screenshots were inspected. Early startup failed because the API transport rejected direct document navigation; the workspace-only navigation rule fixed it. A later combined run caught a test navigation race; waits now require the replacement document. The final combined rerun passed without retrying business actions to hide failures.
- **Full backend: 3,614 passed, 490 skipped, four expected failures and seven warnings**, in 222.38 seconds; coverage **81.83%** exceeds the required 80%. Default-run opt-in cases were separately enabled above. Existing recovery/fencing expected failures remain unresolved.
- **108 focused authentication/composition checks passed**. Source mypy passed for **394 files**. JavaScript syntax checked successfully. Workflow YAML parsed and its exact nine-name/no-skips guard passed against the actual nine browser results. A local wheel built with isolated declared build tools contained the page module and matching CSS/JavaScript bytes; the project environment was not upgraded. Final scoped lint and credential-scan results are in the JSON record.

The browser sessions were issued and installed by the isolated test harness. Provider identities/MFA assertions were synthetic; this is not interactive provider sign-in acceptance. Test record IDs in the JSON belong to disposable databases removed after verification. Existing databases, personal browsers and the running website preview were preserved.

## Screenshots

These are actual screenshots of saved fictional records, not mockups. The literal-markup fixture intentionally verifies safe text rendering.

![Saved local report](assets/facilities-connected-2026-12-14/desktop.png)

[320px mobile](assets/facilities-connected-2026-12-14/mobile.png) · [Arabic RTL](assets/facilities-connected-2026-12-14/arabic.png) · [Stale draft blocked](assets/facilities-connected-2026-12-14/stale.png)

## Reproduce

With development dependencies, Docker, the cached `pgvector/pgvector:pg16` image and an existing Chromium executable, run from the repository root. Supply absolute Python/browser paths and a new evidence directory. The runner owns its loopback database, synthetic sessions, temporary TLS material and browser profiles; it preserves existing services.

```powershell
$cases = @(
  'tests/browser',
  'tests/integration/test_facilities_workspace.py',
  'tests/integration/test_facilities_directory.py',
  'tests/integration/test_facilities_provisioning.py',
  'tests/integration/test_facilities_setup_http.py',
  'tests/integration/test_facilities_grant_migration.py',
  'tests/integration/test_facilities_http.py',
  'tests/integration/test_facilities_intake.py',
  'tests/unit/test_facilities_directory_contracts.py',
  'tests/unit/test_facilities_intake_contracts.py',
  'tests/unit/test_facilities_provisioning_contracts.py',
  'tests/unit/test_facilities_http_composition.py',
  'tests/unit/test_browser_migration_review.py'
)
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $newEvidenceDirectory -TestPaths $cases
```

`facilities-browser-report.json` and screenshots are saved beneath each `scenario-facilities-*` output directory. The normal integration CI runs all nine named browser cases and uploads their evidence. No credentials, bootstrap URLs or live preview link are published: the temporary server and database stop after the test.

## Remaining delivery

F05 verifies the first connected local intake screen. It does not connect the entire original preview, cut over legacy sign-in, route all five workspaces, or implement work orders, attachments, notifications, dispatch or verified repair closure. Main-portal navigation/session integration, broader workspace UX and operational workflows remain next. Native assistive-technology, physical-device, durable draft/restore, process-restart/backup, external-provider and domain acceptance remain pending. No merge, deployment, paid service or real customer message occurred. Facilities remains unfinished and the paused operator reminder remains false.
