# Facilities member sign-out — local verification

16 December 2026. Base revision: `1b47d60e0a220224c4faef7425e6567b4904f044`, PR #87.

The saved-report workspace now offers **Sign out of Facilities**, in English and Arabic. It uses the existing session-bound CSRF endpoint and organization-scoped logout API. Unsaved drafts require confirmation before being discarded. Confirmed sign-out clears displayed records and returns directly to the existing member entry, where a fresh sign-in is required. Unconfirmed responses clear the display, explain the uncertainty and offer an explicit retry or member-entry link. No session backend, commercial role or primary account policy was changed.

The existing fresh-sign-in Chromium journey now signs out after creating and reopening an owned fictional report. The test accepts a synthetic draft-discard confirmation, verifies member entry shows no signed-in session, and verifies both session inspection and protected workspace reads return 401. Independent SQL verifies the durable session has a non-null revocation timestamp while the original incident, reporter, revision and report audit remain intact. The sign-out path does not delete saved reports.

**26 passed**, zero failures/skips, 2 dependency warnings, 55.41 seconds: all **20 browser journeys** plus six workspace integration cases. Scoped Ruff check/format, Mypy for the changed API module and Node syntax checking passed. The publication scope passed the existing credential scanner without new exceptions. Full backend/frontend suites were not repeated for this UI/asset change; previous results and known recovery/fencing expected failures remain historical in [F11 evidence](facilities-access-local-2026-12-14.md).

Two initial runs passed 25 cases but the sign-out journey timed out. The frontend had used an incorrect logout path; it was corrected to the existing `/session/logout` endpoint. The verified run accepted the synthetic draft confirmation and checked the completed transition to member entry. This is local PostgreSQL/HTTPS/Chromium evidence with mock-provider sign-in, not real-provider acceptance. It does not claim exhaustive cancellation or lost-logout-response browser acceptance.

![Member entry after confirmed Facilities sign-out](assets/facilities-signout-2026-12-16/facilities-signed-out.png)

This actual desktop capture was visually inspected. The sign-out control has Arabic text through the existing language switch; the existing member-entry shell remains English. No new full linguistic, accessibility or real-device acceptance is claimed. [Machine-readable results](facilities-signout-local-2026-12-16.json) retain the fictional report reference and executed case names. [Source checksums](facilities-signout-source-manifest-2026-12-16.json) identify the publication scope.

Reproduce from the repository root with existing development dependencies, Chromium, Docker access and the cached PostgreSQL fixture image:

```powershell
$cases = @('tests/browser', 'tests/integration/test_facilities_workspace.py')
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-signout-' + [guid]::NewGuid().ToString('N'))
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
```

Set `$pythonPath` and `$browserPath` to existing executables. The guarded runner owns and removes its temporary database and browser/server processes. Existing accounts, databases and services are preserved. Test ports are not persistent preview URLs.

The base CI frontend dependency audit failed for `semver` (GHSA-rfgr-cjwv-66j6), blocking the frontend job before its tests. [Failed job](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49722991151/job/153170759349). That dependency correction remains pending; no dependency manifests or audit thresholds were changed in this increment.

Persistent local activation, complete portal browser acceptance, remaining authorized workspaces and the work-order lifecycle remain pending. External-provider accounts/configuration remain unconfirmed. Facilities completion and the paused operator reminder remain false. Nothing was merged or deployed.
