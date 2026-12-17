"""Explicit trusted local receiver configuration; no default send route."""

from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

import apps.api.app.facilities_http as endpoint
from core.security.job_encryption import JobEnvelopeCipher
from core.security.organization_membership import SessionMembershipActor
from database.repositories.facilities_intake import FacilitiesIntake
from database.repositories.facilities_reference_tracking import ReferenceTracking
from integrations.maintenance.contracts import DeliveryOutcome
from tests.unit.test_maintenance_reference import client
from tests.unit.test_maintenance_reference import receiver as receiver


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["map", "client", "organization", "zero_org", "cipher"])
async def test_reference_action_rejects_untrusted_or_incomplete_configuration(receiver, kind):
    sender = client(receiver)
    store = FacilitiesIntake(Mock(), environment="test", session_authority=AsyncMock())
    options = {
        "reference_receivers": {receiver.item.organization_id: sender},
        "reference_cipher": JobEnvelopeCipher({"local": b"x" * 32}, "local"),
    }
    if kind == "map":
        options["reference_receivers"] = False
    elif kind == "client":
        options["reference_receivers"] = {receiver.item.organization_id: object()}
    elif kind == "organization":
        options["reference_receivers"] = {uuid4(): sender}
    elif kind == "zero_org":
        options["reference_receivers"] = {UUID(int=0): sender}
    else:
        options["reference_cipher"] = None
    try:
        with pytest.raises(ValueError):
            endpoint.create_mock_facilities_routes(store=store, get_actor=lambda: None, **options)
    finally:
        await sender.aclose()


@pytest.mark.asyncio
async def test_reference_action_passes_only_validated_bound_command_and_masks_internal_result(
    receiver, monkeypatch
):
    c = receiver
    sender = client(c)
    actor = SessionMembershipActor(c.item.organization_id, uuid4(), 1, uuid4())
    active = [actor]

    async def current():
        return active[0]

    store = FacilitiesIntake(
        Mock(side_effect=AssertionError("No unit database")),
        environment="test",
        session_authority=AsyncMock(),
    )
    receipt = c.store.accept(c.item)
    view = ReferenceTracking(
        c.item.incident_id,
        c.item.organization_id,
        c.item.incident_version,
        c.item.work_order_id,
        c.item.source_reference,
        True,
        "reference_received",
        receipt.external_order_id,
        receipt.received_at,
    )
    read = AsyncMock(return_value=view)
    backend = Mock()
    delivery = Mock(attempts=Mock(return_value=backend))
    store.reference_tracking = Mock(return_value=Mock(tracking=read))
    store.reference_delivery = Mock(return_value=delivery)
    drive = AsyncMock(return_value=DeliveryOutcome(state="confirmed_reference", receipt=receipt))
    monkeypatch.setattr(endpoint, "deliver_reference", drive)
    clients = {c.item.organization_id: sender}
    router = endpoint.create_mock_facilities_routes(
        store=store,
        get_actor=current,
        reference_cipher=JobEnvelopeCipher({"local": b"x" * 32}, "local"),
        reference_receivers=clients,
    )
    clients.clear()  # The router keeps an immutable snapshot of explicit configuration.
    app = FastAPI()
    app.include_router(router)
    url = "/facilities/incidents/" + str(c.item.incident_id) + "/reference-delivery"
    body = {
        "work_order_id": str(c.item.work_order_id),
        "assignment_review_id": str(c.item.assignment_review_id),
        "version": c.item.incident_version,
        "draft_proof": c.item.draft_proof,
        "reference_only_confirmed": True,
    }
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://fixture.example.com"
        ) as wire:
            response = await wire.post(url, json=body)
            assert response.status_code == 200, response.text
            data = response.json()
            assert data["read_only"] is False and data["operational_dispatch"] is False
            assert data["outcome"] == "confirmed_reference" and data["tracking"][
                "receipt_id"
            ] == str(receipt.external_order_id)
            drive.assert_awaited_once_with(backend, sender)
            assert not any(
                k in response.text for k in ["owner_token", "ciphertext", "proposed_action"]
            )
            assert (
                await wire.post(url, json={**body, "reference_only_confirmed": False})
            ).status_code == 422
            assert drive.await_count == 1
            active[0] = SessionMembershipActor(uuid4(), uuid4(), 1, uuid4())
            assert (await wire.post(url, json=body)).status_code == 403
            assert drive.await_count == 1
    finally:
        await sender.aclose()
