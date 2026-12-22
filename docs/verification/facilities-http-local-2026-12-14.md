# Facilities protected HTTP bridge — local verification, 14 December 2026

Base: `3edde6449e704b29285bcbe5293294da1e1737ff` on [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87). **All 12 GitHub checks passed on that historical base.** Results for this increment are recorded separately in [the test record](facilities-http-local-2026-12-14.json) and [source manifest](facilities-http-source-manifest-2026-12-14.json).

## Change and boundary

The existing `install_mock_membership_auth` composition now accepts `facilities_routes_enabled=True`, defaulting to false. It requires the existing session transport and an actual durable `MembershipSessions` store. `MembershipSessions.facilities_intake` binds the same database factory and transaction-bound session authority used by the verified intake repository. The development/test environment restriction is unchanged. No application entry point enables this setting.

When explicitly installed, the four endpoints under `/api/v1/membership-auth/facilities` are:

| Method and path | Verifies/does |
|---|---|
| `POST /incidents` | Validated report and request UUID; idempotent durable receipt |
| `GET /incidents/{incident_id}` | Current session and explicit location access before returning the current revision |
| `POST /incidents/{incident_id}/details` | Explicit review grant, expected version and bounded missing-detail question |
| `POST /incidents/{incident_id}/revision` | Original reporter, explicit report grant and expected version |

Requests reuse the existing trusted organization resolver, HTTPS origin check, scoped secure session cookie, rate guard and session-bound CSRF checks. Organization/user/role fields cannot select authority from the payload. The repository rechecks current session authority within its transaction. This increment adds no sign-in system, password, role mapping, account creation or grant editor.

Responses identify `mode: mock` and `dispatch_connected: false`. Successful responses return the incident ID, organization/location/reporter reference, version, status and supplied text. Known failures retain 400/401/403/404/409/422 status semantics; unexpected failures return 503 with generic text. Matched-route success and error responses use the existing private/no-store response headers. Clients must reuse the same request UUID after an uncertain report response; HTTP 200 alone is not permission to dispatch maintenance.

JSON is bounded to 16 KiB for Facilities so a 3,000-character Arabic description fits. Duplicate members, unknown query parameters, wrong content types, malformed input and untrusted authority fields are rejected. Existing membership endpoints retain the original 4 KiB parser default. Reads accept neither bodies nor query parameters. Files/uploads are not supported.

## Actual verification

- **51 local checks passed** against a fresh, owned PostgreSQL database: 21 new HTTP cases plus the existing 13 intake integration and 17 contract cases. The HTTP journey created one fictional report, retried the same request, requested details, supplied a new reporter revision and read the persisted third version. Counts and revision history were asserted in the database.
- Negative HTTP cases covered missing/incorrect/cross-origin CSRF, missing/revoked/foreign-organization/legacy sessions, unsupported bearer authentication, removed explicit grants, malformed/duplicate/oversized bodies, authority injection, location boundaries, conflicts, read validation and redacted internal failures. A maximum-length Arabic report passed.
- **161 focused authentication/composition checks passed**, including eight new composition cases. New routes remain absent by default; incomplete/non-boolean opt-in fails; explicit durable composition exposes exactly the four intake paths. Existing callback, membership-management and session regressions passed.
- **Full backend run passed: 3,578 passed, 434 skipped, four expected failures and seven warnings**, in 196.88 seconds. Coverage **82.59%** exceeds the required 80%. Default-run skips include the opt-in database cases, which were separately enabled and passed above; existing recovery/fencing expected failures remain unresolved.
- Source mypy passed for **390 files**. Scoped lint and formatting passed for six Python files; the scoped credential scan found no leaks. The accompanying JSON records these results separately from historical GitHub success.

The first database attempt could not access the local Docker engine and ran no tests. The authorized retry created its own loopback-only database from the cached image and removed that owned database afterward; existing containers were preserved. Provider assertions and identities were synthetic. This was an HTTP-to-database test, not a visual browser acceptance run.

## Reproduce

With the repository's development dependencies installed:

```powershell
python -m pytest tests/unit/test_facilities_http_composition.py tests/unit/test_membership_browser.py tests/test_oidc_callback.py tests/unit/test_membership_management.py tests/unit/test_membership_sessions.py -q
python -m pytest --cov --cov-report=term --junitxml=facilities-http-backend.xml
```

For the actual database journey, use the existing guarded disposable runner with Docker and the cached `pgvector/pgvector:pg16` image. Supply absolute paths to the installed development Python and an existing browser executable, plus a new evidence directory. These selected HTTP tests do not launch a browser; its executable is a runner prerequisite.

```powershell
$cases = @('tests/integration/test_facilities_http.py', 'tests/integration/test_facilities_intake.py', 'tests/unit/test_facilities_intake_contracts.py')
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $newEvidenceDirectory -TestPaths $cases
```

Do not point this fixture at an existing application database. The normal integration CI job discovers the new tests under `tests/integration`; no skip exception or test weakening was added.

## Remaining acceptance

F02 verifies only the staged HTTP bridge. The Facilities UI remains synthetic and no normal preview or production entry point mounts the API. Locations/grants still come from fixtures. Reviewed organization-admin provisioning, multiple distinct authorized personas, workspace routing and the browser/UI connection remain next. Work orders, human approvals, attachment storage, notifications, dispatch, repair evidence and verified closure remain pending. No merge, deployment, paid provisioning or real messages occurred. Facilities completion and the paused operator reminder remain false.
