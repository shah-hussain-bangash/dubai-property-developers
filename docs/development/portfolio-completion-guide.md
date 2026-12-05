# Dubai Property Developers completion guide

## Current completion scope — local only, 4 December 2026

The selected outcome is a **local-only portfolio/demo**, confirmed by the user.
The [local demo guide](local-demo.md) is the current startup and reproduction
handoff. The latest verified application revision is
`d80df4a3d28758dc24c903aaa215d36b0900e744`;
[all 12 GitHub checks passed](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/47340818817).
The [fresh-checkout acceptance](../verification/fresh-checkout-acceptance-local-2026-12-04.json)
records fictional intake, consent, approved assignment, an owned brief, operator
separation, account controls, restart and restoration through both command entry
points. Its application checkout was `5827843`; the later helper import fix is
identified in the record. Both application and helper are included in `d80df4a`.
The [encrypted mock-action recovery](../verification/durable-actions-local-2026-12-04.md)
remains separately dated evidence for that subsystem.

Latest local increments also have independent records:

- [Agent knowledge recovery](../verification/knowledge-database-restore-local-2026-12-04.json):
  sources, permissions, review history and separate evaluations across 13 agents
  and two fictional organizations; backup-cutoff reconciliation remains required.
- [Source-question ranking](../verification/question-context-ranking-local-2026-12-04.json):
  optional local staff-only question ordering, with explicit source choice and
  answer request. Automatic semantic answers remain disabled.
- [Readiness indicators](../verification/readiness-indicator-local-2026-12-04.json)
  and [mobile menu controls](../verification/mobile-navigation-local-2026-12-04.json):
  local browser checks and automated regressions. Background health alerts and
  physical-device certification are not implied.

The local milestone is complete at those recorded scopes. Hosted acceptance,
deployment, billing and real-provider certification are optional later phases;
unavailable staging no longer blocks this local handoff. Production identity,
distributed recovery and interface-only capabilities retain their documented
limitations. This is not full production SaaS approval, a new browser run or a
decision to merge the PR.

The dated phases below preserve the development history and future release
conditions. Their historical hosting dependencies do not override the selected
local-only scope.

Start with a reviewable portfolio release, then verify its demonstration. Live business
integrations are a later phase. Use fictional records and mock providers throughout
this plan. Merging and deployment require a separate release decision.

## Phase 1 Review the release candidate

Baseline checked on 26 November 2026:

- Repository: `shah-hussain-bangash/dubai-property-developers`.
- [PR 87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87)
  is open and unmerged, with 48 commits and 136 changed files.
- Candidate revision: `c517a6cb584d89975c9a51bf45435db9b0cb348c`.
- Base revision: `4f4b404d3762df3e12596cbeba41311dd18fa2ac`.
- All 11 GitHub checks pass at the candidate revision. This includes backend,
  database integration, frontend, Windows setup and security/configuration checks.
- The existing local candidate snapshot passes all 36 enquiry store/UI tests in
  a fresh focused run. This is automated local evidence, not a new browser journey.

Review the complete diff in these groups before calling this phase complete:

1. Agent and organization boundaries: source access, memory, actions and approvals.
   Initial bounded review complete with 159 local checks passing; see the
   [review record](../verification/phase1-agent-boundary-review-local-2026-11-26.md).
   Private deployment identity verification remains a release dependency.
2. External actions: consent, retries, CRM identity and calendar ownership.
   Initial review found malformed creation acknowledgements; the fix and 43 new
   regression cases pass within 386 focused tests. See the
   [external action record](../verification/phase1-external-actions-local-2026-11-26.md).
   Live provider behavior and reconciliation remain separate release conditions.
3. Knowledge import: files, HTML, Unicode links, deadlines and source review dates.
   Initial review found that truncated website responses could be saved. The fix
   and eight new cases pass within 124 focused checks. See the
   [knowledge import record](../verification/phase1-knowledge-imports-local-2026-11-26.md).
4. Dashboard: agent switching, source approval resets and citation rendering.
   Initial review found misleading recovery after a successful save/removal and
   failed list refresh. Seven new cases pass within 77 focused checks. See the
   [dashboard recovery record](../verification/phase1-dashboard-recovery-local-2026-11-26.md).
5. Compatibility: existing configuration, saved data and outstanding approvals.
   Initial review found missing writable/persistent dashboard storage. The image
   and Compose fix add a real container-replacement check; 95 local tests and a
   separate synthetic knowledge backup/restore rehearsal pass. See the
   [compatibility record](../verification/phase1-deployment-compatibility-local-2026-11-26.md).

Important release conditions:

- Agent-scoped action keys changed. Reconcile persisted pending/completed actions
  before rollout; do not replay an old delivery ledger blindly. See
  [action isolation](../verification/agent-action-isolation-local-2026-11-24.md).
- Conversation memory remains process-local when `AGENT_MEMORY_PATH` is unset.
  Optional SQLite memory now retains scoped history/state and conversation opt-outs.
  Existing memory and SQL legacy state require an ownership/cutover review; they
  are not migrated automatically.
- Back up the private source SQLite volume separately from portal/PostgreSQL data.
  Confirm a writable persistent `AGENT_KNOWLEDGE_PATH` for the chosen environment.
- Local Windows compilation passes with a standalone symlink packaging warning.
  Use a verified build artifact; do not deploy the local standalone folder.

Phase exit: record reviewed revision, unresolved findings and compatibility decisions.
Passing CI establishes a baseline. All five initial review groups have records;
full PR sign-off and environment-specific release conditions remain pending.

## Phase 2 Verify the selected environment

Candidate revision `0d6f4c4` passed the local browser journey on 26 November 2026,
with one consented enquiry, an Alpha-owned brief and no Beta visibility. All 36
focused tests pass. See the [candidate acceptance evidence](../verification/website-operations-local-2026-11-26.md).
Hosted acceptance remains pending the dependencies below.

First identify the actual running revision and use isolated synthetic Admin and
approved operator accounts. The hosted revision and eligible operator access are
unconfirmed. If unavailable, use a disposable local environment and label all
evidence local.

Repeat [the enquiry journey](../verification/website-operations-local-2026-11-24.md):
submit one fictional enquiry, retain consent and receipt, assign an eligible
operator, create its client brief, and verify source linkage and ownership. A second
operator must see neither owned record. Record the tested revision and evidence.

Phase exit: one traceable enquiry and owned brief on the selected revision, with
no CRM writes or outbound messages.

## Phase 3 Accept each agent's knowledge behavior

Local acceptance passed for all 13 agents at revision `4477bec` on 26 November
2026: 52 four-format sources, 91 browser questions, scoped abstention, approval
boundaries and removal/restart checks. Existing evaluation/regression runs pass
112 tests. See the [acceptance matrix and evidence](../verification/all-agent-knowledge-acceptance-local-2026-11-26.md).
Hosted acceptance remains pending; live provider capabilities are unchanged.

For each of the 13 agents, use a distinct fictional fact and independent expected
answers. Exercise PDF, website snapshot and pasted text; keep evaluation questions
separate from source material. Verify correct citations, unrelated-question
abstention, cross-agent exclusion, restart persistence and source removal.
Customer use must require explicit source approval. Staff previews send nothing.

Automated and visible checks above cover the recorded local revision. Repeat
acceptance on a later selected release revision. Sources support excerpt-based
answers, not model training, voice calls or automatic changes to routing rules.

Phase exit: an evidence table for all agents with failures resolved or documented.

## Phase 4 Prepare the portfolio demonstration

The [guided screenshot demonstration](../case-study/portfolio-demo.html), updated
case study and [capability guide](../case-study/PORTFOLIO_CAPABILITIES.md) package
the verified local evidence. The seven steps cover enquiry ownership, operator
separation, source citations, foreign-source abstention and source removal.
The guide includes reproduction commands and functional/partial/interface-only
capabilities. This is a captured-image presentation; a live video recording is
not included. Hosted acceptance and release approval remain outstanding.

Phase exit: a reviewer can reproduce the demonstrated behavior from the guide.

## Phase 5 Develop the shared per-agent evaluation workspace

The first feature is a durable workspace question library, implemented locally on
30 November 2026. Authorized staff can save named snapshots, manually list/load
them and remove them. Staff/customer audiences and check references survive
restart. Organization and agent boundaries apply to every operation; evaluation
material is stored separately and never enters source retrieval. Identical
normalized saves reuse a snapshot, with a limit of 20 snapshots per agent.
See [implementation and local verification](../verification/workspace-question-library-local-2026-11-30.md).

This starts the next feature phase rather than another source-validation patch.
Saved evaluation history is now implemented as the next increment: authorized
staff explicitly run/save current checks, view/download historical results and
remove them separately. Each run retains the exact questions/report and a captured
source metadata/day reference; every case uses the same captured knowledge view.
See [history verification](../verification/saved-evaluation-history-local-2026-11-30.md).
It does not schedule checks, train models or send customer messages.
Local question files remain supported. Hosted rollout stays
separate from development and depends on environment recovery and release review.

Next development increments, each with its own reviewable implementation:

1. Completed locally: scoped evaluation-run results and tested question/source
   references, with explicit manual retention and deletion. Saved quotations can
   outlive source removal and must be removed through history separately.
2. Completed locally: durable follow-up tasks and opt-in due-draft preparation,
   with restart, claim recovery and cancellation fencing. No automatic delivery
   or send approval is added; durable approved-send recovery remains separate.
3. Verify production identity, provider sandbox behavior, monitoring and recovery
   against the selected environment. Live credentials and access are dependencies.
4. Repeat portfolio acceptance on the final selected revision, then make a
   separate merge/deployment decision. Voice and live partner APIs remain distinct
   implementation/access projects, not implied by the knowledge workspace.

## Phase 6 Durable follow-up preparation

The Workflows page now supports saved schedules, manual due-task preparation,
inspection of cited drafts and explicit cancellation/removal. An opt-in worker
loop reads the same private task database and prepares due drafts automatically.
Typed consent/reply/window checks and own approved knowledge remain required;
neither manual nor periodic preparation requests a send. Transactional leases,
bounded recovery and stale-result rejection protect concurrent/restarted workers.
See [implementation and local evidence](../verification/durable-followup-preparation-local-2026-11-30.md).

Before extending this into business delivery, implement durable approval/outcome
tracking, revalidate current consent/source eligibility, and verify task-to-contact
ownership/portal linkage. Current lead references are entered manually and current
contact state is not synchronized automatically. Production identity, provider
sandbox validation, monitoring/recovery and final release acceptance remain later
phases. Merging and deployment remain a separate decision.

## Later development for live business use

The next local development increment implements optional durable agent memory and
conversation consent using `AGENT_MEMORY_PATH`; see the
[verification and configuration record](../verification/durable-agent-memory-local-2026-11-26.md).
It does not add contact-wide consent, automatic migration, durable approvals or replay.

The following increment improves supplied-source question wording: bounded English
wrappers and listed inflection/spelling variants match without rewriting the quoted
source. See [verification and limits](../verification/supplied-question-wording-local-2026-11-26.md).
General semantic retrieval and translation remain future work.

The Knowledge page now adds agent-bound question sets, passage/no-answer checks,
local save/load and downloadable cited results. Expected answers never become
knowledge. See the [local evaluation record](../verification/agent-knowledge-evaluation-local-2026-11-26.md).
Shared server-side named snapshots are now implemented in Phase 5. Durable
evaluation-run history is now available as an explicit save action. Scheduled
evaluation and an immutable audit/retention policy remain future work.

All source import methods now expose optional review deadlines, including raw file
uploads. The page displays stored deadlines; expiry and explicit re-import renewal
pass locally for all 13 agents. See the
[review-date lifecycle record](../verification/source-review-dates-local-2026-11-26.md).
Scheduled review reminders remain future work.

Saved source text can now be read in the Knowledge page before review, with PDF page
numbers and organization/agent-scoped access. Previewing overdue material does not
restore it to answers. See the
[saved text preview record](../verification/saved-source-preview-local-2026-11-26.md).

The saved-text preview now supports explicit source review without re-upload. It
changes only the deadline and a fresh customer-approval choice, preserving content
and ownership. See the [renewal verification](../verification/saved-source-review-local-2026-11-26.md).
Source review history now records authenticated reviewers and previous/new values
atomically, with scoped older-page navigation. See the
[review-history verification](../verification/source-review-history-local-2026-11-26.md).
It covers explicit review actions and is removed with its source. Scheduled reminders and a
broader immutable audit/retention policy remain future work.

A manual selected-agent review queue now shows overdue and seven-day due sources,
using the server calendar and opening the existing review flow. See the
[queue verification](../verification/source-review-queue-local-2026-11-26.md).
It does not schedule notifications or change sources merely by checking dates.

Manual knowledge questions now support staff and customer audiences. Customer mode
quotes only current, approved own sources and explicitly abstains after approval
withdrawal; the dashboard verifies the result's audience. See the
[customer preview record](../verification/customer-knowledge-preview-local-2026-11-26.md).
Saved checks now also support an independent customer audience, retained in local
question files and verified in every reported answer. Legacy files remain staff
checks. See the [customer evaluation record](../verification/customer-knowledge-evaluation-local-2026-11-26.md).
No customer delivery is added.

Plan separate work for durable runtime storage and consent, approved scheduled delivery,
production authentication, sandbox provider validation, monitoring and recovery.
Voice/telephony, live calendar and partner property APIs require additional
implementation or authorized access. Better paraphrase retrieval needs independent
quality evaluations. These are not prerequisites for an accurately labelled
portfolio demonstration.

The Knowledge page now offers an on-demand organization-wide agent source overview,
including empty agents, current staff/customer-approved counts, overdue and seven-day
due counts, with navigation to each agent's existing editor. Counts measure source
availability, not answer quality or live feature readiness. Recheck after changes;
no scheduled notification is added. See the
[coverage verification](../verification/agent-knowledge-coverage-local-2026-11-26.md).

Saved sources also supports Download saved knowledge for one selected agent. The
private JSON copy preserves extracted text, PDF pages and source metadata, including
staff-only and overdue material. It excludes original files, review history and
question sets, changes no saved source state and is not an automatic restore or
complete database backup. See the
[saved-text export record](../verification/agent-source-export-local-2026-11-26.md).

Saved question files now preserve their original check IDs through load, edits,
runs and result downloads. Added questions receive a currently unused reference;
other checks are not renumbered. To recover references lost in an older download, load the original question
file again. See the
[traceability fix and reproduction](../verification/stable-knowledge-check-ids-local-2026-11-26.md).

If an agent's initial source list fails or times out, use Refresh sources. Knowledge
actions stay disabled until a successful owned list is loaded; a 45-second initial
load deadline makes the read retry available, and stale responses are discarded.
See the [loading recovery record](../verification/knowledge-source-load-recovery-local-2026-11-26.md).

If the workspace agent list fails or stalls, Retry knowledge workspace reloads that
read in place after an error or 45-second deadline. Invalid or stale registry
responses are not applied, and a valid empty registry has its own status. Source
readiness still gates all knowledge actions. See the
[workspace loading record](../verification/knowledge-workspace-load-recovery-local-2026-11-26.md).

Source lists are now checked before application, so malformed successful responses
cannot replace the last valid list or crash the editor. Initial failures keep
knowledge actions disabled; an invalid refresh after an acknowledged save retains
its success notice and permits a read retry. See the
[source-list recovery record](../verification/knowledge-source-list-validation-local-2026-11-27.md).

Source saves now require the existing selected-agent saved-source acknowledgement
before clearing drafts or showing success. Unconfirmed outcomes retain the draft
and request a source-list refresh before another import; a save may already have
committed. See the
[save acknowledgement record](../verification/knowledge-save-acknowledgement-local-2026-11-27.md).

Source removal now requires the existing boolean removed acknowledgement before the
page claims success. Unconfirmed outcomes retain the last known list, close the
confirmation and request read-only refresh before another attempt; the deletion may
already have committed. See the
[removal acknowledgement record](../verification/knowledge-removal-acknowledgement-local-2026-11-27.md).

In a saved-source review, withdrawing review confirmation now clears the draft's
customer approval. Reconfirm review and explicitly select customer use again if
needed; toggling the form alone does not revoke an existing stored approval. See the
[review confirmation record](../verification/knowledge-review-confirmation-local-2026-11-27.md).

Saved evaluation question files now share a 256 KB save/load budget, so a valid
20-case multilingual set can reload its own download. The existing case/field and
ownership/audience checks remain; source-upload limits are unchanged. See the
[question-file size record](../verification/knowledge-question-file-size-local-2026-11-27.md).

Main knowledge operations now release their UI wait at the 45-second deadline even
when a read ignores cancellation. Refresh sources before retrying; late abandoned
results cannot alter the recovered view. Server processing may still finish and
writes are not automatically repeated. See the
[operation timeout record](../verification/knowledge-operation-timeout-local-2026-11-27.md).

The independent source overview, review queue and review history now also release
their UI wait at the existing 45-second deadline if a read ignores cancellation.
Manual retry remains available and expired results cannot replace the newer read.
See the [panel timeout record](../verification/knowledge-panel-read-timeout-local-2026-11-27.md).

JSON source imports now require actual boolean customer approval, matching explicit
source reviews. Non-boolean flags are rejected before persistence or website fetch;
omission remains staff-only. Existing raw-upload query parameters and stored sources
are unchanged. See the
[strict JSON approval record](../verification/knowledge-json-approval-local-2026-11-27.md).

JSON source-import review dates now require calendar strings (YYYY-MM-DD), matching
explicit review operations. Timestamp/datetime aliases are rejected; omitted/null
dates still preserve an existing deadline and cannot revive expired material. See
the [calendar-date import record](../verification/knowledge-json-review-dates-local-2026-11-28.md).
