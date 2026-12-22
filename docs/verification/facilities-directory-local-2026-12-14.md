# Facilities scoped directory — local verification, 14 December 2026

Base: `296efc8a4c992d82ebde458e05d06ae82ecc75f8` on [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87). All 12 GitHub checks passed on that historical base. [Results and test names](facilities-directory-local-2026-12-14.json) and the [source manifest](facilities-directory-source-manifest-2026-12-14.json) identify this increment independently.

## Added read models

`FacilitiesDirectory` uses the same database factory, organization lock and transaction-bound membership-session authority as intake and provisioning. Authority is checked before the read and again before returning it. No schema migration or permission changes are introduced.

- Location discovery selects active locations under explicit `report` or `review` grants. The SQL checks the same bounded building/unit/asset hierarchy as the existing individual-record policy, including active ancestors and organization boundaries. A unit grant covers that unit and its assets; it does not expose neighboring units or the building's other records.
- The incident queue contains a caller's own reports only with current report access, and other reporters' incidents only with explicit review access. This matches the existing individual-read policy, including its own-report requirement. Organization ownership alone does not permit incident discovery.
- The organization administrator can separately page through active operational locations for setup. This administrative registry is not incident permission. Inactive locations and their descendants are excluded from operational discovery; this increment is not an archive-management interface.

Access selection happens inside the database before ordering and limiting results. Each page contains at most 50 items, default 25, with one extra row used to determine `next_after`. The cursor is the last visible UUID, not a grant or authority token. Every page rechecks the current session and access policy. Changes between requests can alter later pages; no fixed snapshot, global count or completeness metric is implied.

Location records contain references, kind, code and parent reference. Incident summaries contain incident/location/reporter references, version, status and the supplied urgent flag. Descriptions, missing-detail text, request fingerprints and credentials are omitted. The urgent flag still does not represent a notification, assessment or dispatch.

## HTTP boundary

The existing explicitly enabled local Facilities composition now supplies its directory service. Normal application entry points still do not enable Facilities. Paths are under `/api/v1/membership-auth/facilities`:

| Method and path | Scope and query |
|---|---|
| `GET /directory/locations` | Explicit location grants; `permission=report` by default or `review`, plus `limit` and `after` |
| `GET /incidents` | Current caller's readable incident summaries; `limit` and `after` |
| `GET /setup/locations` | Current organization administrator; additionally requires setup-route opt-in; `limit` and `after` |

The existing report submission at `POST /incidents` and setup creation at `POST /setup/locations` remain available only under their original explicit settings. Reads reuse trusted organization routing, origin/session and rate checks. Responses are private/no-store and labelled `mode: mock`; queue responses retain `dispatch_connected: false`.

Duplicate parameters, unknown authority/filter fields, non-ASCII or out-of-range limits, malformed cursors, unsupported permission names and read bodies are rejected. An authenticated caller with no applicable grants receives an empty scoped page; it is not evidence that the organization has no incidents. Unexpected internal errors remain redacted.

## Actual local checks

- **152 combined Facilities checks passed**, with two existing deprecation warnings and nine passing subtests: 82 actual PostgreSQL cases plus 70 unit/contract cases. The new directory contributes 22 integration/HTTP cases and nine page/cursor contract cases. Existing intake, setup, migrations and composition regressions were included.
- A distinct fictional agent discovered no locations before its explicit unit grant, then paged through only its unit and asset, submitted a report, and found its saved report in the queue. The separate administrator reviewed that report through its existing review grant. After revocation, location and queue pages were empty and the individual report read was denied.
- SQL-directory results were compared with the existing per-location authority check for both report/review permissions and both users. Other-user reports, neighboring units, other organizations, inactive/malformed ancestry and revoked sessions were excluded as appropriate. Pagination preserved UUID order without duplicates, and grant revocation was enforced between pages.
- Admin-registry separation, malformed/duplicate/oversized query values, read bodies, unsupported queue filters, missing session cookies and private internal-error handling were checked through HTTP. Summaries were asserted not to contain supplied private report text.
- Source mypy passed across **393 files**. Scoped Ruff and formatting passed for eight Python files. Final backend and credential-scan results are recorded in the accompanying JSON.
- **Full backend run passed: 3,610 passed, 482 skipped, four expected failures and seven warnings**, in 251.42 seconds. Coverage **81.89%** exceeds the required 80%. The opt-in database cases skipped by this default run were separately enabled above. Existing recovery/fencing expected failures remain unresolved. The scoped credential scan found no leaks.

Only the runner-owned disposable database was removed; existing containers, local previews and data were preserved. These are HTTP/database tests using synthetic identities and provider assertions, not visual browser acceptance.

## Reproduce

From the repository root, with development dependencies installed:

```powershell
python -m pytest tests/unit/test_facilities_directory_contracts.py tests/unit/test_facilities_http_composition.py -q
python -m pytest --cov --cov-report=term --junitxml=facilities-directory-backend.xml
```

For the focused real-database run, use the existing guarded disposable runner with Docker and the cached `pgvector/pgvector:pg16` image. Supply absolute development-Python and existing-browser paths, and a new evidence directory. The browser executable remains a runner prerequisite; these selected tests do not launch it.

```powershell
$cases = @(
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

The normal integration CI job discovers the new database cases without skip exceptions. The runner controls the connection, upgrades only its owned loopback database and performs guarded cleanup.

## Remaining work

F04 verifies the read models and local HTTP boundary. The current Facilities screens still use synthetic preview state. Connecting the authenticated browser to these saved reports, handling empty/denied/stale states, and routing all five authorized workspaces remain next. Work orders, repair evidence, approvals, dispatch and verified closure remain pending. No process-restart/backup-restore, external-provider or domain acceptance is claimed. No merge, deployment, paid service, real customer communication or primary-data change occurred. Facilities completion and the paused operator reminder remain false.
