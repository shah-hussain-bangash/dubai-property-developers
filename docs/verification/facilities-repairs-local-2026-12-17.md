# Facilities fictional repair records — local verification

17 December 2026. Base revision `8081b105c0f62f15f14edd9535e8bb44bdf06423`; [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Implemented foundation

F26 adds a durable **local fictional repair attestation** service, not a real repair-completion or incident-closure feature. `FacilitiesRepairs` extends the existing membership-bound Facilities repository. An assigned worker with the current location work grant can submit bounded repair notes and an evidence narrative only after the existing encrypted ledger proves receipt by the fictional receiver. A distinct supervisor with explicit location review permission may record an immutable verified/rejected verdict and reason. Rejection permits a new numbered submission while preserving the prior record. Verification prevents further submissions for that current work order. At most 50 numbered submissions are accepted per order.

Every write binds the work order, current incident version and exact authenticated receiver receipt. Current source approval, assignment approval, original assignee membership/grant versions and report status are required; expiry or material change blocks writes. This conservative local policy also blocks verification after approval expiry; a future reviewed lifecycle policy is needed for longer repairs. Scoped reviewers may still read stored notes after approval expiry. Revoked assignees and other organizations cannot read them. An agent/owner role alone supplies no Facilities permission. Self-verification is denied even if the worker separately has a review grant.

The existing organization lock serializes submissions/verdicts. Same request/content replays return the existing record; changed content under the same request fails. Concurrent conflicting verdicts yield one winner. Immutable decisions are replayable only with the same actor, verdict and reason. Writes and redacted audit entries share a transaction; audit failure rolls back the repair. Audit details contain IDs/version/sequence and explicit non-operational/non-closure flags, never the private narrative or reason. The returned snapshot excludes input digests and request keys. Notes are private database text, following the existing assessment storage pattern; this is not encrypted photo storage or a compliance certification.

Receipt projection is extracted into a private transaction-local helper so technician checks reuse F23's authenticated request/receipt binding without granting technicians its staff GET endpoint. The public tracking wrapper still requires review scope. No new route, account, grant, environment switch, provider action or worker publication is installed. Existing draft, receipt and incident states remain distinct. `verified` means a supervisor's **fictional local attestation**, not proof of a physical repair or closure.

Migration `0021_facilities_repairs` adds an initially empty repair table and a tenant-qualified unique order key for its composite foreign key. Organization/order/user bindings, request and sequence uniqueness, status/review consistency, separate reviewer and bounded narrative checks are enforced. Empty downgrade/re-upgrade passed; populated rollback refuses data loss. Existing work orders are preserved. Migrations were applied only to owned disposable databases.

## Observed checks

- **35 unit checks passed**: 19 bounded/frozen command checks, ten repair lifecycle/permission-context checks and six existing receipt-projection checks. A separate coverage run of the 29 repair-specific cases measured **98.02%** of the new repair service, passing the unchanged 80% gate; these are a subset, not extra independent tests. The migration graph's 14 cases and nine subtests also passed with the exact new head/parent edge and all earlier checks retained.
- **75 disposable database/browser checks passed**, zero skips/failures: 16 new repair cases, 17 reference-action cases, seven tracking cases, ten delivery cases, 15 held-intent cases, seven outbox cases, one earlier draft-migration case and two existing connected receipt/action browser cases.
- The new database journey submitted fictional notes → rejected → resubmitted as sequence 2 → independently verified. Recreated repository objects retained notes and verdicts. Source incident remained `reported`, work order remained a draft and the outbox stayed held with zero publication attempts. Receiver methods stayed GET/POST from fixture delivery only; repair operations made no receiver calls.
- Wrong order/version/receipt/worker/organization, missing key, revoked work/session and expired assignment were denied. Saved-read isolation, self-verification denial with an extra review grant, concurrent requests/verdicts, audit rollback, review constraint enforcement and populated migration guard were checked. Recreating objects is not a process-restart claim.
- Whole default backend: **3802 passed, 706 skipped, 4 existing expected failures, 10 warnings; 80.40% line coverage**. Skips and known Redis/PostgreSQL recovery/fencing failures are not passes.
- Whole backend mypy passed for 413 modules with CI dependency versions. Repository Ruff/check/format passed (1004 files); the exact publication whitelist passed the unchanged redacted credential scan without new exceptions. No frontend/build or new UI screenshot claim: the new service is not connected to portal forms yet. The two existing browser regressions verify the shared receipt refactor.

The initial database run had 48 passes and one failing test setup: the self-review fixture referenced an empty list of newly created locations. The corrected test reads the actual saved report location and still grants explicit synthetic review permission before asserting self-verification denial. No application permission check was relaxed. The final 75-case run above supersedes that failed rehearsal.

The initial full backend run passed 3,801 tests but failed one migration-graph expectation that still named `0020` as the latest revision. The test now explicitly requires `0021_facilities_repairs` and its `0020` parent, retaining every earlier migration edge assertion. All 14 migration-review cases/nine subtests passed, followed by the final full backend result recorded above.

## Reproduce

Install development dependencies. With no database, run:

```powershell
python -m pytest tests/unit/test_facilities_repair_contracts.py tests/unit/test_facilities_repairs.py tests/unit/test_facilities_reference_tracking.py -q
python -m ruff check .
python -m ruff format --check .
python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term
```

For connected verification create a new disposable local PostgreSQL/pgvector database. Set `ENVIRONMENT=test`, `DATABASE_URL` to that fixture and `RUN_INTEGRATION_TESTS=1`; apply existing migrations and fictional seeds there only. For the two browser cases also set the existing `RUN_RECIPIENT_DB_BROWSER_TESTS=1`, `RECIPIENT_BROWSER_DISPOSABLE_DB=1`, `RECIPIENT_BROWSER_EXECUTABLE` and an owned `RECIPIENT_BROWSER_OUTPUT`. The local browser database guard requires `dpd_recipient_browser` (CI's existing fixture is separately allowed). Do not migrate/reset a primary user store.

```powershell
python -m pytest tests/integration/test_facilities_repairs.py tests/integration/test_facilities_reference_action.py tests/integration/test_facilities_reference_tracking.py tests/integration/test_facilities_reference_delivery.py tests/integration/test_facilities_reference_intents.py tests/integration/test_postgres_job_outbox_store.py tests/integration/test_facilities_work_draft_migration.py tests/browser/test_facilities_reference_tracking.py -q
```

The repair fixture establishes fictional approved work, a real local receiver receipt and separate durable worker/reviewer sessions. Construct `FacilitiesRepairs` with the existing session authority and saved-key `JobEnvelopeCipher`, then use typed `SubmitRepair`/`VerifyRepair` commands. The integration tests give the complete reproducible setup; no credentials or client-supplied identity bypass is supplied. Fixtures remove their own repair records before the existing parent cleanup. Owned database/browser services were stopped.

## Pending UI and operations

No new technician form or supervisor review form is connected in this increment. Existing Facilities preview screens remain labelled as simulations. The next increment is scoped transport plus connected forms and browser acceptance. Evidence is a narrative, not an uploaded file or photo; private uploads, assignment changes, read auditing/retention, historical-version investigation, closure/reopening, operational approval consumption, webhooks and external/domain acceptance remain pending. Physical-device behavior and human Facilities-domain sign-off are also pending.

Facilities is incomplete and the saved operator-authentication checkpoint remains paused. Public website, palette, sales workflows, accounts and existing stores remain unchanged. No real maintenance dispatch, customer message, paid provisioning, merge or deployment occurred.

Parent [Dependency Review](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49996788694) and [CI](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49996788655) passed. New-head results require their own verification. [Machine-readable results](facilities-repairs-local-2026-12-17.json) · [Source hashes](facilities-repairs-source-manifest-2026-12-17.json).
