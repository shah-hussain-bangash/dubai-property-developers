# Facilities organization registry — local verification

14 December 2026. Base revision: `d65c8211e2b3940d8262cbe42e95dc3d3f7b27fd`, PR #87. All 11 CI jobs and Dependency Review passed on that base before this increment; these are historical base results.

## Connected scope

Added a read-only organization-admin location screen at `/api/v1/membership-auth/facilities/setup/workspace`. In the explicitly configured local composition, an existing owner member opens **Organization location registry** from the saved-report workspace. A current owner check runs on the server before returning the page, and the existing directory API rechecks organization/session authority for every read. Commercial agent accounts cannot open the screen or its registry API. The link is hidden for non-owners and when setup is not enabled; hiding the link is not the authorization boundary.

The screen shows active buildings, units and assets, their stable references and parent references from the existing PostgreSQL directory. It loads 25 rows at a time, supports refresh and continuation, and distinguishes loading, empty, unavailable and failed-read states. Failed or revoked reads clear displayed rows. English/Arabic RTL, visible keyboard focus, readable stacked location cards and mobile width are included. Location names use text nodes and do not execute embedded HTML.

This reuses the existing owner/session policy, setup opt-in and directory repository. No schema, role, account or permission changes are introduced. Normal runtime entry points remain unchanged. The new page is read-only: location creation, grant management and technician assignment interfaces are still pending. The broader five-workspace requirement is incomplete.

## Checks and actual outcomes

- Combined database/browser run: **67 passed**, two dependency warnings, 42.25 seconds. Includes all **14 browser regressions**, 14 setup HTTP cases, 22 directory cases and 17 composition unit cases.
- Focused final-navigation run after link styling: **33 passed**, two warnings, 10.01 seconds. Includes actual browser reload plus owner/agent routing.
- Final card-layout browser run: **two passed**, two warnings, 4.27 seconds. Both screenshots below come from this final run.
- Scoped Ruff check/format: passed for six Python files. Mypy: passed for three changed API modules. Both JavaScript files passed Node syntax checking.
- The workflow's named browser-case assertion now requires all **14 named cases** without skips. Its final JUnit acceptance and missing/skipped negative controls passed; workflow YAML parsed successfully.
- The final publication scope passed the existing redacted credential scan without new exceptions.

Full backend suite: **3,614 passed, 507 skipped, 4 known expected failures, 7 warnings**, 223.85 seconds; **81.71% line coverage** (80% minimum). Browser/integration opt-ins were exercised separately above. The final card-only style correction was then verified in the dedicated final-layout browser run. No frontend source changed; the frontend suite was not repeated for this increment.

The browser fixture uses separately preissued synthetic owner and agent member sessions. Fresh browser sign-in is independently covered by the existing F07 tests; this increment does not claim new external-provider acceptance. It verifies 25/30-row pagination, reload, parent/type display, text-only handling of an HTML-shaped name, recovery from a synthetic 503, empty state, cleared rows after owner suspension, agent denial and unchanged database audit count during read-only activity. Existing directory integration cases cover organization boundaries and scope filtering.

One final-verification attempt could not start its owned temporary PostgreSQL container in the existing readiness window; the runner removed that container. The unchanged runner succeeded on retry. Screenshot inspection then found an inherited flex-list style compressing mobile card details. A targeted block-layout fix and browser assertion corrected it; the final two-case run passed. No timeout limits or authorization rules were relaxed.

## Actual local screenshots

![Read-only owner location registry](assets/facilities-registry-2026-12-14/owner-registry.png)

![Arabic registry at 320-pixel mobile width](assets/facilities-registry-2026-12-14/owner-registry-arabic-mobile.png)

Both captures were visually inspected. The mobile check asserts RTL, no horizontal document overflow and stacked cards; this is not a full accessibility, real-device or linguistic acceptance claim. [Machine-readable evidence](facilities-registry-local-2026-12-14.json) records each executed case and scenario. [Source checksums](facilities-registry-source-manifest-2026-12-14.json) identify the files in this increment.

## Reproduction

From the repository root, using an existing development interpreter, installed Chromium, Docker access and the cached `pgvector/pgvector:pg16` image:

```powershell
$pythonPath = (Resolve-Path '..\.venv\Scripts\python.exe').Path
$browserPath = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-registry-' + [guid]::NewGuid().ToString('N'))
$cases = @(
  'tests/browser',
  'tests/integration/test_facilities_setup_http.py',
  'tests/integration/test_facilities_directory.py',
  'tests/unit/test_facilities_http_composition.py'
)
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
```

Adjust interpreter/browser paths for your environment. The guarded runner creates and migrates only a labelled temporary database on a generated loopback port. Tests own their temporary TLS, browser profiles and HTTP servers. Each successful run removed its database and stopped its own browser/server processes. The original preview remains running. Random-port test services are not persistent preview links.

The new test names are `test_facilities_owner_registry_browser[pagination-revocation]` and `[empty-recovery]` in [test_facilities_registry_browser.py](../../tests/browser/test_facilities_registry_browser.py). Five owner/agent/query/body/cross-site HTTP cases were added to [test_facilities_setup_http.py](../../tests/integration/test_facilities_setup_http.py).

## Remaining work

Persistent local service configuration and activation, complete Next.js portal browser acceptance, creation/grant-management UI, all five authorized workspaces, work-order delivery and repair verification, and the remaining Facilities capabilities stay pending. External identity and maintenance-provider acceptance require approved accounts/configuration; none has been confirmed. Existing recovery/fencing expected failures remain unresolved. Nothing was merged, deployed, reset or sent externally. Facilities completion and the paused operator-authentication reminder remain false.
