# Supplied knowledge and evaluation backup — local restore record

Executed **4 December 2026**, Asia/Dubai, at application revision
`7e51daf30006e148d7e9c92583ab8b856284fcf2`. This publication summarizes an earlier
completed local rehearsal; it does not rerun tests or change application code.

## Scope and method

The active local demo held one Supervisor-owned snapshot of the
[user-supplied public page](https://dubaipropertydevelopers.com/dubai-real-estate-agents/)
and a separate saved two-question evaluation set. A read-only SQLite connection
and SQLite's online backup API produced a private archive. An independent copy of
that archive was opened through an isolated mock FastAPI TestClient runtime.

This was a one-off **scripted local API rehearsal**, not a new checked-in pytest
suite, interactive browser run, hosted acceptance or full-system recovery drill.
The script, private source content and local runtime files are not published.

## Recorded outcomes

| Check | Observed outcome |
| --- | --- |
| Archive integrity | SQLite quick check returned `ok`; source/evaluation data fingerprints matched the active records at backup time. |
| Restored source | One source retained its Supervisor owner and original URL. |
| Customer approval | Staff-only status was preserved; customer preview refused to answer. |
| Supported question | A cited passage from the restored source was returned with the expected text and source identity. |
| Unsupported question | No answer was returned. |
| Separate evaluation set | Both saved questions were restored and **2/2 passed** when rerun against the copied source. Expected answers remained in the evaluation table, outside knowledge retrieval. |
| Other agents | All **12 other agent identities** saw no Supervisor source or question set. |
| Other organization | Source/question lists were empty; direct source and question-set reads returned 404. |
| Active workspace | Logical fingerprints before and after verification were identical. The active knowledge and questions were not changed. |
| Preserved archive | The archive checksum remained unchanged after verification; only the independent test copy was opened by the API runtime. |

No external message, live provider operation, merge or deployment occurred.

## Reproduction procedure and related tests

Use an authorized disposable local workspace and retain the real private paths
outside the repository. Repeat the following on a copy:

1. Create a consistent SQLite backup containing both `agent_sources` and
   `agent_question_sets`; verify archive integrity and compare logical records.
2. Copy the archive to another private path. Configure an isolated test runtime
   with that restored knowledge path, mock providers and the original fictional
   tenant. Keep other runtime stores separate from the active workspace.
3. List Supervisor sources and question sets, retrieve the saved set, and run its
   two cases through `POST /api/v1/knowledge/agents/supervisor/evaluate`.
4. Verify the supported cited answer, unrelated-question abstention and customer
   exclusion. Check the other 12 agents and a separate trusted test organization.
5. Compare active logical records and the preserved archive checksum again.

Relevant existing automated companions, run from the source root:

```text
python -m pytest tests/security/test_saved_question_library.py tests/unit/test_supplied_faq_ranking.py -q
```

Those suites exercise saved-question boundaries and supplied FAQ matching; they
are not the one-off backup runner and were not rerun for this publishing step.

## Evidence handling and limits

[Structured outcome summary](supplied-knowledge-restore-local-2026-12-04.json).
The private archive, verification copy, source text, generated accounts,
credentials, encryption keys, absolute local paths and private checksums remain
local. Only the observed testing outcomes are included here.

The backup covers **knowledge and saved question sets only**. It does not cover
portal accounts/enquiries, conversation memory, follow-up tasks or encrypted
action storage. It establishes neither production disaster recovery nor live
provider delivery. The selected product scope remains a local-only portfolio demo.
