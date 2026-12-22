# Disposable browser startup · local verification, 12 December 2026

Follow-up to `01b452f87d216ab68e04ae0a53feeb1f304773c5`. Only the test fixture and regression tests change; website colours/layout and all application code remain unchanged.

## Observed failure and correction

At `633e8ad`, [CI job 150572406163](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/48954972596/job/150572406163) completed 410 database integration cases, then its seven-browser group recorded six passes and one failure. The revoked operator-outcome case raised `Disposable browser port was not readable in time`, before journey assertions.

A deterministic regression simulates a browser publishing its port after twelve seconds. Against the unchanged fixture this reproduced the same exception at ten seconds; after correction it passes and connects exactly once. This reproduces the timeout mechanism, **not the unproven reason that Chromium was delayed on that runner**.

Expanded the bounded startup wait from ten to thirty seconds. Early process-exit detection, port validation, process termination and isolated profiles are retained. No browser relaunch, business-action retry, skip, assertion weakening or application timeout change was added.

## Automated checks

- **14 passed:** seven startup cases (slow publication, transient file lock, empty/malformed/out-of-range ports, early process exit) and seven existing disposable-environment guards. Time is simulated; these tests start no real browser/database.
- **59 passed:** the existing acceptance script executed all **seven real Chromium/PostgreSQL browser journeys** plus **52 focused operator integration cases**, including the previously failing revoked operator scenario. The fresh loopback database was migrated and removed after the run; existing containers/data were preserved.
- Scoped Ruff lint and formatting checks passed. Both test runs report the two existing Starlette/Authlib deprecation warnings.
- [Sanitized test names and durations](browser-startup-local-2026-12-12.json) are copied from the actual JUnit reports. Raw runtime stores, credentials, cookies, generated TLS keys and full browser artifacts stay private.

Reproduce startup/guard checks from the repository root:

```powershell
python -m pytest tests/unit/test_disposable_browser_startup.py tests/unit/test_recipient_durable_browser_guard.py -q -p no:cacheprovider
python -m ruff check tests/browser/browser_runtime.py tests/unit/test_disposable_browser_startup.py
python -m ruff format --check tests/browser/browser_runtime.py tests/unit/test_disposable_browser_startup.py
```

For the full local journey use `scripts/maintenance/check_recipient_durable_browser.ps1` with your Python executable, installed Chromium executable and a **new** output directory. It requires Docker access and a cached `pgvector/pgvector:pg16` image; it never pulls an image, mounts host data or reuses a database. It opts into the synthetic test environment and runs `pytest tests/browser` plus the five operator/outcome integration files listed in the script. The local run initially lacked Docker access, then passed with access to the existing engine.

## Limits

This is local acceptance of a test-runtime correction. New-head GitHub CI is separate and must execute before claiming the CI blocker resolved. Prior failing CI remains historical evidence. External identity/provider assertions remain synthetic; no production acceptance, merge or deployment is claimed. Broader Facilities work remains open.
