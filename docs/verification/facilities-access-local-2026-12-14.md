# Facilities inherited location grants — local verification

14 December 2026. Base revision: `6a82e534833f0b54a2286b50db52326b97d06aaf`, PR #87. Its CI workflow and Dependency Review passed before this increment. Those are historical base results.

## What changed

The owner permission screen now explains which active direct or parent-location grants permit the selected `report` or `review` scope. It shows source location names/references, grant versions and a read-only **Inspect this parent grant** action. Opening a parent grant clears scope review and performs inspection; it does not revoke or grant anything automatically.

The new owner-only endpoint is `/api/v1/membership-auth/facilities/setup/access/{user_id}/{location_id}/{permission}`. It uses the same bounded location-scope rule as report/review operations: active organization locations, valid building/unit/asset ancestry, at most three levels, explicit active same-organization grants, and the requested permission. The canonical rule was extracted into a shared protected helper so explanation and operational checks do not implement separate grant policies. Existing grant mutation, membership-role and session policies remain unchanged.

The response separately states whether the target account is approved/active with an active membership. **A location grant explanation is not an authorization receipt:** a valid current session, record ownership/review rules and all operational checks still apply. A suspended member can have active grants listed for cleanup while being ineligible to act. Unusable location scopes return no matching sources; foreign source names are never exposed.

The screen preserves the distinction between a revoked direct grant and access inherited from a building or unit. After each successful inspection or change, it reads the current explanation. An explanation failure clears old sources and shows unavailable state, without pretending that a confirmed direct-grant save failed. The next inspection retries reads only. English/Arabic RTL and the existing navy/gold theme are retained.

## Results and boundaries

- Initial focused database/browser run: **82 passed**, two dependency warnings, 29.31 seconds.
- Final selected run: **131 passed**, zero failed/skipped, two dependency warnings, 91.22 seconds. Includes all **20 browser journeys**, 13 new access explanation integration cases, 13 intake cases, 22 directory cases, 16 provisioning cases, 30 setup HTTP cases and 17 composition unit cases.
- Scoped Ruff check/format passed for seven Python files. Mypy passed for four changed source modules. The form script passed Node syntax checking.
- CI now requires all **20 named browser cases**, without skips. The exact assertion and missing/skipped negative controls were checked against the final JUnit; workflow YAML parsed successfully.
- The final publication scope passed the existing redacted credential scan without new exceptions.

Full backend suite: **3,614 passed, 542 skipped, 4 known expected failures and 7 warnings**, 219.33 seconds; **81.35% line coverage** exceeds the required 80%. Browser/integration opt-ins were exercised separately above.

The new browser cases are `test_facilities_inherited_access_browser[inherited-retained]` and `[read-failure]` in [test_facilities_access_browser.py](../../tests/browser/test_facilities_access_browser.py). They use preissued synthetic member sessions; fresh mock-provider sign-in remains independently covered by F07. This is local Chromium/HTTPS/PostgreSQL verification, not external-provider or production acceptance.

In the inherited-access journey, the fictional member initially has both building and unit report grants. The owner revokes the unit's direct grant. The explanation still lists the building source, and the member successfully creates an owned report through the actual connected screen. The owner then explicitly inspects and revokes the building grant. No usable source remains, reporting becomes unavailable, and reading the saved report returns 403. Independent SQL confirms the report's original owner, both revoked grants and four grant-change audits including fixture setup.

The failed-read journey returns a synthetic 503 for one explanation read. Old sources disappear, the unavailable state is shown, and a subsequent explicit inspection recovers the parent source without any grant write. SQL confirms only the original fixture grant/audit exists.

[test_facilities_access.py](../../tests/integration/test_facilities_access.py) checks agreement with report API outcomes, three-level asset sources, suspended-member eligibility, inactive ancestry, permission separation, owner/agent boundaries, foreign/unknown members, an actual other-organization location, and unsupported query/body/cross-site requests. Existing intake, directory and provisioning suites also run against the extracted canonical rule. No Next.js frontend source changed, so its separate suite was not repeated.

## Actual local screenshots

Revoked unit grant while a building grant still permits the location scope:

![Inherited building grant after direct revocation](assets/facilities-access-2026-12-14/inherited-access.png)

Arabic mobile explanation after read recovery, with the parent source still active:

![Arabic inherited-access explanation](assets/facilities-access-2026-12-14/access-arabic-mobile.png)

Failed explanation reads and source clearing were verified automatically in the read-failure browser case.

The final captures were visually inspected. Browser checks assert RTL and no document overflow at 320 pixels. These do not establish full accessibility, real-device or linguistic acceptance. [Machine-readable evidence](facilities-access-local-2026-12-14.json) retains executed test names, fictional organization/member/location/report references and SQL outcomes. [Source checksums](facilities-access-source-manifest-2026-12-14.json) identify this increment.

## Reproduction

From the repository root, using existing development dependencies, installed Chromium, Docker access and the cached `pgvector/pgvector:pg16` image:

```powershell
$pythonPath = (Resolve-Path '..\.venv\Scripts\python.exe').Path
$browserPath = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-access-' + [guid]::NewGuid().ToString('N'))
$cases = @(
  'tests/browser',
  'tests/integration/test_facilities_access.py',
  'tests/integration/test_facilities_intake.py',
  'tests/integration/test_facilities_directory.py',
  'tests/integration/test_facilities_provisioning.py',
  'tests/integration/test_facilities_setup_http.py',
  'tests/unit/test_facilities_http_composition.py'
)
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
```

Adjust interpreter/browser paths for your checkout. The existing guarded runner owns its labelled temporary database on a generated loopback port, generated TLS, browser profiles and HTTP processes. Successful runs removed their databases and stopped only their own browser/server processes. The original preview remains running. Random test ports are not persistent preview links.

## Remaining delivery

Persistent local activation, complete Next.js portal browser acceptance, remaining authorized workspaces, work-order dispatch, technician updates, repair verification and the remaining Facilities capabilities are pending. The new explanation covers location grants and basic target eligibility, not a complete session-specific or record-specific authorization trace. Approved external identity/maintenance provider accounts and configuration remain unconfirmed. Existing recovery/fencing expected failures are unresolved. No schema, primary accounts/data, live integration, merge or deployment was changed. Facilities completion and the paused operator-authentication reminder remain false.
