# Connected fictional repair forms — local verification

17 December 2026. Base revision `c3ebe0e7cb7f417922f5a84c0f358a1d8fa63aeb`; [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Connected journey

F27 adds a dedicated, private **Fictional repair workspace**, linked from the saved-report workspace only when explicitly enabled. Staff enter the saved report reference and read the current repair. The assigned technician sees a text-only submission form; a separate authorized supervisor sees a verdict form for the exact pending submission. Confirmations start unchecked and reset after every attempt. All displays distinguish fictional notes, review and the still-open incident. No physical repair or operational completion is claimed.

The browser journey used separate real durable technician and supervisor sessions, genuine current work/approval records, an authenticated fictional receiver receipt, TLS API and PostgreSQL. It submitted notes, recovered from an injected lost acknowledgement, rejected them as supervisor, resubmitted as technician and independently verified the new notes. Private text including markup-like content was rendered using text content rather than HTML. Wrong-actor response substitution was rejected and cleared the displayed private record. Native Tab order and Arabic RTL at 320px were checked. Desktop technician/supervisor and Arabic mobile screenshots were visually inspected. [Trace and checks](assets/facilities-repair-forms-2026-12-17/repair-browser-report.json).

This is the F26 durable repository connected to typed HTTP transport and real HTML/JavaScript forms. It does not convert the separate simulated Next.js preview into live operational data. Public website and global palette are unchanged; shared Facilities styles are reused, with a page-scoped single-column form layout. No new Next.js production build is claimed.

## Explicit trusted configuration

`install_mock_membership_auth` accepts `facilities_repairs_enabled=True` only with the existing Facilities-route opt-in and saved-key `facilities_reference_cipher`. The underlying `create_mock_facilities_routes` requires `repairs_enabled=True` and an actual existing `JobEnvelopeCipher`. No new environment activation, provider URL field, key field, actor selector, account or grant is installed. Without the flag the four repair routes do not exist and the navigation link is absent. A configured receiver client is unnecessary for repairs: these actions validate an already-saved fictional receipt and make no new maintenance calls.

| Local route (under `/api/v1/membership-auth/facilities`) | Purpose |
| --- | --- |
| `GET /repairs/workspace` | Private neutral repair form shell; no record is disclosed until a scoped read |
| `GET /incidents/{incident_id}/repair-view` | Current report/work-order/receipt bindings, scoped latest notes and allowed actions |
| `POST /incidents/{incident_id}/repair-submissions` | Exact typed, explicitly confirmed technician command |
| `POST /incidents/{incident_id}/repair-verdicts` | Exact typed, explicitly confirmed separate-supervisor verdict |

Existing durable member identity, organization, location, assignment/version, CSRF, Origin and revocation checks remain authoritative. Responses use private no-store headers; the page uses hashes of its final inline script/styles in CSP, with no third-party resources. Read routes reject query/body injection. Submission size is bounded at the existing parser's 16 KiB maximum and verdicts at 8 KiB. Extra caller identity fields are rejected. Snapshots omit input digests/request keys; responses explicitly identify the actor and organization/report so the client can reject mismatched contexts.

Before writing, the page requires a fresh scoped read and explicit confirmation. Pending commands retain the same request ID and content after an unknown response; there is no automatic write retry. A saved read recovers a committed response and disables further submissions for a pending/verified record. Known validation failures permit correction after another read. Record selection, access failure, refresh and page departure clear cached notes/verdicts and confirmation state. Server-side session expiry/revocation is checked again on every operation; client flags never grant authority. The repair view supports only the current report version and requires its authenticated receipt.

## Results

- **58 focused unit checks passed**: explicit composition/cipher gates, route registration and default absence, private/CSP policies, typed transport, action projection, existing repair contracts and lifecycle behavior.
- **105 disposable database/browser checks passed**, zero skips/failures, including all **23 named browser journeys**, ten new repair HTTP cases, 16 existing repair repository cases and related receipt/delivery/outbox checks. The new HTTP journey exercised submission → supervisor rejection → new technician submission → separate verification. Access/CSRF/Origin/body/query/binding denials and committed-response replay were checked. Repair operations did not add receiver calls.
- A separate **populated-rollback regression passed** after correcting the old exact expected migration revision from `0020` to `0021`. Destructive rollback refusal, preservation and exact retained revision are still asserted. Both this fixture and the 105-case fixture passed empty Facilities downgrade/re-upgrade; owned databases/servers were stopped and existing stores/services preserved.
- Full default backend: **3814 passed, 717 skipped, 4 existing expected failures, 10 warnings; 80.47% line coverage**. Explicit skips and the known Redis/PostgreSQL fencing/recovery expected failures are not passes.
- Whole backend type checks passed for 415 modules with CI dependency versions. Repository Ruff/check/format (1010 files), JavaScript syntax and the exact whitelist's unchanged redacted credential scan passed. Workflow YAML parsed; its exact 23-name/no-skip assertion passed against the actual browser subset. Actionlint remains a GitHub check.

The first unit/targeted rehearsal exposed a configured submission-body limit larger than the existing parser allows. It is now 16384; the parser and its checks were retained. The first browser wait also tested a returned DOM object rather than an explicit boolean; the corrected presence wait passed. The corrected targeted rehearsal passed all 11 cases before the final 105-case run (which additionally injected the lost response in the browser). Results above describe final runs.

The prior head's [CI run](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49999558945) failed both database-integration jobs solely on the old rollback-head assertion (700 passes and one existing expected failure per job). The exact expected revision is corrected and the isolated populated rollback passed locally. Parent [Dependency Review](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49999558965) passed. New-head GitHub results must be checked independently; this is not a claim that they already passed.

## Reproduce

Use an explicitly configured fictional member environment with migration `0021`, the existing receipt cipher and `facilities_repairs_enabled=True`. In the saved-report workspace choose **Fictional repair workspace**. Enter the report reference and read it. As the assigned worker, enter fictional notes/evidence narrative, confirm and save. Read again to inspect the persisted submission. Sign in as a distinct explicitly authorized supervisor, read that same report and reject or verify its exact submission with a reason and confirmation. Rejection permits a new numbered worker submission. Verification leaves the source incident open. No files are uploaded.

From repository root with development dependencies:

```powershell
python -m pytest tests/unit/test_facilities_repair_http.py tests/unit/test_facilities_http_composition.py tests/unit/test_facilities_repairs.py tests/unit/test_facilities_repair_contracts.py -q
node --check apps/api/app/facilities_assets/repairs.js
python -m ruff check .
python -m ruff format --check .
python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term
```

For connected checks use a **new disposable** local PostgreSQL/pgvector database with `ENVIRONMENT=test`, `DATABASE_URL` selecting only it, existing migrations and fictional seeds. Set `RUN_INTEGRATION_TESTS=1`, `RUN_RECIPIENT_DB_BROWSER_TESTS=1`, `RECIPIENT_BROWSER_DISPOSABLE_DB=1`, existing Chromium in `RECIPIENT_BROWSER_EXECUTABLE` and an owned `RECIPIENT_BROWSER_OUTPUT`. The local browser guard requires database name `dpd_recipient_browser`; the existing CI fixture is accepted separately. Never reset/migrate a primary user store.

```powershell
python -m pytest tests/browser tests/integration/test_facilities_repair_http.py tests/integration/test_facilities_repairs.py tests/integration/test_facilities_reference_action.py tests/integration/test_facilities_reference_tracking.py tests/integration/test_facilities_reference_delivery.py tests/integration/test_facilities_reference_intents.py tests/integration/test_postgres_job_outbox_store.py -q
python -m pytest tests/integration/test_facilities_intake.py::test_populated_facilities_migration_refuses_destructive_rollback -q
```

The browser test replaces one successful API response with a synthetic 503 after the real commit, and substitutes one wrong-actor read response. These are explicitly injected test controls, not evidence of a physical network outage. The underlying records and saved read are genuine local fixture data. Separate sessions are exchanged within the owned browser fixture; this is not external identity-provider acceptance. Neither browser nor API tests claim real-device, assistive-technology or external maintenance acceptance.

## Screenshots

![Assigned technician form](assets/facilities-repair-forms-2026-12-17/repair-technician-desktop.png)

![Separate supervisor review](assets/facilities-repair-forms-2026-12-17/repair-supervisor-desktop.png)

![Arabic mobile verified notes, incident still open](assets/facilities-repair-forms-2026-12-17/repair-verified-arabic-mobile.png)

## Remaining work

Private file/photo uploads, a discoverable assigned-job queue, assignment changes, closure/reopening, historical-version investigation, operational authority, notifications/webhooks, retention/read auditing and provider/domain acceptance remain pending. The existing conservative approval-expiry rule still blocks new repair writes after expiry. A fictional supervisor verdict is not proof of physical repair. Facilities remains incomplete and the saved operator-authentication checkpoint stays paused. No real dispatch, customer message, primary account/data reset, paid provisioning, merge or deployment occurred.

[Machine-readable results](facilities-repair-forms-local-2026-12-17.json) · [Source hashes](facilities-repair-forms-source-manifest-2026-12-17.json).
