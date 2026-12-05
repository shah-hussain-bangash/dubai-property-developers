"""Historical evaluation results retain one scoped knowledge view."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from core.exceptions.errors import (
    ConflictError,
    DomainValidationError,
    NotFoundError,
    PolicyViolationError,
)
from knowledge.agent_data.catalogue import dataset_ids
from knowledge.assigned_sources import AssignedSources, CapturedSources
from knowledge.evaluation.history import EvaluationRuns
from knowledge.evaluation.saved_sets import SavedSetInput
from tests.security.test_assigned_source_api_isolation import BASE, headers, workspace

TEXT = "Fictional historicmarker gardens require two visits."


def body(agent="documents", audience="staff"):
    return {
        "name": "Fictional saved evaluation",
        "checks": {
            "agent_id": agent,
            "audience": audience,
            "cases": [
                {
                    "id": "garden-policy",
                    "question": "historicmarker gardens",
                    "expectation": "answer",
                    "expected_excerpt": "require two visits",
                }
            ],
        },
    }


@pytest.mark.parametrize("agent", dataset_ids())
@pytest.mark.parametrize("audience", ["staff", "customer"])
def test_saved_results_are_private_durable_and_independent_of_source_deletion(
    tmp_path, agent, audience
):
    path = tmp_path / "sources.sqlite3"
    route = f"{BASE}/{agent}"
    with workspace(path) as client:
        response = client.post(
            route + "/sources",
            headers=headers(),
            json={
                "kind": "text",
                "title": "Fictional historical source",
                "text": TEXT,
                "customer_safe": True,
            },
        )
        source_id = response.json()["source"]["id"]
        saved = client.post(
            route + "/evaluation-runs", headers=headers(), json=body(agent, audience)
        )
        assert saved.status_code == 200, saved.text
        record = saved.json()["run"]
        assert record["created_by"] == "a-manager" and record["passed"] == 1
        assert record["report"]["sent"] is False
        assert record["knowledge_snapshot"]["sources"][0]["id"] == source_id
        assert record["knowledge_snapshot"]["revision"] == record["source_revision"]
        assert "details" not in record
        run_id = record["id"]
        other = next(a for a in dataset_ids() if a != agent)
        for identity, target in [("b-manager", route), ("a-manager", f"{BASE}/{other}")]:
            assert (
                client.get(
                    target + "/evaluation-runs/" + run_id, headers=headers(identity)
                ).status_code
                == 404
            )
            assert (
                client.delete(
                    target + "/evaluation-runs/" + run_id, headers=headers(identity)
                ).status_code
                == 404
            )
        assert len(client.get(route + "/sources", headers=headers()).json()["sources"]) == 1
        assert client.delete(route + "/sources/" + source_id, headers=headers()).status_code == 200
    with workspace(path) as client:
        loaded = client.get(route + "/evaluation-runs/" + run_id, headers=headers("a-viewer"))
        assert loaded.status_code == 200 and loaded.json()["run"] == record
        assert loaded.headers["cache-control"] == "no-store, private"
        assert client.get(route + "/sources", headers=headers()).json()["sources"] == []
        current = client.post(
            route + "/answer",
            headers=headers(),
            json={"question": "historicmarker gardens", "audience": audience},
        ).json()
        assert not current["answered"]
        rows = client.get(route + "/evaluation-runs", headers=headers()).json()["runs"]
        assert [row["id"] for row in rows] == [run_id]
        assert all(key not in rows[0] for key in ["checks", "report", "knowledge_snapshot"])
        assert (
            client.delete(
                route + "/evaluation-runs/" + run_id, headers=headers("a-viewer")
            ).status_code
            == 403
        )
        assert client.delete(route + "/evaluation-runs/" + run_id, headers=headers()).json() == {
            "removed": True
        }
    with workspace(path) as client:
        assert client.get(route + "/evaluation-runs", headers=headers()).json()["runs"] == []
        assert (
            client.get(route + "/evaluation-runs/" + run_id, headers=headers()).status_code == 404
        )


def test_source_capture_is_consistent_when_sources_change_between_cases(tmp_path, monkeypatch):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    source = store.add("a", "documents", "Fictional capture", "text", [TEXT], customer_safe=True)
    original = CapturedSources.answer
    calls = []

    def answer(self, tenant, agent, question, *, customer=False):
        result = original(self, tenant, agent, question, customer=customer)
        calls.append(result)
        if len(calls) == 1:
            store.remove(tenant, agent, source["id"])
        return result

    monkeypatch.setattr(CapturedSources, "answer", answer)
    payload = body(audience="customer")
    payload["checks"]["cases"] *= 2
    payload["checks"]["cases"][1] = {**payload["checks"]["cases"][1], "id": "second-check"}
    history = EvaluationRuns(store.path)
    record = history.record(
        store, "a", "documents", SavedSetInput.model_validate(payload), "reviewer"
    )
    assert record["passed"] == 2 and len(calls) == 2
    assert store.list_sources("a", "documents") == []
    assert record["knowledge_snapshot"]["sources"][0]["id"] == source["id"]
    assert all(result["sources"][0]["excerpt"] == TEXT for result in calls)


def test_snapshot_revisions_track_approval_and_captured_scope(tmp_path):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add("a", "documents", "Fictional capture", "text", [TEXT])
    first = store.capture("a", "documents")
    assert not first.answer("a", "documents", "historicmarker gardens", customer=True)["answered"]
    store.add("a", "documents", "Fictional capture", "text", [TEXT], customer_safe=True)
    second = store.capture("a", "documents")
    assert first.manifest()["revision"] != second.manifest()["revision"]
    assert second.answer("a", "documents", "historicmarker gardens", customer=True)["answered"]
    assert not second.answer("a", "documents", "🌴🌴🌴")["answered"]
    with pytest.raises(PolicyViolationError):
        second.answer("b", "documents", "historicmarker gardens")


@pytest.mark.parametrize(
    "patch",
    [
        {"report": {}},
        {"tenant": "b"},
        {"created_by": "forged"},
        {"name": " "},
        {"name": "x" * 101},
        {"checks": {**body()["checks"], "agent_id": "marketing"}},
        {"checks": {**body()["checks"], "cases": []}},
    ],
)
def test_invalid_or_forged_runs_are_not_saved(tmp_path, patch):
    with workspace(tmp_path / "sources.sqlite3") as client:
        route = f"{BASE}/documents/evaluation-runs"
        assert client.post(route, headers=headers(), json={**body(), **patch}).status_code == 422
        assert client.get(route, headers=headers()).json()["runs"] == []


def test_saved_history_requires_auth_and_preview_stays_read_only(tmp_path):
    with workspace(tmp_path / "sources.sqlite3") as client:
        route = f"{BASE}/documents/evaluation-runs"
        for method, suffix in [
            ("GET", ""),
            ("POST", ""),
            ("GET", "/unknown"),
            ("DELETE", "/unknown"),
        ]:
            assert client.request(method, route + suffix).status_code == 401
        assert client.post(route, headers=headers("a-viewer"), json=body()).status_code == 403
        assert client.get(f"{BASE}/unknown/evaluation-runs", headers=headers()).status_code == 404
        assert (
            client.post(
                f"{BASE}/documents/evaluate", headers=headers("a-viewer"), json=body()["checks"]
            ).status_code
            == 200
        )
        assert client.get(route, headers=headers()).json()["runs"] == []


def test_run_capacity_is_atomic_and_deletion_frees_a_slot(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge.evaluation.history.MAX_SAVED_RUNS", 3)
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    history = EvaluationRuns(store.path)
    payload = SavedSetInput.model_validate(body())

    def save(_):
        try:
            return history.record(store, "a", "documents", payload, "reviewer")
        except ConflictError:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        records = [row for row in pool.map(save, range(8)) if row is not None]
    assert len(records) == len(history.list_runs("a", "documents")) == 3
    history.remove("a", "documents", records[0]["id"])
    with pytest.raises(NotFoundError):
        history.remove("a", "documents", records[0]["id"])
    assert history.record(store, "a", "documents", payload, "reviewer")["id"] not in [
        row["id"] for row in records
    ]
    with pytest.raises(DomainValidationError):
        history.record(store, "a", "marketing", payload, "reviewer")
