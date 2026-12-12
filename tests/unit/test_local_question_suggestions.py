"""A local model can reorder source choices, never invent or answer a question."""

import json
import subprocess
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from apps.api.app.main import create_app
from core.config.settings import Environment
from core.exceptions.errors import DomainValidationError
from knowledge.agent_data.catalogue import dataset_ids
from knowledge.assigned_sources import AssignedSources
from knowledge.retrieval import question_suggestions as qs

TEXT = "Which fictional gardens open?\nFour fictional gardens open.\nHow do clients register?\nClients provide contact details."


def configure(settings, tmp_path):
    python = tmp_path / "python.exe"
    python.touch()
    model = tmp_path / "model"
    model.mkdir(parents=True)
    (model / "tokenizer.json").touch()
    (model / "model.onnx").touch()
    settings.local_faq_suggestions_python = str(python)
    settings.local_faq_suggestions_model_path = str(model)


@pytest.mark.parametrize("agent", dataset_ids())
def test_model_only_orders_existing_choices_for_the_owner(tmp_path, settings, monkeypatch, agent):
    configure(settings, tmp_path)
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    own = store.add("tenant", agent, "Own guide", "pdf", [TEXT])
    store.add("foreign", agent, "Other tenant", "pdf", [TEXT])
    store.add("tenant", "email" if agent != "email" else "documents", "Other agent", "pdf", [TEXT])
    contexts = []
    questions = []

    def scores(_settings, _question, headings, values):
        questions.extend(headings)
        contexts.extend(values)
        return [0.1, 0.9]

    monkeypatch.setattr(qs, "_scores", scores)
    monkeypatch.setattr(store, "answer", lambda *a, **k: pytest.fail("Suggestions must not answer"))
    result = qs.suggest_source_questions(store, "tenant", agent, "fictional question", settings)
    assert [q["question"] for q in result] == [
        "How do clients register?",
        "Which fictional gardens open?",
    ]
    assert all(
        q["source_id"] == own["id"] and q["title"] == "Own guide" and q["page"] == 1 for q in result
    )
    assert questions == ["Which fictional gardens open?", "How do clients register?"]
    assert contexts == [
        "Which fictional gardens open?\nFour fictional gardens open.",
        "How do clients register?\nClients provide contact details.",
    ]


def test_removed_source_is_not_published_after_inference(tmp_path, settings, monkeypatch):
    configure(settings, tmp_path)
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    source = store.add("tenant", "documents", "Own", "text", [TEXT])

    def scores(*_args):
        store.remove("tenant", "documents", source["id"])
        return [0.8, 0.7]

    monkeypatch.setattr(qs, "_scores", scores)
    assert (
        qs.suggest_source_questions(store, "tenant", "documents", "fictional gardens", settings)
        == []
    )


def test_source_expiring_during_inference_is_not_published(tmp_path, settings, monkeypatch):
    configure(settings, tmp_path)
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add("tenant", "documents", "Own", "text", [TEXT], review_by=date(2030, 1, 1))

    class Later(date):
        @classmethod
        def today(cls):
            return cls(2031, 1, 1)

    def scores(*_args):
        monkeypatch.setattr("knowledge.assigned_sources.date", Later)
        return [0.8, 0.7]

    monkeypatch.setattr(qs, "_scores", scores)
    assert (
        qs.suggest_source_questions(store, "tenant", "documents", "fictional gardens", settings)
        == []
    )


@pytest.mark.parametrize(
    "value", ["[]", "[true]", "[NaN]", "[1.1]", '["invented question"]', '{"source_id":"foreign"}']
)
def test_worker_output_cannot_introduce_questions_ids_or_invalid_scores(
    tmp_path, settings, monkeypatch, value
):
    configure(settings, tmp_path)
    monkeypatch.setattr(qs.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=value))
    with pytest.raises(DomainValidationError, match="Browse source questions"):
        qs._scores(settings, "fictional gardens", ["Own source text"])


def test_worker_has_bounded_lifetime_no_shell_and_no_inherited_secrets(
    tmp_path, settings, monkeypatch
):
    configure(settings, tmp_path)
    monkeypatch.setenv("PRIVATE_FIXTURE_SECRET", "not-for-worker")
    captured = {}

    def run(args, **kwargs):
        captured.update(kwargs)
        assert args[1] == "-I" and args[2].endswith("question_similarity_worker.py")
        return SimpleNamespace(stdout="[0.5]")

    monkeypatch.setattr(qs.subprocess, "run", run)
    assert qs._scores(settings, "fictional ; & question", ["Own source text"]) == [0.5]
    assert captured["timeout"] == 15 and not captured.get("shell", False)
    assert "PRIVATE_FIXTURE_SECRET" not in captured["env"]
    assert json.loads(captured["input"])["question"] == "fictional ; & question"


def test_model_timeout_does_not_leak_private_process_details(tmp_path, settings, monkeypatch):
    configure(settings, tmp_path)

    def timeout(*a, **k):
        raise subprocess.TimeoutExpired("private-fixture-path", 15)

    monkeypatch.setattr(qs.subprocess, "run", timeout)
    with pytest.raises(DomainValidationError) as error:
        qs._scores(settings, "fictional gardens", ["Own source text"])
    assert "private-fixture-path" not in str(error.value)


def test_single_local_model_slot_refuses_concurrent_work(tmp_path, settings):
    configure(settings, tmp_path)
    assert qs._MODEL_SLOT.acquire(blocking=False)
    try:
        with pytest.raises(DomainValidationError, match="busy"):
            qs._scores(settings, "fictional gardens", ["Own source text"])
    finally:
        qs._MODEL_SLOT.release()


def test_unconfigured_and_production_modes_do_not_start_model(tmp_path, settings, monkeypatch):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    monkeypatch.setattr(qs, "_scores", lambda *a: pytest.fail("Model must stay off"))
    with pytest.raises(DomainValidationError):
        qs.suggest_source_questions(store, "tenant", "documents", "fictional gardens", settings)
    configure(settings, tmp_path)
    settings.environment = Environment.PRODUCTION
    assert not qs.suggestions_available(settings)
    with pytest.raises(DomainValidationError):
        qs.suggest_source_questions(store, "tenant", "documents", "fictional gardens", settings)


def test_api_exposes_suggestions_only_and_never_customer_answers(tmp_path, settings, monkeypatch):
    configure(settings, tmp_path)
    settings.agent_knowledge_path = str(tmp_path / "sources.sqlite3")
    monkeypatch.setattr(qs, "_scores", lambda *a: [0.1, 0.9])
    with TestClient(create_app(settings)) as client:
        base = "/api/v1/knowledge/agents/documents"
        assert client.get("/api/v1/knowledge/agents").json()["suggestions_available"] is True
        added = client.post(base + "/sources", json={"title": "Own", "kind": "text", "text": TEXT})
        assert added.status_code == 200
        result = client.post(
            base + "/source-question-suggestions", json={"question": "fictional gardens"}
        )
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
        data = result.json()
        assert data["suggestions_only"] and not data["sent"] and "answered" not in data
        assert (
            len(data["questions"]) == 2
            and data["questions"][0]["question"] == "How do clients register?"
        )
        assert (
            client.post(
                base + "/source-question-suggestions",
                json={"question": "fictional gardens", "audience": "customer"},
            ).status_code
            == 422
        )
        assert (
            client.post(
                base + "/source-question-suggestions",
                json={"question": "fictional gardens", "agent_id": "email"},
            ).status_code
            == 422
        )
