"""Separate FAQ answers cannot supply each other's missing operation or subject."""

import pytest

from knowledge.assigned_sources import AssignedSources
from knowledge.ingestion.chunking import chunk_text
from knowledge.retrieval.faq_evidence import faq_evidence_sections

MIXED = [
    (
        "When is the final payment due?\nThe final payment is due on 14 March 2030.\n"
        "How are event tickets refunded?\nEvent tickets are refunded within thirty days.",
        "When is the final payment refunded?",
    ),
    (
        "How do I book a viewing?\nSubmit a viewing request in the portal.\n"
        "How do I cancel an event ticket?\nTicket cancellation requires approval.",
        "How do I cancel a viewing?",
    ),
    (
        "How do I register a client?\nProvide the client name and details.\n"
        "How do I delete a photograph?\nPhotograph deletion requires approval.",
        "How do I delete a client?",
    ),
    (
        "Which orchard is open?\nThe fictional orchard opens Sundays.\n"
        "Which laboratory is open?\nThe fictional laboratory needs appointments.\n"
        "Which marina is open?\nThe fictional marina charges a fee.",
        "Compare orchard laboratory marina",
    ),
    (
        "## When is the final payment\nrefunded?\nThe final payment is due on 14 March 2030.\n"
        "## How are event tickets refunded?\nEvent tickets are refunded within thirty days.",
        "When is the final payment refunded?",
    ),
]


@pytest.mark.parametrize("captured", [False, True])
@pytest.mark.parametrize("text,question", MIXED)
def test_unrelated_faq_sections_cannot_be_combined(tmp_path, text, question, captured):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add("tenant", "documents", "Mixed FAQ", "pdf", [text], customer_safe=True)
    reader = store.capture("tenant", "documents") if captured else store
    for customer in [False, True]:
        answer = reader.answer("tenant", "documents", question, customer=customer)
        assert not answer["answered"] and answer["sources"] == []


@pytest.mark.parametrize("captured", [False, True])
def test_valid_faq_keeps_original_chunk_and_exact_approval_reference(tmp_path, captured):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    text = MIXED[0][0]
    own = store.add("tenant", "documents", "Own FAQ", "pdf", [text], customer_safe=True)
    store.add("foreign", "documents", "Foreign FAQ", "pdf", [text], customer_safe=True)
    store.add("tenant", "email", "Other agent FAQ", "pdf", [text], customer_safe=True)
    reader = store.capture("tenant", "documents") if captured else store
    answer = reader.answer("tenant", "documents", "How are event tickets refunded?", customer=True)
    assert answer["answered"] and answer["sources"][0]["source_id"] == own["id"]
    hit = answer["sources"][0]
    assert hit["excerpt"] == chunk_text(text, chunk_size=700, overlap=80)[hit["chunk"]]
    citations = reader.tool_search("tenant", "documents", "How are event tickets refunded?")[
        "citations"
    ]
    store.validate_message(
        "tenant", "documents", citations, "\n\n".join(c["excerpt"] for c in citations)
    )


def test_question_without_following_answer_is_not_an_answer(tmp_path):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add("tenant", "documents", "Question only", "text", ["Which fictional gardens open?"])
    assert not store.answer("tenant", "documents", "Which fictional gardens open?")["answered"]


@pytest.mark.parametrize("padding", [560, 580, 600, 620, 640, 660, 680])
def test_question_split_at_chunk_boundary_cannot_supply_an_unrelated_action(tmp_path, padding):
    page = (
        "How do I book a viewing?\nSubmit a viewing request. "
        + "x" * padding
        + "\nHow do I cancel\nan unrelated event ticket?\nTicket cancellation requires approval."
    )
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add("tenant", "documents", "Boundary FAQ", "pdf", [page])
    assert not store.answer("tenant", "documents", "How do I cancel a viewing?")["answered"]
    valid = store.answer("tenant", "documents", "How do I cancel an unrelated event ticket?")
    assert valid["answered"] and "Ticket cancellation requires approval." in valid["text"]


def test_narrative_before_faq_and_ordinary_how_prose_remain_eligible(tmp_path):
    page = (
        "The fictional orchard opens Tuesday.\nHow do I register a client?\nProvide client details."
    )
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add("tenant", "documents", "Mixed narrative", "text", [page])
    assert store.answer("tenant", "documents", "fictional orchard Tuesday")["answered"]
    for prose in [
        "How to book a viewing: request staff assistance.",
        "How to book a viewing: request staff assistance",
    ]:
        assert faq_evidence_sections(prose)[0].text == prose
