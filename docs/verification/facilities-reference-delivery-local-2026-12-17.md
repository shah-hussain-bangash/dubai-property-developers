# Facilities reference delivery tracking — local verification

17 December 2026. Base revision `71451d4efe989f83552f9dcc33cd2230be5607da`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Implemented boundary

F22 connects a current, reviewed local Facilities work order to the **fictional numeric-loopback reference receiver** through a durable one-shot attempt and encrypted receipt. It reuses `ToolExecutionLedger`, the existing held encrypted `JobOutbox`, `JobEnvelopeCipher`, current member-session/location policy and atomic `AuditLog`. No new migration or parallel job/identity system was added. Existing intent preparation was extracted into a transaction-bound helper so attempt registration and authority checks share the same organization lock and commit.

The first call saves an `in_progress` claim before any receiver I/O, bound to the organization/source reference, exact order digest and owner token. Later calls cannot acquire another send attempt: they only read/reconcile the receiver. A missing receiver order after an existing claim remains uncertain; it never authorizes another POST. Failed or interrupted attempts are not leased away or automatically retried. Receiver-side idempotency and HMAC/replay checks remain those verified in F19.

Current report version, approvals, expiry, reviewer and assignee scope are checked at begin, immediately before I/O and again when recording the receipt. The pre-I/O check also returns a receipt that another caller completed after the initial claim, preventing a stale caller from proceeding to send. Completed receipts are authenticated, encrypted in ledger result JSON and immutable; a late uncertain outcome cannot replace a completion. The outbox stays `held_reference` with zero publications. Assignment approval records remain unchanged; this is not operational dispatch approval consumption.

**Authorization limit:** this local orchestration does not hold database locks across network I/O. Revocation or expiry during an in-flight reference request cannot retract an acceptance already made by the receiver. Receipt persistence then fails closed, preserving the earlier unresolved claim rather than claiming success or sending again. Resolving stale approvals and operator investigation remain future work. This is not a production authorization/atomicity guarantee and must not be used as a real maintenance sender.

The repository and driver require explicit trusted local composition. They are not registered in the portal, a worker, main integration factory or a public API. Thus this adds durable local tracking, not dashboard delivery controls or live job execution. No resident data or action text is written to attempt audits; source/request metadata remains in existing indexed ledger columns and the receipt body is encrypted.

## Observed results

- **91 focused unit/ASGI checks passed**, one dependency deprecation warning. These include 30 new driver/binding/audit checks plus the existing reference protocol and intent-contract checks. They cover replay without I/O, completion between claim and authorization, receipt-persistence failure, interrupted claims, cancellation, invalid/cross-bound receipts, owner/fingerprint/purpose validation and private audit exclusions.
- **32 PostgreSQL checks passed**, zero skips/failures, two dependency deprecation warnings: ten new delivery cases, 15 existing held-intent cases and seven existing encrypted-outbox cases. They verify concurrent calls, a single POST, pre-I/O and post-I/O revocation, encrypted receipts, immutable completion, corrupted persisted state and atomic claim/audit rollback.
- The actual loopback HTTP case injected a receipt-persistence failure **after receiver acceptance**. A new repository/session reconciled the committed attempt with GET and saved its receipt; another call returned the cached receipt. Observed methods: **GET → POST → GET**, with no second POST. [Sanitized trace](assets/facilities-reference-delivery-2026-12-17/reference-delivery-http-report.json). A separate ASGI case injected receiver 503 after commit and also recovered with one POST.
- The owned disposable database was removed; owned HTTP server stopped. Existing empty Facilities downgrade from `0020` to `0016` and re-upgrade passed. No migration was added. This verifies committed persistence and repository/session recreation, **not separate-process or PostgreSQL restart**, TCP packet loss, external provider acceptance or live dispatch.
- Full default backend: **3761 passed, 664 skipped, 4 existing expected failures, 10 warnings; 80.18% line coverage**. Explicit database/browser/model/provider skips are not passes. Four known Redis/PostgreSQL recovery/fencing expected failures remain unresolved.
- Repository Ruff/format passed (988 files). Whole backend mypy passed for 409 source modules using existing tools and the isolated CI mypy 2.5.0 / SQLAlchemy 2.1.10 combination. Credential scan passed with existing rules and no new exceptions.

An earlier full run was superseded after review added the completed-between-claim-and-send guard and regression. Only final-source results above are accepted as final evidence. Earlier local database runs (24 and 32 checks) passed, but final reviewed-source results are reported separately here. No source check was disabled or weakened.

## Reproduce

From repository root with development dependencies:

```powershell
python -m pytest tests/unit/test_reference_delivery_driver.py tests/unit/test_reference_delivery_bindings.py tests/unit/test_maintenance_reference.py tests/unit/test_maintenance_reference_boundaries.py tests/unit/test_facilities_reference_intent_contracts.py -q
python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m ruff check .
python -m ruff format --check .
python -m pytest --cov --cov-report=term
```

For actual persistence/HTTP acceptance, create a new disposable PostgreSQL/pgvector fixture bound only to loopback. Set `DATABASE_URL` to that owned fixture and `ENVIRONMENT=test`, then apply existing migrations and the fictional seed. Never run migration/seed rehearsal against an existing user database.

```powershell
python -m alembic upgrade head
python -m database.seeds.load_demo
$env:RUN_INTEGRATION_TESTS='1'
python -m pytest tests/integration/test_facilities_reference_delivery.py tests/integration/test_facilities_reference_intents.py tests/integration/test_postgres_job_outbox_store.py -q
Remove-Item Env:RUN_INTEGRATION_TESTS
```

Fixtures create isolated organizations, access grants, water report, manual assessment, source approval, draft and assignment review. They use ephemeral signing/encryption keys, a private temporary receiver file and an ephemeral HTTP port. Set `RECIPIENT_BROWSER_OUTPUT` to an existing owned output directory to retain the sanitized HTTP report; no browser is required for these tests. Fixtures remove their ledger/outbox records before parent cleanup. Remove only the owned disposable database after testing.

## Remaining work

Dashboard/API controls and a read-only investigation view remain unconnected. Real dispatch authorization/approval consumption, deliberate retry/review policy, status webhooks, recovery of stale authorization, technician access/reassignment and saved repair verification/closure remain pending. No raw owner token or private action should be exposed when those UI controls are added. Provider/domain acceptance and operational monitoring require separate evidence.

No frontend source changed, so no new screenshots/browser tests are claimed; the capability-map UI and public colours are unchanged. Parent [CI](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49985432929) and [Dependency Review](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49985432972) passed; new-head CI is separate. Facilities remains incomplete; the operator checkpoint stays paused. No primary data/account/role reset, real messages/jobs, paid provisioning, merge or deployment occurred.

[Machine-readable checks](facilities-reference-delivery-local-2026-12-17.json) · [Source hashes](facilities-reference-delivery-source-manifest-2026-12-17.json).
