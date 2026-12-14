"""Owner-only explanation agrees with canonical location scope and target eligibility."""

import os
from uuid import uuid4

import pytest
import sqlalchemy as sa

from database.models.facilities import FacilitiesLocation as Location
from database.models.organization_membership import OrganizationMembership as Member
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import command
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_setup_http import PREFIX
from tests.integration.test_facilities_setup_http import setup_http_case as setup_http_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


def path(c, *, user=None, location=None, permission="report"):
    return (
        PREFIX
        + "/setup/access/"
        + str(user or c.p.user)
        + "/"
        + str(location or c.p.f.unit)
        + "/"
        + permission
    )


async def test_asset_explanation_uses_the_same_bounded_three_level_scope(setup_http_case):
    c = setup_http_case
    for location in (c.p.f.building, c.p.f.unit, c.p.f.asset):
        await c.p.store.change_grant(c.p.f.actor, command(c.p, location=location))
    response = await c.admin.client.get(path(c, location=c.p.f.asset))
    access = response.json()["access"]
    assert access["location_allowed"] and access["member_eligible"]
    assert len(access["sources"]) == 3
    assert {source["location_id"] for source in access["sources"]} == {
        str(c.p.f.building),
        str(c.p.f.unit),
        str(c.p.f.asset),
    }
    assert sum(source["direct"] for source in access["sources"]) == 1
    report = {
        "request_id": str(uuid4()),
        "report": {
            "location_id": str(c.p.f.asset),
            "description": "Fictional three-level asset report",
        },
    }
    assert (
        await c.agent.client.post(PREFIX + "/incidents", headers=c.agent.headers, json=report)
    ).status_code == 200


async def test_explanation_retains_parent_after_direct_revocation_and_matches_report_api(
    setup_http_case,
):
    c = setup_http_case
    parent = await c.p.store.change_grant(c.p.f.actor, command(c.p, location=c.p.f.building))
    await c.p.store.change_grant(c.p.f.actor, command(c.p))
    initial = await c.admin.client.get(path(c))
    assert initial.status_code == 200 and initial.headers["cache-control"] == "no-store"
    assert initial.json()["requires_current_session"] is True
    access = initial.json()["access"]
    assert access["member_eligible"] and access["location_allowed"]
    assert {s["direct"] for s in access["sources"]} == {True, False}
    assert {s["location_id"] for s in access["sources"]} == {str(c.p.f.unit), str(c.p.f.building)}
    await c.p.store.change_grant(c.p.f.actor, command(c.p, version=1, active=False))
    access = (await c.admin.client.get(path(c))).json()["access"]
    assert access["location_allowed"] and len(access["sources"]) == 1
    assert access["sources"][0]["grant_id"] == str(parent.id) and not access["sources"][0]["direct"]
    report = {
        "request_id": str(uuid4()),
        "report": {
            "location_id": str(c.p.f.unit),
            "description": "Fictional inherited scope report",
        },
    }
    assert (
        await c.agent.client.post(PREFIX + "/incidents", headers=c.agent.headers, json=report)
    ).status_code == 200
    await c.p.store.change_grant(
        c.p.f.actor, command(c.p, location=c.p.f.building, version=1, active=False)
    )
    access = (await c.admin.client.get(path(c))).json()["access"]
    assert not access["location_allowed"] and access["sources"] == []
    report["request_id"] = str(uuid4())
    assert (
        await c.agent.client.post(PREFIX + "/incidents", headers=c.agent.headers, json=report)
    ).status_code == 403


@pytest.mark.parametrize("kind", ["suspended_member", "inactive_parent", "other_permission"])
async def test_explanation_distinguishes_eligibility_and_usable_location_grants(
    setup_http_case, kind
):
    c = setup_http_case
    await c.p.store.change_grant(c.p.f.actor, command(c.p, location=c.p.f.building))
    async with c.p.f.c.factory() as session, session.begin():
        if kind == "suspended_member":
            await session.execute(
                sa.update(Member)
                .where(
                    Member.organization_id == c.p.f.actor.organization_id,
                    Member.user_id == c.p.user,
                )
                .values(status="suspended", version=2)
            )
        elif kind == "inactive_parent":
            await session.execute(
                sa.update(Location).where(Location.id == c.p.f.building).values(active=False)
            )
    access = (
        await c.admin.client.get(
            path(c, permission="review" if kind == "other_permission" else "report")
        )
    ).json()["access"]
    assert access["member_eligible"] == (kind != "suspended_member")
    assert access["location_allowed"] == (kind == "suspended_member")
    if kind == "suspended_member":
        assert access["membership_version"] == 2


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("agent", 403),
        ("foreign_member", 404),
        ("unknown_member", 404),
        ("foreign_location", 200),
        ("invalid_permission", 422),
        ("query", 400),
        ("body", 400),
        ("cross_site", 403),
    ],
)
async def test_access_explanation_rejects_untrusted_scope_or_discloses_no_foreign_sources(
    setup_http_case, kind, expected
):
    c = setup_http_case
    foreign_location = uuid4()
    if kind == "foreign_location":
        async with c.p.f.c.factory() as session, session.begin():
            session.add(
                Location(
                    id=foreign_location,
                    organization_id=c.p.f.other.organization_id,
                    kind="building",
                    code="Fictional other-organization building",
                    active=True,
                )
            )
    url = path(
        c,
        user=c.p.f.other.user_id
        if kind == "foreign_member"
        else uuid4()
        if kind == "unknown_member"
        else None,
        location=foreign_location if kind == "foreign_location" else None,
        permission="admin" if kind == "invalid_permission" else "report",
    )
    response = await (c.agent.client if kind == "agent" else c.admin.client).request(
        "GET",
        url + ("?organization_id=other" if kind == "query" else ""),
        **(
            {"content": b"unsupported"}
            if kind == "body"
            else {"headers": {"Sec-Fetch-Site": "cross-site"}}
            if kind == "cross_site"
            else {}
        ),
    )
    assert response.status_code == expected and response.headers["cache-control"] == "no-store"
    if kind == "foreign_location":
        async with c.p.f.c.factory() as session, session.begin():
            await session.execute(sa.delete(Location).where(Location.id == foreign_location))
        assert (
            response.json()["access"]["sources"] == []
            and response.json()["access"]["location_allowed"] is False
        )
