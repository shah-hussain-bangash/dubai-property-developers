"""Opt-in real-model ranking checks; fictional sources and evaluation data stay separate."""

import json
import os
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from core.config.settings import Environment, Settings
from knowledge.agent_data.catalogue import dataset_ids
from knowledge.assigned_sources import AssignedSources
from knowledge.retrieval.question_suggestions import suggest_source_questions

ROOT = Path(__file__).resolve().parents[2]


def fixture_data(dataset="question_suggestions_cases.json"):
    sources = json.loads((ROOT / "tests/fixtures/question_suggestions/sources.json").read_text())[
        "sources"
    ]
    cases = json.loads((ROOT / "tests/evaluations/data" / dataset).read_text())["cases"]
    return sources, cases


@pytest.mark.parametrize(
    "dataset", ["question_suggestions_cases.json", "question_suggestions_holdout.json"]
)
def test_fixtures_cover_each_agent_and_keep_evaluation_queries_separate(dataset):
    sources, cases = fixture_data(dataset)
    assert set(row["agent"] for row in sources) == set(dataset_ids())
    assert set(Counter(row["agent"] for row in sources).values()) == {4}
    assert len(sources) == len(cases) == 52
    lookup = {row["id"]: row for row in sources}
    assert len(lookup) == 52 and len({case["id"] for case in cases}) == 52
    knowledge = "\n".join(row["question"] + "\n" + row["answer"] for row in sources)
    for case in cases:
        source = lookup[case.get("source_case_id", case["id"])]
        assert case["agent"] == source["agent"]
        assert case["expected_question"] == source["question"]
        assert case["expected_excerpt"] == source["answer"]
        assert case["query"] not in knowledge


@pytest.mark.skipif(
    not (os.getenv("LOCAL_FAQ_RANKING_TEST_PYTHON") and os.getenv("LOCAL_FAQ_RANKING_TEST_MODEL")),
    reason="Opt-in local-model trial: set LOCAL_FAQ_RANKING_TEST_PYTHON and LOCAL_FAQ_RANKING_TEST_MODEL.",
)
@pytest.mark.parametrize(
    "dataset", ["question_suggestions_cases.json", "question_suggestions_holdout.json"]
)
def test_real_model_multichoice_ranking_and_owned_guided_answers(
    tmp_path, record_testsuite_property, dataset
):
    sources, cases = fixture_data(dataset)
    store = AssignedSources(str(tmp_path / "fictional-ranking.sqlite3"))
    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        local_faq_suggestions_python=os.environ["LOCAL_FAQ_RANKING_TEST_PYTHON"],
        local_faq_suggestions_model_path=os.environ["LOCAL_FAQ_RANKING_TEST_MODEL"],
    )
    ids = {}
    for row in sources:
        pages = ["Fictional extracted-page fixture only.", row["question"] + "\n" + row["answer"]]
        ids[row["id"]] = store.add("own", row["agent"], row["title"], "pdf", pages)["id"]
        store.add(
            "foreign", row["agent"], "FOREIGN - never select", "pdf", pages, customer_safe=True
        )
    results = []
    for case in cases:
        agent = case["agent"]
        ranked = suggest_source_questions(store, "own", agent, case["query"], settings)
        own_ids = {ids[row["id"]] for row in sources if row["agent"] == agent}
        assert len(ranked) == 4 and all(
            item["source_id"] in own_ids and not item["title"].startswith("FOREIGN")
            for item in ranked
        )
        assert not store.source_questions("own", agent, customer=True)
        choice = next(item for item in ranked if item["question"] == case["expected_question"])
        position = ranked.index(choice) + 1
        answer = store.answer("own", agent, choice["question"])
        assert case["expected_excerpt"] in answer["text"]
        source_id = ids[case.get("source_case_id", case["id"])]
        assert any(s["source_id"] == source_id and s["page"] == 2 for s in answer["sources"])
        results.append({"case_id": case["id"], "agent": agent, "expected_rank": position})
    top_one = sum(row["expected_rank"] == 1 for row in results)
    top_three = sum(row["expected_rank"] <= 3 for row in results)
    record_testsuite_property("ranking_cases", 52)
    record_testsuite_property("ranked_first", top_one)
    record_testsuite_property("ranked_top_three", top_three)
    (tmp_path / "ranking-results.json").write_text(json.dumps(results, indent=2))
    assert top_one >= 50, results
    assert top_three == 52, results


@pytest.mark.skipif(
    not (os.getenv("LOCAL_FAQ_RANKING_TEST_PYTHON") and os.getenv("LOCAL_FAQ_RANKING_TEST_MODEL")),
    reason="Requires the optional local ranking environment.",
)
def test_worker_bounds_context_payload_and_accepts_utf8():
    worker = ROOT / "knowledge/retrieval/question_similarity_worker.py"
    command = [
        os.environ["LOCAL_FAQ_RANKING_TEST_PYTHON"],
        "-I",
        str(worker),
        os.environ["LOCAL_FAQ_RANKING_TEST_MODEL"],
    ]
    base = {"question": "Which fictional source?", "questions": ["Which source?"]}
    invalid = [
        json.dumps({**base, "contexts": []}),
        json.dumps({**base, "contexts": ["x" * 1601]}),
        json.dumps({**base, "contexts": [False]}),
        " " * 250001,
    ]
    for payload in invalid:
        result = subprocess.run(  # noqa: S603 -- opt-in interpreter, fixed worker; payload is stdin only.
            command, input=payload, text=True, capture_output=True, timeout=15
        )
        assert result.returncode == 1 and not result.stdout
        assert result.stderr.strip() == "Question ranking could not finish."
    payload = {
        "question": "Which fictional source?",
        "questions": ["Which source?"] * 12,
        "contexts": ["\u0628" * 1600] * 12,
    }
    encoded = json.dumps(payload)
    assert 40000 < len(encoded) < 250000
    result = subprocess.run(  # noqa: S603 -- opt-in interpreter, fixed worker; payload is stdin only.
        command, input=encoded, text=True, capture_output=True, timeout=15
    )
    assert result.returncode == 0
    scores = json.loads(result.stdout)
    assert len(scores) == 12 and all(type(s) is float and 0 <= s <= 1 for s in scores)
