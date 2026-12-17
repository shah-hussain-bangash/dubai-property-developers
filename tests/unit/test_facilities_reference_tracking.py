"""Private read projection: correct state labels and no worker/receipt secrets."""

from dataclasses import asdict
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from apps.api.app.facilities_http import create_mock_facilities_routes
from core.exceptions.errors import ConflictError
from core.security.organization_membership import SessionMembershipActor
from database.repositories.facilities_intake import FacilitiesIntake
from database.repositories.facilities_reference_tracking import (
    FacilitiesReferenceTracking,
    ReferenceTracking,
    receipt_projection,
)
from tests.unit.test_maintenance_reference import receiver as receiver
from tests.unit.test_reference_delivery_bindings import bound, row


@pytest.mark.parametrize("state", ["in_progress", "uncertain", "completed"])
def test_read_projection_has_explicit_unresolved_and_locked_states(receiver, state):
    item = receiver.item
    view = ReferenceTracking(
        item.incident_id,
        item.organization_id,
        item.incident_version,
        item.work_order_id,
        item.source_reference,
        False,
        "not_attempted",
    )
    saved = row(receiver)
    saved.state = state
    result = receipt_projection(view, saved, item, None, "fictional")
    assert (
        result.state
        == {"in_progress": "unresolved", "uncertain": "uncertain", "completed": "receipt_locked"}[
            state
        ]
    )
    assert (
        result.receipt_id is None and result.received_at is None and result.source_current is False
    )
    assert not {"owner_token", "ciphertext", "proposed_action", "request_digest"}.intersection(
        asdict(result)
    )


def test_read_projection_rejects_unconfirmed_result_and_wrong_request(receiver):
    item = receiver.item
    view = ReferenceTracking(
        item.incident_id,
        item.organization_id,
        item.incident_version,
        None,
        None,
        False,
        "not_attempted",
    )
    saved = row(receiver)
    saved.result_json = {"raw": "forbidden"}
    with pytest.raises(ConflictError):
        receipt_projection(view, saved, item, None, "fictional")
    saved.result_json = None
    saved.request_fingerprint = "2" * 64
    with pytest.raises(ConflictError):
        receipt_projection(view, saved, item, None, "fictional")


def test_tracking_requires_local_authority_and_explicit_cipher(receiver):
    with pytest.raises(ValueError):
        FacilitiesReferenceTracking(Mock(), environment="production", session_authority=Mock())
    with pytest.raises(ValueError):
        FacilitiesReferenceTracking(
            Mock(), environment="test", session_authority=Mock(), cipher=object()
        )
    assert isinstance(bound(receiver).store.reference_tracking(), FacilitiesReferenceTracking)


@pytest.mark.asyncio
async def test_tracking_route_is_get_only_and_validates_read_shape_before_repository_call():
    actor = SessionMembershipActor(uuid4(), uuid4(), 1, uuid4())
    store = FacilitiesIntake(
        Mock(side_effect=AssertionError("No unit database")),
        environment="test",
        session_authority=AsyncMock(),
    )
    id_ = uuid4()
    view = ReferenceTracking(id_, actor.organization_id, 1, None, None, False, "not_prepared")
    read = AsyncMock(return_value=view)
    store.reference_tracking = Mock(return_value=Mock(tracking=read))

    async def current():
        return actor

    app = FastAPI()
    app.include_router(create_mock_facilities_routes(store=store, get_actor=current))
    url = "/facilities/incidents/" + str(id_) + "/reference-tracking"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://fixture.example.com"
    ) as client:
        response = await client.get(url)
        assert response.status_code == 200 and response.json()["read_only"] is True
        assert response.json()["tracking"]["state"] == "not_prepared"
        read.assert_awaited_once_with(actor, id_)
        for method, path, body, expected in [
            ("GET", url + "?send=1", None, 400),
            ("GET", url, b"{}", 400),
            ("POST", url, None, 405),
            ("GET", url.replace(str(id_), "not-an-id"), None, 422),
        ]:
            assert (await client.request(method, path, content=body)).status_code == expected
        assert read.await_count == 1
