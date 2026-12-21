# Private repair text attachment API - local verification

21 December 2026. Base revision 19be99f9dba2ec5e62349c4f525ca93d33a3c136; [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87). Repository/API local acceptance only. Upload forms, viewer and file-aware supervisor confirmation are still pending.

## Implemented

F31 connects the existing private text evidence repository to a separately enabled local HTTP router. Trusted composition must call create_mock_facilities_routes with repairs_enabled=True, repair_evidence_enabled=True and the existing reference_cipher. Both flags require actual booleans; evidence cannot be enabled without repairs and its existing cipher. Defaults and normal startup activation remain unchanged. The new FacilitiesIntake.repair_evidence factory preserves the existing session authority, environment and session factory.

Under /api/v1/membership-auth/facilities/incidents/{incident_id}/repair-submissions/{submission_id}/files:

- POST accepts the existing strict AttachRepairText JSON command with an 8192-byte request limit. The body submission must match the canonical path reference. The repository enforces the current assigned submitter, exact report/work-order/receipt, one-use request identity and five UTF-8 .txt files of at most 4096 bytes each.
- GET lists only private metadata for that authorized current submission, never content/ciphertext/key/digest fields.
- GET /{evidence_id} rechecks access and returns bounded UTF-8 text inside application/json, with no-store, no-referrer, nosniff and a restrictive content policy. Nothing is served as HTML or from a public/static path.

All requests use the existing member-session dependency and transaction-bound authorization. Writes reuse its origin/CSRF protections. GET requests reject query parameters and bodies. Invalid JSON, duplicate members, unsupported encodings/content types, oversized input, identity overrides, filenames and unknown fields fail without echoing private input. Errors retain the existing generic private response behavior.

An uncertain upload is recovered by reading the saved list and replaying the exact request identity, not creating a replacement request. The fixture simulates acknowledgement loss after a real commit; exactly one file remains. This is an explicit test control, not a real network outage.

The current repair verdict guard remains in force: uploads do not authorize verification or rejection of attached submissions. Neither a metadata list nor a text GET counts as a recorded supervisor review. A future viewer must bind the exact evidence set to the explicit verdict before that guard can be replaced.

## Observed checks

- 69 focused unit tests passed, including separate/default-disabled composition, inherited authority, bounded transport, server-owned actor binding, JSON-only text rendering and private read error contracts.
- 196 PostgreSQL/browser checks passed, zero skips/failures. These include 27 new HTTP cases for actual session/CSRF/origin enforcement, malformed and duplicate JSON, body limits, mismatched path/receipt, denied supervisor upload, revoked session/work/review scope, missing/wrong-organization cookies, unknown files, read-only request shape, acknowledgement recovery and default-disabled routes.
- All 23 existing Chromium browser journeys passed. The unchanged CI assertion accepted their exact names and no-skip results. These exercise the existing portal and composition; they do not certify a new browser upload/viewer.
- Whole repository Ruff/check/format and 419-module backend type checking passed. Scoped redacted credential scanning passed with no new exceptions.
- Empty Facilities downgrade/re-upgrade passed in the disposable fixture. Owned temporary databases were removed; existing stores/services were preserved. This increment introduces no migration.
- Two initial revocation test fixtures used a nonexistent field; they were corrected to use the existing active/version fields and both cases passed in the final run. An initial unit route-inspection assumption was corrected for the installed router version without changing application routing.
- Historical parent only: 3,861 backend tests and 80.76% line coverage, with 758 skips and four existing expected failures. That whole default suite was not rerun for this focused API increment. All 12 parent GitHub checks passed at 19be99f9dba2ec5e62349c4f525ca93d33a3c136. New-head CI is separate.

## Reproduce

Use a new disposable PostgreSQL/pgvector fixture with existing migrations, fictional seeds and ENVIRONMENT=test / RUN_INTEGRATION_TESTS=1. Reuse the existing member transport, trusted organization context and cipher. The shared integration application helper enables evidence only when evidence=True is passed alongside repairs=True. Never reset or migrate a primary user store to reproduce these checks.

    python -m pytest tests/unit/test_facilities_repair_evidence_http.py tests/unit/test_facilities_repair_evidence.py tests/unit/test_facilities_repair_http.py tests/unit/test_facilities_http_composition.py -q
    python -m pytest tests/integration/test_facilities_repair_evidence_http.py tests/integration/test_facilities_repair_evidence.py tests/integration/test_facilities_repair_http.py -q
    python -m ruff check .
    python -m ruff format --check .
    python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker

For the final wider run use the [existing explicitly isolated browser setup](facilities-repair-review-list-local-2026-12-17.md). Its fixture database is dpd_recipient_browser, with RUN_RECIPIENT_DB_BROWSER_TESTS=1, RECIPIENT_BROWSER_DISPOSABLE_DB=1, existing Chromium in RECIPIENT_BROWSER_EXECUTABLE and a new owned RECIPIENT_BROWSER_OUTPUT directory. Run tests/browser plus the new evidence HTTP tests, evidence repository, repair HTTP/repository, directory, reference action/tracking/delivery/intents, job outbox and populated Facilities migration regression. Exact case names are in the companion JSON.

## Remaining

Connect accessible upload controls and a private text viewer, clear private drafts/results on identity/context changes, and bind explicit supervisor confirmation to the current evidence set before allowing attached-submission verdicts. Photos/PDFs, malware scanning, retention/deletion, restore/key lifecycle acceptance, historical evidence, reassignment, closure/reopening, operational controls and external/domain acceptance remain pending.

No frontend source changed. No new screenshots or frontend build are claimed. The API is not a new portal screen. Facilities remains incomplete and the operator-authentication checkpoint remains paused. No maintenance dispatch, real messages, paid provisioning, primary reset, merge or deployment occurred.

[Machine-readable results](facilities-repair-evidence-http-local-2026-12-21.json) and [source hashes](facilities-repair-evidence-http-source-manifest-2026-12-21.json).
