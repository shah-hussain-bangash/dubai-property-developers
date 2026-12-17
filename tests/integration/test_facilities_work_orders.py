"""Permission-eligible draft preparation, never dispatch or approved assignment."""

import asyncio
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from core.exceptions.errors import AuthorizationError
from database.models.facilities import FacilitiesGrant, FacilitiesWorkOrder
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.models.organization_membership import OrganizationMembership
from database.repositories.account_sessions import users
from database.repositories.facilities_work_orders import FacilitiesWorkOrders
from database.repositories.organization_setup import approval_users
from schemas.facilities.provisioning import ChangeGrant
from schemas.facilities.work_orders import PrepareWorkOrder
from tests.integration.test_facilities_assessment import manual
from tests.integration.test_facilities_http import INCIDENTS, payload, private
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import command
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


@pytest.fixture
async def draft_case(http_case, provision_case):
    c, p = http_case, provision_case
    assert c.f.actor == p.f.actor
    grant = await p.store.change_grant(
        p.f.actor, ChangeGrant(**{**command(p).model_dump(), "permission": "work"})
    )
    row = (await c.client.post(INCIDENTS, headers=c.headers, json=payload(c))).json()["incident"]
    url = INCIDENTS + "/" + row["id"]
    assert (
        await c.client.post(
            url + "/assessment",
            headers=c.headers,
            json={"version": 1, "assessment": manual().model_dump()},
        )
    ).status_code == 200
    result = await c.client.post(
        url + "/decision",
        headers=c.headers,
        json={"version": 1, "decision": {"decision": "approved", "reason": "Fictional review"}},
    )
    assert result.status_code == 200, result.text
    approval = result.json()["decision_review"]["decision"]
    body = {
        "request_id": str(uuid4()),
        "version": 1,
        "approval_id": approval["id"],
        "assignee_id": str(p.user),
        "assignee_membership_version": 1,
        "work_grant_id": str(grant.id),
        "work_grant_version": 1,
    }
    yield SimpleNamespace(c=c, p=p, row=row, url=url, body=body, grant=grant)


async def test_candidates_and_draft_are_durable_scoped_and_never_dispatch(draft_case):
    d = draft_case
    c = d.c
    candidates = await c.client.get(d.url + "/workers?limit=1")
    assert candidates.status_code == 200, candidates.text
    private(candidates)
    page = candidates.json()["candidates"]
    assert len(page["items"]) == 1 and page["items"][0]["user_id"] == str(d.p.user)
    assert "email" not in page["items"][0] and page["next_after"] is None
    assert (await c.client.get(d.url + "/work-order")).json()["draft_review"]["work_order"] is None
    result = await c.client.post(d.url + "/work-order", headers=c.headers, json=d.body)
    assert result.status_code == 200, result.text
    private(result)
    assert result.json()["dispatch_authorized"] is False
    row = result.json()["draft_review"]["work_order"]
    assert row["status"] == "draft_requires_assignment_review" and row["assignee_id"] == str(
        d.p.user
    )
    assert row["proposed_action"] == manual().proposed_action
    assert row["approval_current"] is True and row["assignee_scope_current"] is True
    assert (await c.client.get(d.url + "/work-order")).json() == result.json()
    assert (
        await c.client.post(d.url + "/work-order", headers=c.headers, json=d.body)
    ).json() == result.json()
    duplicate = {**d.body, "request_id": str(uuid4())}
    assert (
        await c.client.post(d.url + "/work-order", headers=c.headers, json=duplicate)
    ).status_code == 409
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(FacilitiesWorkOrder)
                .where(FacilitiesWorkOrder.incident_id == UUID(d.row["id"]))
            )
            == 1
        )
        events = (
            await session.scalars(
                sa.select(AuditLog).where(
                    AuditLog.resource_id == d.row["id"],
                    AuditLog.action == "facilities.work_order_prepared",
                )
            )
        ).all()
        assert len(events) == 1 and events[0].details["dispatch_authorized"] is False
    # Work permission alone does not reveal incident or draft details to a proposed candidate.
    c.client.cookies.clear()
    c.client.cookies.set(
        "__Host-dpd_member_" + d.p.reporter.organization_id.hex,
        d.p.token.token,
        domain="facilities.example.com",
        path="/",
    )
    assert (await c.client.get(d.url)).status_code == 403
    assert (await c.client.get(d.url + "/work-order")).status_code == 403
    assert (await c.client.get(d.url + "/workers")).status_code == 403


@pytest.mark.parametrize(
    "kind",
    [
        "no_work_grant",
        "suspended",
        "disabled",
        "unapproved",
        "membership_changed",
        "grant_changed",
        "expired",
        "rejected",
        "stale_report",
        "foreign_approval",
    ],
)
async def test_draft_rechecks_candidate_and_source_before_write(draft_case, kind):
    d = draft_case
    c = d.c
    async with c.f.c.factory() as session, session.begin():
        if kind == "no_work_grant":
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(FacilitiesGrant.id == d.grant.id)
                .values(active=False, version=2)
            )
        elif kind == "suspended":
            await session.execute(
                sa.update(OrganizationMembership)
                .where(OrganizationMembership.user_id == d.p.user)
                .values(status="suspended", version=2)
            )
        elif kind == "membership_changed":
            await session.execute(
                sa.update(OrganizationMembership)
                .where(OrganizationMembership.user_id == d.p.user)
                .values(version=2)
            )
        elif kind == "disabled":
            await session.execute(
                users.update().where(users.c.id == d.p.user).values(is_active=False)
            )
        elif kind == "unapproved":
            await session.execute(
                approval_users.update()
                .where(approval_users.c.id == d.p.user)
                .values(
                    approval_status="pending", approval_decided_by=None, approval_decided_at=None
                )
            )
        elif kind == "grant_changed":
            await session.execute(
                sa.update(FacilitiesGrant).where(FacilitiesGrant.id == d.grant.id).values(version=2)
            )
        elif kind in {"expired", "rejected"}:
            approval = await session.get(ApprovalRequestRecord, UUID(d.body["approval_id"]))
            if kind == "expired":
                approval.expires_at = approval.decided_at - timedelta(seconds=1)
            else:
                approval.status = "rejected"
    if kind == "stale_report":
        assert (
            await c.client.post(
                d.url + "/revision",
                headers=c.headers,
                json={
                    "version": 1,
                    "report": {**payload(c)["report"], "description": "Changed fictional report"},
                },
            )
        ).status_code == 200
    if kind == "foreign_approval":
        d.body["approval_id"] = str(uuid4())
    result = await c.client.post(d.url + "/work-order", headers=c.headers, json=d.body)
    assert result.status_code in {403, 409}, result.text
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(FacilitiesWorkOrder)
                .where(FacilitiesWorkOrder.incident_id == UUID(d.row["id"]))
            )
            == 0
        )


async def test_work_permission_inherits_only_through_valid_active_hierarchy(draft_case):
    d = draft_case
    c = d.c
    await d.p.store.change_grant(
        c.f.actor,
        ChangeGrant(**{**command(d.p, location=c.f.building).model_dump(), "permission": "work"}),
    )
    await d.p.store.change_grant(
        c.f.actor,
        ChangeGrant(**{**command(d.p, active=False, version=1).model_dump(), "permission": "work"}),
    )
    response = await c.client.get(d.url + "/workers")
    assert response.status_code == 200
    items = response.json()["candidates"]["items"]
    assert len(items) == 1 and items[0]["user_id"] == str(d.p.user)
    assert items[0]["work_grant_id"] != str(d.grant.id)


async def test_saved_draft_marks_revoked_scope_and_expiry_without_mutation(draft_case):
    d = draft_case
    c = d.c
    assert (
        await c.client.post(d.url + "/work-order", headers=c.headers, json=d.body)
    ).status_code == 200
    async with c.f.c.factory() as session, session.begin():
        await session.execute(
            sa.update(FacilitiesGrant)
            .where(FacilitiesGrant.id == d.grant.id)
            .values(active=False, version=2)
        )
        approval = await session.get(ApprovalRequestRecord, UUID(d.body["approval_id"]))
        approval.expires_at = approval.decided_at - timedelta(seconds=1)
    result = await c.client.get(d.url + "/work-order")
    assert result.status_code == 200, result.text
    row = result.json()["draft_review"]["work_order"]
    assert (
        row["status"] == "draft_requires_assignment_review"
        and not row["approval_current"]
        and not row["assignee_scope_current"]
    )
    assert (
        await c.client.post(d.url + "/work-order", headers=c.headers, json=d.body)
    ).status_code == 409


async def test_concurrent_retry_and_lost_response_reconcile_one_draft(draft_case):
    d = draft_case
    c = d.c
    orders = c.f.store().work_orders()
    command_ = PrepareWorkOrder(**d.body)
    results = await asyncio.gather(
        *(orders.prepare(c.f.actor, UUID(d.row["id"]), command_) for _ in range(3))
    )
    assert results[0] == results[1] == results[2]
    original = FacilitiesWorkOrders.prepare

    async def lost(self, *args, **kwargs):
        await original(self, *args, **kwargs)
        raise RuntimeError("Synthetic lost draft response")

    with patch.object(FacilitiesWorkOrders, "prepare", lost):
        assert (
            await c.client.post(d.url + "/work-order", headers=c.headers, json=d.body)
        ).status_code == 503
    read = await c.client.get(d.url + "/work-order")
    repeat = await c.client.post(d.url + "/work-order", headers=c.headers, json=d.body)
    assert read.status_code == repeat.status_code == 200 and read.json() == repeat.json()


async def test_final_authority_failure_rolls_back_draft_and_audit(draft_case):
    d = draft_case
    c = d.c
    calls = 0

    async def authority(session, actor):
        nonlocal calls
        calls += 1
        if calls > 1:
            raise AuthorizationError("Synthetic session expiry")
        await c.f.s.store.require_request_actor(session, actor)

    orders = FacilitiesWorkOrders(c.f.c.factory, environment="test", session_authority=authority)
    with pytest.raises(AuthorizationError):
        await orders.prepare(c.f.actor, UUID(d.row["id"]), PrepareWorkOrder(**d.body))
    assert (
        await c.f.store().work_orders().get_draft(c.f.actor, UUID(d.row["id"]))
    ).work_order is None
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.resource_id == d.row["id"],
                    AuditLog.action == "facilities.work_order_prepared",
                )
            )
            == 0
        )


@pytest.mark.parametrize(
    "kind", ["csrf", "bool_version", "unknown_field", "wrong_candidate_proof", "query", "body"]
)
async def test_draft_transport_rejects_bad_requests(draft_case, kind):
    d = draft_case
    c = d.c
    headers = c.headers
    url = d.url + "/work-order"
    expected = 422
    if kind == "csrf":
        headers = {}
        expected = 403
    elif kind == "bool_version":
        d.body["version"] = True
    elif kind == "unknown_field":
        d.body["dispatch_authorized"] = True
    elif kind == "wrong_candidate_proof":
        d.body["work_grant_version"] = 2
        expected = 409
    elif kind == "query":
        url += "?organization_id=foreign"
        expected = 400
    if kind == "body":
        result = await c.client.request("GET", url, content=b"{}")
        expected = 400
    else:
        result = await c.client.post(url, headers=headers, json=d.body)
    assert result.status_code == expected, result.text
    private(result)
