# Supervisor repair review list — local verification

17 December 2026. Base revision `83bec45a11db88870cac398934118a50afca0419`; [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Connected behavior

F29 adds **Fictional repairs awaiting your review** to the existing private local repair workspace. Authorized supervisors can discover a pending submission and open its current record without copying report references. The direct-open action rechecks the saved report and moves keyboard focus to its heading. The separate existing verdict form still requires a reason and unchecked-by-default confirmation. Nothing is approved by the list itself.

`GET /api/v1/membership-auth/facilities/repairs/pending-reviews` is a GET-only, private no-store endpoint under the existing explicit repair/cipher opt-in. No new default route activation, role, grant, key, migration or provider is introduced. Durable member-session authority and organization isolation are rechecked for every page. SQL selects only the current report/work-order version, latest submitted repair and locations covered by the actor's active explicit review grants. The worker and submitter cannot review their own assignment. Every candidate then reuses the authenticated fictional receipt and current repair-view checks. Expired approvals, revoked assignee scope, revoked review permission, inactive locations, outdated versions and already-decided notes are excluded.

The response exposes only organization context, report/work-order/submission IDs, version, sequence and continuation cursor. It contains no private note, evidence narrative, supervisor reason, receipt ID, worker contact detail or report description. A pending job's details are read separately through the existing authorized record endpoint. The list never creates a verdict, closes an incident or dispatches work.

Both technician and supervisor lists load after access refresh. Loading, empty, unavailable and next-page states are explicit. Buttons are disabled during requests. The client validates actor/organization, bounded items, identifiers, versions, sequence, duplicate IDs and cursor progression before rendering text. A response for another actor or organization clears **both lists and open private notes/verdicts**, disables actions and requires a new access refresh. Record selection asks before replacing pending commands or unsaved text, including an evidence-only draft. These checks supplement server authority and never grant permission.

Paging is bounded to 1–10 candidates (default 10), ordered by submission UUID. Only latest submissions currently ready for a separate verdict are returned; a page can be empty but still have a continuation if candidates became ineligible. Refresh restarts discovery. This is a current read per page, not a historical snapshot, chronological/SLA queue or emergency escalation path. Manually opening a permitted reference remains available to inspect records that are no longer eligible for a new verdict.

## Observed validation

- **83 focused unit checks passed**, covering bounded queries, latest/current-view projection, minimal private actor-bound transport and existing repair/directory/composition contracts. The unit store received no business-record writes from the review list.
- **154 disposable database/browser checks passed**, zero skips/failures, including all **23 named browser journeys**. New review cases verified minimal scope, worker/other-organization exclusion, revoked review/work grants, inactive locations, expired assignment, changed report versions, rejected/verified removal, two-record pagination and query/body rejection. Two genuine synthetic submissions paged once each; recording a separate verdict removed the decided item.
- Real Chromium/TLS/PostgreSQL verified supervisor-list discovery of submission 1 and the later resubmission 2, direct open and heading focus. The original technician → rejection → resubmission → independent verification journey still passed. A deliberately substituted wrong-actor review-list response cleared both cached lists and private notes, then access refresh recovered. Native field order and Arabic RTL at 320px without horizontal overflow passed. Desktop and Arabic mobile screenshots were visually inspected. [Browser trace](assets/facilities-repair-review-list-2026-12-17/repair-browser-report.json).
- Default backend: **3830 passed, 744 skipped, 4 existing expected failures, 10 warnings; 80.67% line coverage**. Explicitly skipped provider/database/browser checks and known Redis/PostgreSQL recovery/fencing expected failures are not passes.
- Whole backend mypy passed for 415 source modules with CI dependency versions. Repository Ruff/check/format, JavaScript syntax and exact-whitelist redacted credential scan passed, without new exceptions. The unchanged workflow's exact 23-name/no-skip assertion passed against the actual browser subset. No new Next.js build is claimed: this increment uses the API-served connected workspace and preserves the public website/global palette.
- Existing empty Facilities downgrade/re-upgrade passed in the owned fixture. Owned databases/browser servers were stopped; existing stores/services/accounts were preserved. No new migration was needed.

## Reproduce

Use the [existing explicit local member/repair configuration](facilities-repair-forms-local-2026-12-17.md), current source/assignment approval and authenticated fictional receipt. A technician submits fictional repair notes. Sign in as a distinct supervisor with explicit review permission for that location, then refresh access in **Fictional repair workspace**. Open the pending submission from the review list. Check its current record and use the separate verdict form. Refresh the list after a verdict: the decided submission disappears. A rejected record can be resubmitted by its assigned technician; the new current submission appears for independent review. The source incident remains open.

```powershell
python -m pytest tests/unit/test_facilities_assigned_repairs.py tests/unit/test_facilities_repair_http.py tests/unit/test_facilities_http_composition.py tests/unit/test_facilities_repairs.py tests/unit/test_facilities_repair_contracts.py tests/unit/test_facilities_directory_contracts.py -q
node --check apps/api/app/facilities_assets/repairs.js
python -m ruff check .
python -m ruff format --check .
python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term
```

For connected reproduction use a **new disposable** local PostgreSQL/pgvector store, existing migrations and fictional seeds. Set `ENVIRONMENT=test`, `DATABASE_URL` for that fixture, `RUN_INTEGRATION_TESTS=1`, `RUN_RECIPIENT_DB_BROWSER_TESTS=1`, `RECIPIENT_BROWSER_DISPOSABLE_DB=1`, existing Chromium in `RECIPIENT_BROWSER_EXECUTABLE` and a new owned `RECIPIENT_BROWSER_OUTPUT`. The existing local browser guard requires `dpd_recipient_browser`; CI's fixture is accepted separately. Never reset/migrate a primary user store.

```powershell
python -m pytest tests/browser tests/integration/test_facilities_repair_http.py tests/integration/test_facilities_repairs.py tests/integration/test_facilities_directory.py tests/integration/test_facilities_reference_action.py tests/integration/test_facilities_reference_tracking.py tests/integration/test_facilities_reference_delivery.py tests/integration/test_facilities_reference_intents.py tests/integration/test_postgres_job_outbox_store.py -q
```

The browser substitutes a wrong-actor response and a lost acknowledgement as explicit test controls. Underlying sessions, permissions, receipt validation, notes, verdicts and recovery use actual local fixture storage. These controls are not evidence of an external provider, physical-device acceptance or a real network outage.

## Screenshots

![Pending supervisor review — desktop](assets/facilities-repair-review-list-2026-12-17/repair-review-list-desktop.png)

![Pending supervisor review — Arabic mobile](assets/facilities-repair-review-list-2026-12-17/repair-review-list-arabic-mobile.png)

## Remaining scope

Private file/photo evidence, reassignment/unavailability, closure/reopening, historical investigation, operational approval consumption, urgent escalation/notifications, authenticated webhooks, retention/read auditing and external/domain acceptance remain pending. The conservative current-approval requirement still governs repair writes. A fictional supervisor verdict does not prove a physical repair. Facilities remains incomplete and the saved operator-authentication checkpoint remains paused.

Parent [CI](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/50006126277) and [Dependency Review](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/50006126260) passed. New-head results are separate. No real maintenance dispatch, customer message, account/data reset, paid provisioning, merge or deployment occurred.

[Machine-readable results](facilities-repair-review-list-local-2026-12-17.json) · [Source hashes](facilities-repair-review-list-source-manifest-2026-12-17.json).
