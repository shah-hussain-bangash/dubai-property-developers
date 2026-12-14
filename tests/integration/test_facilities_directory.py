"""Actual scoped SQL directory, pagination and HTTP discovery with distinct users."""

import os
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from core.exceptions.errors import AuthenticationError, AuthorizationError
from database.models.facilities import FacilitiesLocation
from database.repositories.facilities_directory import FacilitiesDirectory
from schemas.facilities.models import WaterLeakReport
from schemas.facilities.provisioning import ChangeGrant
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import command
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_setup_http import PREFIX, grant
from tests.integration.test_facilities_setup_http import setup_http_case as setup_http_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


async def test_directory_is_explicit_and_admin_registry_does_not_grant_reporting(provision_case):
    c = provision_case
    directory = c.f.s.store.facilities_directory(environment="test")
    assert (await directory.locations(c.reporter)).items == []
    assert {r.id for r in (await directory.locations(c.f.actor)).items} == {c.f.unit, c.f.asset}
    assert {r.id for r in (await directory.locations(c.f.actor, permission="review")).items} == {
        c.f.building,
        c.f.unit,
        c.f.second_unit,
        c.f.asset,
    }
    assert len((await directory.admin_locations(c.f.actor)).items) == 4
    with pytest.raises(AuthorizationError):
        await directory.admin_locations(c.reporter)
    await c.store.change_grant(c.f.actor, command(c))
    assert {r.id for r in (await directory.locations(c.reporter)).items} == {c.f.unit, c.f.asset}
    assert (await directory.locations(c.reporter, permission="review")).items == []
    assert (await directory.locations(c.f.other)).items == []
    assert (await directory.admin_locations(c.f.other)).items == []


@pytest.mark.parametrize("permission", ["report", "review"])
async def test_directory_sql_matches_existing_per_location_policy(provision_case, permission):
    c = provision_case
    await c.store.change_grant(c.f.actor, command(c))
    directory = c.f.s.store.facilities_directory(environment="test")
    for actor in (c.f.actor, c.reporter):
        expected = set()
        for id_ in (c.f.building, c.f.unit, c.f.second_unit, c.f.asset):
            try:
                async with c.f.store()._transaction(actor) as session:
                    await c.f.store()._scope(session, actor, id_, permission)
                expected.add(id_)
            except AuthorizationError:
                pass
        assert {
            r.id for r in (await directory.locations(actor, permission=permission)).items
        } == expected


async def test_queue_uses_own_report_or_explicit_review_and_keeps_summaries_minimal(provision_case):
    c = provision_case
    directory = c.f.s.store.facilities_directory(environment="test")
    await c.store.change_grant(c.f.actor, command(c))
    owner = await c.f.store().report(
        c.f.actor,
        uuid4(),
        WaterLeakReport(
            location_id=c.f.unit, description="PRIVATE fictional owner text", reported_urgent=True
        ),
    )
    reporter = await c.f.store().report(
        c.reporter,
        uuid4(),
        WaterLeakReport(location_id=c.f.unit, description="PRIVATE fictional reporter text"),
    )
    await c.store.change_grant(
        c.f.actor,
        ChangeGrant(
            user_id=c.f.actor.user_id,
            location_id=c.f.second_unit,
            permission="report",
            active=True,
            membership_version=1,
            version=0,
        ),
    )
    other = await c.f.store().report(
        c.f.actor,
        uuid4(),
        WaterLeakReport(location_id=c.f.second_unit, description="PRIVATE fictional other unit"),
    )
    assert {r.id for r in (await directory.incidents(c.reporter)).items} == {reporter.id}
    assert {r.id for r in (await directory.incidents(c.f.actor)).items} == {
        owner.id,
        reporter.id,
        other.id,
    }
    await c.store.change_grant(c.f.actor, command(c).model_copy(update={"permission": "review"}))
    page = await directory.incidents(c.reporter)
    assert {r.id for r in page.items} == {owner.id, reporter.id}
    assert "PRIVATE" not in str(page) and not hasattr(page.items[0], "description")
    assert next(r for r in page.items if r.id == owner.id).reported_urgent is True
    assert (await directory.incidents(c.f.other)).items == []


async def test_cursor_pages_are_bounded_ordered_and_recheck_revoked_access(provision_case):
    c = provision_case
    await c.store.change_grant(c.f.actor, command(c))
    directory = c.f.s.store.facilities_directory(environment="test")
    ids = [
        (
            await c.f.store().report(
                c.reporter,
                uuid4(),
                WaterLeakReport(location_id=c.f.unit, description="Fictional page report"),
            )
        ).id
        for _ in range(5)
    ]
    seen, after = [], None
    while True:
        page = await directory.incidents(c.reporter, limit=2, after=after)
        assert len(page.items) <= 2
        seen += [r.id for r in page.items]
        if page.next_after is None:
            break
        assert page.next_after == page.items[-1].id
        after = page.next_after
    assert seen == sorted(ids) and len(set(seen)) == 5
    first = await directory.incidents(c.reporter, limit=1)
    await c.store.change_grant(c.f.actor, command(c, active=False, version=1))
    assert (await directory.incidents(c.reporter, after=first.next_after)).items == []
    assert (await directory.locations(c.reporter)).items == []
    assert (await directory.incidents(c.f.actor, after=UUID(int=(1 << 128) - 1))).items == []


@pytest.mark.parametrize("kind", ["inactive_unit", "inactive_building", "invalid_unit_parent"])
async def test_inactive_or_malformed_ancestors_do_not_leak_directory_or_queue(provision_case, kind):
    c = provision_case
    await c.store.change_grant(c.f.actor, command(c))
    await c.f.store().report(
        c.reporter, uuid4(), WaterLeakReport(location_id=c.f.unit, description="Fictional report")
    )
    async with c.f.c.factory() as session, session.begin():
        id_ = c.f.building if kind == "inactive_building" else c.f.unit
        await session.execute(
            sa.update(FacilitiesLocation)
            .where(FacilitiesLocation.id == id_)
            .values(
                **(
                    {"parent_id": c.f.second_unit}
                    if kind == "invalid_unit_parent"
                    else {"active": False}
                )
            )
        )
    directory = c.f.s.store.facilities_directory(environment="test")
    assert (await directory.locations(c.reporter)).items == []
    assert (await directory.incidents(c.reporter)).items == []


async def test_revoked_session_cannot_read_even_an_empty_directory(provision_case):
    c = provision_case
    await c.f.s.store.revoke(c.token.token, organization_id=c.reporter.organization_id)
    directory = c.f.s.store.facilities_directory(environment="test")
    for operation in (directory.locations, directory.incidents, directory.admin_locations):
        with pytest.raises(AuthenticationError):
            await operation(c.reporter)


async def test_http_discovery_report_queue_and_revocation(setup_http_case):
    c = setup_http_case
    locations, incidents = PREFIX + "/directory/locations", PREFIX + "/incidents"
    assert (await c.agent.client.get(locations)).json()["page"]["items"] == []
    assert (
        await c.admin.client.post(PREFIX + "/setup/grants", headers=c.admin.headers, json=grant(c))
    ).status_code == 200
    page = await c.agent.client.get(locations + "?limit=1")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    data = page.json()["page"]
    assert len(data["items"]) == 1 and data["next_after"] == data["items"][-1]["id"]
    next_page = await c.agent.client.get(locations + "?limit=1&after=" + data["next_after"])
    assert (
        len(next_page.json()["page"]["items"]) == 1
        and next_page.json()["page"]["next_after"] is None
    )
    response = await c.agent.client.post(
        incidents,
        headers=c.agent.headers,
        json={
            "request_id": str(uuid4()),
            "report": {"location_id": str(c.p.f.unit), "description": "PRIVATE fictional leak"},
        },
    )
    id_ = response.json()["incident"]["id"]
    for context in (c.agent, c.admin):
        queue = await context.client.get(incidents)
        assert queue.status_code == 200 and queue.json()["dispatch_connected"] is False
        assert {r["id"] for r in queue.json()["page"]["items"]} == {id_}
        assert "PRIVATE" not in queue.text
    registry = await c.admin.client.get(PREFIX + "/setup/locations?limit=2")
    assert registry.status_code == 200 and len(registry.json()["page"]["items"]) == 2
    assert (await c.agent.client.get(PREFIX + "/setup/locations")).status_code == 403
    assert (
        await c.admin.client.post(
            PREFIX + "/setup/grants",
            headers=c.admin.headers,
            json=grant(c, active=False, version=1),
        )
    ).status_code == 200
    assert (await c.agent.client.get(locations)).json()["page"]["items"] == []
    assert (await c.agent.client.get(incidents)).json()["page"]["items"] == []
    assert (await c.agent.client.get(incidents + "/" + id_)).status_code == 403


@pytest.mark.parametrize(
    "query,status",
    [
        ("limit=0", 422),
        ("limit=51", 422),
        ("limit=-1", 422),
        ("limit=1e2", 422),
        ("limit=٢", 422),
        ("limit=1&limit=2", 400),
        ("after=invalid", 422),
        ("after=", 422),
        ("permission=owner", 422),
        ("organization_id=other", 400),
        ("permission=report&permission=review", 400),
    ],
)
async def test_directory_http_rejects_ambiguous_or_unbounded_queries(
    setup_http_case, query, status
):
    c = setup_http_case
    response = await c.agent.client.get(PREFIX + "/directory/locations?" + query)
    assert response.status_code == status and response.headers["cache-control"] == "no-store"


async def test_read_bodies_unsupported_queue_filters_and_private_failures(setup_http_case):
    c = setup_http_case
    assert (
        await c.agent.client.request("GET", PREFIX + "/directory/locations", content=b"x")
    ).status_code == 400
    assert (await c.agent.client.get(PREFIX + "/incidents?permission=report")).status_code == 400
    with patch.object(
        FacilitiesDirectory, "locations", side_effect=RuntimeError("PRIVATE_INTERNAL_FAILURE")
    ):
        response = await c.agent.client.get(PREFIX + "/directory/locations")
    assert response.status_code == 503 and "PRIVATE_INTERNAL_FAILURE" not in response.text
    assert response.headers["cache-control"] == "no-store"
    c.agent.client.cookies.clear()
    assert (await c.agent.client.get(PREFIX + "/directory/locations")).status_code == 401
