"""Repair opt-in, private page policy and typed transport contracts; no unit DB."""

import base64
import hashlib
import os
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI

from apps.api.app.facilities_http import create_mock_facilities_routes
from apps.api.app.facilities_repair_http import repair_routes
from apps.api.app.facilities_repair_workspace import SCRIPT, STYLE, repair_workspace_page
from core.security.job_encryption import JobEnvelopeCipher
from database.repositories.facilities_repairs import RepairWorkspaceView
from tests.unit.test_facilities_repairs import repairs as repairs


@pytest.mark.parametrize("flag,key", [(None, True), (1, True), ("true", True), (True, False)])
def test_repairs_require_explicit_boolean_and_existing_cipher(repairs, flag, key):
    c = repairs
    with pytest.raises(ValueError, match="Repairs"):
        create_mock_facilities_routes(
            store=c.repo,
            get_actor=AsyncMock(),
            repairs_enabled=flag,
            reference_cipher=JobEnvelopeCipher({"test": os.urandom(32)}, "test") if key else None,
        )


def test_repair_page_csp_matches_final_script_and_preserves_text_only_fields():
    response = repair_workspace_page()
    policy = response.headers["content-security-policy"]
    for value in (SCRIPT, STYLE):
        assert (
            "'sha256-" + base64.b64encode(hashlib.sha256(value.encode()).digest()).decode() + "'"
            in policy
        )
    html = response.body.decode()
    assert 'type="file"' not in html and 'id="repair-submit-confirm" type="checkbox"' in html
    assert 'id="repair-review-confirm" type="checkbox"' in html and " checked" not in html
    assert "frame-ancestors 'none'" in policy and "form-action 'none'" in policy


@pytest.mark.asyncio
async def test_repair_workspace_projection_shows_only_current_actor_actions(repairs):
    c = repairs
    c.repo._incident = AsyncMock(return_value=SimpleNamespace(status="reported"))
    first = await c.repo.workspace_view(c.worker, c.incident)
    assert first.may_submit is True and first.may_verify is False and first.latest is None
    saved = await c.repo.submit(c.worker, c.incident, c.command)
    row = next(
        call.args[0] for call in c.session.add.call_args_list if hasattr(call.args[0], "notes")
    )
    c.repo._latest_repair.return_value = row
    review = await c.repo.workspace_view(c.reviewer, c.incident)
    assert review.may_verify is True and review.may_submit is False and review.latest.id == saved.id
    c.tracking.source_current = False
    stale = await c.repo.workspace_view(c.reviewer, c.incident)
    assert stale.may_verify is False and stale.latest.id == saved.id


@pytest.mark.asyncio
async def test_repair_http_private_read_and_write_binding(repairs):
    c = repairs
    view = RepairWorkspaceView(
        c.incident,
        c.worker.organization_id,
        1,
        c.order.id,
        c.tracking.receipt_id,
        True,
        False,
        None,
    )
    c.repo.workspace_view = AsyncMock(return_value=view)

    async def actor():
        return c.worker

    app = FastAPI()
    app.include_router(repair_routes(store=c.repo, get_actor=actor))
    url = "/incidents/" + str(c.incident)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://fixture.example.com"
    ) as client:
        page = await client.get("/repairs/workspace")
        assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
        response = await client.get(url + "/repair-view")
        assert response.status_code == 200 and response.json()["actor_id"] == str(c.worker.user_id)
        assert response.json()["view"]["latest"] is None
        c.repo.workspace_view.assert_awaited_once_with(c.worker, c.incident)
        for path, content in [(url + "/repair-view?retry=1", None), (url + "/repair-view", b"{}")]:
            assert (await client.request("GET", path, content=content)).status_code == 400
        assert (
            await client.get(url.replace(str(c.incident), "BAD") + "/repair-view")
        ).status_code == 422
        saved = await client.post(
            url + "/repair-submissions", json=c.command.model_dump(mode="json")
        )
        assert saved.status_code == 200 and saved.json()["incident_closed"] is False
        assert (
            saved.json()["actor_id"] == str(c.worker.user_id) and "input_digest" not in saved.text
        )
        assert saved.headers["cache-control"] == "no-store"
        assert (
            await client.post(
                url + "/repair-submissions",
                json={**c.command.model_dump(mode="json"), "submitted_by": str(c.worker.user_id)},
            )
        ).status_code == 422
        row = next(
            call.args[0] for call in c.session.add.call_args_list if hasattr(call.args[0], "notes")
        )
        c.repo.verify = AsyncMock(return_value=c.repo._repair_view(row))
        command = {
            key: value
            for key, value in c.command.model_dump(mode="json").items()
            if key not in {"notes", "evidence_note", "request_id"}
        }
        command.update(submission_id=str(row.id), decision="verified", reason="Fictional reason")
        assert (await client.post(url + "/repair-verdicts", json=command)).status_code == 200
        assert asdict(view)["may_verify"] is False
