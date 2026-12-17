# Facilities fictional reference action — local verification

17 December 2026. Base revision `221c2d30b63f00d3585f08946d5af87433bc7526`; [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Connected behavior

F24 connects an explicitly confirmed fictional reference action to the saved-report workspace. A reviewer must load the current saved draft and assignment review, read saved reference status, and check the initially unchecked fictional-reference confirmation. Only trusted server configuration can enable the action. A first attempt reads the numeric-loopback receiver before its one permitted submission; existing unresolved/uncertain attempts reconcile by reading only. Cached receipts replay without another receiver write. The checkbox resets after response; received state hides the action. Late or wrong organization/report/version responses are rejected. Existing access, CSRF, origin, draft proof and current scope checks remain authoritative. Capability-card copy now describes this local scope; colours are unchanged.

The optional `reference_receivers` mapping on `create_mock_facilities_routes` binds organization UUIDs to existing `ReferenceMaintenanceClient` instances. `install_mock_membership_auth` forwards `facilities_reference_receivers` only with Facilities routes explicitly enabled. Configured clients require the existing server-held `JobEnvelopeCipher`. Configuration is snapshotted and checked for organization mismatch. The caller owns shared clients and must close them at shutdown. No browser URL/key input, environment activation, live maintenance provider or new migration is introduced. Without a configured map the POST route does not exist and saved tracking remains read-only.

The POST `/facilities/incidents/{incident_id}/reference-delivery` accepts only the current `PrepareReferenceIntent` command: work-order and assignment-review IDs, version, draft proof and true strict-boolean fictional-reference confirmation. The response contains a safe current-version tracking projection, never owner tokens, ciphertext, request digests or action text. It reuses F22's durable one-shot ledger and encrypted receipt. Held outbox records stay held; no operational approval is consumed and no real maintenance job is dispatched.

## Observed checks

- 120 focused unit checks passed, including six new configuration/route-boundary tests.
- 73 disposable database/browser checks passed, zero skips or failures: all 22 named browser cases, 12 action cases, seven tracking cases, ten reference-delivery cases, 15 held-intent cases and seven outbox cases. Includes denied CSRF/origin/session/scope/proof/review/version/extra-provider inputs, single-write replay, existing-attempt read-only reconciliation and receipt replay after an acknowledgement failure following commit.
- Actual Chromium, TLS API, PostgreSQL and a numeric-loopback HTTP fictional receiver verified unchecked confirmation, one explicit submission, receipt persistence, hidden completed action, read refresh, and Arabic RTL at 320px without horizontal overflow. Receiver observed GET then POST only. [Browser report](assets/facilities-reference-action-2026-12-17/reference-action-browser-report.json).
- Default backend: 3773 passed, 685 skipped, four existing expected failures, 10 warnings; **80.22% line coverage**. Skips and known Redis/PostgreSQL recovery/fencing failures remain separate from passes.
- Six frontend files / 37 checks, whole frontend TypeScript and scoped ESLint passed. No new Next.js production build is claimed for capability-card copy only.
- Repository Ruff/check/format passed (996 files), backend mypy passed for 410 modules with CI dependency versions, and JavaScript syntax passed. Workflow YAML parsed and its exact new 22-case assertion passed against the actual browser subset. Actionlint remains a GitHub check. Existing empty migration downgrade/re-upgrade passed; owned services/database were stopped and existing stores preserved.

## Reproduce

Use only an explicitly configured local fictional Facilities environment. Supply organization-bound numeric-loopback clients and the existing encryption key through trusted server composition; never enter keys or receiver URLs in the form. As authorized review staff, select a saved report, load its current saved draft and assignment review, then **Read saved reference status**. Confirm the fictional-reference checkbox and choose **Submit fictional reference once**. Verify the saved receipt and read-refresh without another send. Existing unresolved attempts offer reconciliation only. Repeat in Arabic at 320px.

```powershell
python -m pytest tests/unit/test_facilities_reference_action.py tests/unit/test_facilities_reference_tracking.py tests/unit/test_facilities_http_composition.py tests/unit/test_reference_delivery_driver.py tests/unit/test_reference_delivery_bindings.py tests/unit/test_maintenance_reference.py tests/unit/test_maintenance_reference_boundaries.py tests/unit/test_facilities_reference_intent_contracts.py -q
node --check apps/api/app/facilities_assets/workspace.js
python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m ruff check .
python -m ruff format --check .
python -m pytest --cov --cov-report=term
```

For database/browser checks use a new disposable loopback PostgreSQL/pgvector store, `ENVIRONMENT=test`, and a `DATABASE_URL` selecting only that fixture. Apply existing migrations and fictional seeds there. Set `RUN_INTEGRATION_TESTS=1`, `RUN_RECIPIENT_DB_BROWSER_TESTS=1`, `RECIPIENT_BROWSER_DISPOSABLE_DB=1`, `RECIPIENT_BROWSER_EXECUTABLE` to existing Chromium and `RECIPIENT_BROWSER_OUTPUT` to an owned evidence directory. The local guard requires database name `dpd_recipient_browser`; CI's existing `dubai_ai` fixture is accepted only in CI. Never reset or migrate a primary store.

```powershell
python -m pytest tests/browser tests/integration/test_facilities_reference_action.py tests/integration/test_facilities_reference_tracking.py tests/integration/test_facilities_reference_delivery.py tests/integration/test_facilities_reference_intents.py tests/integration/test_postgres_job_outbox_store.py -q
```

## Screenshots

![Explicit fictional-reference confirmation](assets/facilities-reference-action-2026-12-17/reference-action-confirmation.png)

![Saved receipt](assets/facilities-reference-action-2026-12-17/reference-action-receipt.png)

![Arabic mobile receipt](assets/facilities-reference-action-2026-12-17/reference-action-arabic-mobile.png)

The exact publication whitelist passed the existing redacted credential scan without new exceptions.

## Remaining boundaries

This is a fictional local-reference workflow, not operational dispatch. Revocation during in-flight receiver I/O cannot retract acceptance; the fresh persistence check denies saving and leaves an unresolved claim. The existing five-second route deadline can leave an unknown outcome. There is no automatic resend or force reset: read saved status and reconcile an existing attempt. Current report version only; historical investigation, operational approval consumption, delivery webhooks, technician repair evidence/verification/closure and external provider/domain acceptance remain pending. Facilities remains incomplete and the operator-authentication checkpoint remains paused.

Parent [CI](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49993092848) and [Dependency Review](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49993092775) passed. New-head checks are separate. No real dispatch, paid provisioning, primary account/data reset, merge or deployment occurred.

[Machine-readable results](facilities-reference-action-local-2026-12-17.json) · [Source hashes](facilities-reference-action-source-manifest-2026-12-17.json).
