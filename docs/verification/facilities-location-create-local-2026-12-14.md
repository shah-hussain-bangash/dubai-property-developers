# Facilities location creation — local verification

14 December 2026. Base revision: `d305778e0785eef49d860c9a044846396409490c`, PR #87. Its CI workflow and Dependency Review passed before publication of this increment. Those are historical base results.

## What is connected

Existing organization-owner members can now follow **Organization location registry → Add location** in the opt-in local Facilities workspace. The new screen at `/api/v1/membership-auth/facilities/setup/locations/new` creates buildings, units and assets through the existing audited setup API. A unit requires an active building parent; an asset requires an active building or unit. Parent options come from the owner-checked paginated organization registry. The server still enforces parent scope, hierarchy and current session authority.

Both the page and command API require the current owner session. Commercial agents are denied even when requesting the URL directly. Every save fetches the existing session CSRF proof and sends the validated command to the existing endpoint. No organization, role or permission is accepted from a form field. Creating a location does not grant a member access or change their commercial role.

The form uses the existing navy/gold theme, English/Arabic RTL, named fields, native required-field validation, loading and unavailable states, a saved reference and an explicit **Add another location** action. A save freezes its fields. If a response is uncertain, the form retains its exact generated location ID and details and exposes **Retry the same location**; it does not automatically repeat the write. The repository's existing same-ID/same-content behavior resolves the retry without a duplicate location or audit. Conflict or access-denial responses require review rather than a new automatic command.

The retained request lives only in the open tab. The page warns before leaving with an unresolved request and explains that reload discards it; inspect the registry before creating a replacement. This increment does not claim durable browser draft recovery or external maintenance dispatch. The registry page remains read-only; creation occurs on its separate form.

## Checks and measured results

- Initial focused run: **38 passed**, two dependency warnings, 11.62 seconds.
- Final selected run: **68 passed**, zero failed/skipped, two dependency warnings, 45.58 seconds. Includes all **16 browser journeys**, 19 setup HTTP cases, 16 provisioning integration cases and 17 composition unit cases.
- New browser cases: `test_facilities_owner_creates_location_browser[saved-hierarchy]` and `[lost-ack]` in [test_facilities_location_browser.py](../../tests/browser/test_facilities_location_browser.py).
- The hierarchy journey creates one building, then one unit under it, then one asset under that unit, opens the registry and reloads it. Independent SQL verifies organization/parent relationships and exactly one creation audit per location.
- The lost-response journey commits the first location then simulates a missing acknowledgement. Its explicit retry uses identical command content and ID. SQL verifies one location and one creation audit after two save attempts. Native empty-field validation sends no command; member grants remain unchanged; agents cannot open the form.
- Five additional form-shell HTTP cases cover owner, agent, query, request body and cross-site handling. Existing provisioning cases exercise scope, hierarchy, stale authority, idempotency and audit behavior.
- Scoped Ruff check/format passed for six Python files. Mypy passed for the three changed API modules. The form script passed Node syntax checking.
- CI now requires all **16 named browser cases** without skips. The exact assertion passed against the final JUnit; missing/skipped-case negative controls were rejected. Workflow YAML parsed successfully.
- The final publication scope passed the existing redacted credential scan without new exceptions.

Full backend suite: **3,614 passed, 514 skipped, 4 known expected failures and 7 warnings**, 219.82 seconds; **81.64% line coverage** exceeds the required 80%. Browser and integration opt-ins were exercised separately above.

The browser uses preissued synthetic owner/agent fixture sessions; F07 separately verifies fresh mock-provider sign-in. This is local PostgreSQL/HTTPS/Chromium evidence, not external-provider or production acceptance. No frontend Next.js source changed, so the separate frontend suite was not repeated.

## Actual screenshots and traceability

Owner creation form:

![Local Facilities location form](assets/facilities-location-create-2026-12-14/location-form.png)

Confirmed location and stable reference:

![Saved asset reference](assets/facilities-location-create-2026-12-14/saved-location.png)

Arabic mobile receipt at 320-pixel width:

![Arabic mobile location receipt](assets/facilities-location-create-2026-12-14/saved-location-arabic-mobile.png)

Uncertain save with an explicit same-location retry:

![Unconfirmed local location save](assets/facilities-location-create-2026-12-14/unconfirmed-location.png)

The desktop form and receipt and Arabic mobile receipt were visually inspected. The browser checks RTL and absence of horizontal overflow. These checks do not establish full accessibility, real-device or linguistic acceptance. [Machine-readable evidence](facilities-location-create-local-2026-12-14.json) records fictional location references, parents, save attempts and all executed test names. [Source checksums](facilities-location-create-source-manifest-2026-12-14.json) identify this increment.

## Reproduction

From the repository root, using existing development dependencies, installed Chromium, Docker access and the cached `pgvector/pgvector:pg16` image:

```powershell
$pythonPath = (Resolve-Path '..\.venv\Scripts\python.exe').Path
$browserPath = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-location-create-' + [guid]::NewGuid().ToString('N'))
$cases = @(
  'tests/browser',
  'tests/integration/test_facilities_setup_http.py',
  'tests/integration/test_facilities_provisioning.py',
  'tests/unit/test_facilities_http_composition.py'
)
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
```

Adjust interpreter/browser paths for your checkout. The existing guarded runner creates only a labelled temporary PostgreSQL container on a generated loopback port and migrates that disposable database. Tests own their TLS material, isolated profiles and HTTP processes. The successful runs removed their databases and stopped their own browser/server processes. The original preview and other services remain untouched. Random-port test services are not persistent preview URLs.

## Remaining scope

Persistent local activation and complete Next.js portal browser acceptance remain pending. Grant-management UI, the remaining authorized workspaces, work-order delivery, technician updates, repair verification and remaining Facilities capabilities are incomplete. Approved external identity/maintenance provider accounts and configuration have not been confirmed, so external acceptance stays pending. Known recovery/fencing expected failures remain unresolved. No schema, role, primary account/database, production integration, merge or deployment was changed. Facilities completion and the paused operator-authentication reminder remain false.
