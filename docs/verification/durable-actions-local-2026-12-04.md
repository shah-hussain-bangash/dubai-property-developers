# Durable approvals and outcomes — local verification

Verified on **4 December 2026**, Asia/Dubai. Parent revision
`8a4576f7eb9f289867511e4d9f28b766fabe478c`, plus this change in PR #87.
This completes the optional **mock action persistence** milestone, not the entire
SaaS release. No deployment, merge, live CRM write or customer message occurred.

## What changed

Completed and tested the previously unfinished encrypted SQLite approval/outcome
store. It is opt-in with `ACTION_STORE_PATH` and a private base64-encoded random
32-byte `ACTION_STORE_ENCRYPTION_KEY`; default operation remains process-local.
Enabling it with non-mock integration mode is rejected.

Approval payloads, decisions and execution results use authenticated encryption.
New requests stay pending until an authorized human decision. Durable execution
claims serialize attempts across independent database connections. Completed
actions replay their saved result; unresolved or cancelled attempts cannot be
automatically reclaimed or retried. Such records remain `in_progress` or
`needs_review`; there is no automatic dispatch or reconciliation endpoint.

The approval API provides tenant-scoped recent status, details and explicit
execution/replay. Summaries omit payload previews and successful responses are
private/no-store. Existing RBAC remains required before execution and replay.

Docker Compose has a separate `COMPOSE_ACTION_STORE_PATH` opt-in, so the ordinary
local `.data/...` setting does not silently select an unmounted container path.
For Compose, set it to `/app/agent-actions/actions.sqlite3` and supply the private
encryption key. API and worker images provide the private persistent directory;
their shared named volume is `agent-action-data`.

## Automated results and exact scope

- **45 final focused tests passed** across `tests/unit/test_durable_actions.py`
  and `tests/unit/test_durable_action_routes.py`.
- The complete local backend run passed **2,780 tests**, with **156 skips**,
  **four existing xfails**, **662 passing subtests**, and **six warnings** in
  206.62 seconds. Coverage was **84.25%**; `sqlite_actions.py` line coverage was
  **95.26%**. This full run collected the first 43 new checks; the backup and
  separate-process rehearsal checks were added afterward and passed in the final
  45-test focused run. Do not describe the full run as collecting all 45.
- Ruff checks and repository formatting passed; mypy passed for all 346 backend
  source files. The smoke helper also passed its focused type check.
- The existing enquiry/brief dashboard suites passed **36 tests in two files**.
  This was an automated regression run, not a new manual hosted journey.
- Compose configuration parsed successfully. Both disposable images built
  successfully: API Python 3.15 and worker Python 3.12.
- A network-disabled API container wrote the encrypted approval and outcome;
  a replacement worker container read the same private volume and replayed the
  outcome with **zero new tool calls**. Unfinished claims remained blocked,
  another tenant's listing was empty, and Linux permissions were checked
  (directory `0700`, database `0600`). The test volume was removed afterward.
- The same container check is now in CI under **Verify encrypted approvals across
  API and worker containers**. Local evidence does not claim a new CI result.

The final focused run retains the existing Starlette/httpx deprecation warning.
The full run's four expected failures concern the existing Redis/PostgreSQL
ownership handoff/fencing gap; this SQLite path does not resolve them. Integration
prerequisite skips and the Windows-only permission skip are not passing tests.

## Reproduction

From the repository root, with the development dependencies installed:

```text
python -m pytest tests/unit/test_durable_actions.py tests/unit/test_durable_action_routes.py -q
python -m pytest tests/unit/test_durable_action_routes.py::test_separate_process_api_restart_and_backup_rehearsal -q
python -m pytest --cov --cov-report=xml --junitxml=backend-results.xml -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m mypy scripts/maintenance/check_durable_actions.py
```

From `apps/dashboard`:

```text
npm test -- src/__tests__/ConnectedEnquiries.test.ts src/__tests__/ConnectedEnquiryViews.test.tsx
```

The separate-process test uses three fresh Python processes and FastAPI's local
TestClient: decide/execute, reopen/replay, then restore/replay from a SQLite backup.
The encryption key is sent to child processes through stdin and checked absent
from captured output. It uses disposable databases and a fictional tool that has
no provider client or network request.

For the cross-version container check, use the new CI step in
`.github/workflows/ci.yml` and `scripts/maintenance/check_durable_actions.py`.
That step generates an ephemeral key, passes it through the environment, mounts
one disposable volume and runs `write` in the API image and `read` in the worker
image with `--network none`. Never substitute a real customer database or key.

## Backup and release limitations

The backup tests use SQLite's backup API, then open the copied database using the
same private key. Preserve that key through an independent secret-management
process; without it, encrypted records cannot be restored. Losing the database
loses duplicate-execution history even if the key survives. Limits of 200
approval and 200 execution records per tenant refuse further work rather than
silently deleting history. Retention and key rotation remain future work.

The encrypted content does not conceal all database metadata: record identifiers,
tenant/action keys, sequence numbers and statuses are indexed in plaintext.
Backups and files still need private access controls. This is a single-host
SQLite option with no distributed live-provider exactly-once guarantee. Mock
provider records themselves are not made durable by saving an outcome.

The previous staging endpoint `https://dubai-property-test.duckdns.org/health`
timed out during a read-only check (8-second connection limit). No hosted revision
was confirmed. Only the local Windows device was listed by the connected device
service. Hosted enquiry/account/knowledge acceptance still needs a reachable
staging release and synthetic administrator/operator accounts. Provider sandbox
access, production identity integration and complete-system recovery/monitoring
remain separate production release conditions in the roadmap. The user selected
portfolio/demo scope; paid subscriptions are outside its required scope. Fresh
portal HTTP restart/restore evidence is recorded separately in
[the 4 December demo journey](portfolio-demo-journey-local-2026-12-04.md).

The existing unrelated local dataset changes and release-handoff draft were
preserved and excluded from this milestone's published files.
