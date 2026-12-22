# Source title preflight — local verification

Date: 30 November 2026 (Dubai).
Parent revision: `f66953adcce12a8b6660b7e9677e00a39147a277`.
Scope: PR #87, disposable local API fixtures. No hosted verification, live CRM/email writes, merge or deployment.

## Observed blocker

An authorized website import with an internal NUL in its title fetched the website before the store rejected the title with 422. Raw PDF/text/Markdown titles also reached extraction before the store checked their validity. A fetch/parser error could mask the actionable title error, and the work was unnecessary.

The pre-fix website reproduction produced one failing case: the expected 422 arrived, but the importer had been called. The blank and overlong JSON title cases already stopped in schema validation and passed. All website access and extraction in these new tests are stubbed; no external website was contacted.

## Change

The existing title normalization and validation rule is shared as `validate_source_title`. JSON source imports call it before fetching; supported raw file imports call it before extraction. `AssignedSources.add` retains the same check for direct callers. Titles still trim surrounding whitespace, must contain 1–200 characters after trimming, and reject internal ASCII control characters. No source data migration, approval, deadline, source identity, ownership or retrieval policy changes are introduced.

The API still reads a bounded request body before this check. Unsupported file types retain their 415 rejection. This change does not claim to reject every possible invalid import before parsing or network activity: capacity and extracted-content validation remain at the store boundary. If several metadata fields are invalid, the title error can now take precedence earlier.

## Reproduction

From the repository root with backend dependencies installed:

```powershell
python -m pytest tests/security/test_source_title_preflight.py -q -p no:cacheprovider
python -m pytest tests/security/test_source_title_preflight.py tests/security/test_source_deadline_preflight.py tests/security/test_source_import_strict_dates.py tests/security/test_source_import_strict_approval.py tests/security/test_uploaded_source_review_dates.py -q -p no:cacheprovider
```

Twelve invalid-title cases cover NUL, whitespace-only and 201-character titles across website, PDF, text and Markdown imports. They require 422, no fetch/extraction call, and unchanged existing own/foreign tenant sources. Four compatibility cases each exercise surrounding whitespace, Arabic/Chinese text and the 200-character boundary, checking saved titles and staff answer citations. Another tenant cannot see these saved sources. These are orchestration tests; existing format tests cover actual extraction.

## Results

- New regression cases: 16 passed within the focused run.
- Focused title/deadline/approval/upload checks: 155 passed.
- Ruff, formatting and focused mypy: passed.
- Full backend suite: 2,633 passed, 156 skipped, four existing expected failures, 662 passing subtests and three warnings in 164.79 seconds. The skips include service-backed database integration cases (run against disposable services in CI) and a Unix-only file-mode check. Existing expected failures concern recovery fencing; no new skips or expected failures were introduced.

Frontend files are unchanged. Hosted verification remains dependent on AWS access recovery.
