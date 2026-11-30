# Phase 5: saved evaluation history — local verification

Date: 30 November 2026 (Dubai).
Parent revision: `c22319f1b5f8299033fde87e3f17e14ac7baac74`.
Scope: PR #87; local API/component evidence, not a hosted or browser acceptance journey. No live provider/CRM writes, outbound messages, merge or deployment.

## Implemented behavior

The question editor now offers an explicit **Run and save current checks** action. It computes a report on the server, then saves the questions, actual results and cited excerpts, reviewer/time, and question/knowledge snapshot references. Staff can manually list, inspect, download and remove their selected agent's saved runs. History views do not replace current drafts and reset when switching agents. Existing **Run saved checks** and `/evaluate` remain previews without history writes.

Four authenticated endpoints under `/api/v1/knowledge/agents/{agent}/evaluation-runs` list/record and read/remove by ID. Reads require `knowledge:read`; writes require `workflows:execute`. Authenticated organization/registered agent scope applies to every query. POST accepts only a run name and validated checks; a client cannot supply computed results, reviewer or ownership. List responses contain counts/references, not stored questions or excerpts.

Each run uses one captured source view from a single scoped SQLite SELECT. All questions use its page data and fixed server calendar day for deadline/customer eligibility, even if the database changes between cases. Existing ranking/formatting is reused. The saved manifest includes source IDs, titles, kind/URI, character counts, creation times, deadlines and approval flags, plus the captured day. Hashes reference that manifest and normalized question set. They are not signed attestations or a full copy of original source documents; only returned excerpts are retained as text.

The additive `agent_evaluation_runs` table uses the same private knowledge database/backup. There are at most 20 runs per organization/agent; transactional quota checks prevent concurrent overfill. Every intentional run has a new random ID. No automatic retry, deduplication, age-based expiry or silent eviction is added. After a timeout or uncertain acknowledgement, refresh history before deciding whether to run again.

## Retention and source separation

Saved runs retain private questions, expected passages and quoted answers after a source/question set is removed or approval changes. The UI discloses this before saving and requires a separate confirmed history deletion. Historical results describe eligibility at capture, not current permission to send a customer reply. The history is staff-only, never used as retrieval knowledge and not an immutable audit trail. Deleting a run removes its stored record; private database backups/downloads need their own retention handling.

## Reproduction

From the repository root:

```powershell
python -m pytest tests/security/test_saved_evaluation_runs.py tests/security/test_saved_question_library.py -q -p no:cacheprovider
```

From `apps/dashboard`:

```powershell
npm.cmd test -- src/__tests__/EvaluationHistory.test.tsx src/__tests__/WorkspaceQuestionLibrary.test.tsx src/__tests__/AgentKnowledgeEvaluation.test.tsx
```

New backend cases cover all 13 agents in staff/customer mode, scoped reads/deletes, trusted actor/result creation, restart and source-removal persistence, separate history removal, unchanged preview semantics, invalid payloads and concurrent quotas. A deliberate source deletion after the first of two evaluation cases proves both cases retain the same captured view. A separate case checks approval changes produce different knowledge references and captured-scope misuse is rejected.

The companion JSON records a real local lifecycle: a two-case customer run passes, approval withdrawal causes current abstention and a newly saved failed answer check with a changed knowledge reference, source removal/restart preserves the original historical record, other-organization/agent reads return 404, and explicit history removal survives restart. This independently verifies the API; component tests mock network responses and do not claim a browser-to-API execution.

## Results

- Focused backend/library tests: 72 passed, including 37 new history/capture cases.
- Focused dashboard history/library/evaluation tests: 76 passed, including 23 new cases.
- Ruff/formatting and focused backend mypy: passed.
- Dashboard type checking and lint: passed, with 27 existing warnings and no errors.
- Production compilation: exit 0, with the existing Windows standalone-symlink EPERM warning; the local standalone folder is not a verified deployment artifact.
- Full backend suite: 2,705 passed, 156 skipped, four existing expected failures and 662 passing subtests. Coverage: 83.40%, above 80%; the new history module has 100% line coverage. Six warnings include dependency/configuration deprecations and three ResourceWarnings during existing source-history tests, as in the preceding full run.
- Full dashboard suite: 1,231 passed in 116 files.

Hosted acceptance still depends on AWS access recovery and a selected release revision. Scheduled evaluations, automatic retention, signed audit records, full source archiving and live delivery remain outside this feature.
