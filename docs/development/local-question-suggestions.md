# Local source-question suggestions

Staff can use **Find questions for this draft** on Knowledge to order existing FAQ questions from the selected agent's eligible sources. The result is a list of choices. Selecting one replaces the draft; the user must review it and separately request an answer. The existing answer endpoint continues to quote supplied passages using the same matching and approval rules. No automatic semantic answer fallback is enabled.

This optional feature is disabled by default and unavailable outside development/test or in customer preview. It never creates knowledge, adds evaluation examples to sources, sends a message, or generates a new question. The worker returns numbers only; the server maps those numbers back to the original source-question catalogue and rechecks source eligibility before returning it.

## Local configuration

Use a separate Python environment containing the `local-question-suggestions` optional dependencies from `pyproject.toml`. Download the [Qdrant ONNX export](https://huggingface.co/Qdrant/all-MiniLM-L6-v2-onnx) of the [MiniLM sentence model](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) before running the app. The tested export snapshot is `d13954661f83248295ba75c1ed411eef3b7b936e`, with `tokenizer.json` and `model.onnx`. Model binaries and private runtime settings stay outside the repository. The worker compares the draft with each source question and its own FAQ passage, using equal weighting. Evaluation answer keys are never model input to the application.

Set both server variables to absolute local paths:

```text
LOCAL_FAQ_SUGGESTIONS_PYTHON=<separate environment's Python executable>
LOCAL_FAQ_SUGGESTIONS_MODEL_PATH=<downloaded MiniLM snapshot directory>
```

No model is downloaded at request time. The server starts a fixed worker script without a shell, with isolated Python imports, a limited environment, one concurrent model process and a 15-second timeout. Runtime telemetry is disabled and Python socket connections are blocked while loading and evaluating the model. This is local inference, not an operating-system network sandbox.

## Checks and limits

The model can misjudge relevance. Its scores affect ordering only and are not presented as correctness or certainty. The prior automatic-answer trial failed unsupported-question checks; do not use these scores to enable automatic answers. Browse source questions remains available when ranking is unconfigured or fails. All eligible source questions stay in the returned catalogue rather than being discarded by a confidence threshold.

Focused verification:

```text
python -m pytest tests/unit/test_local_question_suggestions.py tests/unit/test_source_question_picker.py -q
```

Dashboard tests: `QuestionSuggestions.test.tsx` and `SourceQuestionPicker.test.tsx`. They check scope validation, explicit selection, draft changes, cancellation, unavailable modes and the separation between suggestions and answers. Actual local model runs and all-agent results are recorded separately in `docs/verification/`; prior reports are historical evidence.

## Multiple-choice local regression

Fictional knowledge fixtures live in `tests/fixtures/question_suggestions/sources.json`. Paraphrased queries and answer keys live separately in `tests/evaluations/data/question_suggestions_cases.json`. They must never be loaded into the interactive demo. The suite has four source questions per registered agent and 52 query cases.

Set `LOCAL_FAQ_RANKING_TEST_PYTHON` and `LOCAL_FAQ_RANKING_TEST_MODEL` to the separate local environment and cached MiniLM directory, then run:

```text
python -m pytest tests/evaluations/test_question_suggestions_multichoice.py -q
```

The real-model check is skipped unless both paths are provided. It creates its own disposable source database, verifies ownership and customer exclusion, and records ranking results. The current regression floors are 50/52 first-choice matches and 52/52 top-three matches on each of the development and separately frozen holdout sets. The holdout is in `question_suggestions_holdout.json` and remains evaluation-only. They are development benchmarks, not general accuracy guarantees or proof that a suggested question answers the original draft. All four choices remain available for explicit review.
