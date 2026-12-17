# Phase 6: durable follow-up preparation — local verification

Date: 30 November 2026 (Dubai).
Parent revision: `34c6812227f12bd84853b44f55b7329e0da47324`.
Scope: new feature in PR #87; disposable local records, mock providers and component tests. No hosted/browser acceptance, CRM writes, outbound messages, merge or deployment.

## Implemented behavior

The Workflows page now has saved follow-up schedules: create, list, inspect, manually prepare due drafts, cancel, and confirm removal. UI times are explicitly Dubai; new API timestamps require an offset and normalize to UTC. Existing legacy task input semantics remain unchanged. Metadata lists omit contact payloads/draft text; authorized detail reads include them. A verified save clears the form; uncertain acknowledgements retain drafts and offer read recovery. A bounded UI wait releases stalled operations, ignores late results and cancels on unmount.

`FOLLOWUP_TASK_PATH` selects a separate SQLite task store. API/worker Compose services share a new private volume; both non-root images create the directory with mode 0700. The optional periodic worker loop is disabled by default. Enabling `FOLLOWUP_SCHEDULER_ENABLED` requires both task storage and supplied-agent knowledge; the worker must be running. The default interval is a 60-second pause between passes (5–3,600 configurable), not a wall-clock delivery guarantee. Each pass handles up to 25 due claims. There is a 200-record limit per organization, including completed/cancelled records; removal frees capacity. No silent eviction or automatic enrolment is added.

Authenticated `/api/v1/followups` endpoints list/create, read/remove by ID, cancel and prepare due tasks. Reads require `workflows:read`; mutation/preparation requires `workflows:execute`. Organization and creator come from authentication; task IDs/state/attempts are assigned on the server. Extra ownership, dispatch or forged-state fields are rejected. New dates and recorded consent/reply booleans are strict. Responses are private/no-store and explicitly report `sent:false`.

The scheduler claims one task at a time using SQLite transactions and a 120-second lease/token. Concurrent workers cannot claim the same task. Expired claims are recoverable up to three preparation attempts, then need staff review. Completion must match the current unexpired token; cancellation/deletion or a replacement claim fences late results. Actor/time and preparation count are retained. A worker crash may cause a preparation retry; outbound-attempt counts are not incremented because nothing is sent.

Both manual and periodic preparation invoke Follow-Up with `dispatch=False`, against that agent's own current customer-approved sources. Existing due/status, recorded reply/WhatsApp opt-in, source evidence and WhatsApp-window rules apply. Ineligible tasks or missing evidence require staff review. The separate legacy `followup.scan` workflow and approval-gated dispatch are unchanged; this scheduler never calls them or requests a send approval.

## Limits before business delivery

This is durable draft preparation, not a durable approved-send pipeline. Lead references/contacts are entered manually, without portal-brief ownership linkage or automatic enrolment. Consent/reply flags are recorded task inputs, not provider/contact-wide synchronized state. Prepared drafts can become outdated after source changes. Approved delivery needs fresh eligibility/ownership checks and durable approval/outcome handling in a separate increment. Cancellation clears the stored result; removal deletes the record. Backups/downloads require independent private retention handling. The new private task database must be backed up separately from knowledge/portal/memory data.

## Reproduction

From the repository root with backend dependencies installed:

```powershell
python -m pytest tests/security/test_durable_followup_tasks.py tests/security/test_followup_schedule_timezones.py tests/agents/test_followup_assigned_sources.py tests/unit/test_worker_handlers.py tests/unit/test_reliable_worker.py -q -p no:cacheprovider
```

From `apps/dashboard`:

```powershell
npm.cmd test -- src/__tests__/FollowUpTasksPanel.test.tsx
```

To use a disposable local environment, configure absolute private `FOLLOWUP_TASK_PATH` and `AGENT_KNOWLEDGE_PATH`, keep mock integrations, and supply a fictional approved Follow-Up source. Open Workflows, save a fictional due task and choose Prepare due follow-up drafts. Refresh/view the cited draft, then cancel or remove it. For periodic preparation, explicitly enable the flag and run the existing Redis worker. The API manual pass does not require a running worker.

The companion JSON records a real local email/WhatsApp lifecycle with a one-hour-old fictional inbound message and explicit WhatsApp opt-in. Due tasks prepare exact cited drafts; future, cancelled and another organization's tasks remain untouched. No email, WhatsApp message or approval is created. Prepared results survive runtime restart; cancellation clears a result, and removal survives another restart. Component tests independently mock network responses; no browser-to-API journey is claimed.

## Results

- Focused backend/worker compatibility: 84 passed, including 32 new task/scheduler cases.
- New dashboard cases: 24 passed, covering Dubai time, WhatsApp inputs, draft-only responses, acknowledgement/read recovery, cancel/remove and timeout/unmount behavior.
- Full backend: 2,737 passed, 156 skipped, four existing expected failures and 662 passing subtests; coverage 83.89%, above 80%. New task-store/scheduler modules have 100% line coverage. Six warnings include deprecations and the same three ResourceWarnings reported in existing source-history tests.
- Full dashboard: 1,255 passed in 117 files.
- Ruff/formatting, focused mypy, dashboard type checking and lint: passed; lint retains 27 existing warnings and no errors.
- Production compilation: exit 0, retaining the existing Windows standalone-symlink EPERM warning; the local standalone folder is not treated as a deployment artifact.
- Local Compose/workflow YAML, shared-volume wiring and both replacement-container command Python bodies validated. CI now builds both images and writes a task with the API image, then reads it with a non-root worker image sharing the private volume. Local Docker execution is not claimed.

Hosted acceptance remains dependent on AWS access recovery and a selected release revision. Deployment and enabling any scheduler remain separate operational actions.
