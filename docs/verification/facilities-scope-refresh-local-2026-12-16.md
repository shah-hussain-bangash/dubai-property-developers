# Facilities stale membership scope — local verification

16 December 2026. Base revision: `25223310763d0fdefa6185e25c341b8e7f212b86`, PR #87. The base CI and Dependency Review passed; these are historical base results.

The owner permission screen previously accepted a freshly inspected grant while retaining an older member version in its selected scope. The server correctly rejected stale writes, but the screen could still invite a change. It now requires the explanation's current membership version to match the selected member snapshot before enabling review, allow or revoke controls. A mismatch clears the review checkbox and directs the owner to choose scope and refresh members. An unavailable explanation also disables changes until a fresh read succeeds. The existing server authority and optimistic version checks remain in force.

The extended read-failure Chromium journey first verifies that unavailable explanation data disables all change controls. A test-only fixture then advances the synthetic target membership version while the page retains its earlier snapshot. Reinspection displays the changed-member message and keeps changes disabled. Refreshing member choices and inspecting again restores the review control against the new version. Independent SQL still confirms only the original fixture grant and audit; these reads send no permission change. No production membership is modified by the application change.

Results: **63 passed**, zero failures/skips, **20 browser journeys**, 2 dependency warnings, 58.46 seconds. The run also includes 30 setup HTTP cases and 13 access-explanation cases. Scoped Ruff check/format, Mypy for the changed API module and Node syntax checking passed. The publication scope passed the existing credential scanner without new exceptions. No backend policy or Next.js source changed, so full backend/frontend suites were not repeated. The prior full backend results and known recovery/fencing expected failures are historical in [F11 evidence](facilities-access-local-2026-12-14.md).

![Changed member requires a refreshed scope](assets/facilities-scope-refresh-2026-12-16/membership-changed.png)

This actual desktop browser capture was visually inspected. The existing journey also checks Arabic RTL and 320-pixel overflow after recovery; no full linguistic, accessibility or real-device acceptance is claimed. [Machine-readable results](facilities-scope-refresh-local-2026-12-16.json) record every executed case. [Source checksums](facilities-scope-refresh-source-manifest-2026-12-16.json) identify this increment.

Reproduce from the repository root with the existing development interpreter, Chromium, Docker access and cached PostgreSQL fixture image:

```powershell
$cases = @('tests/browser', 'tests/integration/test_facilities_setup_http.py', 'tests/integration/test_facilities_access.py')
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('scope-refresh-' + [guid]::NewGuid().ToString('N'))
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
```

Set `$pythonPath` and `$browserPath` to existing executables. The guarded runner owns a labelled disposable database, local TLS, isolated browser profiles and HTTP processes. It removed its own database after verification. It does not alter existing accounts, databases or running services.

Persistent local activation, complete portal browser acceptance, remaining Facilities workspaces and the work-order lifecycle are still pending. This snapshot comparison is a UI guard, not a session or record authorization receipt. External-provider accounts/configuration remain unconfirmed. Nothing was merged, deployed or sent externally. Facilities completion and the paused operator reminder remain false.
