# Facilities reviewed decisions — local verification

16 December 2026. Base revision `77191e4f0d4df4493e6cb130315b26685eb1a6f9`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

The connected Facilities workspace now records an immutable **local approval or rejection** of a saved manual assessment. The current scoped reviewer supplies a mandatory reason. The original reporter can read the decision after reload. English/Arabic screens display the exact version, decision reference, deciding account, proposed action, reason and Dubai timestamps. Every response explicitly returns `dispatch_connected: false` and `dispatch_authorized: false`; the screen states that no work order, alert or dispatch authorization was created.

The implementation reuses the existing `ApprovalRequest` contract, `ApprovalStatus`, PostgreSQL `ApprovalRequestRecord` and atomic `AuditLog`. It does not create another approval table, authentication system or audit mechanism. Facilities uses the existing PostgreSQL session transaction rather than calling the separate legacy in-memory/SQLite tool gateway; no gateway execution is wired to this action. No schema migration or default runtime activation was added.

`POST /api/v1/membership-auth/facilities/incidents/{incident_id}/decision` requires current membership/session authority, the existing CSRF/origin boundary and explicit active location review permission. A sales/commercial role alone grants nothing. The reported version must match the submitted version and have a saved manual assessment. Organization, incident/version, location and a canonical digest of the immutable assessment (including proposed action and assessor) bind the approval record. Raw findings and action text are not duplicated into its execution payload. A reserved namespaced key permits one decision per organization/incident/version.

The identical original-actor retry returns the same record and timestamps without a second audit. Conflicting reason/outcome/actor, changed version, pending detail request or missing assessment is rejected. Final current-authority failure rolls back both decision and audit. The reason is stored in the existing protected-by-access approval record and omitted from audit details. This local synthetic flow does not claim completed production encryption/retention acceptance for the pre-existing approval storage.

Approval expiry is 48 hours from database time, matching the existing contract's default interval. The server derives expired status on read without rewriting the historical decision. An expired approval cannot be replayed or renewed by an identical submission. A changed report returns no current decision while preserving the old record. The GET endpoint rechecks current reader scope and verifies all saved binding fields before returning a decision. Rejection remains a historical rejection rather than dispatch permission.

This is a recorded review decision, **not a dispatch certificate**. Assignment, availability, approved maintenance procedure/evidence, action/assignee binding and fresh authority/expiry checks immediately before dispatch are still required in the later work-order implementation. Renewal, amendment and historical-decision UI are pending. The current correction route is an explicit request for updated report details, followed by a new assessed version; this increment does not silently replace a decision. Supervisor separation-of-duties policy/domain acceptance is not claimed: the same explicitly authorized reviewer may assess and decide in this local workflow.

The UI requires the saved assessment and an explicit saved-decision read before displaying decision entry. Confirmed records replace the form. Uncertain saves retain and disable the draft and direct the reviewer to reload/read before resubmission. Rendered private text uses text nodes; supplied markup stays literal. Stale responses cannot populate a different selected report. Revoked access clears decision content. Approval expiry is checked on server reads; a real-time expiry timer or automatic renewal is not claimed.

Final local results:

- **143 selected checks passed**, **9 subtests passed**, no failures/skips; 2 dependency warnings; 110.50 seconds. Includes all **20 existing browser journeys**, decision/assessment/history/intake HTTP and persistence, the earlier assessment migration and the composition/migration graph checks.
- **3,614 backend tests passed**, 594 skipped, 4 expected failures, 7 warnings; 297.73 seconds; **80.80% line coverage**. Integration opt-ins are disabled in this full run; the selected PostgreSQL/browser run above is separate. Skipped tests are not passes. Four known recovery/fencing expected failures remain unresolved.
- Scoped Ruff check/format, Mypy for the three changed backend modules and JavaScript syntax passed. The exact publication scope passed the existing redacted credential scanner without new exceptions.

The first selected run passed 142 checks and failed the query-denial fixture, whose query string preceded the endpoint suffix and reached the wrong URL. The fixture now constructs the endpoint before appending the query, and all 143 checks passed. Visual review then removed an approval-expiry label from rejected records. The final complete selected rerun above includes that display assertion and refreshed evidence. The initial failure is retained locally rather than counted as a pass.

Browser evidence covers distinct reporter/reviewer sessions, approval and rejection with reasons, literal markup, original reporter readback after reload, Arabic 320px layout, stale report versions and revoked-access clearing. The approval journey simulates a lost save response after the server commits: the draft stays disabled, and explicit reload/read finds the existing decision without another submission. Independent SQL confirms one decision audit for each browser report. API/database tests additionally cover expiry, binding mismatch, concurrent retries, missing assessment, CSRF, current grant/session revocation, foreign organization denial and transaction rollback after final authority loss. No browser clock-expiry or delayed-selection-race injection is claimed.

![Local approval after lost-response reconciliation](assets/facilities-decision-2026-12-16/approved-desktop.png)

![Arabic local approval readback at 320px](assets/facilities-decision-2026-12-16/approved-arabic.png)

![Separate fictional report version rejected with a reason](assets/facilities-decision-2026-12-16/rejected-desktop.png)

All captures are actual local Chromium output and were visually inspected. Mobile uses desktop emulation; full real-device, linguistic, accessibility and facilities-domain acceptance remain pending. Synthetic draft-discard confirmation is accepted by the test fixture. There is no real provider assertion or maintenance receiver in these tests.

Reproduce from the repository root with installed development dependencies, Chromium, Docker access and the cached disposable PostgreSQL image:

```powershell
$cases = @('tests/browser', 'tests/integration/test_facilities_decision.py', 'tests/integration/test_facilities_assessment.py', 'tests/integration/test_facilities_assessment_migration.py', 'tests/integration/test_facilities_history.py', 'tests/integration/test_facilities_intake.py', 'tests/integration/test_facilities_http.py', 'tests/integration/test_facilities_workspace.py', 'tests/unit/test_facilities_http_composition.py', 'tests/unit/test_browser_migration_review.py')
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-decision-' + [guid]::NewGuid().ToString('N'))
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml -p no:cacheprovider
```

Set installed executable paths. The runner owns/removes its temporary database and restores its environment. The backend run used task-owned TEMP/TMP and COVERAGE_FILE paths. Test ports are not persistent preview URLs. The dashboard package is unchanged; no frontend bundle/build rerun is claimed.

[Machine-readable outcomes and executed cases](facilities-decision-local-2026-12-16.json) and [source checksums](facilities-decision-source-manifest-2026-12-16.json) identify the evidence. Historical base checks passed: [CI 49735557075](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49735557075) and [Dependency Review 49735557063](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49735557063). Checks on the new decision revision must still be verified separately.

Facilities remains incomplete. Persistent local activation, evidence/procedure review, fully scoped assignments, work orders, reliable dispatch/reconciliation, technician repair, closure/reopening and other capabilities still require implementation and acceptance. External provider/domain accounts and acceptance remain pending. No existing database, primary account, running service or public website was changed. No merge, deployment, real message or maintenance dispatch occurred. Facilities completion and the paused operator reminder remain false.
