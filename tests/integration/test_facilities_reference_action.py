"""Explicit local reference POST through real session/CSRF/approval/storage boundaries."""

import os
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa

from database.models.facilities import FacilitiesGrant
from database.models.job_outbox import JobOutbox
from database.models.tool_execution import ToolExecutionLedger
from database.repositories.facilities_reference_tracking import FacilitiesReferenceTracking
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
