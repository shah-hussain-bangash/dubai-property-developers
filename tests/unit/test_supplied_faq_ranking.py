"""FAQ answers should beat equally matching navigation, without rewriting citations."""

import pytest

from knowledge.assigned_sources import AssignedSources
from knowledge.ingestion.chunking import chunk_text

QUESTION = "What do fictional garden agents do?"
ANSWER = "These fictional agents coordinate garden visits and document the requested tour."
PAGE = (
    "Fictional Garden Agents\nHOME\nPROPERTY\nLOGIN\n"
    + " \n" * 380
    + QUESTION
    + "\n\n"
    + ANSWER
    + "\n\n"
    + " \n" * 380
    + "Which fictional garden agents offer tours?\nAn unrelated answer."
)


@pytest.mark.parametrize("captured", [False, True])
@pytest.mark.parametrize(
    "question",
    [QUESTION, "WHAT DO FICTIONAL GARDEN AGENTS DO?", "What  do fictional garden agents do"],
)
def test_exact_faq_with_answer_beats_matching_page_navigation(tmp_path, captured, question):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    source = store.add(
        "fixture",
        "supervisor",
        "Fictional page",
        "website",
        [PAGE],
        uri="https://example.test/agents",
    )
    view = store.capture("fixture", "supervisor") if captured else store
    result = view.search("fixture", "supervisor", question)
    assert len(result) == 1 and result[0]["source_id"] == source["id"]
    assert ANSWER in result[0]["excerpt"]
    # Citations still identify the original, unchanged source chunk.
    assert result[0]["excerpt"] == chunk_text(PAGE, chunk_size=700, overlap=80)[result[0]["chunk"]]


def test_faq_ranking_preserves_owner_customer_and_unknown_question_boundaries(tmp_path):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add(
        "fixture",
        "supervisor",
        "Fictional page",
        "website",
        [PAGE],
        uri="https://example.test/agents",
    )
    assert not store.answer("fixture", "documents", QUESTION)["answered"]
    assert not store.answer("other", "supervisor", QUESTION)["answered"]
    assert not store.answer("fixture", "supervisor", QUESTION, customer=True)["answered"]
    assert not store.answer("fixture", "supervisor", "orbital engine warranty")["answered"]


def test_question_at_chunk_end_does_not_displace_question_with_its_answer(tmp_path):
    # The first matching FAQ fragment stops at the question; the overlap contains
    # its actual answer. Navigation must not win either equal-score tie.
    page = "Fictional Garden Agents\n" + " \n" * 315 + QUESTION + "\n\n" + ANSWER
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add("fixture", "supervisor", "Fictional page", "text", [page])
    result = store.answer("fixture", "supervisor", QUESTION)
    assert ANSWER in result["text"]
