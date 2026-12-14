# Facilities access setup — local verification, 14 December 2026

Base: `e3ca713ea7187cfd3f5312ebca84609966c19bb5`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87). All 12 GitHub checks passed on that historical base. [Machine-readable results](facilities-provisioning-local-2026-12-14.json) and the [source manifest](facilities-provisioning-source-manifest-2026-12-14.json) identify this increment independently.

## Implemented local boundary

`FacilitiesProvisioning` reuses the intake transaction, organization lock and existing durable membership-session checks. Only a current active organization `owner` membership can administer setup. This uses the commercial organization's existing administrator authority; it does not map the legacy portal owner, grant incident access implicitly, create accounts or change sales roles.

An administrator can create an operational building, unit or asset using an explicit UUID, bounded code and valid same-organization active parent. Repeating the same UUID and fields returns the existing location; changing its meaning or reusing an existing code conflicts. Existing locations are not edited or deleted by this increment.

Administrators explicitly grant or revoke `report` and `review` independently for an existing member and location. Enabling access requires a current approved, active user and membership, its expected membership version and a valid active location hierarchy. Revocation also remains possible for an inactive location or suspended/inactive target, using the current target membership version. Target accounts are neither created nor approved by the service.

Migration `0018_facilities_grant_versions` gives existing grants version 1 without changing their permission, active state or membership. New grants require expected version 0; changes require the current grant version and increment it. Stale updates conflict. An unchanged state at the current version returns without an extra mutation audit. Reading the current grant lets a client resolve an uncertain response or stale decision before deciding what to submit again; grant mutations are not automatically replayed. A missing grant reads as `null`.

All mutations and their audits commit atomically, with authority rechecked before commit. Audits record target/location/permission/version identifiers and omit location codes and report text. Reporting and reading incidents still require the separate explicit location grants, even for an organization owner.

## Explicit HTTP opt-in

`facilities_setup_routes_enabled=True` is a second, default-false setting in the existing local mock membership-auth composition. It requires the existing intake opt-in, session transport and durable session store. Normal entry points do not enable either Facilities setting. The added routes under `/api/v1/membership-auth/facilities` are:

| Method and path | Request/response |
|---|---|
| `POST /setup/locations` | `CreateLocation` → location reference and hierarchy |
| `POST /setup/grants` | `ChangeGrant` → current grant ID, state and version |
| `GET /setup/grants/{user_id}/{location_id}/{permission}` | Current grant or `null`; administrator only |

The existing HTTPS origin, scoped session cookie, rate-guard and CSRF protections remain in force. Setup JSON uses the existing 4 KiB limit and rejects client-selected organization/role fields. Reads accept neither bodies nor query parameters. Responses remain private/no-store and explicitly identify mock mode. Membership selection must use the existing organization membership boundary; this is not a complete directory/settings UI.

## Actual verification

- **121 focused checks passed**: 60 actual PostgreSQL cases and 61 unit/contract cases, with two existing deprecation warnings and nine passing subtests. This includes the original intake/HTTP regressions, 16 provisioning cases, nine setup HTTP cases, a migration case, 17 new command-contract cases, composition opt-in checks and migration graph review.
- The HTTP journey used distinct fictional admin and sales-agent sessions. The agent first could not report, received an explicit unit grant, submitted a durable report, then lost report access after revocation. The administrator retained its separate review grant. The agent's commercial role and membership version were unchanged.
- Negative cases covered unauthorized self-grants, missing CSRF, body authority injection, foreign users/locations, inactive/unapproved/suspended targets, stale membership/grant versions, invalid parents, duplicate codes, concurrent mutations, audit rollback and loss of authority before commit. Grant inspection permits only the administrator and returns the current version after revocation.
- In an owned disposable schema, migration 0018 preserved both active and inactive grant values, initialized version 1, rejected version 0, refused populated rollback and passed empty downgrade/re-upgrade. The membership sentinel retained its sales-agent role. Offline migration SQL generation passed.
- Source mypy passed across **392 files**. Final backend, lint and scoped credential-scan results are recorded in the accompanying JSON.
- **Final backend run passed: 3,601 passed, 460 skipped, four expected failures and seven warnings**, in 267.71 seconds. Coverage **82.18%** exceeds the required 80%. Opt-in database cases skipped in this default run were separately enabled above. The existing recovery/fencing expected failures remain unresolved release limitations. Scoped lint/formatting passed for all 15 Python files; the credential scan found no leaks.

Only the test runner's owned temporary database was removed; existing containers, previews and data were preserved. Synthetic identities and provider assertions were used. No browser, external provider or production acceptance is claimed.

## Reproduce

With the development dependencies installed, from the repository root:

```powershell
python -m pytest tests/unit/test_facilities_provisioning_contracts.py tests/unit/test_facilities_http_composition.py tests/unit/test_browser_migration_review.py -q
python -m pytest --cov --cov-report=term --junitxml=facilities-provisioning-backend.xml
python -m alembic upgrade head --sql
```

For the complete focused run, use the existing guarded disposable runner with Docker and the cached `pgvector/pgvector:pg16` image. Supply absolute development-Python and existing-browser paths, plus a new evidence directory. These selected HTTP/database tests do not launch a browser; the browser executable is an existing runner prerequisite.

```powershell
$cases = @(
  'tests/integration/test_facilities_provisioning.py',
  'tests/integration/test_facilities_setup_http.py',
  'tests/integration/test_facilities_grant_migration.py',
  'tests/integration/test_facilities_http.py',
  'tests/integration/test_facilities_intake.py',
  'tests/unit/test_facilities_intake_contracts.py',
  'tests/unit/test_facilities_provisioning_contracts.py',
  'tests/unit/test_facilities_http_composition.py',
  'tests/unit/test_browser_migration_review.py'
)
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $newEvidenceDirectory -TestPaths $cases
```

The runner owns the connection configuration, migration, loopback-only database and guarded cleanup. The normal integration CI job discovers all new database cases; no skip exceptions were added.

## Remaining work

F03 is local repository/API acceptance, not completed Facilities delivery. The current screens remain synthetic. Scoped directory/read models, authenticated UI connection and routing across all five distinct workspaces remain next. Work orders, approval, attachments, dispatch, repair evidence and verified closure remain pending. Process-restart/backup-restore, external and domain acceptance have not been completed. No real user permissions, primary data, deployment, merge or paid service was changed. The paused operator-authentication reminder remains untriggered.
