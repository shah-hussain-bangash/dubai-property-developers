"""Read-only saved versions use the same current session and location policy as intake."""

import os
from uuid import uuid4

import pytest
import sqlalchemy as sa

from core.exceptions.errors import AuthorizationError, NotFoundError
from database.models.facilities import FacilitiesGrant
from database.models.governance import AuditLog
from schemas.facilities.models import DetailsRequest, WaterLeakReport
from tests.integration.test_facilities_http import INCIDENTS, payload, private
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


async def test_history_preserves_versions_paginates_and_does_not_write(http_case):
    c = http_case
    created = await c.client.post(INCIDENTS, headers=c.headers, json=payload(c))
    row = created.json()["incident"]
    url = INCIDENTS + "/" + row["id"]
    details = await c.client.post(
        url + "/details",
        headers=c.headers,
        json={"version": 1, "request": {"question": "Which fictional pipe? أي أنبوب؟"}},
    )
    assert details.status_code == 200
    revised = await c.client.post(
        url + "/revision",
        headers=c.headers,
        json={
            "version": 2,
            "report": {
                "location_id": row["location_id"],
                "description": "Fictional revision <img src=x>",
                "reported_urgent": False,
            },
        },
    )
    assert revised.status_code == 200

    async def audits():
        async with c.f.c.factory() as session:
            return await session.scalar(sa.select(sa.func.count()).select_from(AuditLog))

    count = await audits()
    first = await c.client.get(url + "/history?limit=2")
    assert first.status_code == 200, first.text
    private(first)
    assert first.json()["dispatch_connected"] is False
    page = first.json()["history"]
    assert page["organization_id"] == row["organization_id"]
    assert page["incident_id"] == row["id"] and page["current_version"] == 3
    assert [item["version"] for item in page["items"]] == [3, 2]
    assert page["items"][0]["description"] == "Fictional revision <img src=x>"
    assert page["items"][0]["question"] == ""
    assert page["items"][0]["reported_urgent"] is False
    assert page["items"][1]["question"] == "Which fictional pipe? أي أنبوب؟"
    assert all(item["actor_id"] == row["reporter_id"] for item in page["items"])
    assert all(item["created_at"].endswith(("Z", "+00:00")) for item in page["items"])
    assert page["next_before"] == 2
    second = (await c.client.get(url + "/history?limit=2&before=2")).json()["history"]
    assert [item["version"] for item in second["items"]] == [1]
    assert second["items"][0]["description"] == row["description"]
    assert second["next_before"] is None
    empty = (await c.client.get(url + "/history?before=1")).json()["history"]
    assert empty["items"] == [] and empty["next_before"] is None
    assert await audits() == count
    assert (await c.client.get(url)).json() == revised.json()


@pytest.mark.parametrize(
    "query,expected",
    [
        ("?limit=0", 422),
        ("?limit=51", 422),
        ("?limit=01", 422),
        ("?before=0", 422),
        ("?before=-1", 422),
        ("?before=1.0", 422),
        ("?before=01", 422),
        ("?before=2147483648", 422),
        ("?before=%D9%A1", 422),
        ("?limit=1&limit=2", 400),
        ("?before=2&before=3", 400),
        ("?organization_id=foreign", 400),
    ],
)
async def test_history_rejects_malformed_query(http_case, query, expected):
    response = await http_case.client.get(INCIDENTS + "/" + str(uuid4()) + "/history" + query)
    assert response.status_code == expected
    private(response)


@pytest.mark.parametrize("kind", ["body", "unknown", "no_session", "revoked", "no_grant"])
async def test_history_denies_unavailable_access(http_case, kind):
    c = http_case
    created = await c.client.post(INCIDENTS, headers=c.headers, json=payload(c))
    url = INCIDENTS + "/" + created.json()["incident"]["id"] + "/history"
    kwargs = {}
    expected = 403
    if kind == "body":
        kwargs["content"] = b"{}"
        expected = 400
    elif kind == "unknown":
        url = INCIDENTS + "/" + str(uuid4()) + "/history"
        expected = 404
    elif kind == "no_session":
        c.client.cookies.clear()
        expected = 401
    elif kind == "revoked":
        await c.f.s.store.revoke(c.f.issued.token, organization_id=c.f.actor.organization_id)
        expected = 401
    else:
        async with c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(FacilitiesGrant.organization_id == c.f.actor.organization_id)
                .values(active=False)
            )
    response = await c.client.request("GET", url, **kwargs)
    assert response.status_code == expected
    private(response)
    assert "Fictional water leak" not in response.text


async def test_history_checks_foreign_organization_and_report_permission_each_page(facilities_case):
    c = facilities_case
    store = c.store()
    row = await store.report(
        c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Fictional pipe")
    )
    await store.request_details(c.actor, row.id, 1, DetailsRequest(question="Fictional question?"))
    assert (await store.history(c.actor, row.id, limit=1)).next_before == 2
    with pytest.raises(NotFoundError):
        await store.history(c.other, row.id)
    async with c.c.factory() as session, session.begin():
        await session.execute(
            sa.update(FacilitiesGrant)
            .where(
                FacilitiesGrant.organization_id == c.actor.organization_id,
                FacilitiesGrant.permission == "report",
            )
            .values(active=False)
        )
    # An own-report reader cannot substitute a review grant after losing report access.
    with pytest.raises(AuthorizationError):
        await store.history(c.actor, row.id, limit=1, before=2)
