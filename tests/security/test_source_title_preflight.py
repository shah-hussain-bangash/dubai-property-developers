"""Invalid source titles must not trigger fetching or file extraction."""

import pytest

from tests.security.test_assigned_source_api_isolation import BASE, headers, workspace


@pytest.fixture
def import_calls(monkeypatch):
    calls = []

    def website(url):
        calls.append("website")
        return ["Fictional titlemarker gardens allow two visits."], url

    def extract(data, mime):
        calls.append(mime)
        return ["Fictional titlemarker gardens allow two visits."]

    monkeypatch.setattr("apps.api.app.api.v1.routes.agent_knowledge.import_website", website)
    monkeypatch.setattr("apps.api.app.api.v1.routes.agent_knowledge.extract_input", extract)
    return calls


def submit(client, kind, title):
    if kind == "website":
        return client.post(
            f"{BASE}/documents/sources",
            headers=headers(),
            json={
                "kind": "website",
                "title": title,
                "url": "https://example.test/fictional",
            },
        )
    return client.post(
        f"{BASE}/documents/sources",
        headers={**headers(), "Content-Type": kind},
        params={"title": title},
        content=b"Fictional input; extraction is stubbed.",
    )


@pytest.mark.parametrize("kind", ["website", "application/pdf", "text/plain", "text/markdown"])
@pytest.mark.parametrize("title", ["Fictional\x00title", "   ", "x" * 201])
def test_invalid_title_rejects_before_import_and_preserves_scoped_sources(
    tmp_path, import_calls, kind, title
):
    with workspace(tmp_path / "sources.sqlite3") as client:
        for identity in ["a-manager", "b-manager"]:
            response = client.post(
                f"{BASE}/documents/sources",
                headers=headers(identity),
                json={
                    "kind": "text",
                    "title": "Fictional existing title",
                    "text": "Fictional existing titlemarker policy.",
                    "customer_safe": True,
                },
            )
            assert response.status_code == 200, response.text
        before = {
            identity: client.get(f"{BASE}/documents/sources", headers=headers(identity)).json()
            for identity in ["a-manager", "b-manager"]
        }
        response = submit(client, kind, title)
        assert response.status_code == 422, response.text
        assert import_calls == []
        for identity, snapshot in before.items():
            assert (
                client.get(f"{BASE}/documents/sources", headers=headers(identity)).json()
                == snapshot
            )


@pytest.mark.parametrize("kind", ["website", "application/pdf", "text/plain", "text/markdown"])
def test_valid_titles_keep_trimming_unicode_and_length_boundary(tmp_path, import_calls, kind):
    with workspace(tmp_path / "sources.sqlite3") as client:
        for title in ["  Fictional title  ", "Fictional العربية 中文", "x" * 200]:
            import_calls.clear()
            response = submit(client, kind, title)
            assert response.status_code == 200, response.text
            assert response.json()["source"]["title"] == title.strip()
            assert len(import_calls) == 1
            answer = client.post(
                f"{BASE}/documents/answer",
                headers=headers("a-viewer"),
                json={"question": "titlemarker gardens"},
            )
            assert answer.status_code == 200 and answer.json()["answered"]
            assert answer.json()["sources"][0]["title"] == title.strip()
        assert (
            client.get(f"{BASE}/documents/sources", headers=headers("b-manager")).json()["sources"]
            == []
        )
