# Facilities local assignment review — verification

16 December 2026. Base revision `ac2c6bea59598e378941be4d90e1f90b3d3feec2`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

The connected Facilities workspace now records an immutable **local assignment approval or rejection** against the exact prepared work-order draft, proposed assignee and action. Approval requires explicit fictional availability and skills confirmations from the currently authorized reviewer. These are recorded human attestations for this isolated exercise: they do not verify real availability, qualifications, schedules, competence or safety. Both API responses and UI state that dispatch and technician access remain unauthorized.

The implementation reuses `ApprovalRequest`, the existing `ApprovalRequestRecord` table and atomic `AuditLog`. There is no new schema migration, account/role change, default runtime activation, notification or external gateway execution. The original draft remains stored with its preparation status; the separate assignment-review record is the source for the new review display. The UI calls it a prepared draft and shows the separate local review result rather than claiming that a job was dispatched or that a technician was assigned access.

The work-order read now includes a canonical draft proof binding organization, incident/version, location, draft identity, source approval, proposed assignee, captured membership/work-grant versions, proposed action digest and original draft request digest. `POST /api/v1/membership-auth/facilities/incidents/{incident_id}/assignment-review` requires this proof, the exact current draft/version, a reason and strict confirmation booleans. The existing session/origin/CSRF boundary and active location review permission remain mandatory; a commercial role or work-only grant cannot approve or read an unassigned draft.

Preparation of the assignment review rechecks the current source approval, proposed assignee permission and active/approved accounts. An approval cannot be recorded against stale source/candidate scope. An authorized reviewer may reject an unavailable candidate with a reason and false confirmations. Approved expiry is capped at the earlier of 48 hours from database time and the source approval expiry. Identical original-actor retries return the same record without another audit; conflicting or expired reviews cannot be overwritten or renewed by resubmission.

The matching GET revalidates stored organization/draft/assignee/action binding. It derives expired status and a separate internal `current` flag from source approval, selected membership/grant scope and the reviewer's current access. Here `current` means these internal checks hold; it does not mean external availability or skills were verified. Permission or source changes make the recorded approval non-current, and a changed draft proof cannot reuse the earlier review. Material report changes return no review for the new version, while preserving earlier records. Authority loss before transaction completion rolls back both review and audit.

English/Arabic controls require both explicit fictional checks before sending an approval. The saved result replaces the form. Uncertain saves retain and disable the draft, and explicit reload/read reconciles before another submission. Text is rendered literally, response identity/version guards ignore superseded selections, and the original reporter can read the saved local review within their existing report scope. Work-only candidates remain denied. The screen shows external verification pending and never offers dispatch.

Automated local checks:

- **332 tests passed plus 9 subtests**, zero failures/skips; 2 dependency warnings; 197.60 seconds. This includes all **20 existing browser journeys**, every Facilities integration file, migration/composition checks and the draft/assignment contract unit tests.
- **3,670 backend tests passed**, 638 skipped, 4 expected failures, 7 warnings; 335.53 seconds; **80.15% line coverage**. Database/provider opt-ins are disabled in this full run. Skipped integration tests are not passes; the selected real PostgreSQL/browser results above are separate. Four known recovery/fencing expected failures remain unresolved.
- Scoped Ruff check/format, Mypy for the three changed repository/API/schema modules, JavaScript syntax and the existing redacted credential scanner passed without new exceptions.

The first narrow run passed all 75 selected assignment/contract/composition cases. The complete Facilities run above then passed on the same application behavior. It covers approval and rejection, missing/ambiguous confirmations, exact draft proof, source/candidate/reviewer revocation, expiry, stale report/draft, read/write authorization, work-only denial, conflicting decisions, concurrent retries, lost acknowledgements and atomic final-authority rollback. Unit tests distinguish fixture transport/binding checks from actual PostgreSQL acceptance. No actual model or external provider run is claimed.

The browser extends the existing separate reporter/reviewer journey. It refuses approval before both fictional checkboxes are selected, saves a local assignment review, simulates response loss after commit, keeps the draft disabled, reloads/reads the existing review without resubmission and lets the original reporter read it after reload. Supplied markup stays text. SQL confirms exactly one assignment-review audit for the browser report. Approval expiry is checked by server reads; there is no background expiry timer or automatic renewal. Rejection/currentness are exercised through API/database tests, not a new browser rejection journey.

Manual visual inspection:

![Local assignment review after lost-response reconciliation](assets/facilities-assignment-2026-12-16/assignment-desktop.png)

![Arabic assignment review readback at 320px](assets/facilities-assignment-2026-12-16/assignment-arabic.png)

These actual local Chromium captures were visually inspected. Mobile is desktop emulation; full linguistic, accessibility, real-device and facilities-domain acceptance remain pending. The test fixture accepts the synthetic draft-discard confirmation. Provider identity and availability/skills assertions are synthetic. Delayed-selection race injection and real provider calendar/credential checks are not claimed.

Reproduce from the repository root with installed development dependencies, Chromium, Docker access and the cached disposable PostgreSQL image:

```powershell
$cases = @('tests/browser', 'tests/unit/test_facilities_http_composition.py', 'tests/unit/test_browser_migration_review.py', 'tests/unit/test_facilities_work_order_contracts.py', 'tests/unit/test_facilities_assignment_contracts.py') + @(rg --files tests/integration -g 'test_facilities*.py')
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-assignment-' + [guid]::NewGuid().ToString('N'))
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml -p no:cacheprovider
```

Set installed executable paths. The guarded runner owns/removes its temporary database and restores environment settings. Backend validation used task-owned TEMP/TMP and COVERAGE_FILE paths. Existing account databases and services are preserved. Test ports are not persistent preview URLs. The dashboard bundle is unchanged; no frontend package/build rerun is claimed.

[Machine-readable outcomes and executed cases](facilities-assignment-local-2026-12-16.json) and [publication checksums](facilities-assignment-source-manifest-2026-12-16.json) identify the evidence. Historical base checks passed: [CI 49742423707](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49742423707), [Dependency Review 49742423734](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49742423734). New-revision GitHub verification must still run separately.

Planned: real availability/skills policy and domain acceptance, review amendment/withdrawal/renewal, versioned reassignment, limited assigned-job technician access, durable dispatch intent and receipts/reconciliation, repair verification, closure/reopening, persistent activation and remaining Facilities capabilities. The same explicitly permitted reviewer may assess, prepare and review locally; separation-of-duties acceptance is not claimed. Existing approval storage encryption/retention acceptance remains pending. No merge, deployment, existing database migration, real message, dispatch or technician access grant occurred. Facilities completion and the paused operator reminder remain false.
