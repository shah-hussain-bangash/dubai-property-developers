"""Private attachment transport contracts; storage authority is tested separately."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from apps.api.app.facilities_http import create_mock_facilities_routes
from apps.api.app.facilities_repair_evidence_http import repair_evidence_routes
from database.repositories.facilities_repair_evidence import PrivateRepairText, RepairFile
from tests.unit.test_facilities_repair_evidence import evidence as evidence
from tests.unit.test_facilities_repairs import repairs as repairs


@pytest.mark.parametrize(
    "enabled,repairs_enabled", [(None, True), (1, True), ("true", True), (True, False)]
)
def test_private_file_transport_requires_separate_explicit_opt_in(
    evidence, enabled, repairs_enabled
):
    e = evidence
    with pytest.raises(ValueError, match="evidence"):
        create_mock_facilities_routes(
            store=e.c.repo,
            get_actor=AsyncMock(),
            repairs_enabled=repairs_enabled,
            repair_evidence_enabled=enabled,
            reference_cipher=e.store._file_cipher,
        )


def test_attachment_routes_absent_by_default_and_factory_reuses_authority(evidence):
    e = evidence
    router = create_mock_facilities_routes(store=e.c.repo, get_actor=AsyncMock())
    assert not any("/files" in route.path for route in router.routes)
    store = e.c.repo.repair_evidence(cipher=e.store._file_cipher)
    assert store._factory is e.c.repo._factory and store._authority is e.c.repo._authority
    enabled = create_mock_facilities_routes(
        store=e.c.repo,
        get_actor=AsyncMock(),
        repairs_enabled=True,
        repair_evidence_enabled=True,
        reference_cipher=e.store._file_cipher,
    )
    app = FastAPI()
    app.include_router(enabled)
    assert (
        sum(len(methods) for path, methods in app.openapi()["paths"].items() if "/files" in path)
        == 3
    )


@pytest.mark.asyncio
async def test_attachment_json_is_private_bounded_and_server_actor_bound(evidence):
    e = evidence
    file = RepairFile(
        uuid4(), e.c.worker.organization_id, e.parent.id, 1, "fixture.txt", 24, datetime.now(UTC)
    )
    e.store.attach = AsyncMock(return_value=file)
    e.store.list_files = AsyncMock(return_value=[file])
    e.store.read = AsyncMock(return_value=PrivateRepairText(file, b"<script>fixture</script>"))

    async def actor():
        return e.c.worker

    app = FastAPI()
    app.include_router(repair_evidence_routes(store=e.store, get_actor=actor))
    url = f"/incidents/{e.c.incident}/repair-submissions/{e.parent.id}/files"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://fixture.example.com"
    ) as wire:
        saved = await wire.post(url, json=e.item.model_dump(mode="json"))
        assert saved.status_code == 200 and saved.json()["file"]["id"] == str(file.id)
        e.store.attach.assert_awaited_once_with(e.c.worker, e.c.incident, e.item)
        listed = await wire.get(url)
        assert listed.status_code == 200 and "text" not in listed.json()
        read = await wire.get(url + "/" + str(file.id))
        assert read.json()["text"] == "<script>fixture</script>"
        for response in (saved, listed, read):
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["content-type"] == "application/json"
            assert "default-src 'none'" in response.headers["content-security-policy"]
            assert response.json()["actor_id"] == str(e.c.worker.user_id)
            assert response.json()["organization_id"] == str(e.c.worker.organization_id)
            assert response.json()["incident_closed"] is False
            assert all(
                key not in response.text
                for key in ("ciphertext", "key_id", "input_digest", "uploaded_by", "content_base64")
            )
        for method, path, body, status in [
            ("GET", url + "?retry=1", None, 400),
            ("GET", url, b"{}", 400),
            ("GET", url + "/" + str(file.id) + "?retry=1", None, 400),
            ("GET", url + "/" + str(file.id), b"{}", 400),
            ("GET", url + "/BAD", None, 422),
        ]:
            denied = await wire.request(method, path, content=body)
            assert denied.status_code == status and denied.headers["cache-control"] == "no-store"
        changed = await wire.post(
            url.replace(str(e.parent.id), str(uuid4())), json=e.item.model_dump(mode="json")
        )
        assert changed.status_code == 422
        assert e.store.attach.await_count == 1


@pytest.mark.parametrize(
    "store,actor", [(object(), AsyncMock()), (None, AsyncMock()), (object(), None)]
)
def test_private_file_router_rejects_untrusted_composition(store, actor):
    with pytest.raises(ValueError):
        repair_evidence_routes(store=store, get_actor=actor)
