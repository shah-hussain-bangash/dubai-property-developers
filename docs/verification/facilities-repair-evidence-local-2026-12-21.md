# Private repair text evidence foundation - local verification

21 December 2026. Base revision 204807e9b5c8cf3a64c5d416d86ec31386e61828; [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87). This is repository-layer local evidence, not a connected upload feature.

## Implemented

F30 stores at most five fictional UTF-8 .txt attachments, each 1-4096 bytes, against the current latest repair submission and its exact work-order version and authenticated fictional receipt. Only the currently assigned worker who submitted the pending notes can add files. Current permitted worker/reviewer reads recheck organization, member session, location scope, assignment and receipt on every call. No new permission is granted.

The existing envelope cipher encrypts content in the private database with organization and evidence identity binding. Filename, length and actor metadata remain private database columns; keys are supplied through existing configuration. Stored content is checked against its purpose and saved metadata before return. No filesystem paths, URLs, HTTP upload/download routes, static files or background delivery jobs are introduced. Audit records contain identifiers and ordinal only, without filename or content. Duplicate request references replay the saved result; changed input conflicts. Evidence and audit commit atomically.

Migration 0022_facilities_repair_evidence adds an initially empty table and composite submission binding. A populated downgrade refuses destructive rollback. It creates no accounts, grants or sample records. It was applied only to owned disposable databases.

Existing note-only forms still work. If a private attachment is present, the current workspace disables the verdict and the repository rejects verification/rejection until file-aware review is implemented. This prevents a supervisor from approving unseen files; attached records are not yet a usable end-to-end UI workflow.

## Observed checks

- 62 focused unit tests passed, including strict canonical base64, UTF-8/control/size/name validation, nonzero bindings, encryption roundtrip, immutable command privacy, replay conflict, altered stored evidence and the verdict guard.
- 15 focused PostgreSQL tests passed: private durable storage/read, concurrent request replay, five-file limit, organization and reviewer-upload denial, revoked access, mismatched receipt/submission, corrupted content/metadata, atomic audit rollback and populated migration refusal.
- 169 wider PostgreSQL/browser tests passed with zero skips/failures, including all 23 existing browser journeys. The unchanged CI assertion accepted their exact names. This is regression evidence for existing interfaces, not a browser upload acceptance test.
- Default backend: 3861 passed, 758 skipped, 4 existing expected failures, 10 warnings, 662 passing subtests; 80.76% line coverage. Skipped provider/database/browser checks and existing expected failures are not passes.
- Whole repository Ruff and formatting passed. Backend type checking passed for 418 source modules with isolated CI dependency versions. Scoped redacted credential scan passed with no new exceptions.
- Empty Facilities downgrade/re-upgrade passed and owned temporary databases were removed. The initial local Windows runner mishandled normal migration stderr and Docker argument quoting; the corrected local runner produced the passing results above. Existing user databases and services were preserved.
- No frontend source changed, no new screenshots and no new frontend build are claimed. Parent CI and Dependency Review passed; new-head checks require separate verification.

## Reproduce

Use a new disposable local PostgreSQL/pgvector database with the existing integration-test setup. Set ENVIRONMENT=test and RUN_INTEGRATION_TESTS=1, migrate that fixture to head and use only fictional seeded identities. Never migrate or reset a primary user store for these checks.

Focused commands:

    python -m pytest tests/unit/test_facilities_repair_evidence.py tests/unit/test_facilities_repairs.py tests/unit/test_facilities_repair_http.py tests/unit/test_browser_migration_review.py -q
    python -m pytest tests/integration/test_facilities_repair_evidence.py tests/integration/test_facilities_intake.py::test_populated_facilities_migration_refuses_destructive_rollback -q
    python -m ruff check .
    python -m ruff format --check .
    python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker
    python -m pytest --cov --cov-report=term

The integration fixture creates an assigned fictional repair submission, attaches text through FacilitiesRepairEvidenceStore, reads it using permitted identities and exercises denied access and rollback. No browser file upload is available. Wider browser reproduction uses the existing explicitly isolated Chromium/database configuration in [F29](facilities-repair-review-list-local-2026-12-17.md), adding the new evidence integration file and populated migration regression to its command.

## Remaining

Connect private transport and accessible forms/viewer, bind supervisor review to the exact evidence set, and verify that journey in the browser. Photos/PDFs, malware scanning, retention/deletion and evidence restore/key lifecycle acceptance, historical submissions, reassignment, closure/reopening, operational authority and external/domain acceptance remain pending. A fictional text attestation does not establish a physical repair.

Facilities remains incomplete and the saved operator-authentication checkpoint stays paused. No real maintenance job/message, paid provisioning, primary reset, merge or deployment occurred.

[Machine-readable results](facilities-repair-evidence-local-2026-12-21.json) and [source hashes](facilities-repair-evidence-source-manifest-2026-12-21.json).
