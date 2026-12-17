# Facilities saved receipt tracking — local verification

17 December 2026. Base revision `85af0dd4a5e08fddd4b8267ef6cdafb567ac23fa`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Connected behavior

F23 adds **Saved reference receipt tracking** to the existing session-bound local saved-report workspace. A reviewer selects a saved report and chooses **Read saved reference status**. Its GET-only endpoint projects existing current-version work-order/attempt metadata without creating an intent, calling a receiver, sending an order or changing database records.

States distinguish no prepared draft, no saved attempt, an unresolved claim, an uncertain outcome, a receipt locked pending its server-side key, and an authenticated reference-receiver receipt. The panel shows the source/receipt references, receiver timestamp in Dubai time and whether source approvals/assignee scope are current at that read. Receipt delivery is explicitly separate from repair completion and live dispatch. Authorized review staff may inspect a saved receipt after approval expiry; that status grants no authority to send work. This view covers the **current report version** only; historical-version investigation remains future work.

The endpoint requires the same durable member session and explicit location review grant as existing Facilities reviews. An owner/sales role alone is not a substitute for that policy. IDs, organization and version are checked again by the client. The panel is hidden outside the previewed review scope; server checks remain authoritative. Report selection changes, refreshed access and sign-out clear cached receipt content. Request epochs prevent late responses from restoring it. Rendering uses text content, validates state/date/reference shapes and rejects responses claiming write/operational modes.

The read service reuses saved work orders, assignment-review records and `ToolExecutionLedger`. Receipt decoding is extracted from the existing F22 helper, retaining its authenticated purpose and exact request binding. API responses contain no owner token, ciphertext, action text or request digest. Current-scope validation and private no-store response handling are retained. The view adds no schema, send route, worker or queue release.

## Explicit local composition

The existing mock membership/Facilities opt-ins still control route registration; nothing is mounted by default. `create_mock_facilities_routes` accepts an optional trusted `reference_cipher`; `install_mock_membership_auth` forwards an optional `facilities_reference_cipher` only with Facilities routes enabled. Supply the existing server-held `JobEnvelopeCipher` with the saved ledger/outbox key map to decrypt receipts. Never collect keys in the browser or generate a replacement key for an existing store. Without that cipher, authorized staff can read attempt metadata but completed receipt contents remain locked. No new environment secret, identity provider or production activation was introduced.

## Observed validation

- **114 focused unit checks passed**, two dependency deprecation warnings: read projection/private fields, local composition, GET-only transport shape and the existing reference delivery/receipt contracts.
- **60 disposable database/browser checks passed**, zero skips/failures, two warnings. They include all **21 named browser regressions**, seven new tracking HTTP/database cases, ten existing delivery cases, 15 held-intent cases and seven outbox cases. The tracking reads left measured outbox/ledger/audit row counts and receiver-call lists unchanged. Query/body injection, unsupported POST, missing/revoked session, another organization, unresolved/uncertain state, absent key and expired approval display were checked.
- The new real Chromium/TLS/PostgreSQL case opened the authorized saved-report workspace, read the actual synthetic receipt, verified desktop and Arabic RTL 320px layouts with no horizontal overflow, rejected a wrong-organization response and discarded a delayed response after refresh. No browser runtime exceptions were observed. [Browser report](assets/facilities-reference-tracking-2026-12-17/reference-tracking-browser-report.json).
- CI's browser expectation now requires the added named case alongside the original twenty. The exact assertion passed locally against the actual 21-case browser subset of the combined report. Workflow YAML parsed; full actionlint validation remains a GitHub CI check, not a new local claim.
- Full default backend: **3767 passed, 672 skipped, 4 existing expected failures, 10 warnings; 80.20% line coverage**. Explicit browser/database/model/provider skips are not passes. Four known Redis/PostgreSQL recovery/fencing expected failures remain unresolved.
- Whole backend mypy passed for 410 source modules using existing and isolated CI mypy 2.5.0/SQLAlchemy 2.1.10 tools. Repository Ruff/format passed (994 files); JavaScript syntax and redacted credential scan passed without new exceptions.
- Existing empty Facilities migration downgrade/re-upgrade passed in the owned fixture; no new migration was added. Owned browser server/database were stopped and existing services/stores preserved.

An initial composition assertion needed the new exact GET path; the updated assertion also explicitly rejects POST registration. The first targeted browser rehearsal matched an old status message before refresh finished. The corrected wait passed an 18-case targeted rerun, followed by the full 60-case run above. No application access or dispatch guard was relaxed.

The publication scanner initially mistook a long dotted test expression adjacent to a token argument for a credential. No credential value was present. Extracting the organization ID to a local variable preserves the same revocation call; all seven tracking HTTP/database cases were rerun and passed afterward. The unchanged scanner rules then reported no leaks. No exception or suppression was added.

## Reproduce

In an explicitly configured local member Facilities workspace, open a saved report within your review scope, then **Read saved reference status**. The screen does not start a delivery. An existing F22 reference receipt is needed to see receipt contents; otherwise the no-attempt/unresolved/key-required state is shown. A draft/review alone is not a delivered order. Switching reports or refreshing access must clear displayed receipt content. Repeat in Arabic at 320px width.

From repository root with development dependencies:

```powershell
python -m pytest tests/unit/test_facilities_reference_tracking.py tests/unit/test_facilities_http_composition.py tests/unit/test_reference_delivery_driver.py tests/unit/test_reference_delivery_bindings.py tests/unit/test_maintenance_reference.py tests/unit/test_maintenance_reference_boundaries.py tests/unit/test_facilities_reference_intent_contracts.py -q
node --check apps/api/app/facilities_assets/workspace.js
python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m ruff check .
python -m ruff format --check .
python -m pytest --cov --cov-report=term
```

For database/browser reproduction, use a **new disposable loopback PostgreSQL/pgvector database** with `ENVIRONMENT=test` and `DATABASE_URL` selecting that fixture. Apply existing migrations and the fictional demo seed there only; never reset/migrate a primary user store. Set `RUN_INTEGRATION_TESTS=1`, `RUN_RECIPIENT_DB_BROWSER_TESTS=1`, `RECIPIENT_BROWSER_DISPOSABLE_DB=1`, `RECIPIENT_BROWSER_EXECUTABLE` to an existing Chromium executable and `RECIPIENT_BROWSER_OUTPUT` to a new owned evidence directory. The browser guard requires a disposable database named `dpd_recipient_browser` locally; GitHub's existing `dubai_ai` fixture is accepted only in CI.

```powershell
python -m pytest tests/browser tests/integration/test_facilities_reference_tracking.py tests/integration/test_facilities_reference_delivery.py tests/integration/test_facilities_reference_intents.py tests/integration/test_postgres_job_outbox_store.py -q
```

Fixtures prepare synthetic sessions, reports, reviews and reference receipts, then clean their records. The tracking browser test deliberately substitutes wrong-org/delayed read responses for negative checks; these are test-only controls. Its underlying stored receipt is real local fixture data. No live maintenance system, customer data or outbound message is used.

## Screenshots

![Saved reference receipt — desktop](assets/facilities-reference-tracking-2026-12-17/reference-receipt-desktop.png)

![Saved reference receipt — Arabic mobile](assets/facilities-reference-tracking-2026-12-17/reference-receipt-arabic-mobile.png)

## Limits and next step

This connects a read-only receipt panel in the saved-report workspace, not a send/retry console or the simulated Next.js preview data. Next.js/public website source and global colours are unchanged, so no new Next.js build/tests are claimed. F22's before-I/O/after-I/O authorization limits still apply to its separate reference sender. Historical-version tracking, operator investigation/review actions, controlled local reference delivery controls, operational approval consumption, status webhooks and technician repair/verification remain pending. Provider/domain acceptance is separate.

Parent [CI](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49989048404) and [Dependency Review](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49989048418) passed. New-head checks must independently run. Facilities remains incomplete; the saved operator checkpoint remains paused. No real dispatch, paid provisioning, primary account/data reset, merge or deployment occurred.

[Machine-readable results](facilities-reference-tracking-local-2026-12-17.json) · [Source hashes](facilities-reference-tracking-source-manifest-2026-12-17.json).
