# Facilities work-order drafts — local verification

16 December 2026. Base revision `23b3a5744c6150656d4f19f59f784cd93d163368`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

The connected workspace now prepares a **durable local work-order draft** from a current reviewed approval and a proposed organization member with explicit location work permission. The draft retains its source incident/version, approval, proposed assignee, membership/grant versions, creator and stable request reference. It is always `draft_requires_assignment_review`. It is not an approved assignment, availability confirmation, dispatched job, delivery receipt or technician access grant.

The existing owner permission page can now explicitly allow/revoke `work`, alongside the unchanged `report` and `review` permissions. No commercial role implies work permission. Migration `0020_facilities_work_drafts` widens only the permission check and adds an empty draft table with scoped assessment/member/creator references, uniqueness and status/version checks. It does not create grants, change roles or backfill assignments. Populated drafts or any work-permission rows prevent destructive downgrade. The migration was applied only to owned disposable databases/schemas; existing application databases remain untouched.

Canonical active ancestry validation was extracted and reused. Work permission can inherit from an active building/unit through the same bounded hierarchy. Work permission alone still grants no report, candidate-directory or draft read. Proposed candidates are not given technician access to unapproved drafts. The existing approved active membership/account checks and audited owner grant changes are reused; there is no separate staff identity or permission store.

The new reviewer-only `GET /api/v1/membership-auth/facilities/incidents/{incident_id}/workers` returns bounded, cursor-paginated minimal candidate names/references and current membership/grant versions. Eligibility here means only current approved account, active membership and explicit location work permission. Skills, trade qualifications, real availability, schedules and assignment approval remain unconfirmed. No staff email addresses are returned.

The matching `/incidents/{incident_id}/work-order` GET/POST checks the existing current session/origin/CSRF boundary. Preparation requires a current reported version, exact source assessment/approval binding, unexpired approval, currently permitted/active source reviewer, and current selected assignee membership/work-grant versions. The action comes from the bound assessment; the caller cannot replace it or claim dispatch authority. Checks run under the existing organization transaction lock and are repeated before completion. Final current-actor failure rolls back draft and audit atomically.

Identical request retries return one durable draft without another audit; changed request content or a second request for the same assessed incident version conflicts. A lost response is reconciled by explicit read. Readback shows when source approval or selected account/grant scope is no longer current, without mutating or dispatching the historical draft. Changed report versions require a fresh review/draft and do not carry the old draft forward. Current drafts cannot be amended, reassigned, approved, dispatched or completed through this increment; those transitions are pending.

English/Arabic controls distinguish the proposed candidate from an approved assignee. The preparation form requires a saved decision, saved-draft check and current candidate selection. Uncertain saves keep and disable the selection, explain the uncertainty and require reload/read before another submission. Private values use text nodes; selection/version guards ignore responses for an older selection. The existing report, assessment and decision screens remain available, with their current access rules.

Automated local results:

- **274 tests passed and 9 subtests passed**, zero failures/skips; 2 dependency warnings; 154.39 seconds. This run includes all **20 existing browser journeys**, **every Facilities integration test file**, and the composition, migration graph and new request-contract unit checks.
- **3,634 backend tests passed**, 616 skipped, 4 expected failures, 7 warnings; 260.87 seconds; **80.41% line coverage**. This full run keeps database/provider opt-ins disabled; its skipped integration tests are not counted as passes. The PostgreSQL/browser results above are separate. The four known recovery/fencing expected failures remain unresolved.
- Scoped Ruff check/format, Mypy for four repository/API modules, JavaScript syntax and the existing redacted credential scan passed without new exceptions.

The first narrow database run passed 51 checks and failed one synthetic account fixture: changing an approved account to pending violated the existing decision-metadata constraint. The fixture now clears the associated decision fields, preserving the existing account policy. The complete Facilities run above passed after that correction. The initial failed attempt is retained locally and is not counted as a pass.

Tests cover current/parent work permission, work-only read denial, account approval/status, membership/grant changes between selection and preparation, expiry/rejection, stale report, unknown approval, duplicate requests, concurrent identical retries, lost acknowledgements, current-actor rollback, CSRF, strict versions/identifiers, spoofed dispatch fields and read bodies. The migration test verifies empty creation, unchanged existing grants/roles, relational/status constraints, both rollback guards and an empty round trip. The browser uses a separate fictional reporter with explicitly fixture-provisioned work permission; it saves one draft, simulates a lost response, reloads/readbacks without resubmission and lets the original reporter read the pending draft without candidate-directory access. Owner work-permission changes are exercised through the existing provisioning service in synthetic fixtures. A separate browser/HTTP acceptance case for selecting and submitting that new owner-menu option is not claimed.

Manual visual check:

![Work-order draft awaiting assignment review](assets/facilities-work-draft-2026-12-16/draft-desktop.png)

![Arabic draft readback at 320px](assets/facilities-work-draft-2026-12-16/draft-arabic.png)

Both are actual local Chromium captures and were visually inspected. Mobile is desktop emulation. Full real-device, linguistic, accessibility and facilities-domain acceptance remain pending. Multi-page candidate browser acceptance and injected delayed-selection races are not claimed. Identity assertions and fixture provisioning are synthetic; no real maintenance receiver is involved.

Reproduce from the repository root with installed development dependencies, Chromium, Docker access and the cached disposable PostgreSQL image:

```powershell
$cases = @('tests/browser', 'tests/unit/test_facilities_http_composition.py', 'tests/unit/test_browser_migration_review.py', 'tests/unit/test_facilities_work_order_contracts.py') + @(rg --files tests/integration -g 'test_facilities*.py')
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-work-draft-' + [guid]::NewGuid().ToString('N'))
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml -p no:cacheprovider
```

Set installed executable paths. The guarded runner migrates and removes only its owned temporary database and restores its environment. The backend run used task-owned TEMP/TMP and COVERAGE_FILE paths. Test ports are not persistent preview URLs. The dashboard bundle is unchanged; no frontend package/build rerun is claimed.

[Machine-readable results and executed cases](facilities-work-draft-local-2026-12-16.json) and [publication checksums](facilities-work-draft-source-manifest-2026-12-16.json) retain the evidence. Historical base checks passed: [CI 49738422831](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49738422831), [Dependency Review 49738423176](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49738423176). New-revision GitHub verification remains pending until it runs.

Planned: assignment-specific approval and availability/skills policy, controlled reassignment, limited assigned-job technician workspace, durable dispatch intent/receipts/reconciliation, repair verification, closure/reopening, persistent local activation and the remaining Facilities capabilities. Existing review approval cannot authorize dispatch. External provider/domain accounts and acceptance remain pending. Facilities completion and the paused operator reminder remain false. Nothing was merged, deployed, dispatched or sent externally; primary accounts, running services and existing databases were preserved.
