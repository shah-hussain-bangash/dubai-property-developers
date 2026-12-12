# Unicode source titles — local verification

Date: 30 November 2026 (Dubai).
Parent revision: `1de40e3cbbaf631946531fc67fe1a63a50cab2eb`.
Scope: PR #87. Local API fixtures and dashboard component tests; no hosted/browser acceptance, live customer messages, CRM writes, merge or deployment.

## Observed problem

The source API counts title length using Unicode code points, with a limit of 200. The dashboard's source-list verifier used JavaScript string length, which counts UTF-16 code units. An emoji takes two such units. Valid saved titles could therefore fail dashboard loading or save acknowledgement even though the API accepted them. This affected file uploads using a Unicode filename as the title as well as existing sources imported through the API.

The new seven-case component/service suite initially had five failures and two passing over-limit rejection cases. Failures included loading an existing 200-code-point title and confirming an uploaded filename with 120 palm emoji plus `.txt` (124 code points, 244 UTF-16 units).

## Change

The source-list verifier now counts title code points, matching the API. Save confirmations reuse this verifier, so both paths are corrected by the same check. The 200-code-point limit, metadata validation, ownership checks, source policy, API and stored data are unchanged. No normalization or truncation is added. A grapheme made of several code points still counts as several, consistent with the API. This does not alter native HTML input `maxLength` behavior or other field limits.

## Reproduction

From `apps/dashboard`:

```powershell
npm.cmd test -- src/__tests__/AgentKnowledgeUnicodeTitle.test.tsx src/__tests__/AgentKnowledgeSourceList.test.tsx src/__tests__/AgentKnowledgeSaveAcknowledgement.test.tsx
```

Seven new cases cover valid 200-emoji and mixed 200-code-point titles, a Unicode filename, invalid 201-code-point emoji/ASCII titles, initial workspace loading, and upload acknowledgement followed by list refresh. The upload case requires exactly one POST and the unchanged filename in its title query parameter.

The companion JSON records five real local TestClient/API boundary checks against a disposable source database. Three valid titles were saved exactly; both over-limit titles returned 422. The owned list contained three sources and another tenant's list remained empty. These API checks establish the contract; the dashboard tests stub network responses and do not claim a single browser-to-API end-to-end execution.

## Results

- Focused dashboard tests: 43 passed, including seven new cases.
- Real local API boundary checks: five passed.
- Type checking and lint: passed, with 27 existing lint warnings and no errors.
- Full dashboard suite: 1,180 passed in 113 files.
- Production compilation: completed with exit 0. The existing Windows standalone dependency-symlink EPERM warning remains; the local standalone folder is not a verified deployment artifact. CI container checks validate packaging separately.

Backend source is unchanged; the preceding full backend run passed 2,633 tests. Hosted verification remains dependent on AWS access recovery.
