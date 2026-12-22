"""Version-bound local decisions reuse existing approval records without execution."""

import asyncio
import os
from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from core.exceptions.errors import AuthorizationError, NotFoundError
from database.models.facilities import FacilitiesGrant
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.repositories.facilities_intake import FacilitiesIntake
from schemas.facilities.models import ReviewDecision, WaterLeakReport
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


async def assessed(c):
    row = (await c.client.post(INCIDENTS, headers=c.headers, json=payload(c))).json()["incident"]
    url = INCIDENTS + "/" + row["id"]
    saved = await c.client.post(
        url + "/assessment",
        headers=c.headers,
        json={"version": 1, "assessment": manual().model_dump()},
    )
    assert saved.status_code == 200
    return row, url


def body(outcome="approved"):
    return {
        "version": 1,
        "decision": {
            "decision": outcome,
            "reason": "Fictional reviewed reason · <img src=x> · سبب",
        },
    }


@pytest.mark.parametrize("outcome", ["approved", "rejected"])
async def test_decision_is_durable_immutable_scoped_and_invalid_after_report_change(
    http_case, outcome
):
    c = http_case
    row, url = await assessed(c)
    assert (await c.client.get(url + "/decision")).json()["decision_review"]["decision"] is None
    result = await c.client.post(url + "/decision", headers=c.headers, json=body(outcome))
    assert result.status_code == 200, result.text
    private(result)
    assert (
        result.json()["dispatch_connected"] is False
        and result.json()["dispatch_authorized"] is False
    )
    saved = result.json()["decision_review"]["decision"]
    assert saved["version"] == 1 and saved["actor_id"] == str(c.f.actor.user_id)
    assert saved["location_id"] == row["location_id"] and saved["status"] == outcome
    assert saved["proposed_action"] == manual().proposed_action
    assert (await c.client.get(url + "/decision")).json() == result.json()
    assert (
        await c.client.post(url + "/decision", headers=c.headers, json=body(outcome))
    ).json() == result.json()
    different = body(outcome)
    different["decision"]["reason"] = "Changed fictional reason"
    assert (
        await c.client.post(url + "/decision", headers=c.headers, json=different)
    ).status_code == 409
    async with c.f.c.factory() as session:
        record = await session.get(ApprovalRequestRecord, UUID(saved["id"]))
        assert record.tool_name == "facilities.manual_review" and record.requested_by == str(
            c.f.actor.user_id
        )
        assert (
            record.payload["version"] == 1 and record.payload["location_id"] == row["location_id"]
        )
        assert set(record.payload) == {"incident_id", "version", "location_id", "assessment_digest"}
        assert record.expires_at - record.decided_at == timedelta(hours=48)
        events = (
            await session.scalars(
                sa.select(AuditLog).where(
                    AuditLog.resource_id == row["id"],
                    AuditLog.action == "facilities.decision_recorded",
                )
            )
        ).all()
        assert len(events) == 1 and events[0].details["dispatch_authorized"] is False
        assert "reason" not in events[0].details
    revised = await c.client.post(
        url + "/revision",
        headers=c.headers,
        json={
            "version": 1,
            "report": {**payload(c)["report"], "description": "Changed fictional report"},
        },
    )
    assert revised.status_code == 200
    current = (await c.client.get(url + "/decision")).json()["decision_review"]
    assert current["current_version"] == 2 and current["decision"] is None
    assert (
        await c.client.post(url + "/decision", headers=c.headers, json=body(outcome))
    ).status_code == 409
    async with c.f.c.factory() as session:
        assert (await session.get(ApprovalRequestRecord, UUID(saved["id"]))).status == outcome


async def test_decision_requires_current_assessment_and_reported_state(http_case):
    c = http_case
    row = (await c.client.post(INCIDENTS, headers=c.headers, json=payload(c))).json()["incident"]
    url = INCIDENTS + "/" + row["id"]
    assert (
        await c.client.post(url + "/decision", headers=c.headers, json=body())
    ).status_code == 409
    assert (
        await c.client.post(
            url + "/details",
            headers=c.headers,
            json={"version": 1, "request": {"question": "Fictional missing detail?"}},
        )
    ).status_code == 200
    pending = body()
    pending["version"] = 2
    assert (
        await c.client.post(url + "/decision", headers=c.headers, json=pending)
    ).status_code == 409


@pytest.mark.parametrize("kind", ["expired", "tampered"])
async def test_expired_or_mismatched_approval_cannot_be_replayed(http_case, kind):
    c = http_case
    _, url = await assessed(c)
    result = await c.client.post(url + "/decision", headers=c.headers, json=body())
    id_ = UUID(result.json()["decision_review"]["decision"]["id"])
    async with c.f.c.factory() as session, session.begin():
        row = await session.get(ApprovalRequestRecord, id_)
        if kind == "expired":
            row.expires_at = row.decided_at - timedelta(seconds=1)
        else:
            row.payload = {**row.payload, "location_id": str(uuid4())}
    read = await c.client.get(url + "/decision")
    if kind == "expired":
        assert (
            read.status_code == 200
            and read.json()["decision_review"]["decision"]["status"] == "expired"
        )
    else:
        assert read.status_code == 409
    assert (
        await c.client.post(url + "/decision", headers=c.headers, json=body())
    ).status_code == 409


async def test_reporter_cannot_decide_and_revoked_reviewer_cannot_retry(provision_case):
    p = provision_case
    await p.store.change_grant(p.f.actor, command(p))
    store = p.f.store()
    row = await store.report(
        p.reporter, uuid4(), WaterLeakReport(location_id=p.f.unit, description="Fictional pipe")
    )
    await store.assess(p.f.actor, row.id, 1, manual())
    decision = ReviewDecision(**body()["decision"])
    with pytest.raises(AuthorizationError):
        await store.decide(p.reporter, row.id, 1, decision)
    saved = await store.decide(p.f.actor, row.id, 1, decision)
    assert (await store.decision(p.reporter, row.id)).decision == saved
    with pytest.raises(NotFoundError):
        await store.decision(p.f.other, row.id)
    async with p.f.c.factory() as session, session.begin():
        await session.execute(
            sa.update(FacilitiesGrant)
            .where(
                FacilitiesGrant.organization_id == p.f.actor.organization_id,
                FacilitiesGrant.permission == "review",
            )
            .values(active=False)
        )
    with pytest.raises(AuthorizationError):
        await store.decide(p.f.actor, row.id, 1, decision)


async def test_concurrent_identical_decisions_have_one_record_and_audit(facilities_case):
    c = facilities_case
    row = await c.store().report(
        c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Fictional pipe")
    )
    await c.store().assess(c.actor, row.id, 1, manual())
    decision = ReviewDecision(**body()["decision"])
    results = await asyncio.gather(
        *(c.store().decide(c.actor, row.id, 1, decision) for _ in range(3))
    )
    assert results[0] == results[1] == results[2]
    async with c.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(ApprovalRequestRecord)
                .where(ApprovalRequestRecord.correlation_id == str(row.id))
            )
            == 1
        )
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.resource_id == str(row.id),
                    AuditLog.action == "facilities.decision_recorded",
                )
            )
            == 1
        )


@pytest.mark.parametrize(
    "kind",
    [
        "csrf",
        "revoked",
        "no_grant",
        "bool_version",
        "extra",
        "blank",
        "choice",
        "query",
        "read_body",
    ],
)
async def test_decision_rejects_bad_requests_without_creating_record(http_case, kind):
    c = http_case
    row, url = await assessed(c)
    url += "/decision"
    request = body()
    headers = c.headers
    expected = 422
    if kind == "csrf":
        headers = {}
        expected = 403
    elif kind == "revoked":
        await c.f.s.store.revoke(c.f.issued.token, organization_id=c.f.actor.organization_id)
        expected = 401
    elif kind == "no_grant":
        async with c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(
                    FacilitiesGrant.organization_id == c.f.actor.organization_id,
                    FacilitiesGrant.permission == "review",
                )
                .values(active=False)
            )
        expected = 403
    elif kind == "bool_version":
        request["version"] = True
    elif kind == "extra":
        request["decision"]["dispatch_authorized"] = True
    elif kind == "blank":
        request["decision"]["reason"] = "   "
    elif kind == "choice":
        request["decision"]["decision"] = "dispatch"
    elif kind == "query":
        url += "?role=supervisor"
        expected = 400
    if kind == "read_body":
        result = await c.client.request("GET", url, content=b"{}")
        expected = 400
    else:
        result = await c.client.post(url, headers=headers, json=request)
    assert result.status_code == expected, result.text
    private(result)
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(ApprovalRequestRecord)
                .where(ApprovalRequestRecord.correlation_id == row["id"])
            )
            == 0
        )


async def test_lost_decision_response_reconciles_without_duplicate_audit(http_case):
    c = http_case
    row, url = await assessed(c)
    original = FacilitiesIntake.decide

    async def lost(self, *args, **kwargs):
        await original(self, *args, **kwargs)
        raise RuntimeError("Synthetic lost decision acknowledgement")

    with patch.object(FacilitiesIntake, "decide", lost):
        assert (
            await c.client.post(url + "/decision", headers=c.headers, json=body())
        ).status_code == 503
    read = await c.client.get(url + "/decision")
    repeat = await c.client.post(url + "/decision", headers=c.headers, json=body())
    assert read.status_code == repeat.status_code == 200 and read.json() == repeat.json()
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.resource_id == row["id"],
                    AuditLog.action == "facilities.decision_recorded",
                )
            )
            == 1
        )


async def test_final_authority_failure_rolls_back_decision_and_audit(facilities_case):
    c = facilities_case
    row = await c.store().report(
        c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Fictional pipe")
    )
    await c.store().assess(c.actor, row.id, 1, manual())
    calls = 0

    async def authority(session, actor):
        nonlocal calls
        calls += 1
        if calls > 1:
            raise AuthorizationError("Synthetic authority expiry")
        await c.s.store.require_request_actor(session, actor)

    with pytest.raises(AuthorizationError):
        await c.store(authority).decide(c.actor, row.id, 1, ReviewDecision(**body()["decision"]))
    assert (await c.store().decision(c.actor, row.id)).decision is None
    async with c.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.resource_id == str(row.id),
                    AuditLog.action == "facilities.decision_recorded",
                )
            )
            == 0
        )
