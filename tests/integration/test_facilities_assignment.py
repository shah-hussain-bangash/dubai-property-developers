"""Real disposable PostgreSQL assignment review; fictional reviewer attestations only."""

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
from database.repositories.facilities_work_orders import FacilitiesWorkOrders
from schemas.facilities.work_orders import ReviewAssignment
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_http import payload, private
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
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
async def assignment_case(draft_case):
    d = draft_case
    result = await d.c.client.post(d.url + "/work-order", headers=d.c.headers, json=d.body)
    assert result.status_code == 200, result.text
    draft = result.json()["draft_review"]["work_order"]
    body = {
        "work_order_id": draft["id"],
        "version": 1,
        "draft_proof": draft["draft_proof"],
        "decision": "approved",
        "reason": "Fictional assignment reason · <img src=x> · مراجعة",
        "availability_confirmed": True,
        "skills_confirmed": True,
    }
    yield SimpleNamespace(d=d, c=d.c, draft=draft, body=body, url=d.url + "/assignment-review")


@pytest.mark.parametrize("outcome", ["approved", "rejected"])
async def test_assignment_is_immutable_version_bound_and_not_dispatch_authority(
    assignment_case, outcome
):
    a = assignment_case
    c = a.c
    assert (await c.client.get(a.url)).json()["assignment_view"]["assignment_review"] is None
    a.body["decision"] = outcome
    if outcome == "rejected":
        a.body.update(availability_confirmed=False, skills_confirmed=False)
    response = await c.client.post(a.url, headers=c.headers, json=a.body)
    assert response.status_code == 200, response.text
    private(response)
    assert (
        response.json()["dispatch_authorized"] is False
        and response.json()["dispatch_connected"] is False
    )
    saved = response.json()["assignment_view"]["assignment_review"]
    assert saved["work_order_id"] == a.draft["id"] and saved["assignee_id"] == str(a.d.p.user)
    assert saved["status"] == outcome and saved["current"] == (outcome == "approved")
    assert (await c.client.get(a.url)).json() == response.json()
    assert (await c.client.post(a.url, headers=c.headers, json=a.body)).json() == response.json()
    different = {**a.body, "reason": "Different fictional review"}
    assert (await c.client.post(a.url, headers=c.headers, json=different)).status_code == 409
    async with c.f.c.factory() as session:
        record = await session.get(ApprovalRequestRecord, UUID(saved["id"]))
        assert (
            record.tool_name == "facilities.assignment_review"
            and record.payload["draft_proof"] == a.draft["draft_proof"]
        )
        source = await session.get(ApprovalRequestRecord, UUID(a.draft["approval_id"]))
        if outcome == "approved":
            assert record.expires_at <= source.expires_at
        events = (
            await session.scalars(
                sa.select(AuditLog).where(
                    AuditLog.resource_id == a.d.row["id"],
                    AuditLog.action == "facilities.assignment_reviewed",
                )
            )
        ).all()
        assert (
            len(events) == 1
            and events[0].details["dispatch_authorized"] is False
            and "reason" not in events[0].details
        )
        assert (
            await session.get(FacilitiesWorkOrder, UUID(a.draft["id"]))
        ).status == "draft_requires_assignment_review"
    # Material report changes preserve the old record and require a new draft/review.
    revised = await c.client.post(
        a.d.url + "/revision",
        headers=c.headers,
        json={
            "version": 1,
            "report": {**payload(c)["report"], "description": "Changed fictional report"},
        },
    )
    assert revised.status_code == 200
    view = (await c.client.get(a.url)).json()["assignment_view"]
    assert (
        view["current_version"] == 2
        and view["work_order_id"] is None
        and view["assignment_review"] is None
    )
    assert (await c.client.post(a.url, headers=c.headers, json=a.body)).status_code == 409


@pytest.mark.parametrize(
    "kind",
    [
        "candidate_revoked",
        "source_expired",
        "assignment_expired",
        "reviewer_revoked",
        "draft_changed",
    ],
)
async def test_assignment_currentness_rechecks_source_permission_expiry_and_exact_draft(
    assignment_case, kind
):
    a = assignment_case
    c = a.c
    result = await c.client.post(a.url, headers=c.headers, json=a.body)
    assert result.status_code == 200, result.text
    id_ = UUID(result.json()["assignment_view"]["assignment_review"]["id"])
    async with c.f.c.factory() as session, session.begin():
        if kind == "candidate_revoked":
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(FacilitiesGrant.id == a.d.grant.id)
                .values(active=False, version=2)
            )
        elif kind == "reviewer_revoked":
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(
                    FacilitiesGrant.organization_id == c.f.actor.organization_id,
                    FacilitiesGrant.permission == "review",
                )
                .values(active=False, version=2)
            )
        elif kind in {"source_expired", "assignment_expired"}:
            target = await session.get(
                ApprovalRequestRecord,
                UUID(a.draft["approval_id"]) if kind == "source_expired" else id_,
            )
            target.expires_at = target.decided_at - timedelta(seconds=1)
        else:
            await session.execute(
                sa.update(FacilitiesWorkOrder)
                .where(FacilitiesWorkOrder.id == UUID(a.draft["id"]))
                .values(work_grant_version=2)
            )
    read = await c.client.get(a.url)
    if kind == "draft_changed":
        assert read.status_code == 409
    else:
        assert read.status_code == 200, read.text
        assert read.json()["assignment_view"]["assignment_review"]["current"] is False
    assert (await c.client.post(a.url, headers=c.headers, json=a.body)).status_code in {403, 409}


async def test_unavailable_candidate_can_be_rejected_but_not_approved(assignment_case):
    a = assignment_case
    c = a.c
    async with c.f.c.factory() as session, session.begin():
        await session.execute(
            sa.update(FacilitiesGrant)
            .where(FacilitiesGrant.id == a.d.grant.id)
            .values(active=False, version=2)
        )
    assert (await c.client.post(a.url, headers=c.headers, json=a.body)).status_code == 409
    rejected = {
        **a.body,
        "decision": "rejected",
        "reason": "Fictional availability not confirmed",
        "availability_confirmed": False,
        "skills_confirmed": False,
    }
    result = await c.client.post(a.url, headers=c.headers, json=rejected)
    assert result.status_code == 200, result.text
    assert result.json()["assignment_view"]["assignment_review"]["status"] == "rejected"


async def test_work_only_candidate_cannot_read_or_approve_unassigned_draft(assignment_case):
    a = assignment_case
    c = a.c
    p = a.d.p
    c.client.cookies.clear()
    c.client.cookies.set(
        "__Host-dpd_member_" + p.reporter.organization_id.hex,
        p.token.token,
        domain="facilities.example.com",
        path="/",
    )
    assert (await c.client.get(a.url)).status_code == 403
    assert (await c.client.post(a.url, headers=c.headers, json=a.body)).status_code == 403
    with pytest.raises(AuthorizationError):
        await (
            c.f.store()
            .work_orders()
            .review_assignment(p.reporter, UUID(a.d.row["id"]), ReviewAssignment(**a.body))
        )


async def test_foreign_organization_cannot_read_assignment(assignment_case):
    a = assignment_case
    a.c.selected_org[0] = a.c.f.other.organization_id
    assert (await a.c.client.get(a.url)).status_code in {400, 401, 403}


async def test_assignment_concurrent_retry_and_lost_response_have_one_audit(assignment_case):
    a = assignment_case
    c = a.c
    store = c.f.store().work_orders()
    command = ReviewAssignment(**a.body)
    results = await asyncio.gather(
        *(store.review_assignment(c.f.actor, UUID(a.d.row["id"]), command) for _ in range(3))
    )
    assert results[0] == results[1] == results[2]
    original = FacilitiesWorkOrders.review_assignment

    async def lost(self, *args, **kwargs):
        await original(self, *args, **kwargs)
        raise RuntimeError("Synthetic lost assignment response")

    with patch.object(FacilitiesWorkOrders, "review_assignment", lost):
        assert (await c.client.post(a.url, headers=c.headers, json=a.body)).status_code == 503
    read = await c.client.get(a.url)
    repeat = await c.client.post(a.url, headers=c.headers, json=a.body)
    assert read.status_code == repeat.status_code == 200 and read.json() == repeat.json()
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.resource_id == a.d.row["id"],
                    AuditLog.action == "facilities.assignment_reviewed",
                )
            )
            == 1
        )


async def test_assignment_final_authority_failure_rolls_back_review_and_audit(assignment_case):
    a = assignment_case
    c = a.c
    calls = 0

    async def authority(session, actor):
        nonlocal calls
        calls += 1
        if calls > 1:
            raise AuthorizationError("Synthetic authority expiry")
        await c.f.s.store.require_request_actor(session, actor)

    store = FacilitiesWorkOrders(c.f.c.factory, environment="test", session_authority=authority)
    with pytest.raises(AuthorizationError):
        await store.review_assignment(c.f.actor, UUID(a.d.row["id"]), ReviewAssignment(**a.body))
    assert (await c.client.get(a.url)).json()["assignment_view"]["assignment_review"] is None
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.resource_id == a.d.row["id"],
                    AuditLog.action == "facilities.assignment_reviewed",
                )
            )
            == 0
        )


@pytest.mark.parametrize(
    "kind",
    [
        "csrf",
        "revoked",
        "false_availability",
        "string_skills",
        "bool_version",
        "wrong_order",
        "wrong_proof",
        "spoof_dispatch",
        "query",
        "read_body",
    ],
)
async def test_assignment_transport_and_review_proof_cannot_be_spoofed(assignment_case, kind):
    a = assignment_case
    c = a.c
    body = dict(a.body)
    headers = c.headers
    url = a.url
    expected = 422
    if kind == "csrf":
        headers = {}
        expected = 403
    elif kind == "revoked":
        await c.f.s.store.revoke(c.f.issued.token, organization_id=c.f.actor.organization_id)
        expected = 401
    elif kind == "false_availability":
        body["availability_confirmed"] = False
    elif kind == "string_skills":
        body["skills_confirmed"] = "true"
    elif kind == "bool_version":
        body["version"] = True
    elif kind == "wrong_order":
        body["work_order_id"] = str(uuid4())
        expected = 409
    elif kind == "wrong_proof":
        body["draft_proof"] = "2" * 64
        expected = 409
    elif kind == "spoof_dispatch":
        body["dispatch_authorized"] = True
    elif kind == "query":
        url += "?role=supervisor"
        expected = 400
    if kind == "read_body":
        response = await c.client.request("GET", url, content=b"{}")
        expected = 400
    else:
        response = await c.client.post(url, headers=headers, json=body)
    assert response.status_code == expected, response.text
    private(response)
