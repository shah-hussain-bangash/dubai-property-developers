"""Read-only HTTP tracking against actual PostgreSQL and durable member sessions."""

import os
import secrets
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
import sqlalchemy as sa
from fastapi import FastAPI

from apps.api.app.dependencies.membership_browser import create_mock_membership_transport
from apps.api.app.facilities_http import create_mock_facilities_routes
from core.exceptions.errors import NotFoundError
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.models.job_outbox import JobOutbox
from database.models.tool_execution import ToolExecutionLedger
from integrations.maintenance.delivery import deliver_reference
from tests.integration.test_facilities_assignment import assignment_case as assignment_case
from tests.integration.test_facilities_http import ORIGIN, PREFIX, private
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_reference_delivery import delivery_case as delivery_case
from tests.integration.test_facilities_reference_intents import intent_case as intent_case
from tests.integration.test_facilities_work_orders import draft_case as draft_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


def application(
    d, origin=ORIGIN, *, cipher=True, workspace=False, receiver=None, repairs=False, evidence=False
):
    f = d.c.f

    async def organization():
        return f.actor.organization_id

    async def guard():
        return None

    transport = create_mock_membership_transport(
        sessions=f.s.store,
        trusted_origins={f.actor.organization_id: origin},
        csrf_secret=secrets.token_bytes(32),
        get_organization=organization,
        rate_guard=guard,
        clock=lambda: f.c.clock[0],
        workspace_navigation_enabled=workspace,
    )
    app = FastAPI()
    app.include_router(transport["router"], prefix=PREFIX)
    app.include_router(
        create_mock_facilities_routes(
            store=f.store(),
            get_actor=transport["get_actor"],
            directory=f.s.store.facilities_directory(environment="test") if workspace else None,
            workspace_enabled=workspace,
            reference_cipher=d.c.cipher if cipher else None,
            repairs_enabled=repairs,
            repair_evidence_enabled=evidence,
            reference_receivers={f.actor.organization_id: receiver}
            if receiver is not None
            else None,
        ),
        prefix=PREFIX,
    )
    return app


@pytest.fixture
async def tracking_case(delivery_case):
    d = delivery_case
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application(d)), base_url=ORIGIN
    ) as client:
        client.cookies.set(
            "__Host-dpd_member_" + d.c.f.actor.organization_id.hex,
            d.c.f.issued.token,
            domain="facilities.example.com",
            path="/",
        )
        yield SimpleNamespace(
            d=d,
            client=client,
            url=PREFIX + "/facilities/incidents/" + str(d.c.incident) + "/reference-tracking",
        )


async def counts(c):
    async with c.d.c.f.c.factory() as session:
        return tuple(
            [
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(model)
                    .where(model.organization_id == c.d.c.f.actor.organization_id)
                )
                for model in (JobOutbox, ToolExecutionLedger, AuditLog)
            ]
        )


async def test_read_tracking_does_not_prepare_or_send_and_receipt_is_private(tracking_case):
    c = tracking_case
    d = c.d
    before = await counts(c)
    response = await c.client.get(c.url)
    assert response.status_code == 200, response.text
    private(response)
    assert response.json()["tracking"]["state"] == "not_attempted"
    assert await counts(c) == before and d.methods == []
    sender = d.client()
    try:
        received = await deliver_reference(d.backend(), sender)
    finally:
        await sender.aclose()
    before = await counts(c)
    methods = list(d.methods)
    for _ in range(2):
        response = await c.client.get(c.url)
        assert response.status_code == 200, response.text
        data = response.json()
        view = data["tracking"]
        assert data["read_only"] is True and data["operational_dispatch"] is False
        assert view["state"] == "reference_received" and view["receipt_id"] == str(
            received.receipt.external_order_id
        )
        assert view["source_current"] is True
        assert not any(
            key in response.text
            for key in ["owner_token", "ciphertext", "proposed_action", "request_digest"]
        )
    assert await counts(c) == before and d.methods == methods
    # Current review scope can inspect old approval state without granting new dispatch authority.
    async with d.c.f.c.factory() as session, session.begin():
        approval = await session.get(ApprovalRequestRecord, d.c.command.assignment_review_id)
        approval.expires_at = approval.decided_at - timedelta(seconds=1)
    response = await c.client.get(c.url)
    assert response.json()["tracking"]["state"] == "reference_received"
    assert response.json()["tracking"]["source_current"] is False


@pytest.mark.parametrize("kind", ["query", "body", "post", "no_cookie", "revoked"])
async def test_tracking_transport_and_access_fail_closed(tracking_case, kind):
    c = tracking_case
    before = await counts(c)
    if kind == "no_cookie":
        c.client.cookies.clear()
    elif kind == "revoked":
        org = c.d.c.f.actor.organization_id
        await c.d.c.f.s.store.revoke(c.d.c.f.issued.token, organization_id=org)
        before = await counts(c)
    response = await c.client.request(
        "POST" if kind == "post" else "GET",
        c.url + ("?send=1" if kind == "query" else ""),
        content=b"{}" if kind == "body" else None,
    )
    assert response.status_code in (
        {400} if kind in {"query", "body"} else {405} if kind == "post" else {401, 403}
    )
    assert await counts(c) == before and c.d.methods == []


async def test_tracking_unresolved_locked_and_cross_organization(delivery_case):
    d = delivery_case
    f = d.c.f
    tracking = f.store().reference_tracking(cipher=d.c.cipher)
    with pytest.raises(NotFoundError):
        await tracking.tracking(f.other, d.c.incident)
    await d.backend().begin()
    assert (await tracking.tracking(f.actor, d.c.incident)).state == "unresolved"
    sender = d.client()
    try:
        assert (await deliver_reference(d.backend(), sender)).state == "uncertain"
    finally:
        await sender.aclose()
    assert (await tracking.tracking(f.actor, d.c.incident)).state == "uncertain"
    attempt = await d.backend().begin()
    receipt = d.store.accept(attempt.order)
    from integrations.maintenance.contracts import DeliveryOutcome

    await d.backend().record(attempt, DeliveryOutcome(state="confirmed_reference", receipt=receipt))
    assert (
        await f.store().reference_tracking().tracking(f.actor, d.c.incident)
    ).state == "receipt_locked"
