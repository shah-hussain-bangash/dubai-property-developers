"""Common grammatical forms match without inventing synonyms or source facts."""

import pytest

from knowledge.assigned_sources import AssignedSources

CASES = [
    ("The agency investor owns the project.", "agencies investors projects"),
    ("A joint venture requires a plot owner.", "joint ventures owners"),
    ("The client agreement contains a reservation.", "clients agreements reservations"),
    ("The property category contains a listing.", "properties categories listings"),
    ("The channel update describes a newsletter.", "channels updates newsletters"),
    ("The calculator uses a budget amount.", "calculators budgets amounts"),
    ("The partner introduces an opportunity.", "partners introduced opportunities"),
    ("The project describes a development route.", "projects described routes"),
    ("The client registers a contact.", "clients registered contacts"),
    ("The subscriber receives a newsletter.", "subscribers receive newsletters"),
]


@pytest.mark.parametrize("text,question", CASES)
def test_inflections_preserve_original_citation_and_owner(tmp_path, text, question):
    store = AssignedSources(str(tmp_path / "knowledge.sqlite3"))
    own = store.add("tenant", "qualification", "Own facts", "text", [text])
    store.add("other", "qualification", "Foreign facts", "text", [text], customer_safe=True)
    store.add("tenant", "email", "Other agent", "text", [text], customer_safe=True)
    answer = store.answer("tenant", "qualification", question)
    assert answer["answered"]
    assert answer["text"] == "[1] " + text
    assert [hit["source_id"] for hit in answer["sources"]] == [own["id"]]
    assert not store.answer("tenant", "qualification", question, customer=True)["answered"]
    captured = store.capture("tenant", "qualification")
    assert captured.answer("tenant", "qualification", question)["text"] == answer["text"]


@pytest.mark.parametrize(
    "question",
    [
        "clients secret authentication tokens",
        "ventures approved guaranteed return percentage",
        "properties actual current availability identifiers",
        "subscribers approved consent retention duration",
        "calculators verified completed transactions November",
        "partners signed contract clause seventeen",
        "contact email password",
        "flat fees",
    ],
)
def test_unprovided_subjects_are_not_removed_from_queries(tmp_path, question):
    store = AssignedSources(str(tmp_path / "knowledge.sqlite3"))
    store.add(
        "tenant",
        "qualification",
        "Reference",
        "text",
        [
            "A client, venture, property, subscriber, calculator, partner and contact are listed. Apartment fees apply."
        ],
    )
    assert not store.answer("tenant", "qualification", question)["answered"]
