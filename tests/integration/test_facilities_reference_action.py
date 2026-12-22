"""Explicit local reference POST through real session/CSRF/approval/storage boundaries."""

import asyncio
import os
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa

from database.models.facilities import FacilitiesGrant
from database.models.governance import AuditLog
from database.models.job_outbox import JobOutbox
from database.models.tool_execution import ToolExecutionLedger
from database.repositories.facilities_reference_tracking import FacilitiesReferenceTracking
from integrations.maintenance.client import ReferenceMaintenanceClient
from tests.integration.test_facilities_assignment import assignment_case as assignment_case
from tests.integration.test_facilities_http import ORIGIN, PREFIX, private
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_reference_delivery import delivery_case as delivery_case
from tests.integration.test_facilities_reference_intents import intent_case as intent_case
from tests.integration.test_facilities_reference_tracking import application
from tests.integration.test_facilities_work_orders import draft_case as draft_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


@pytest.fixture
async def action_case(delivery_case):
    d = delivery_case
    sender = d.client()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application(d, receiver=sender)), base_url=ORIGIN
        ) as wire:
            wire.cookies.set(
                "__Host-dpd_member_" + d.c.f.actor.organization_id.hex,
                d.c.f.issued.token,
                domain="facilities.example.com",
                path="/",
            )
            csrf = (await wire.get(PREFIX + "/session/csrf")).json()["csrf_token"]
            yield SimpleNamespace(
                d=d,
                client=wire,
                url=PREFIX + "/facilities/incidents/" + str(d.c.incident) + "/reference-delivery",
                body=d.c.command.model_dump(mode="json"),
                headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
            )
    finally:
        await sender.aclose()


async def test_reference_post_saves_once_and_replays_receipt_without_resend(action_case):
    c = action_case
    first = await c.client.post(c.url, headers=c.headers, json=c.body)
    assert first.status_code == 200, first.text
    private(first)
    data = first.json()
    assert data["read_only"] is False and data["operational_dispatch"] is False
    assert (
        data["tracking"]["state"] == "reference_received"
        and data["outcome"] == "confirmed_reference"
    )
    assert c.d.methods == ["GET", "POST"]
    assert (await c.client.post(c.url, headers=c.headers, json=c.body)).json() == data
    assert c.d.methods == ["GET", "POST"]
    async with c.d.c.f.c.factory() as session:
        records = list(
            (
                await session.scalars(
                    sa.select(ToolExecutionLedger).where(
                        ToolExecutionLedger.organization_id == c.d.c.f.actor.organization_id
                    )
                )
            ).all()
        )
        assert len(records) == 1 and records[0].state == "completed"
        outbox = await session.scalar(
            sa.select(JobOutbox).where(JobOutbox.organization_id == c.d.c.f.actor.organization_id)
        )
        assert outbox.status == "held_reference" and outbox.publish_attempts == 0


async def test_existing_unresolved_reference_post_is_read_only_reconciliation(action_case):
    c = action_case
    await c.d.backend().begin()
    for _ in range(2):
        response = await c.client.post(c.url, headers=c.headers, json=c.body)
        assert response.status_code == 200, response.text
        assert (
            response.json()["outcome"] == "uncertain"
            and response.json()["tracking"]["state"] == "uncertain"
        )
    assert c.d.methods == ["GET", "GET"]


async def test_lost_http_ack_after_receipt_commit_never_repeats_receiver_write(
    action_case, monkeypatch
):
    c = action_case
    original = FacilitiesReferenceTracking.tracking
    calls = []

    async def lose_once(self, actor, id_):
        calls.append(True)
        if len(calls) == 1:
            raise RuntimeError("Synthetic response failure after durable receipt")
        return await original(self, actor, id_)

    monkeypatch.setattr(FacilitiesReferenceTracking, "tracking", lose_once)
    assert (await c.client.post(c.url, headers=c.headers, json=c.body)).status_code == 503
    assert c.d.methods == ["GET", "POST"]
    recovered = await c.client.post(c.url, headers=c.headers, json=c.body)
    assert recovered.status_code == 200 and recovered.json()["outcome"] == "confirmed_reference"
    assert c.d.methods == ["GET", "POST"]


async def assert_held_attempt(c, state, outcomes):
    """Read actual committed rows; no test-only reset or retry of a held intent."""
    org = c.d.c.f.actor.organization_id
    async with c.d.c.f.c.factory() as session:
        rows = list(
            (
                await session.scalars(
                    sa.select(ToolExecutionLedger).where(ToolExecutionLedger.organization_id == org)
                )
            ).all()
        )
        assert len(rows) == 1 and rows[0].state == state
        assert (rows[0].result_json is not None) == (state == "completed")
        outbox = await session.scalar(sa.select(JobOutbox).where(JobOutbox.organization_id == org))
        assert outbox.status == "held_reference" and outbox.publish_attempts == 0
        actual = list(
            (
                await session.scalars(
                    sa.select(AuditLog.outcome).where(
                        AuditLog.organization_id == org,
                        AuditLog.action.like("facilities.reference_attempt_%"),
                    )
                )
            ).all()
        )
        assert sorted(actual) == sorted(outcomes)


async def test_overlapping_http_commands_read_while_first_delivery_is_in_flight(
    action_case, monkeypatch
):
    c = action_case
    entered, release = asyncio.Event(), asyncio.Event()
    deliver = ReferenceMaintenanceClient.deliver

    async def paused(sender, order):
        entered.set()
        await release.wait()
        return await deliver(sender, order)

    monkeypatch.setattr(ReferenceMaintenanceClient, "deliver", paused)
    first = asyncio.create_task(c.client.post(c.url, headers=c.headers, json=c.body))
    try:
        async with asyncio.timeout(3):
            await entered.wait()
            concurrent = await c.client.post(c.url, headers=c.headers, json=c.body)
        assert concurrent.status_code == 200, concurrent.text
        assert concurrent.json()["outcome"] == "uncertain"
        assert c.d.methods == ["GET"]  # existing claim only reconciles; no reference exists yet
        await assert_held_attempt(c, "uncertain", ["in_progress", "uncertain"])
        release.set()
        completed = await first
        assert completed.status_code == 200 and completed.json()["outcome"] == "confirmed_reference"
        for _ in range(2):
            replay = await c.client.post(c.url, headers=c.headers, json=c.body)
            assert replay.status_code == 200 and replay.json() == completed.json()
        assert c.d.methods == ["GET", "GET", "POST"]
        await assert_held_attempt(c, "completed", ["in_progress", "uncertain", "completed"])
    finally:
        release.set()
        if not first.done():
            first.cancel()
        await asyncio.gather(first, return_exceptions=True)


@pytest.mark.parametrize("interruption", ["route_deadline", "request_cancelled"])
async def test_http_interruption_after_receiver_acceptance_recovers_by_read_only(
    action_case, monkeypatch, interruption
):
    c = action_case
    accepted, hold = asyncio.Event(), asyncio.Event()
    deliver = ReferenceMaintenanceClient.deliver
    receipts = []

    async def paused(sender, order):
        outcome = await deliver(sender, order)
        assert outcome.state == "confirmed_reference"
        receipts.append(outcome.receipt)
        accepted.set()
        await hold.wait()  # actual receiver committed, but API has not recorded its receipt
        return outcome

    monkeypatch.setattr(ReferenceMaintenanceClient, "deliver", paused)
    first = asyncio.create_task(c.client.post(c.url, headers=c.headers, json=c.body))
    try:
        async with asyncio.timeout(3):
            await accepted.wait()
        if interruption == "request_cancelled":
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
        else:
            async with asyncio.timeout(7):
                response = await first
            assert response.status_code == 503
            private(response)
        assert c.d.methods == ["GET", "POST"]
        await assert_held_attempt(c, "in_progress", ["in_progress"])
        # Rebuild API composition/client: recover using committed database/receiver state,
        # not the failed request's response or an in-memory execution result.
        sender = c.d.client()
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=application(c.d, receiver=sender)),
                base_url=ORIGIN,
                cookies=c.client.cookies,
            ) as recovered:
                csrf = (await recovered.get(PREFIX + "/session/csrf")).json()["csrf_token"]
                response = await recovered.post(
                    c.url, headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}, json=c.body
                )
                assert response.status_code == 200, response.text
                private(response)
                data = response.json()
                assert data["outcome"] == "confirmed_reference"
                assert data["tracking"]["receipt_id"] == str(receipts[0].external_order_id)
                assert data["operational_dispatch"] is False
                assert c.d.methods == ["GET", "POST", "GET"]
                assert (
                    await recovered.post(
                        c.url, headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}, json=c.body
                    )
                ).json() == data
                assert c.d.methods == ["GET", "POST", "GET"]
        finally:
            await sender.aclose()
        await assert_held_attempt(c, "completed", ["in_progress", "completed"])
    finally:
        hold.set()
        if not first.done():
            first.cancel()
        await asyncio.gather(first, return_exceptions=True)


@pytest.mark.parametrize("revocation", ["session", "work_grant"])
async def test_http_revocation_during_delivery_denies_receipt_commit_and_replay(
    action_case, monkeypatch, revocation
):
    c = action_case
    deliver = ReferenceMaintenanceClient.deliver
    receipts = []

    async def revoked(sender, order):
        outcome = await deliver(sender, order)
        assert outcome.state == "confirmed_reference"
        receipts.append(outcome.receipt)
        org = c.d.c.f.actor.organization_id
        if revocation == "session":
            await c.d.c.f.s.store.revoke(c.d.c.f.issued.token, organization_id=org)
        else:
            async with c.d.c.f.c.factory() as session, session.begin():
                await session.execute(
                    sa.update(FacilitiesGrant)
                    .where(
                        FacilitiesGrant.organization_id == org,
                        FacilitiesGrant.permission == "work",
                    )
                    .values(active=False, version=2)
                )
        return outcome

    monkeypatch.setattr(ReferenceMaintenanceClient, "deliver", revoked)
    response = await c.client.post(c.url, headers=c.headers, json=c.body)
    assert response.status_code in {401, 403, 409}, response.text
    private(response)
    assert (
        len(receipts) == 1
        and c.d.store.lookup(receipts[0].organization_id, receipts[0].source_reference)
        == receipts[0]
    )
    await assert_held_attempt(c, "in_progress", ["in_progress"])
    replay = await c.client.post(c.url, headers=c.headers, json=c.body)
    assert replay.status_code in {401, 403, 409}, replay.text
    assert c.d.methods == ["GET", "POST"]  # no authority to reconcile or send again
    await assert_held_attempt(c, "in_progress", ["in_progress"])


@pytest.mark.parametrize(
    "kind",
    [
        "csrf",
        "origin",
        "confirmation",
        "provider_url",
        "proof",
        "review",
        "version",
        "no_review",
        "revoked",
    ],
)
async def test_reference_post_rejects_unapproved_inputs_and_access_without_io(action_case, kind):
    c = action_case
    body = dict(c.body)
    headers = dict(c.headers)
    expected = 422
    if kind == "csrf":
        headers.pop("X-CSRF-Token")
        expected = 403
    elif kind == "origin":
        headers["Origin"] = "https://wrong.example.com"
        expected = 403
    elif kind == "confirmation":
        body["reference_only_confirmed"] = False
    elif kind == "provider_url":
        body["receiver_url"] = "https://external.example.com/jobs"
    elif kind == "proof":
        body["draft_proof"] = "2" * 64
        expected = 409
    elif kind == "review":
        body["assignment_review_id"] = str(uuid4())
        expected = 409
    elif kind == "version":
        body["version"] = 2
        expected = 409
    elif kind == "no_review":
        async with c.d.c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(
                    FacilitiesGrant.organization_id == c.d.c.f.actor.organization_id,
                    FacilitiesGrant.permission == "review",
                )
                .values(active=False, version=2)
            )
        expected = 403
    else:
        org = c.d.c.f.actor.organization_id
        await c.d.c.f.s.store.revoke(c.d.c.f.issued.token, organization_id=org)
        expected = 401
    response = await c.client.post(c.url, headers=headers, json=body)
    assert response.status_code == expected, response.text
    assert c.d.methods == []
    async with c.d.c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(ToolExecutionLedger)
                .where(ToolExecutionLedger.organization_id == c.d.c.f.actor.organization_id)
            )
            == 0
        )
