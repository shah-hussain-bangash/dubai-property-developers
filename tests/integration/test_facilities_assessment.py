"""Manual version-bound assessment; no AI, approval, alert or dispatch provider."""

import asyncio
import os
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from core.exceptions.errors import AuthorizationError, ConflictError, NotFoundError
from database.models.facilities import FacilitiesAssessment, FacilitiesGrant
from database.models.governance import AuditLog
from database.repositories.facilities_intake import FacilitiesIntake
from schemas.facilities.models import DetailsRequest, ManualAssessment, WaterLeakReport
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


def manual(**changes):
    return ManualAssessment(
        findings="Fictional inspection notes · <img src=x> · مراجعة",
        proposed_action="Inspect the fictional pipe; do not dispatch",
        urgency="routine",
    ).model_copy(update=changes)


async def test_assessment_retry_is_immutable_audited_and_old_version_is_not_current(http_case):
    c = http_case
    created = (await c.client.post(INCIDENTS, headers=c.headers, json=payload(c))).json()[
        "incident"
    ]
    url = INCIDENTS + "/" + created["id"]
    empty = await c.client.get(url + "/assessment")
    assert empty.status_code == 200 and empty.json()["review"]["assessment"] is None
    body = {"version": 1, "assessment": manual().model_dump()}
    first = await c.client.post(url + "/assessment", headers=c.headers, json=body)
    assert first.status_code == 200, first.text
    private(first)
    assert first.json()["dispatch_connected"] is False
    saved = first.json()["review"]["assessment"]
    assert saved["actor_id"] == str(c.f.actor.user_id)
    assert saved["version"] == 1 and saved["location_id"] == created["location_id"]
    assert (await c.client.get(url + "/assessment")).json() == first.json()
    assert (
        await c.client.post(url + "/assessment", headers=c.headers, json=body)
    ).json() == first.json()
    different = {
        "version": 1,
        "assessment": manual(findings="Different fictional finding").model_dump(),
    }
    assert (
        await c.client.post(url + "/assessment", headers=c.headers, json=different)
    ).status_code == 409
    revised = await c.client.post(
        url + "/revision",
        headers=c.headers,
        json={
            "version": 1,
            "report": {**payload(c)["report"], "description": "Fictional changed pipe"},
        },
    )
    assert revised.status_code == 200
    view = (await c.client.get(url + "/assessment")).json()["review"]
    assert view["current_version"] == 2 and view["assessment"] is None
    assert (
        await c.client.post(url + "/assessment", headers=c.headers, json=body)
    ).status_code == 409
    async with c.f.c.factory() as session:
        row = await session.get(
            FacilitiesAssessment, (c.f.actor.organization_id, UUID(created["id"]), 1)
        )
        assert row.findings == manual().findings
        events = (
            await session.scalars(
                sa.select(AuditLog).where(
                    AuditLog.resource_id == created["id"], AuditLog.action == "facilities.assessed"
                )
            )
        ).all()
        assert len(events) == 1 and events[0].details["approval"] == "not_granted"
        assert "findings" not in events[0].details


async def test_distinct_reporter_cannot_assess_and_reviewer_needs_current_grant(provision_case):
    p = provision_case
    await p.store.change_grant(p.f.actor, command(p))
    store = p.f.store()
    row = await store.report(
        p.reporter,
        uuid4(),
        WaterLeakReport(location_id=p.f.unit, description="Fictional water leak"),
    )
    with pytest.raises(AuthorizationError):
        await store.assess(p.reporter, row.id, 1, manual())
    saved = await store.assess(p.f.actor, row.id, 1, manual(urgency="urgent"))
    assert saved.actor_id == p.f.actor.user_id and saved.version == row.version
    assert (await store.assessment(p.reporter, row.id)).assessment == saved
    with pytest.raises(NotFoundError):
        await store.assess(p.f.other, row.id, 1, manual())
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
        await store.assess(p.f.actor, row.id, 1, manual(urgency="urgent"))


async def test_concurrent_assessment_retry_and_audit_rollback(facilities_case):
    c = facilities_case
    row = await c.store().report(
        c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Fictional pipe")
    )
    results = await asyncio.gather(
        *(c.store().assess(c.actor, row.id, 1, manual()) for _ in range(3))
    )
    assert results[0] == results[1] == results[2]
    await c.store().revise(
        c.actor,
        row.id,
        1,
        WaterLeakReport(location_id=c.unit, description="Fictional changed pipe"),
    )

    async def fail(*args, **kwargs):
        raise AuthorizationError("Synthetic expiry after write")

    calls = 0

    async def authority(session, actor):
        nonlocal calls
        calls += 1
        if calls > 1:
            await fail()
        await c.s.store.require_request_actor(session, actor)

    with pytest.raises(AuthorizationError):
        await c.store(authority).assess(c.actor, row.id, 2, manual())
    async with c.c.factory() as session:
        assert await session.get(FacilitiesAssessment, (c.actor.organization_id, row.id, 2)) is None
        events = (
            await session.scalars(
                sa.select(AuditLog).where(
                    AuditLog.resource_id == str(row.id), AuditLog.action == "facilities.assessed"
                )
            )
        ).all()
        assert len(events) == 1
    await c.store().request_details(
        c.actor, row.id, 2, DetailsRequest(question="Which fictional pipe?")
    )
    with pytest.raises(ConflictError):
        await c.store().assess(c.actor, row.id, 3, manual())


@pytest.mark.parametrize(
    "kind", ["csrf", "no_grant", "revoked", "version", "extra", "blank", "urgency", "query", "body"]
)
async def test_assessment_rejects_unauthorized_or_malformed_requests(http_case, kind):
    c = http_case
    row = (await c.client.post(INCIDENTS, headers=c.headers, json=payload(c))).json()["incident"]
    url = INCIDENTS + "/" + row["id"] + "/assessment"
    body = {"version": 1, "assessment": manual().model_dump()}
    headers = c.headers
    expected = 422
    if kind == "csrf":
        headers = {}
        expected = 403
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
    elif kind == "revoked":
        await c.f.s.store.revoke(c.f.issued.token, organization_id=c.f.actor.organization_id)
        expected = 401
    elif kind == "version":
        body["version"] = True
    elif kind == "extra":
        body["assessment"]["approved"] = True
    elif kind == "blank":
        body["assessment"]["findings"] = "   "
    elif kind == "urgency":
        body["assessment"]["urgency"] = "safe"
    elif kind == "query":
        url += "?version=1"
        expected = 400
    if kind == "body":
        response = await c.client.request("GET", url, content=b"{}")
        expected = 400
    else:
        response = await c.client.post(url, headers=headers, json=body)
    assert response.status_code == expected, response.text
    private(response)
    async with c.f.c.factory() as session:
        assert (
            await session.get(FacilitiesAssessment, (c.f.actor.organization_id, UUID(row["id"]), 1))
            is None
        )


async def test_failed_assessment_response_construction_rolls_back_record_and_audit(facilities_case):
    c = facilities_case
    row = await c.store().report(
        c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Fictional pipe")
    )
    with (
        patch.object(
            FacilitiesIntake,
            "_assessment",
            side_effect=RuntimeError("Synthetic acknowledgement construction failure"),
        ),
        pytest.raises(RuntimeError),
    ):
        await c.store().assess(c.actor, row.id, 1, manual())
    assert (await c.store().assessment(c.actor, row.id)).assessment is None
    async with c.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.resource_id == str(row.id), AuditLog.action == "facilities.assessed"
                )
            )
            == 0
        )


async def test_lost_assessment_acknowledgement_reconciles_before_identical_retry(http_case):
    c = http_case
    row = (await c.client.post(INCIDENTS, headers=c.headers, json=payload(c))).json()["incident"]
    url = INCIDENTS + "/" + row["id"] + "/assessment"
    body = {"version": 1, "assessment": manual().model_dump()}
    original = FacilitiesIntake.assess

    async def lost(self, *args, **kwargs):
        await original(self, *args, **kwargs)
        raise RuntimeError("Synthetic response lost after the assessment commit")

    with patch.object(FacilitiesIntake, "assess", lost):
        response = await c.client.post(url, headers=c.headers, json=body)
        assert response.status_code == 503
    read = await c.client.get(url)
    assert read.status_code == 200 and read.json()["review"]["assessment"]["version"] == 1
    repeat = await c.client.post(url, headers=c.headers, json=body)
    assert repeat.status_code == 200 and repeat.json() == read.json()
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(AuditLog.resource_id == row["id"], AuditLog.action == "facilities.assessed")
            )
            == 1
        )
