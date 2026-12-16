# Facilities held reference intent — local verification

16 December 2026. Base revision `069484a5df091796489005cf3dbc60875fee837d`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Implemented

F20 adds an explicitly local repository operation that reserves one **held, non-operational reference delivery intent** for an exact approved work order. It requires the current membership session, review scope, report version/status, draft proof, exact assignment approval and both original reviewer and proposed assignee permissions. Source and assignment expiry are rechecked after staging; session authority is rechecked at transaction commit. Fictional availability/skills confirmations remain reviewer attestations, not external verification.

The operation reuses the existing `BackgroundJob`, encrypted `JobOutbox`, `JobEnvelopeCipher` and `AuditLog`. Both job/outbox records and the audit commit in the existing organization-locked Facilities transaction. There is no new table or migration. A source reference derived from organization/work-order identity remains stable across concurrent retries and repository/session recreation. The encrypted request includes the exact source incident version, location, assignee, approval and draft proof; raw action text stays out of the audit and plaintext job metadata.

Both job and outbox are stored as `held_reference`, outside the existing dispatcher's claimable states. The ordinary publisher rejects the reserved reference job type. The shared publisher's insertion/validation logic now accepts a caller-owned transaction for held references; normal publication retains its existing transaction and metadata/content conflict checks. Seven original PostgreSQL publication tests passed after this refactor.

Assignment reviews remain immutable and approved; this reservation **does not consume approval for dispatch**, grant technician access or authorize work. A future sender must recheck current authority and explicitly bind approval consumption/delivery attempts before any transmission. No HTTP route, worker handler, default factory or UI action activates this repository. There is no receiver call in this increment, even to the local reference server. Existing work-order draft status and portal presentation are unchanged.

## Observed checks

- **11 unit checks passed** with one dependency deprecation warning: strict IDs/version/proof and reference confirmation, extra-field rejection, reserved-type normal-publication refusal, caller transaction requirement, typed preparation and production/encryption configuration refusal.
- **44 actual PostgreSQL checks passed** with two dependency deprecation warnings: 15 new intent cases, 22 existing assignment-review cases and seven existing encrypted-outbox cases. No skips/failures in this final run. Three concurrent preparations returned one reservation, one encrypted outbox row and one audit. A fresh repository/session returned the same reservation. The dispatcher found no eligible reference message.
- Tests covered expired approvals, revoked work/review access, wrong proof/review/version/order, another organization and revoked session; no intent rows were created. Exceptions deliberately preserve existing hidden-resource and authentication behavior. Injected failure after outbox insertion and authority loss before commit rolled back both records and audit. Wrong-key or tampered-ciphertext replay failed without replacing the original records.
- Empty Facilities migration downgrade from existing head `0020` to `0016` and re-upgrade passed in the owned disposable database. This tests existing migrations; no migration was added. The temporary database container was removed, with existing containers preserved.
- Full default backend: **3731 passed, 654 skipped, 4 existing expected failures, 10 warnings; 80.32% line coverage**. Skipped explicit database/browser/model/provider tests are not passes. The four known Redis/PostgreSQL recovery/fencing expected failures remain unresolved.
- Repository Ruff/format passed (980 files); mypy passed (407 source modules). Scoped source checks also passed. Redacted credential scan passed without new exceptions.

The initial disposable run had 14 passes and eight failures: two new test assertions expected different denial exception types, while six older outbox tests required the missing synthetic `demo-org` seed. The corrected final run used the same existing seed as CI and asserted the actual hidden-resource/authentication errors. The first results are historical setup failures, superseded by the complete final rerun above.

## Reproduction

From repository root, with development dependencies installed:

```powershell
python -m pytest tests/unit/test_facilities_reference_intent_contracts.py -q
```

For database checks, create a **new disposable PostgreSQL 16/pgvector database** reachable only over loopback. Set `DATABASE_URL` to that database and `ENVIRONMENT=test`; never point this rehearsal at an existing application database. The seed is needed by the older publication tests. Then:

```powershell
python -m alembic upgrade head
python -m database.seeds.load_demo
$env:RUN_INTEGRATION_TESTS='1'
python -m pytest tests/integration/test_facilities_reference_intents.py tests/integration/test_postgres_job_outbox_store.py tests/integration/test_facilities_assignment.py -q
Remove-Item Env:RUN_INTEGRATION_TESTS
```

Fixtures create isolated fictional organizations, reports, assessment/source approval, work permission, draft and assignment review. They use ephemeral encryption keys and clean their own held records before parent fixtures clean up. No Redis or external maintenance service is required. The local verification additionally removed its owned temporary container after the empty migration round trip.

```powershell
python -m pytest --cov --cov-report=term
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
```

## Remaining work

Held references are not delivered jobs. Approval consumption for actual transmission, durable delivery attempts/receipts, current-authority recheck at send time, uncertain-outcome investigation, status webhooks, technician access/reassignment and repair verification/closure remain pending. The existing distributed recovery expected failures are separate unresolved work. Provider/domain acceptance and persistent activation remain unavailable dependencies, not local passes.

No separate-process or PostgreSQL restart was exercised for these new held records; durability here is verified across committed transactions and repository/session recreation. F19's reference receiver HTTP/server-store restart evidence is [historical](maintenance-reference-local-2026-12-16.md), separate from this increment. No UI changed, so no new screenshots or browser acceptance are claimed. No primary data/account/role change, real maintenance dispatch, messages, paid provisioning, merge or deployment occurred. Facilities remains incomplete and the saved operator-authentication checkpoint remains paused. New-head CI must be checked separately.

[Machine-readable results](facilities-reference-intent-local-2026-12-16.json) · [Source hashes](facilities-reference-intent-source-manifest-2026-12-16.json).
