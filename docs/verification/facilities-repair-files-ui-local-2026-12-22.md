# Private repair text upload and viewer - local verification

22 December 2026. Base revision 2b97f5ec32cc5b0150fd30245eeaa3fb682061f5; [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Connected local behavior

F32 adds a Private text attachments panel to the API-served fictional repair workspace under the existing separate repair_evidence_enabled=True route-factory opt-in. It is absent by default. No new global startup switch, account, permission, provider, migration or real maintenance action is introduced. The public website and shared colour palette are unchanged.

After opening a saved repair submission, read its attachment list. The current submitter sees a labelled native .txt picker, explicit unchecked fictional-evidence confirmation and upload action. The panel explains the limit of five UTF-8 text files, each 1-4096 bytes, and the ASCII filename restriction. Arabic and English content are supported. Photos/PDFs remain unsupported.

Uploads reuse the existing private member-session/CSRF API and repository checks. Client checks reject invalid filename/size/encoding/control characters before a POST; the server remains authoritative. Writes capture the exact submission, work order, version and receipt. Loading and busy states disable conflicting actions. Confirmation resets after every attempt.

An uncertain upload retains its exact request identity and bytes in page memory. The user must read the saved list, then explicitly confirm an exact retry if necessary. No automatic retry occurs and no replacement request is generated for that retry. Changing identity, record context or refreshing access clears pending private state. Users should inspect saved state before starting a new independent upload after clearing an uncertain command.

The list validates actor/organization/submission context, bounded metadata, unique IDs and contiguous file ordinals before display. Opening a file rechecks server access and validates its saved identity/length. Text is rendered using textContent, never interpreted as HTML; the wrapping, scrollable viewer receives keyboard focus. Stale responses, mismatched context, denied access and pagehide clear private file display and selection. Pending uploads are dropped when the report/submission binding changes.

Supervisors can read permitted private text after opening the report reference. They cannot upload on behalf of a technician. Attached submissions remain excluded from the verdict-ready queue and cannot receive a verdict: merely reading text is not a durable file review or approval. Exact evidence-set review binding is the next milestone.

## Observed validation

- 74 focused unit checks passed, including default/explicit rendering, actual-boolean flags, unchecked confirmation, CSP/source binding and existing transport/repository/composition contracts.
- 197 PostgreSQL/browser checks passed, zero failures/skips, including all 24 named browser journeys. The existing 23 names were preserved and the new attachment journey was added explicitly to CI's exact-name/no-skip gate.
- The new real Chromium/TLS/PostgreSQL journey verified native file selection, 4097-byte client rejection without a POST, a real committed upload with simulated lost acknowledgement, explicit exact replay leaving one saved file, literal script-shaped text, worker/supervisor reads, viewer focus, wrong-actor screen clearing, denied-read clearing and Arabic RTL at 320px without horizontal overflow.
- Lost acknowledgement, wrong-actor payload and forbidden read are explicit browser response controls. Underlying storage, sessions, normal API calls and file content are real local fixture operations. These are not external-provider or real-network-outage acceptance claims.
- Existing technician rejection/resubmission/independent note-only verification still passed with attachments disabled. The first new browser attempt correctly failed the direct-navigation guard; the test was corrected to use the supported Facilities workspace entry. No access restriction was loosened.
- Repository Ruff/formatting, JavaScript syntax and 419-module backend type checking passed. The updated workflow gate passed against the actual browser JUnit subset. Exact-whitelist redacted credential scan passed without new exceptions.
- Empty Facilities downgrade/re-upgrade passed and owned disposable databases/browser processes were stopped. No primary data reset occurred.
- No whole default backend rerun or new Next.js build is claimed for this API-served UI increment. Previous full-suite results remain historical. All 12 parent GitHub checks passed; new-head checks need separate verification.

## Reproduce

Use the [existing explicit private attachment API configuration](facilities-repair-evidence-http-local-2026-12-21.md) with a new disposable PostgreSQL/pgvector fixture, fictional identities and the existing member session transport/cipher. Both repairs_enabled and repair_evidence_enabled must be true in trusted local route composition. This does not enable production startup.

Enter through the supported Facilities workspace navigation and open Fictional repair workspace. As the assigned technician, open a saved report with submitted fictional notes, then Read attachment list. Choose a permitted fictional .txt file, check confirmation and save. Read the list and select its file button. As a separate supervisor with current review permission, open the same report reference and read the file; upload/verdict controls remain unavailable.

    python -m pytest tests/unit/test_facilities_repair_files_workspace.py tests/unit/test_facilities_repair_evidence_http.py tests/unit/test_facilities_repair_evidence.py tests/unit/test_facilities_repair_http.py tests/unit/test_facilities_http_composition.py -q
    python -m pytest tests/browser/test_facilities_repair_files_browser.py tests/browser/test_facilities_repairs_browser.py -q
    node --check apps/api/app/facilities_assets/repairs.js
    python -m ruff check .
    python -m ruff format --check .
    python -m mypy --no-incremental agents core tools integrations schemas database knowledge workflows apps/api apps/worker

Browser/database commands require ENVIRONMENT=test, RUN_INTEGRATION_TESTS=1, the existing disposable browser database guard, local Chromium and a new owned output directory. See [prior browser setup](facilities-repair-review-list-local-2026-12-17.md). The final wider run includes tests/browser, evidence HTTP/repository, repair HTTP/repository, directory, reference action/tracking/delivery/intents, outbox and populated migration regression. Exact case names are in the JSON record. Never reset/migrate a primary user store for these checks.

## Screenshots

Final desktop and Arabic mobile screenshots were visually inspected.

![Technician private text upload and viewer](assets/facilities-repair-files-ui-2026-12-22/repair-files-worker-desktop.png)

![Supervisor read-only attachment view](assets/facilities-repair-files-ui-2026-12-22/repair-files-supervisor-desktop.png)

![Arabic mobile private text viewer](assets/facilities-repair-files-ui-2026-12-22/repair-files-arabic-mobile.png)

## Remaining

Durable exact evidence-set review/receipt and supervisor verdict integration, photos/PDFs, comprehensive assistive-technology/physical-device/other-engine acceptance, evidence retention/deletion and restore/key lifecycle acceptance, historical evidence, reassignment, closure/reopening, operational controls and external/domain acceptance remain pending. Current write eligibility still depends on existing assignment/source approval.

Facilities remains incomplete and the saved operator-authentication checkpoint stays paused. No real maintenance dispatch, customer message, paid provisioning, primary reset, merge or deployment occurred.

[Machine-readable results](facilities-repair-files-ui-local-2026-12-22.json) and [source hashes](facilities-repair-files-ui-source-manifest-2026-12-22.json).
