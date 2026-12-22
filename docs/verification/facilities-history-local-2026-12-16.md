# Facilities saved report history — local verification

16 December 2026. Base revision: `398d3b36170aa6b63639522158000cf2bd1ecd6a`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

The connected saved-report workspace now reads immutable report versions through `GET /api/v1/membership-auth/facilities/incidents/{incident_id}/history`. Each entry shows its version, saving account reference, Dubai timestamp, description, detail question and urgent flag. The English/Arabic controls load history explicitly, newest first, with a separate older-version action. These are saved facts, not an approval, maintenance assignment or restored draft.

History uses the same current session, organization transaction lock and active location/ancestry policy as the existing report read. The original reporter requires report access; another account requires review access. Every page rechecks authority, including a final pre-commit session check. The bounded API accepts a canonical positive integer `before` cursor and a `limit` between 1 and 50; the UI uses 25. Duplicate/unknown query keys, bodies, malformed cursors and foreign incidents are rejected. Reads do not create revisions or audit mutations. No schema, role, grant, runtime default or public website change was required.

The UI renders supplied content as text, validates ordering and response ownership, ignores superseded selections, and clears history after record/access/language changes. A changed current version or failed read clears the history and explains how to reload/retry. Existing report drafts are preserved by a history read. No historical version can be submitted directly from this view.

Local results against the final source:

- **96 selected checks passed**, no failures/skips, 2 dependency warnings, 85.20 seconds. This includes all **20 existing browser cases** and the history, intake, HTTP, workspace and composition checks.
- **3,614 backend tests passed**, 561 skipped and 4 expected failures; 7 warnings, 263.96 seconds; **81.21% line coverage**. Skips are not passes. The known recovery/fencing expected failures remain unresolved and prevent a whole-project completion claim.
- Scoped Ruff check/format, Mypy for the changed repository/API modules and JavaScript syntax checking passed. The exact publication scope passed the existing redacted credential scan without new exceptions.

The first local focused run also passed 96 checks. The final rerun added a history-read-outage/retry assertion and captures scrolled to the actual history. Browser assertions verify the distinct reporter/reviewer sequence, versions 3/2/1, both saving accounts, literal markup, Arabic 320px layout, history failure recovery and clearing after revoked access. PostgreSQL/API checks verify exclusive pagination, preserved questions/descriptions, unchanged current incident and audit counts, malformed request denial, session revocation and foreign-organization denial.

![Saved versions with original reporter and reviewer references](assets/facilities-history-2026-12-16/connected-history-desktop.png)

![Arabic history on a 320px viewport](assets/facilities-history-2026-12-16/connected-history-arabic.png)

Both are actual local Chromium captures and were visually inspected. This is automated desktop/mobile-emulation evidence, not real-device or full linguistic/accessibility acceptance. The history paging API is exercised with small pages; a 26-plus-version browser pagination journey and delayed-response race injection are not claimed.

Reproduce with the existing development environment, Docker access and cached disposable database image:

```powershell
$cases = @('tests/browser', 'tests/integration/test_facilities_history.py', 'tests/integration/test_facilities_http.py', 'tests/integration/test_facilities_intake.py', 'tests/integration/test_facilities_workspace.py', 'tests/unit/test_facilities_http_composition.py')
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-history-' + [guid]::NewGuid().ToString('N'))
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml -p no:cacheprovider
```

Set `$pythonPath` and `$browserPath` to installed executables. The local runner isolates and removes only its owned database and restores its environment. Use task-owned TEMP/TMP and a unique COVERAGE_FILE for the full backend command on this Windows host. The full backend run does not enable integration/provider checks; those selected PostgreSQL/browser checks are reported separately above. Test ports are not persistent preview URLs.

[Machine-readable outcomes and executed test names](facilities-history-local-2026-12-16.json) and [publication checksums](facilities-history-source-manifest-2026-12-16.json) retain the evidence. The base revision's CI and Dependency Review passed ([CI](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49728435509), [Dependency Review](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49728435513)); checks on the new history revision still require verification. Earlier results are historical, not a substitute for this run.

Facilities remains incomplete: persistent local activation, remaining connected workspaces, approval/work-order/repair-closure lifecycle, private evidence and external-provider acceptance remain pending. Providers and identity assertions here are explicitly synthetic. Nothing was merged, deployed, dispatched or sent externally. The paused operator reminder remains undelivered until Facilities is complete.
