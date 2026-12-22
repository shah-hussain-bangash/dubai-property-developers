"""PDF layout whitespace must not change expected-passage results."""

import pytest

from knowledge.assigned_sources import AssignedSources
from knowledge.evaluation.supplied_sources import EvaluationSet, evaluate_sources


@pytest.mark.parametrize("separator", ["\n", "\r\n", "\t", "  ", "\u00a0"])
def test_expected_phrase_ignores_layout_whitespace_but_keeps_raw_citation(tmp_path, separator):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    text = f"Fictional development{separator}partnerships need approval."
    source = store.add("tenant", "sales_conversation", "Guide", "pdf", [text])
    checks = EvaluationSet.model_validate(
        {
            "agent_id": "sales_conversation",
            "cases": [
                {
                    "id": "known",
                    "question": "development partnerships",
                    "expectation": "answer",
                    "expected_excerpt": "development partnerships",
                }
            ],
        }
    )
    result = evaluate_sources(store, "tenant", "sales_conversation", checks)
    assert result["passed"] == 1
    citation = result["cases"][0]["answer"]["sources"][0]
    assert citation["source_id"] == source["id"]
    assert citation["excerpt"] == text and citation["page"] == 1


@pytest.mark.parametrize(
    "expected",
    ["DEVELOPMENT PARTNERSHIPS", "development-partnerships", "development partnerships guaranteed"],
)
def test_comparison_does_not_change_case_punctuation_or_add_facts(tmp_path, expected):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add(
        "tenant",
        "sales_conversation",
        "Guide",
        "text",
        ["Fictional development partnerships need approval."],
    )
    checks = EvaluationSet.model_validate(
        {
            "agent_id": "sales_conversation",
            "cases": [
                {
                    "id": "unknown",
                    "question": "development partnerships",
                    "expectation": "answer",
                    "expected_excerpt": expected,
                }
            ],
        }
    )
    assert evaluate_sources(store, "tenant", "sales_conversation", checks)["failed"] == 1


def test_expected_phrase_cannot_be_assembled_across_sources(tmp_path):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add("tenant", "sales_conversation", "First", "text", ["Fictional project development"])
    store.add(
        "tenant", "sales_conversation", "Second", "text", ["partnerships support fictional project"]
    )
    checks = EvaluationSet.model_validate(
        {
            "agent_id": "sales_conversation",
            "cases": [
                {
                    "id": "split",
                    "question": "fictional project",
                    "expectation": "answer",
                    "expected_excerpt": "development partnerships",
                }
            ],
        }
    )
    assert evaluate_sources(store, "tenant", "sales_conversation", checks)["failed"] == 1
