# Phase 5: workspace question library — local verification

Date: 30 November 2026 (Dubai).
Parent revision: `0db991625caef2d1d3f29d35ffd68700a2238bd2`.
Scope: new feature in PR #87, unmerged and undeployed. Disposable local API data and dashboard component tests; no hosted/browser acceptance, provider calls, CRM writes or outbound messages.

## Implemented behavior

The existing saved-check editor now offers a workspace question library. Authorized staff can save a named snapshot of the current questions, manually refresh the selected agent's list, load a snapshot into the editor, run the existing evaluation, or confirm removal. A load replaces the draft and clears old results. Switching agents resets the library view/name. Existing local JSON save/load remains available.

Each organization/agent can retain up to 20 snapshots containing 1–20 questions, audience and stable check IDs. A name has 1–100 trimmed Unicode code points and rejects internal ASCII controls. Different names/content create separate snapshots. A SHA-256 ID derived from the normalized name/checks makes exact retries return the existing record with its original time/creator. This is scoped deduplication, not a global record or full exactly-once delivery guarantee; deleting and saving again recreates a record. No automatic retry is added.

Four authenticated endpoints under `/api/v1/knowledge/agents/{agent}/question-sets` support list/save and read/remove by ID. Reads require `knowledge:read`; writes use existing `workflows:execute`. Every store operation filters by authenticated organization and registered agent. Creator/time are server-assigned. List responses contain metadata, not expected passages. Responses use the existing private/no-store policy.

An additive `agent_question_sets` table shares the configured knowledge SQLite database but is never queried by source retrieval. The same private volume and whole-database backup must include it. `BEGIN IMMEDIATE` protects deduplication/capacity checks under concurrent saves. No existing source table or data is migrated. Source-only JSON exports intentionally exclude question sets. Files already on a user's device are not imported automatically.

The dashboard verifies agent/record identity, audience, case count and loaded schema before replacing a draft. Save acknowledgements must contain the submitted normalized questions and name. Invalid list/save/load/deletion responses retain the last known list/draft and offer manual read recovery. Operations use the existing bounded wait; aborted results cannot load another agent's editor. A timed-out write may still complete on the server, so refresh before deciding what to do next.

## Reproduction

From the repository root, with backend dependencies installed:

```powershell
python -m pytest tests/security/test_saved_question_library.py -q -p no:cacheprovider
```

From `apps/dashboard`:

```powershell
npm.cmd test -- src/__tests__/WorkspaceQuestionLibrary.test.tsx src/__tests__/AgentKnowledgeEvaluation.test.tsx
```

Backend cases cover all 13 agents in staff/customer mode, distinct organizations, restart/read/remove persistence, viewer/authentication restrictions, unknown agents, rejected payloads, no source contamination and concurrent quota/retry behavior. Component/service cases cover save-load-run, agent switching, malformed responses, uncertain deletion with read reconciliation, successful removal, and late-load cancellation after timeout.

The companion JSON records a real local API lifecycle: save and identical retry, foreign-organization/agent rejection, an empty source list and abstention despite a saved expected passage, exact reload after runtime restart, a correctly failed answer check against empty knowledge, and removal surviving another restart. No UI-to-API browser journey is claimed; component network calls are mocked independently.

## Results

- New backend/API tests: 35 passed.
- Focused dashboard tests: 53 passed, including 17 new library cases.
- Ruff/formatting and focused backend mypy: passed.
- Dashboard type checking and lint: passed, with 27 existing warnings and no errors.
- Production compilation: exit 0, with the existing Windows standalone-symlink EPERM warning. The local standalone folder is not treated as a deployment artifact.
- Full backend suite: 2,668 passed, 156 skipped, four existing expected failures and 662 passing subtests. Coverage is 83.24%, above the required 80%; the new library module has 100% line coverage. The six warnings include dependency/configuration deprecations and three unclosed-database ResourceWarnings reported during the existing source-history tests. The focused new library run reports only the existing TestClient dependency deprecation.
- Full dashboard suite: 1,208 passed in 115 files.

## Remaining phase work

This feature stores question snapshots, not evaluation-run history or source-version attestations. Automatic checks/reminders, immutable audit/retention policy, fine-tuning, semantic retrieval and live provider work remain separate increments. Hosted verification still requires AWS access recovery and a selected release revision. No merge or deployment is included.
