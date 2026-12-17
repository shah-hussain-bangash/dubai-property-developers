# Saved-check Unicode boundaries — local verification

Date: 30 November 2026 (Dubai).
Parent revision: `4b85679a2ca38466c6c6da0e0b34a0e7c2da205b`.
Scope: PR #87. Local component/service tests and disposable API fixtures; no hosted/browser acceptance, source imports, live messages, CRM writes, merge or deployment.

## Observed problem

Saved question-set validation counted JavaScript UTF-16 units, while the API counts Unicode code points after trimming whitespace. Consequently, valid questions/passages containing emoji could fail file loading or downloading. Two-code-point questions such as a palm emoji followed by `a` could pass the local three-character minimum and then be rejected by the API. Surrounding whitespace could also cause a valid normalized 1,000-character field to fail locally before trimming.

The new 11-case suite initially produced eight failures and three passes. Failures included staff and customer file loading, maximum-length fields, whitespace normalization and the minimum-question mismatch.

## Change

Question limits (3–1,000) and expected-passage limits (1–1,000) now measure trimmed Unicode code points. The existing returned normalized text is unchanged. The API, 20-case limit, IDs, agent/audience restrictions, 256 KB file budget and result verification are unchanged. This does not alter native HTML `minLength`/`maxLength` behavior or other fields. Grapheme clusters containing several code points still count as several, matching the API.

## Reproduction

From `apps/dashboard`:

```powershell
npm.cmd test -- src/__tests__/KnowledgeEvaluationUnicode.test.tsx src/__tests__/KnowledgeQuestionFileSize.test.tsx src/__tests__/AgentKnowledgeEvaluation.test.tsx
```

Five valid service cases cover three-emoji questions, 1,000-code-point questions/passages, trimmed boundaries and mixed emoji/ASCII. Four invalid cases cover two-code-point questions and 1,001-code-point questions/passages. Two component cases load, download and run a 1,000-emoji question file in staff/customer mode, retaining its ID and audience, issuing exactly one evaluation POST and no source mutations. The empty-source evaluation result is explicitly mocked as an abstention, not invented knowledge.

The companion JSON records 18 real local TestClient/API checks: the same nine field fixtures for both audiences. Accepted sets retain API trimming; rejected sets return 422. Evaluation sends nothing, answers have no source citations in the empty store, and owned/foreign sources remain empty. These establish the API boundary independently; this is not one browser-to-API execution and does not establish retrieval quality for emoji-only queries.

## Results

- Focused saved-check/file tests: 51 passed.
- New cases rerun after correcting a nullable test assertion: 11 passed.
- Real local API boundary checks: 18 passed.
- Type checking and lint: passed, with 27 existing lint warnings and no errors.
- Production compilation: exit 0; the existing Windows standalone dependency-symlink EPERM warning remains. The local standalone folder is not a verified deployment artifact; CI checks packaging separately.
- Full dashboard suite: 1,191 passed in 114 files.

Backend source is unchanged; the preceding full backend run passed 2,633 tests. Hosted verification remains dependent on AWS access recovery.
