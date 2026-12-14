# Facilities intake foundation — local verification, 14 December 2026

Base revision: `cab4f0c2c072d0707e376cbfe03d34c0e5ac87f8`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87). The accompanying [source manifest](facilities-intake-source-manifest-2026-12-14.json) identifies this increment's exact files. [Machine-readable results and test names](facilities-intake-local-2026-12-14.json) are separate from historical UI evidence.

## Implemented boundary

An additive `0017_facilities_intake` migration creates operational building/unit/asset locations, explicit report/review grants, incidents and revision history. These are separate from sales inventory. Migration upgrade creates empty tables; no existing user, role, membership or account is changed. Populated downgrade refuses data loss.

`FacilitiesIntake` requires the existing durable membership session authority inside its transaction, checks current authority again before commit and validates an active same-organization location hierarchy. Sales roles and organization ownership do not imply Facilities access. Locations and grants are provisioned by synthetic fixtures only; a reviewed provisioning interface remains pending.

The local journey is report → durable receipt → authorized request for missing details → reporter revision. Duplicate submissions reuse one incident; changed payloads cannot reuse an intake key. Concurrent edits require the current version. History is append-only through this repository, not a database immutability guarantee against administrative access. Incident writes, revisions and audits commit together. Audits omit free-text descriptions and questions. English and Arabic text are retained.

An urgent flag is recorded with `notification: not_connected`. It is not a notification, emergency assessment, acknowledgement or dispatch. No AI assessment is implemented.

## Actual checks

- **30 focused tests passed**: 17 input/contract checks and 13 actual PostgreSQL integration cases; one existing Starlette deprecation warning. The integration cases cover idempotency, fresh repository reads, tenant/location boundaries, explicit grants, revoked sessions/grants, stale membership versions, missing-detail history, competing edits, atomic rollback on audit/authority failure, cross-organization foreign keys, invalid hierarchy and populated downgrade protection.
- Empty `0017 → 0016 → 0017` database roundtrip passed after fixture cleanup. Offline migration SQL generation passed. Only the owned temporary database was removed; existing containers were preserved.
- Source-only mypy passed across **389 files**. Scoped Ruff and formatting passed for nine Python files; the PowerShell runner parsed successfully.
- The first wider backend run found one outdated migration-head assertion: **3,569 passed, one failed, 413 skipped and four expected failures**, coverage **82.72%**. The assertion now checks the new head and its parent while retaining the previous authentication migration chain. The final rerun is recorded in the accompanying JSON.
- **Final backend rerun passed: 3,570 passed, 413 skipped, four expected failures and seven warnings** in 217.68 seconds; coverage **82.72%**, exceeding the required 80%. The corrected migration review also passed separately: 14 tests and nine subtests. The scoped credential scan found no leaks.

Skipped integration/provider/browser cases in the default backend run do not count as acceptance; the Facilities database cases were explicitly enabled in the focused run. Existing recovery/fencing expected failures remain unresolved release limitations.

## Reproduce

From the repository root, with the development Python environment installed:

```powershell
python -m pytest tests/unit/test_facilities_intake_contracts.py tests/unit/test_browser_migration_review.py -q
python -m pytest --cov --cov-report=term --junitxml=facilities-backend.xml
```

For the actual database cases, use the existing guarded disposable runner, Docker and the cached `pgvector/pgvector:pg16` image. Supply absolute paths to the development Python and an existing browser executable; the browser is a runner prerequisite but these selected tests do not launch it. Choose a new evidence directory. The runner generates private connection settings, upgrades its own database, enables integration tests and removes only its owned container.

```powershell
$cases = @('tests/unit/test_facilities_intake_contracts.py', 'tests/integration/test_facilities_intake.py')
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $newEvidenceDirectory -TestPaths $cases
```

The runner's default browser/operator selection is preserved when `TestPaths` is omitted. JUnit is written under its existing `durable-browser-results.xml` filename. The populated rollback assertion runs inside the Facilities integration test. To repeat the additional empty rollback roundtrip, run `python -m alembic downgrade 0016_operator_replacements` followed by `python -m alembic upgrade head` only against an explicitly owned empty disposable test database; it was exercised after the focused fixture teardown during this verification.

## Remaining work

F01 is a repository foundation, not full C01/C02 acceptance. The existing Facilities screens remain synthetic UI previews. No HTTP route, real grant-management UI, five-workspace routing, attachment storage, work order, approval, repair, closure or dispatch is connected. No browser or process-restart/backup-restore acceptance is claimed for this increment. No external services, customer messages, production data, merge or deployment were used.

Next: reviewed location/grant provisioning and an authenticated API/UI bridge using the established membership session system, then the approved work-order lifecycle. The complete Facilities prompt remains unfinished; the paused operator-authentication reminder has not been triggered.
