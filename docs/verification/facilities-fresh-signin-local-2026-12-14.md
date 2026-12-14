# Facilities fresh browser sign-in — local verification

14 December 2026. Base revision: `7e4b849209de10f6b5c02bc0c5f37e7861ca28ac` on PR #87. That revision's 11 CI jobs and Dependency Review passed before this increment. Those are historical results, not results for this new change.

## What changed

Added three actual Chromium regressions for the existing opt-in Facilities sign-in. The browser starts with an empty profile and no cookies, loads the member entry, clicks **Start local test sign-in**, visits a separate loopback-hostname provider page, and explicitly continues as a fictional identity. The existing callback validates signed mock claims, nonce, PKCE and browser binding, creates the durable member session, and redirects to the fixed neutral entry. The browser then follows its same-site **Continue to saved reports** link.

The new provider screen and signing transport exist only inside the test fixture. They collect no password, call no external provider and are never installed by a normal application entry point. No member cookie is inserted through the browser automation API. Existing reviewed synthetic identity enrollment and location grants are test prerequisites; sign-in does not create those permissions.

The approved journey creates one fictional report, reloads the workspace, opens the saved report and checks its description. A callback replay returns 401 while the original session remains valid. Independent SQL confirms one session, one consumed attempt with cleared PKCE material, one incident owned by the signed-in member, one revision and one atomic `facilities.reported` audit.

The unknown-identity journey completes the mock exchange but receives no session and cannot enter the protected workspace. The no-grant journey receives a valid member session, sees no reportable locations and receives 403 when submitting directly to the protected report API. SQL confirms neither negative journey created an incident.

CI now requires all **12 named browser cases**, with no skips, including these three new cases. Existing application code, colours, public website, sign-ins and running preview were unchanged by this increment.

## Measured results

- Final selected run: **42 passed, zero failed/skipped, two dependency deprecation warnings, 30.59 seconds**.
- Includes **12 actual browser cases**, seven entry integration cases, six workspace integration cases and 17 composition unit cases.
- New browser cases: `test_facilities_fresh_browser_signin[approved]`, `[unknown_identity]` and `[no_grant]`, in [test_facilities_signin_browser.py](../../tests/browser/test_facilities_signin_browser.py).
- Scoped Ruff check and format check passed for the new test.
- Workflow YAML parsing and the updated named-case gate were checked against the final browser JUnit results. The gate was also checked to reject a missing or skipped case.
- The final source/evidence scope passed the existing credential scanner without new exceptions.

The first test-authoring runs failed because assertions expected description text in a queue that displays references, expected a numeric status in an error body, and did not wait for a new document after reload. Those harness assertions were corrected; no application fix or timeout increase was required. One intermediate collection run contained a test syntax error, corrected before final acceptance. Failed attempt logs remain local and are not presented as passing results.

Full backend/frontend suites were not rerun for this test-and-evidence-only increment. The base's historical local results were 3,614 backend tests passed (497 skips and four known expected failures), 81.78% line coverage and 1,572 frontend tests passed; see [F06 evidence](facilities-entry-local-2026-12-14.md). Existing recovery/fencing expected failures remain unresolved.

## Actual local browser evidence

Fresh session received through the callback, with no injected member cookie:

![Fresh local member entry](assets/facilities-fresh-signin-2026-12-14/fresh-member-entry.png)

Saved fictional report reopened after reload:

![Owned report after fresh local sign-in](assets/facilities-fresh-signin-2026-12-14/fresh-member-saved-report.png)

[Machine-readable results](facilities-fresh-signin-local-2026-12-14.json) include the traceable fictional report reference and all executed test names. [Source checksums](facilities-fresh-signin-source-manifest-2026-12-14.json) identify the reviewed files. Images are browser captures, not mockups. Only the desktop screenshots shown were inspected in this increment; no new mobile, accessibility or Arabic acceptance is claimed.

## Reproduction

From the repository root, with the existing development dependencies, a cached `pgvector/pgvector:pg16` image, Docker access and an installed Chromium browser:

```powershell
$pythonPath = (Resolve-Path '..\.venv\Scripts\python.exe').Path
$browserPath = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-signin-' + [guid]::NewGuid().ToString('N'))
$cases = @(
  'tests/browser',
  'tests/integration/test_facilities_entry.py',
  'tests/integration/test_facilities_workspace.py',
  'tests/unit/test_facilities_http_composition.py'
)
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
```

Adjust the interpreter/browser paths for your checkout. The existing runner requires a new evidence directory, creates a labelled temporary PostgreSQL container on a generated loopback port, migrates that database, enables the explicit browser-test flags and checks ownership before removing its container. Tests use generated local TLS and fresh browser profiles. The successful run removed its database and stopped its own HTTP/browser processes; existing services and the user's preview remain intact. Evidence is local; these random-port test services are not persistent preview links.

## Remaining dependencies and scope

Persistent local runtime configuration and activation are still pending. This increment does not verify the complete Next.js Admin portal in a browser; the F06 link guard has separate frontend tests. External identity-provider acceptance requires an approved provider account and configuration; none was supplied. All five Facilities workspace routes, work-order dispatch/repair/verification, remaining backend capabilities and external/domain acceptance remain open in the delivery matrix. Facilities is incomplete, and the paused operator-authentication reminder remains undelivered.
