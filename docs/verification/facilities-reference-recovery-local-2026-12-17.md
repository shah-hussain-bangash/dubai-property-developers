# Facilities reference delivery recovery — local verification

17 December 2026. Tested application revision `581733aa9ca11ab1fa567bed83f4325be6d6bba4`; [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87). This increment changes tests and evidence only. No application blocker was observed, so application logic, workflow, UI and colours remain unchanged.

## Automated checks

**56 passed, zero failures/skips, two existing dependency deprecation warnings in 45.30 seconds.** Seventeen API-action cases (five new), ten durable-delivery cases, seven tracking cases, 15 held-intent cases and seven outbox cases ran against a newly created disposable local PostgreSQL/pgvector database. The existing empty Facilities migration downgrade/re-upgrade passed. The owned container was removed; existing services and databases were preserved.

The five new cases in `tests/integration/test_facilities_reference_action.py` verify:

| Test | What it verifies |
| --- | --- |
| `test_overlapping_http_commands_read_while_first_delivery_is_in_flight` | Pauses the first authorized delivery before receiver I/O. An overlapping API request only reads and records uncertainty. Releasing the first request yields one receiver POST and one receipt; two later API replays cause no receiver I/O. Ledger/audit states and held queue are checked. |
| `test_http_interruption_after_receiver_acceptance_recovers_by_read_only[route_deadline]` | The genuine receiver accepts, then a test pause lets the unchanged five-second API deadline return a private 503 before receipt persistence. New API/client objects recover by GET and preserve the exact receiver receipt. |
| `test_http_interruption_after_receiver_acceptance_recovers_by_read_only[request_cancelled]` | Cancelling the in-process request task after receiver acceptance leaves the durable claim unresolved. Newly composed API/client objects read the saved receiver receipt; they never POST again. |
| `test_http_revocation_during_delivery_denies_receipt_commit_and_replay[session]` | Session revocation after receiver acceptance denies receipt persistence and subsequent API calls. No stored receipt or extra receiver I/O is permitted. |
| `test_http_revocation_during_delivery_denies_receipt_commit_and_replay[work_grant]` | Removing the proposed worker's work grant during I/O invalidates current authority. The claim stays unresolved; replay cannot reconcile or submit with obsolete authority. |

Each case checks exactly one durable attempt, held outbox status, zero publication attempts and exact reference-attempt audit outcomes. Confirmed cases require an encrypted saved result; unresolved cases require none. Timeout/cancellation observe GET → POST → GET, only one receiver write; overlapping commands observe GET → GET → POST, one write. After revocation the existing receiver receipt remains real fictional fixture data: acceptance cannot be undone retroactively. No receipt completion is falsely recorded in the sender.

The new cases exercise real PostgreSQL, durable member sessions, CSRF/origin checks and ASGI API/receiver transports with controlled pauses around the actual reference client's delivery method. This is not a new browser/TCP-disconnection test, physical device result, external provider test or process-restart claim. API composition and clients are recreated **within the same process**. The existing included delivery suite separately covers real numeric-loopback HTTP.

Changed-test Ruff checks and formatting passed. The exact publication whitelist passed the existing redacted credential scanner without new rules or exceptions. No new full default backend, frontend build or browser run was needed for test/documentation-only changes. The earlier F24 **3,773 backend passes, 685 skips, four expected failures, 80.22% coverage and 73 database/browser passes including 22 browser cases** are historical results at the application revision above, not additional results in this run.

## Reproduction

Use a **new disposable** local PostgreSQL/pgvector database with `ENVIRONMENT=test`, `DATABASE_URL` pointing only at it and `RUN_INTEGRATION_TESTS=1`. Apply existing migrations and fictional seeds there only. Keep all primary/user stores unchanged.

```powershell
python -m pytest tests/integration/test_facilities_reference_action.py tests/integration/test_facilities_reference_delivery.py tests/integration/test_facilities_reference_tracking.py tests/integration/test_facilities_reference_intents.py tests/integration/test_postgres_job_outbox_store.py -q --junitxml=reference-recovery-results.xml
python -m ruff check tests/integration/test_facilities_reference_action.py
python -m ruff format --check tests/integration/test_facilities_reference_action.py
```

The test fixtures create synthetic identities, approvals and receipts and clean their own records. The timeout case intentionally waits for the existing five-second API deadline. Cancellation is an asyncio task cancellation; the ASGI transport does not establish actual browser disconnect semantics. No force-reset, resend permission or queue-release switch is added. For the unchanged screen and explicit local composition steps, see [F24 connected action evidence and screenshots](facilities-reference-action-local-2026-12-17.md).

## Manual and pending acceptance

No new manual UI check or screenshot was produced for this test-only increment. Physical devices, real TCP disconnects, process crashes, production workload, external maintenance providers and domain acceptance remain unverified by these new tests. Historical screenshot evidence stays tied to its original application revision.

Operational approval consumption, historical-version investigation, status webhooks, technician repair evidence/verification/closure and provider acceptance remain future work. Facilities is incomplete; the saved operator checkpoint remains paused. No real dispatch, customer message, account reset, paid provisioning, merge or deployment occurred.

Parent [Dependency Review](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49995881930) passed; parent [CI](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49995881263) was still running when this record was prepared. New-head checks are separate.

[Machine-readable results and case durations](facilities-reference-recovery-local-2026-12-17.json) · [Source hashes](facilities-reference-recovery-source-manifest-2026-12-17.json).
