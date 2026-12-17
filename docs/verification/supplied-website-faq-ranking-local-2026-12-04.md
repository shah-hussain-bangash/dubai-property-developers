# Supplied website FAQ ranking — local verification

Verified on **4 December 2026** in the local-only portfolio workspace. Parent
revision `70ebedf6a999d792351a91ef83394806691be94a`, plus this change in PR #87.

## Imported source and observed blocker

The user supplied [this public website page](https://dubaipropertydevelopers.com/dubai-real-estate-agents/).
It was imported through the actual Knowledge page into the currently selected
**Supervisor Agent**, with customer-facing approval left off. One website
snapshot containing 11,959 characters was saved. Other agents received no source.
The public page text and private runtime data are not copied into the repository.

The first FAQ question selected site navigation instead of its answer. The
navigation, several FAQ fragments and the relevant passage had equal lexical
coverage; the existing deterministic tie-break selected the earliest chunk.
Another candidate ended at the question without including the following answer.

The fix retains the same eligibility checks and lexical thresholds. Among
equal-scoring candidates, it prefers a passage containing the exact question on
its own question-mark-terminated line followed by nonempty, non-question text.
Matching tolerates case, whitespace and terminal query punctuation. The raw
source, chunk boundaries, quoted excerpt, citation identity, one-hit-per-source
rule and three-source limit remain unchanged. Captured evaluations use the same
ranking path as current answers.

This is a bounded FAQ-layout heuristic, not semantic understanding or proof of
the website's claims. Other layouts and paraphrases retain the existing matching
behavior. The application still returns supplied-source quotations, with no
general model generation or automatic customer delivery.

## Regression checks

New synthetic test file: `tests/unit/test_supplied_faq_ranking.py`.

- Before the fix: **seven failed, one passed**; irrelevant navigation or a
  question-only fragment won the tie.
- After the fix: all eight new cases passed inside **94 focused passing tests**.
- Cases cover current/captured retrieval, case and whitespace variations,
  question-only chunk boundaries, exact original citation chunks, foreign agent
  and organization exclusion, customer approval and unrelated-question refusal.
- Repository Ruff and formatting checks passed. Mypy passed for all **346
  backend source files**. One existing Starlette/httpx warning remained in the
  focused run.

The complete local backend run passed **2,790 tests**, with **156 skips**,
**four existing xfails**, **662 passing subtests**, and **six warnings** in
193.14 seconds. Line coverage was **84.29%**. Skips and the existing
Redis/PostgreSQL recovery expected failures are not passes or resolved by this fix.

Run from the source root with the development environment:

```text
python -m pytest tests/unit/test_supplied_faq_ranking.py tests/unit/test_supplied_question_wording.py tests/unit/test_unicode_source_matching.py tests/security/test_assigned_source_api_isolation.py tests/security/test_source_bound_approvals.py -q
python -m pytest --cov --cov-report=xml --junitxml=backend-results.xml -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
```

## Actual local browser checks

The browser imported the page through Website link and displayed a successful
Supervisor-only save. The isolated API was restarted with the same private
configuration to load the fix; the uploaded snapshot survived that restart.

| Browser action | Observed result |
| --- | --- |
| Supervisor staff FAQ question | Relevant FAQ answer passage with a citation and link to the supplied URL, replacing the navigation-only result. |
| Same question in Document Agent | Not found; no borrowed Supervisor source. |
| Supervisor unrelated question | Not found. |
| Supervisor customer preview | Not found, because the imported source remains staff-only. |
| Return to Supervisor staff preview | Relevant cited passage still returned. The browser was left on this result. |

Read-only inspection confirmed exactly one persisted source, owned by Supervisor,
with customer approval off. These are local browser observations, separate from
pytest results. No live CRM/message operation, hosted deployment or merge occurred.
The source remains available in the user's local workspace; it was not removed
after verification.
