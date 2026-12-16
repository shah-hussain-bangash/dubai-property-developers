# Facilities manual assessment — local verification

16 December 2026. Base revision `b2df5addb4d9789c8b8eaeb7693a8206f636e149`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

The saved-report workspace now connects a **manual human assessment** of an exact saved, reported version. An explicitly authorized reviewer records findings, a proposed action and routine/urgent review. The saving account, organization, version and timestamp are durable; the location is resolved from the scoped incident. English and Arabic screens distinguish this record from approval, safety determination, urgent notification or maintenance dispatch. No AI/provider call is involved.

Migration `0019_facilities_assessments` adds only an empty table and its constraints/index. A composite foreign key binds every assessment to an existing organization/incident/revision; another scopes the saving account to the organization. Existing report status, accounts, roles, location grants, public website, runtime defaults and services remain unchanged. The model uses the existing tenant mixin and audit table. Populated downgrade refuses to discard records. The migration was applied only to owned disposable databases/schemas; it has not been applied to the existing application database.

`POST /api/v1/membership-auth/facilities/incidents/{incident_id}/assessment` requires the existing session-bound CSRF token, current review permission, the exact current version and a reported state. Authority is checked before and after the transaction under the existing organization lock. An identical retry by the original assessor returns the stored assessment without another record or audit. A differing assessment for that version, another assessor, stale version or pending detail request is rejected. There is one immutable assessment per report version: corrections currently require an explicit detail request and updated report version; an assessment amendment workflow is not claimed.

The matching GET is read-only and uses the same own-report/read-versus-review policy as the saved report. It returns the current report version and its assessment, or an explicit null. Changed details do not carry an old assessment forward; the old row remains preserved against its original revision. This is a foundation for later reviewed decisions, not an approval receipt or dispatch authorization.

The UI preserves an uncertain-save draft, disables another write, and directs the user to reload/read the saved result before continuing. A confirmed saved assessment replaces the empty entry form with its read-only record. It renders supplied text literally and checks version/organization/record identity. Superseded selections cannot receive an earlier assessment response. Drafts require the existing discard confirmation on reload/navigation. Revoked access clears displayed assessment content. A read failure is shown as unavailable, rather than an empty successful result.

Final local checks:

- **125 selected checks passed**, **9 subtests passed**, no failures/skips; 2 dependency warnings; 80.87 seconds. Includes all **20 existing browser journeys**, assessment persistence/HTTP, migration rollback/constraints, existing intake/history/workspace and composition/migration-review checks.
- **3,614 backend tests passed**, 576 skipped, 4 expected failures, 7 warnings; 236.74 seconds; **81.06% backend line coverage**. These skipped integration checks are not counted as passes. The four known recovery/fencing expected failures remain unresolved.
- Scoped Ruff check/format, Mypy for four changed backend modules and JavaScript syntax checks passed. The publication scope passed the existing redacted credential scanner without new exceptions.

The first focused run passed 124 checks. The following run added lost-response coverage: 124 passed and one browser case timed out because its reload wait accepted an old status message. The corrected browser fixture explicitly waits for the new reload before reading the assessment, and all 125 checks passed. After visually simplifying the confirmed-assessment display, the complete selected suite was rerun successfully with refreshed screenshots as reported above. The failed attempt is retained locally and is not reported as a pass.

The connected browser journey now uses separate fictional reporter/reviewer sessions: report, request missing details, reporter revision, reviewer assessment, simulated lost save response, retained/disabled draft, explicit reload/read, reporter readback, Arabic mobile display and revoked-access clearing. A separate stale-report journey verifies the earlier assessment is not current after version 4 is saved. API/database tests cover an identical concurrent retry, immutable conflicting input, lost-acknowledgement reconciliation, final-authority rollback, response-construction rollback with no orphan record/audit, CSRF, coarse-role versus explicit-grant access, revoked review/session access, malformed input and foreign-organization denial.

![Saved manual assessment after lost-response reconciliation](assets/facilities-assessment-2026-12-16/connected-assessment-desktop.png)

![Arabic assessment readback on a 320px viewport](assets/facilities-assessment-2026-12-16/connected-assessment-arabic.png)

These actual local Chromium captures were visually inspected. Mobile is desktop emulation, not real-device acceptance. The draft-discard confirmation is accepted by the synthetic browser fixture. Comprehensive accessibility/linguistic acceptance and injected delayed-selection races are not claimed. A read-only assessment history/amendment screen is still pending; old records are preserved in the database.

Reproduce from the repository root using installed development dependencies, Chromium, Docker access and the cached disposable PostgreSQL image:

```powershell
$cases = @('tests/browser', 'tests/integration/test_facilities_assessment.py', 'tests/integration/test_facilities_assessment_migration.py', 'tests/integration/test_facilities_history.py', 'tests/integration/test_facilities_intake.py', 'tests/integration/test_facilities_http.py', 'tests/integration/test_facilities_workspace.py', 'tests/unit/test_facilities_http_composition.py', 'tests/unit/test_browser_migration_review.py')
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-assessment-' + [guid]::NewGuid().ToString('N'))
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml -p no:cacheprovider
```

Set executable paths to the installed Python/browser. The guarded runner migrates only its new temporary database, cleans up only owned resources and restores environment settings. Test ports are not a persistent preview URL. The full backend command used task-owned TEMP/TMP and COVERAGE_FILE paths; its external/integration opt-ins are disabled. No frontend package/build rerun was needed because this increment changes API-served screens and backend models, not the dashboard bundle.

[Machine-readable results and executed case names](facilities-assessment-local-2026-12-16.json) and [source checksums](facilities-assessment-source-manifest-2026-12-16.json) identify the publication. Historical base checks passed: [CI 49731972749](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49731972749) and [Dependency Review 49731972779](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49731972779). Checks on this new revision remain pending until GitHub verifies them.

Facilities is still incomplete: persistent local activation, approved procedures/private evidence, supervisor approval/rejection, work-order/assignment/delivery/repair closure, other capability connections and external/domain acceptance remain pending. This records a review; it cannot approve work, notify responders, assign jobs or establish safety. No merge, deployment, real message, maintenance dispatch or existing database mutation occurred. Completion and the paused operator reminder remain false.
