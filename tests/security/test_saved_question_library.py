"""Workspace question snapshots remain separate from tenant/agent knowledge."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from core.exceptions.errors import ConflictError, DomainValidationError, NotFoundError
from knowledge.agent_data.catalogue import dataset_ids
from knowledge.evaluation.saved_sets import SavedQuestionSets, SavedSetInput
from tests.security.test_assigned_source_api_isolation import BASE, headers, workspace


def body(agent="documents", audience="staff", name="Fictional checks", marker="privatecheckmarker"):
    return {
        "name": name,
        "checks": {
            "agent_id": agent,
            "audience": audience,
            "cases": [
                {
                    "id": "policy-check",
                    "question": marker + " gardens",
                    "expectation": "answer",
                    "expected_excerpt": marker + " gardens",
                }
            ],
        },
    }


@pytest.mark.parametrize("agent", dataset_ids())
@pytest.mark.parametrize("audience", ["staff", "customer"])
def test_saved_checks_survive_restart_without_becoming_sources(tmp_path, agent, audience):
    path = tmp_path / "sources.sqlite3"
    route = f"{BASE}/{agent}/question-sets"
    payload = body(agent, audience)
    with workspace(path) as client:
        saved = client.post(route, headers=headers(), json=payload)
        assert saved.status_code == 200, saved.text
        record = saved.json()["question_set"]
        assert record["created_by"] == "a-manager" and record["case_count"] == 1
        assert record["checks"] == payload["checks"]
        retry = client.post(route, headers=headers(), json=payload)
        assert retry.json() == saved.json()
        foreign = client.post(
            route,
            headers=headers("b-manager"),
            json=body(agent, audience, marker="foreigncheckmarker"),
        )
        assert foreign.status_code == 200
        set_id = record["id"]
    with workspace(path) as client:
        response = client.get(route + "/" + set_id, headers=headers("a-viewer"))
        assert response.status_code == 200 and response.json()["question_set"] == record
        assert response.headers["cache-control"] == "no-store, private"
        listed = client.get(route, headers=headers()).json()["question_sets"]
        assert [item["id"] for item in listed] == [set_id]
        assert "checks" not in listed[0]
        assert client.get(route + "/" + set_id, headers=headers("b-manager")).status_code == 404
        other = next(a for a in dataset_ids() if a != agent)
        assert (
            client.get(f"{BASE}/{other}/question-sets/{set_id}", headers=headers()).status_code
            == 404
        )
        assert (
            client.delete(f"{BASE}/{other}/question-sets/{set_id}", headers=headers()).status_code
            == 404
        )
        assert client.delete(route + "/" + set_id, headers=headers("b-manager")).status_code == 404
        for identity in ["a-manager", "b-manager"]:
            assert (
                client.get(f"{BASE}/{agent}/sources", headers=headers(identity)).json()["sources"]
                == []
            )
        answer = client.post(
            f"{BASE}/{agent}/answer",
            headers=headers(),
            json={"question": "privatecheckmarker gardens", "audience": audience},
        ).json()
        assert not answer["answered"] and answer["sources"] == []
        result = client.post(f"{BASE}/{agent}/evaluate", headers=headers(), json=record["checks"])
        assert result.status_code == 200 and result.json()["failed"] == 1
        assert result.json()["sent"] is False
        assert client.delete(route + "/" + set_id, headers=headers("a-viewer")).status_code == 403
        assert client.delete(route + "/" + set_id, headers=headers()).status_code == 200
        assert client.get(route + "/" + set_id, headers=headers()).status_code == 404
        assert len(client.get(route, headers=headers("b-manager")).json()["question_sets"]) == 1
    with workspace(path) as client:
        assert client.get(route, headers=headers()).json()["question_sets"] == []


@pytest.mark.parametrize(
    "patch",
    [
        {"name": " "},
        {"name": "x" * 101},
        {"name": "Fictional\x00name"},
        {"tenant": "tenant-b"},
        {"checks": {"agent_id": "marketing", "cases": []}},
        {"checks": {**body()["checks"], "agent_id": "marketing"}},
        {"checks": {**body()["checks"], "audience": "all"}},
    ],
)
def test_invalid_question_snapshots_are_not_saved(tmp_path, patch):
    with workspace(tmp_path / "sources.sqlite3") as client:
        route = f"{BASE}/documents/question-sets"
        assert client.post(route, headers=headers(), json={**body(), **patch}).status_code == 422
        assert client.get(route, headers=headers()).json()["question_sets"] == []


def test_library_requires_authentication_and_write_permission(tmp_path):
    with workspace(tmp_path / "sources.sqlite3") as client:
        route = f"{BASE}/documents/question-sets"
        for method, suffix in [
            ("GET", ""),
            ("GET", "/unknown"),
            ("POST", ""),
            ("DELETE", "/unknown"),
        ]:
            assert client.request(method, route + suffix).status_code == 401
        assert (
            client.post(
                route, headers={**headers("a-viewer"), "X-Dev-Roles": "admin"}, json=body()
            ).status_code
            == 403
        )
        assert (
            client.get(f"{BASE}/unknown-agent/question-sets", headers=headers()).status_code == 404
        )


def test_store_capacity_and_normalized_retry_are_atomic(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge.evaluation.saved_sets.MAX_SAVED_SETS", 3)
    store = SavedQuestionSets(tmp_path / "library.sqlite3")

    def save(index):
        try:
            return store.save(
                "a",
                "documents",
                SavedSetInput.model_validate(body(name=f"Checks {index}")),
                "first-reviewer",
            )
        except ConflictError:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(save, range(8)))
    records = [r for r in results if r is not None]
    assert len(records) == len(store.list_sets("a", "documents")) == 3
    original = records[0]
    repeated = store.save(
        "a",
        "documents",
        SavedSetInput.model_validate(body(name=" " + original["name"] + " ")),
        "later-reviewer",
    )
    assert repeated == original
    store.remove("a", "documents", original["id"])
    with pytest.raises(NotFoundError):
        store.remove("a", "documents", original["id"])
    created = store.save(
        "a", "documents", SavedSetInput.model_validate(body(name="Replacement")), "reviewer"
    )
    assert created["id"] != original["id"]
    with pytest.raises(DomainValidationError):
        store.save("a", "marketing", SavedSetInput.model_validate(body()), "reviewer")
