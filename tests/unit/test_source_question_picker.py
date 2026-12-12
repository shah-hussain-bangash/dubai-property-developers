"""Source questions are explicit browsing choices, never inferred answers."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from apps.api.app.main import create_app
from knowledge.agent_data.catalogue import dataset_ids
from knowledge.assigned_sources import AssignedSources
from knowledge.retrieval.source_terms import source_faq_questions


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "Heading\nWhich fictional plants grow?\nEight fictional plants grow.",
            ["Which fictional plants grow?"],
        ),
        (
            "Which fictional plants\ngrow in this garden?\nEight plants grow.",
            ["Which fictional plants grow in this garden?"],
        ),
        ("Which fictional plants grow?", []),
        ("Which fictional plants grow?\nHow many ponds exist?", []),
        ("Garden heading\nEight plants grow.", []),
        (
            "What looks unfinished\nWhich question has an answer?\nA fictional answer.",
            ["Which question has an answer?"],
        ),
    ],
)
def test_only_explicit_question_headings_with_following_text(text, expected):
    assert source_faq_questions(text) == expected


@pytest.mark.parametrize("agent", dataset_ids())
def test_choices_keep_agent_tenant_audience_and_citation_boundaries(tmp_path, agent):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    text = "Which fictional plants grow?\nEight fictional plants grow."
    own = store.add("tenant", agent, "Own PDF", "pdf", ["Title only", text])
    store.add("foreign", agent, "Other tenant", "pdf", [text], customer_safe=True)
    other = "email" if agent != "email" else "documents"
    store.add("tenant", other, "Other agent", "pdf", [text], customer_safe=True)
    choices = store.source_questions("tenant", agent)
    assert choices == [
        {
            "question": "Which fictional plants grow?",
            "source_id": own["id"],
            "title": "Own PDF",
            "page": 2,
        }
    ]
    assert store.source_questions("tenant", agent, customer=True) == []
    assert not store.answer("tenant", agent, "unknown orbital warranty")["answered"]
    recovered = store.answer("tenant", agent, choices[0]["question"])
    assert recovered["answered"] and recovered["sources"][0]["source_id"] == own["id"]
    store.remove("tenant", agent, own["id"])
    assert store.source_questions("tenant", agent) == []
    assert not store.answer("tenant", agent, choices[0]["question"])["answered"]


def test_deadlines_are_checked_when_browsing_and_when_answering(tmp_path, monkeypatch):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    text = "Which fictional plants grow?\nEight fictional plants grow."
    store.add(
        "tenant",
        "documents",
        "Approved",
        "text",
        [text],
        review_by=date(2030, 1, 1),
        customer_safe=True,
    )
    assert store.source_questions("tenant", "documents", customer=True)

    class Later(date):
        @classmethod
        def today(cls):
            return cls(2031, 1, 1)

    monkeypatch.setattr("knowledge.assigned_sources.date", Later)
    assert store.source_questions("tenant", "documents") == []
    assert not store.answer("tenant", "documents", "Which fictional plants grow?")["answered"]


def test_round_robin_limits_and_deduplicates_questions_without_starving_sources(tmp_path):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    long = "\n".join(f"Which garden {i} exists?\nFictional garden {i} exists." for i in range(20))
    store.add("tenant", "documents", "Long FAQ", "text", [long])
    short = store.add(
        "tenant", "documents", "Short FAQ", "pdf", ["What grows here?\nA fictional tree."]
    )
    store.add("tenant", "documents", "Duplicate", "text", ["What grows here?\nA fictional tree."])
    choices = store.source_questions("tenant", "documents")
    assert len(choices) == 12
    assert len({item["question"] for item in choices}) == 12
    assert any(item["question"] == "What grows here?" for item in choices[:3])
    assert short["id"] in {s["id"] for s in store.list_sources("tenant", "documents")}


def test_api_validates_scope_audience_and_private_cache_headers(settings, tmp_path):
    settings.agent_knowledge_path = str(tmp_path / "sources.sqlite3")
    with TestClient(create_app(settings)) as client:
        base = "/api/v1/knowledge/agents/documents"
        added = client.post(
            base + "/sources",
            json={
                "title": "Staff FAQ",
                "kind": "text",
                "text": "Which fictional plants grow?\nEight fictional plants grow.",
            },
        )
        assert added.status_code == 200
        result = client.get(base + "/source-questions")
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
        assert result.json()["audience"] == "staff" and len(result.json()["questions"]) == 1
        assert client.get(base + "/source-questions?audience=customer").json()["questions"] == []
        assert client.get(base + "/source-questions?audience=invalid").status_code == 422
        assert client.get("/api/v1/knowledge/agents/unknown/source-questions").status_code == 404


def test_saved_evaluation_questions_never_become_source_choices(settings, tmp_path):
    settings.agent_knowledge_path = str(tmp_path / "sources.sqlite3")
    with TestClient(create_app(settings)) as client:
        base = "/api/v1/knowledge/agents/documents"
        saved = client.post(
            base + "/question-sets",
            json={
                "name": "Separate evaluation data",
                "checks": {
                    "agent_id": "documents",
                    "audience": "staff",
                    "cases": [
                        {
                            "id": "evaluation-only",
                            "question": "Which confidential sentinel exists?",
                            "expectation": "no_answer",
                        }
                    ],
                },
            },
        )
        assert saved.status_code == 200
        assert client.get(base + "/source-questions").json()["questions"] == []
