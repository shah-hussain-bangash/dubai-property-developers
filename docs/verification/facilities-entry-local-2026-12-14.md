# Portal Facilities entry — local verification, 14 December 2026

Base revision: `4e9c2e6e57a9f412e8b2c46456b3656e20474051`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87). All 12 GitHub checks passed on that historical base. This increment has separate [results](facilities-entry-local-2026-12-14.json) and a [source manifest](facilities-entry-source-manifest-2026-12-14.json).

## Entry and account boundary

The Admin portal's **Facilities** navigation now opens the existing `/facilities` page with a workspace-access panel above the unchanged full UI preview. When explicitly configured for local use, its link opens `/api/v1/membership-auth/facilities/entry` on the configured member API site. Without valid configuration, the panel explains that the saved-report connection is unavailable and keeps the preview usable.

The target is server-owned configuration: exact HTTPS loopback origin, explicit opt-in and a hostname different from the portal's hostname. Different ports alone do not separate cookies. Public hosts, credentials, paths, queries, fragments, missing/ambiguous hosts and shared-host configurations produce no link. The panel uses a normal `noopener noreferrer` navigation link; it makes no proxy/fetch request and transfers no portal credential, role, organization identifier or return URL.

The member entry page reuses the existing membership session and mock OIDC flow. It first checks that site's member session. A verified session offers an explicit continuation to the saved-report workspace; missing sessions can start the configured local test sign-in. The provider destination must match the configured HTTPS authorization endpoint. This is a mock-provider flow and collects no password on the entry page.

When the workspace feature is enabled, a successful callback returns to the **fixed member entry page**, then the user continues through a same-site navigation to the protected workspace. This accommodates provider-return navigation without weakening the protected API's cross-site rules. No client-selected return target is accepted. Other sign-in compositions retain their prior landing behavior.

Opening entry does not issue a member session, accept a legacy portal session, remove existing cookies, create membership or grant Facilities access. Successful sign-in still requires a linked, approved existing membership; reporting/review requires separately assigned location permissions. The page is origin-checked, private/no-store, CSP-protected and non-frameable. Normal API startup does not enable this composition.

## Local configuration

For an operator-managed local member API already configured with its reviewed mock flow, durable sessions, organization resolver, rate guard and HTTPS origin, enable `facilities_routes_enabled=True` and `facilities_workspace_enabled=True` in the existing `install_mock_membership_auth` composition. Setup controls remain a separate opt-in. The callback landing is fixed by the workspace setting; a legacy explicit workspace landing is normalized through member entry.

On a portal served from `localhost`, configure its server environment with an already running member API on a distinct loopback hostname, for example:

```text
DUBAI_FACILITIES_LOCAL_ENTRY_ENABLED=1
DUBAI_FACILITIES_MEMBER_ORIGIN=https://127.0.0.1:8443
```

The port is an example, not a deployed service. Use the actual approved local origin with no trailing slash. Restart the operator-managed portal after configuration. This task did not set these values on the running preview, start a persistent identity service or provision credentials. External acceptance requires an approved provider test client/users and callback environment; the current identity store follows the existing Google issuer-link boundary.

## Verification

- **1,572 frontend tests passed** across 160 files. The 17 new access-panel/configuration cases cover safe configured navigation, disabled/unconfigured states, shared-cookie-host refusal, nonlocal/HTTP/credential/query targets and absence of fetch/proxy side effects. Existing Facilities preview and navigation regressions passed.
- Frontend type checking and the production build passed. The first build encountered an unrelated global temporary-directory permission error; the successful isolated-copy build used a fresh task-owned temporary folder. Frontend lint passed with **zero errors and 11 existing image-optimization warnings**; no application lint rule was weakened.
- **178 combined checks passed**, including all nine browser regressions, 95 PostgreSQL integration cases and 74 unit/contract cases, with two existing deprecation warnings and nine passing subtests. The final callback-focused rerun also passed after fixing the neutral member-entry landing.
- Fresh mock sign-in used real durable OIDC attempts, signed token verification, PKCE, browser binding and persisted membership sessions in two fictional organizations. Each returned to the fixed entry path and produced an owned report only where an explicit fixture grant already existed. Callback replay did not issue another session. Unknown subjects and unsupported routing were denied. Sign-in without a Facilities grant left discovery empty and reporting forbidden.
- The entry page neither accepted nor removed a supplied legacy portal cookie. Existing-member entry/continuation was exercised in the real Chromium report journeys. This browser check used a test-issued durable member session; the fresh provider callback path was verified separately through actual HTTP handlers and PostgreSQL. Interactive external-provider sign-in is not claimed.
- Final independent backend run: **3,614 passed, 497 skipped, 4 expected failures and 7 warnings**, in 212.28 seconds. Coverage **81.78%** exceeds the required 80%. Opt-in integration/browser cases were separately enabled above. Existing recovery/fencing expected failures remain unresolved.
- Source mypy passed for **395 files**. Entry JavaScript syntax checked successfully. Scoped lint and credential-scan results are recorded in the JSON.

An initial wider backend run hit the existing 30-second knowledge-recovery subprocess limit while builds were running concurrently. Its unchanged three-test file passed separately in a task-owned temporary directory. A final sequential backend run uses an independent coverage data file and fresh temporary directory. Only final passing runs are presented as acceptance; initial failures remain historical diagnostics.

![Verified local member entry](assets/facilities-entry-2026-12-14/member-entry.png)

## Reproduce

Run frontend tests, `npm run typecheck`, lint and build from `apps/dashboard`. Keep build/test temporary folders owned and isolated on Windows; do not grant access to unrelated temporary directories. For the real database and browser checks, supply installed Python/Chromium paths, Docker with cached `pgvector/pgvector:pg16`, and a new evidence directory:

```powershell
$cases = @(
  'tests/browser',
  'tests/integration/test_facilities_entry.py',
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

The fixture owns its temporary database, TLS material and isolated browser profiles. It removes its own database afterward, preserving existing accounts, data and running services. The final focused callback rerun selects `test_facilities_entry.py`, `test_facilities_browser.py`, `test_facilities_workspace.py` and `test_facilities_http_composition.py` through the same runner.

## Remaining delivery

F06 implements the local portal handoff and member entry. The current preview is not runtime-activated by this task. Full portal-to-provider interactive acceptance, approved identity-provider accounts, persistent local service configuration, all five Facilities workspace routes, work orders and repair verification remain pending. English/Arabic intake remains unchanged; the new entry shell is currently English. No production deployment, merge, paid service, primary-data reset, role bootstrap or real messages occurred. Facilities completion and the paused operator reminder remain false.
