# CI type compatibility repair — local verification

17 December 2026. Base revision `01a7ab8447d4b5b6cf91a6844c59490a3b5e7751`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Observed blocker

[CI run 49983820101](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49983820101) failed on both backend Python versions at mypy, before backend tests could run. The [Python 3.12 job](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49983820101/job/154071012720) installed mypy **2.5.0** and SQLAlchemy **2.1.10**, while the existing local environment used 2.4.1 and 2.1.9. It reported six errors: three redundant ORM result casts, an Any-valued approval-status comparison returned as bool, an optional/mapping-derived digest argument, and a RowMapping supplied where a string-keyed mapping was expected. Frontend, containers, workflow/configuration, Windows setup, credential scanning and separate dependency review passed on that historical revision; it was not an all-green revision. Database integration was skipped behind the failed backend gate.

## Change

- Replace the three casts with explicitly annotated ORM result variables in background-job retrieval, its historical pre-recovery baseline and workflow retrieval. Tenant-filtered SQL and returned values are unchanged. Editing the baseline's type expression does not resolve or alter the known recovery/fencing gaps.
- Treat the approval-status scalar as an object before comparing to the exact approved string, yielding an explicit bool type without changing approved-state policy.
- Convert the revocation row to an ordinary dictionary before the existing atomic audit call. The audited fields and transaction remain unchanged.
- Explicitly reject a missing prior digest or a non-string stored digest before constant-time comparison during operator reauthentication. Valid tokens retain the existing comparison and authorization checks; malformed stored values fail closed.

No type ignores, lint suppression, check removal, dependency pin/downgrade, migration, role/account change, endpoint activation or provider action was introduced. The Facilities dashboard, its colours and capability labels are unchanged. Further delivery-attempt implementation was paused to repair this observed CI blocker first.

## Actual validation

- Entire backend typecheck: **407 source modules passed** using the existing local tools and again using the exact mypy 2.5.0/SQLAlchemy 2.1.10 versions installed into a separate owned tools directory, with incremental cache disabled. This is Python 3.14 local verification; new GitHub Python 3.12/3.15 checks remain separate.
- **83 PostgreSQL regressions passed**, zero skips/failures, two dependency deprecation warnings. These cover background-job/workflow persistence and tenant isolation, organization approval/setup, membership session revocation/audits, operator reauthentication/recovery and one-use/authorization boundaries. The owned container used only fictional data and was removed. Existing empty Facilities migration downgrade/re-upgrade passed; no new migration was added.
- Full default backend: **3731 passed, 654 skipped, 4 existing expected failures, 10 warnings; 80.30% line coverage**. Explicit database/model/browser/provider skips are not passes. The four known Redis/PostgreSQL recovery/fencing expected failures remain unresolved.
- Repository Ruff check and format passed (982 files); redacted credential scan passed with existing rules and no new exceptions.

The first local database rehearsal had 78 passes, one failure and four skips because the selected older tests require a fictional `tenant-isolation-test` organization in addition to the demo seed. A fresh owned fixture supplied that organization without bypassing the CI preparation script's environment guard; all 83 checks then passed. The initial result is historical setup evidence, superseded by the full rerun above.

No frontend/browser tests were rerun for this backend compatibility repair. The previous dashboard CI frontend job passed; screenshots remain tied to the earlier UI revision. No new delivery or maintenance completion is claimed.

## Reproduce

With development dependencies installed, from repository root:

```powershell
python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m ruff check .
python -m ruff format --check .
python -m pytest --cov --cov-report=term
```

To reproduce the stricter tool combination without changing the primary environment, install mypy 2.5.0 and SQLAlchemy 2.1.10 into a separate disposable environment with the project's dependencies, then rerun the exact mypy command. This does not certify all newly released dependency combinations.

For focused database acceptance, use a new disposable PostgreSQL/pgvector database with `ENVIRONMENT=test` and `DATABASE_URL` pointing only to that fixture. Apply `python -m alembic upgrade head`, load `python -m database.seeds.load_demo`, and provision a fictional active organization with slug `tenant-isolation-test` in that fixture as CI does. The repository's `tests.integration.prepare_ci` is restricted to GitHub's specific disposable database; do not bypass that guard or use a primary database. Then:

```powershell
$env:RUN_INTEGRATION_TESTS='1'
python -m pytest tests/integration/test_postgres_background_job_store.py tests/integration/test_postgres_workflow_run_store.py tests/integration/test_organization_setup.py tests/integration/test_membership_sessions.py tests/integration/test_operator_recovery.py -q
Remove-Item Env:RUN_INTEGRATION_TESTS
```

The local verification used an owned cached-image container, synthetic demo/isolation records and explicit cleanup. The exact tests are listed in the companion JSON. No existing user store, service or container was reset.

## Remaining work

New-head CI must independently complete before claiming this repair green on GitHub. Facilities delivery attempts/receipt tracking, approval consumption and technician lifecycle remain pending. The broad Facilities request remains incomplete and the saved operator checkpoint stays paused. No merge or deployment occurred.

[Machine-readable results](ci-types-compatibility-local-2026-12-17.json) · [Source hashes](ci-types-compatibility-source-manifest-2026-12-17.json).
