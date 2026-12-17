# Maintenance reference protocol — local verification

16 December 2026. Base revision `b76ca5e5065dcb1430b1a863381c1b590bcf0fb1`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87). This F19 increment starts the contract/reference-receiver portion of Facilities request Phase 6. It does not complete that phase or activate portal dispatch.

## Implemented boundary

The standalone receiver accepts only fictional `reference` orders with `operational_dispatch: false`. Each organization/source reference identifies one immutable canonical request digest and encrypted reference receipt. Concurrent repeats return the same receipt; changed content conflicts. Receipt fields distinguish `received_reference` from technician completion or verified closure. No proposed action text is persisted; organization/source/digest indexing metadata remains plaintext. The SQLite store uses explicit file ownership/version markers, encrypted store identity, a matching encryption key and explicit reopen. Existing application databases, jobs and outboxes are untouched. Capacity is bounded to 200 receipts and 4,096 unexpired replay records; exhaustion fails closed rather than deleting receipts.

The protocol reuses the shared HMAC verifier and existing AES-GCM storage primitive. HMAC covers timestamp plus method/path/nonce and canonical validated JSON; it is semantic canonical signing, not a signature of original JSON whitespace. Duplicate JSON keys, nonfinite values and extra fields are rejected. Org-specific signing keys and persistent replay records protect reads and writes across store/server restart. Request bodies, responses and waits are bounded. The explicit launcher binds only `127.0.0.1`, disables access logging and rejects production mode. Numeric-loopback client URLs require an explicit non-default port; redirects and environment proxies are disabled. This is an isolated local fixture, not a production receiver or an assertion of Windows ACL hardening.

Inspection found the generic HTTP adapter automatically retries writes. This separate reference client reuses bounded retry/backoff for GET only, with a fresh signature on every attempt. It reads the stable reference before its single POST, then reconciles after any uncertain write response. A 404 after an uncertain POST remains uncertain and never triggers an automatic second write. A later explicit invocation must retain the same source reference and exact order; no application durable sender intent or authority/approval consumption is implemented here.

## Observed automated results

- 50 focused contract/storage/authentication/client/launcher tests passed; one dependency deprecation warning.
- One actual loopback HTTP test passed; one dependency deprecation warning. [Sanitized trace](assets/maintenance-reference-2026-12-16/reference-http-evidence.json).
- Full default backend: **3720 passed, 639 skipped, 4 existing expected failures, 10 warnings**, 80.43% line coverage. Explicit external/database/browser/model opt-ins remain skipped; the four known Redis/PostgreSQL fencing/recovery expected failures remain unresolved.
- Repository Ruff check and formatting passed (975 files); mypy passed for 405 source modules, including a separate six-module reference check. Redacted credential scan passed with existing rules and no new exceptions.

The HTTP trace records GET 404 → POST 503 after a durable reference commit → GET 200. Only one POST occurred. Recreating the server and store in the **same Python process** retained the receipt, denied a captured authenticated request and rejected an altered order's receipt binding. The 503 is an injected lost acknowledgement, not a TCP disconnect. A separate unit transport test injects a real `httpx.ReadError` after acceptance; that test uses ASGI, not a network failure. Concurrent SQLite writes, wrong-key reopening, ciphertext corruption, cross-organization references/keys, stale/replayed/changed-nonce signatures, redirects, malformed receipts and bounded read retries are covered by focused tests. No separate-process restart, public hosting or external provider acceptance is claimed.

## Reproduce locally

From repository root with development dependencies installed:

```powershell
python -m pytest tests/unit/test_maintenance_reference.py tests/unit/test_maintenance_reference_boundaries.py -q
$env:RUN_MAINTENANCE_REFERENCE_TESTS='1'
python -m pytest tests/integration/test_maintenance_reference_http.py -q
Remove-Item Env:RUN_MAINTENANCE_REFERENCE_TESTS
python -m pytest --cov --cov-report=term
python -m ruff check integrations/maintenance apps/api/app/maintenance_reference.py scripts/maintenance/serve_maintenance_reference.py tests/unit/test_maintenance_reference.py tests/unit/test_maintenance_reference_boundaries.py tests/integration/test_maintenance_reference_http.py
python -m mypy integrations/maintenance apps/api/app/maintenance_reference.py scripts/maintenance/serve_maintenance_reference.py
```

The HTTP test generates ephemeral keys and IDs, creates its own SQLite file, opens an ephemeral loopback port and stops both owned servers. Set `MAINTENANCE_REFERENCE_OUTPUT` to an owned output directory to save a sanitized trace. It does not use a portal account or existing application store. The existing CI `RUN_INTEGRATION_TESTS=1` opt-in also enables this test; that path was rerun locally and passed.

For a manual standalone fixture, create a private disposable directory and set separate local environment secrets: `MAINTENANCE_REFERENCE_ENCRYPTION_KEY` must be a base64-encoded random 32-byte key; `MAINTENANCE_REFERENCE_SIGNING_KEY` must be a distinct random secret of at least 32 characters. Keep these private; do not commit them. Then:

```powershell
python -m scripts.maintenance.serve_maintenance_reference --environment development --database ./owned-fixture/receiver.sqlite --organization-id 11111111-1111-4111-8111-111111111111 --port 9087
```

Stop the fixture with Ctrl+C. Reopen only that owned file using the same keys and `--reuse-existing`. A pre-existing unknown SQLite file, wrong key or missing configuration is refused. The typed `ReferenceMaintenanceClient` and test fixture show signed GET/POST usage; ordinary browser navigation is not an authenticated portal entry point. No manual live-provider checks were performed.

## Remaining work and evidence limits

Durable sender intent/delivery attempts, current-authority recheck and atomic approval consumption, operator investigation UI, dispatch worker, status webhook handling, assignment/reassignment authorization and technician repair/verification lifecycle remain pending. The receiver validates protocol shape, not actual Facilities assignment authority. It is deliberately unregistered from the normal integration factory and main API. No jobs, messages, payments, accounts, dispatch permissions or deployments were created.

No UI changed, so new screenshots and browser checks are unnecessary for this increment. F18 UI/browser acceptance remains historical. Approved maintenance-provider access and real domain review are still dependencies for external acceptance. Facilities remains incomplete and the saved operator-authentication checkpoint stays paused. Parent CI and dependency review succeeded in runs [49745747178](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49745747178) and [49745747231](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49745747231); these are parent results, not new-head results.

[Machine-readable results](maintenance-reference-local-2026-12-16.json) · [Exact source hashes](maintenance-reference-source-manifest-2026-12-16.json).
