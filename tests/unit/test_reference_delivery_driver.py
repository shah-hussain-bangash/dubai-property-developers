"""One-shot reference delivery protocol; real receiver boundaries have separate tests."""

import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest

from integrations.maintenance.contracts import DeliveryOutcome
from integrations.maintenance.delivery import ReferenceAttempt, deliver_reference
from tests.unit.test_maintenance_reference import client
from tests.unit.test_maintenance_reference import receiver as receiver


class Attempts:
    def __init__(self, item):
        self.value = ReferenceAttempt(uuid4(), uuid4(), item, True)
        self.saved = []
        self.authorizations = 0

    async def begin(self):
        value = self.value
        self.value = replace(value, new=False)
        return value

    async def authorize(self, attempt):
        self.authorizations += 1

    async def record(self, attempt, outcome):
        self.saved.append(outcome)
        self.value = replace(self.value, receipt=outcome.receipt)
        return outcome


@pytest.mark.asyncio
async def test_committed_reference_receipt_replays_without_another_http_request(receiver):
    c = receiver
    backend = Attempts(c.item)
    methods = []
    transport = httpx.ASGITransport(app=c.app)

    async def wire(request):
        methods.append(request.method)
        return await transport.handle_async_request(request)

    sender = client(c, httpx.MockTransport(wire))
    try:
        first = await deliver_reference(backend, sender)
        assert first.state == "confirmed_reference"
        assert await deliver_reference(backend, sender) == first
        assert methods == ["GET", "POST"] and backend.authorizations == 1
    finally:
        await sender.aclose()


@pytest.mark.asyncio
async def test_receipt_record_failure_and_restart_only_reconciles(receiver):
    c = receiver
    backend = Attempts(c.item)
    save = backend.record
    backend.record = AsyncMock(side_effect=RuntimeError("Synthetic commit failure"))
    methods = []
    transport = httpx.ASGITransport(app=c.app)

    async def wire(request):
        methods.append(request.method)
        return await transport.handle_async_request(request)

    sender = client(c, httpx.MockTransport(wire))
    try:
        with pytest.raises(RuntimeError):
            await deliver_reference(backend, sender)
        backend.record = save
        assert (await deliver_reference(backend, sender)).state == "confirmed_reference"
        assert methods == ["GET", "POST", "GET"]
    finally:
        await sender.aclose()


@pytest.mark.asyncio
async def test_interrupted_claim_without_receiver_order_is_uncertain_not_a_new_send(receiver):
    backend = Attempts(receiver.item)
    await backend.begin()  # Simulates a process stopping after durable claim commit.
    methods = []

    def wire(request):
        methods.append(request.method)
        return httpx.Response(404)

    sender = client(receiver, httpx.MockTransport(wire))
    try:
        assert (await deliver_reference(backend, sender)).state == "uncertain"
        assert methods == ["GET"]
    finally:
        await sender.aclose()


@pytest.mark.asyncio
async def test_completion_between_claim_and_authorization_never_sends_again(receiver):
    backend = Attempts(receiver.item)
    receipt = receiver.store.accept(receiver.item)
    backend.authorize = AsyncMock(return_value=receipt)
    methods = []
    sender = client(
        receiver,
        httpx.MockTransport(lambda request: methods.append(request.method) or httpx.Response(404)),
    )
    try:
        result = await deliver_reference(backend, sender)
        assert result.receipt == receipt and result.state == "confirmed_reference"
        assert methods == [] and backend.saved == []
    finally:
        await sender.aclose()


@pytest.mark.parametrize("kind", ["identity", "owner", "flag", "organization", "cached_binding"])
@pytest.mark.asyncio
async def test_invalid_attempt_or_receipt_fails_before_network(receiver, kind):
    backend = Attempts(receiver.item)
    change = {
        "identity": {"id": UUID(int=0)},
        "owner": {"owner": UUID(int=0)},
        "flag": {"new": 1},
        "organization": {"order": receiver.item.model_copy(update={"organization_id": uuid4()})},
    }
    if kind == "cached_binding":
        receipt = receiver.store.accept(receiver.item).model_copy(update={"work_order_id": uuid4()})
        change[kind] = {"receipt": receipt}
    backend.value = replace(backend.value, **change[kind])
    methods = []
    sender = client(
        receiver, httpx.MockTransport(lambda r: methods.append(r.method) or httpx.Response(500))
    )
    try:
        with pytest.raises(ValueError):
            await deliver_reference(backend, sender)
        assert methods == []
    finally:
        await sender.aclose()


@pytest.mark.parametrize(
    "kind",
    [
        "confirmed_without_receipt",
        "uncertain_with_receipt",
        "conflict_with_receipt",
        "wrong_binding",
    ],
)
@pytest.mark.asyncio
async def test_invalid_provider_outcomes_are_never_saved_as_confirmed(receiver, monkeypatch, kind):
    receipt = receiver.store.accept(receiver.item)
    outcome = DeliveryOutcome(state="confirmed_reference", receipt=receipt)
    if kind == "confirmed_without_receipt":
        outcome = DeliveryOutcome(state="confirmed_reference")
    elif kind in {"uncertain_with_receipt", "conflict_with_receipt"}:
        outcome = DeliveryOutcome(state=kind.split("_")[0], receipt=receipt)
    else:
        outcome = DeliveryOutcome(
            state="confirmed_reference",
            receipt=receipt.model_copy(update={"draft_proof": "2" * 64}),
        )
    sender = client(receiver)
    monkeypatch.setattr(sender, "deliver", AsyncMock(return_value=outcome))
    backend = Attempts(receiver.item)
    try:
        with pytest.raises(ValueError):
            await deliver_reference(backend, sender)
        assert backend.saved == []
    finally:
        await sender.aclose()


@pytest.mark.asyncio
async def test_denied_authorization_or_cancellation_does_not_save_an_outcome(receiver, monkeypatch):
    sender = client(receiver)
    call = AsyncMock(side_effect=asyncio.CancelledError)
    monkeypatch.setattr(sender, "deliver", call)
    backend = Attempts(receiver.item)
    backend.authorize = AsyncMock(side_effect=PermissionError("Synthetic revocation"))
    try:
        with pytest.raises(PermissionError):
            await deliver_reference(backend, sender)
        call.assert_not_called()
        fresh = Attempts(receiver.item)
        with pytest.raises(asyncio.CancelledError):
            await deliver_reference(fresh, sender)
        assert fresh.saved == []
        with pytest.raises(ValueError):
            await deliver_reference(fresh, object())
    finally:
        await sender.aclose()
