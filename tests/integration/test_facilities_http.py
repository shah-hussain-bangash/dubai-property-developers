"""HTTP transport to real disposable PostgreSQL; synthetic existing membership sessions."""

import os
import secrets
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from fastapi import FastAPI

from apps.api.app.dependencies.membership_browser import create_mock_membership_transport
from apps.api.app.facilities_http import create_mock_facilities_routes
from database.models.facilities import FacilitiesGrant
from database.repositories.facilities_intake import FacilitiesIntake
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_intake import facility_counts
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]
PREFIX = "/api/v1/membership-auth"
INCIDENTS = PREFIX + "/facilities/incidents"
ORIGIN = "https://facilities.example.com"


@pytest.fixture
async def http_case(facilities_case):
    f = facilities_case
    selected_org = [f.actor.organization_id]
    guard_calls = []

    async def organization():
        return selected_org[0]

    async def guard():
        guard_calls.append(True)

    transport = create_mock_membership_transport(
        sessions=f.s.store,
        trusted_origins={org: ORIGIN for org in f.c.orgs},
        csrf_secret=secrets.token_bytes(32),
        get_organization=organization,
        rate_guard=guard,
        clock=lambda: f.c.clock[0],
    )
    app = FastAPI()
    app.include_router(transport["router"], prefix=PREFIX)
    app.include_router(
        create_mock_facilities_routes(
            store=f.s.store.facilities_intake(environment="test"), get_actor=transport["get_actor"]
        ),
        prefix=PREFIX,
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as client:
        client.cookies.set(
            "__Host-dpd_member_" + f.actor.organization_id.hex,
            f.issued.token,
            domain="facilities.example.com",
            path="/",
        )
        csrf = await client.get(PREFIX + "/session/csrf")
        assert csrf.status_code == 200, csrf.text
        yield SimpleNamespace(
            f=f,
            app=app,
            client=client,
            selected_org=selected_org,
            guard_calls=guard_calls,
            headers={"Origin": ORIGIN, "X-CSRF-Token": csrf.json()["csrf_token"]},
        )


def payload(c, description="Fictional water leak · تسرب مياه"):
    return {
        "request_id": str(uuid4()),
        "report": {
            "location_id": str(c.f.unit),
            "description": description,
            "reported_urgent": True,
        },
    }


def private(response):
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-dpd-auth-mode"] == "mock"


async def test_http_report_retry_details_revision_and_persisted_read(http_case):
    c = http_case
    body = payload(c)
    created = await c.client.post(INCIDENTS, headers=c.headers, json=body)
    assert created.status_code == 200, created.text
    private(created)
    result = created.json()
    assert result["mode"] == "mock" and result["dispatch_connected"] is False
    incident = result["incident"]
    assert incident["organization_id"] == str(c.f.actor.organization_id)
    assert incident["reporter_id"] == str(c.f.actor.user_id)
    assert incident["description"] == body["report"]["description"]
    retried = await c.client.post(INCIDENTS, headers=c.headers, json=body)
    assert retried.json() == result
    url = INCIDENTS + "/" + incident["id"]
    details = await c.client.post(
        url + "/details",
        headers=c.headers,
        json={"version": 1, "request": {"question": "Which fixture? أي موقع؟"}},
    )
    assert details.status_code == 200 and details.json()["incident"]["status"] == "needs_details"
    revised = await c.client.post(
        url + "/revision",
        headers=c.headers,
        json={
            "version": 2,
            "report": {**body["report"], "description": "Fictional pipe in unit 101 · أنبوب"},
        },
    )
    assert revised.status_code == 200 and revised.json()["incident"]["version"] == 3
    assert revised.json()["incident"]["question"] == ""
    loaded = await c.client.get(url)
    assert loaded.json() == revised.json()
    assert await facility_counts(c.f) == (1, 3)
    assert c.guard_calls


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": ORIGIN},
        {"Origin": "https://other.example.com", "X-CSRF-Token": "0" * 64},
        {"Origin": ORIGIN, "X-CSRF-Token": "0" * 64},
        {"Origin": ORIGIN, "Sec-Fetch-Site": "cross-site"},
    ],
)
async def test_csrf_failures_do_not_store_a_report(http_case, headers):
    response = await http_case.client.post(INCIDENTS, headers=headers, json=payload(http_case))
    assert response.status_code == 403
    private(response)
    assert await facility_counts(http_case.f) == (0, 0)


@pytest.mark.parametrize(
    "kind", ["no_cookie", "bearer", "legacy_cookie", "other_org", "revoked", "no_grant"]
)
async def test_current_session_and_explicit_facilities_access_required(http_case, kind):
    c = http_case
    headers = dict(c.headers)
    if kind == "no_cookie":
        c.client.cookies.clear()
    elif kind == "bearer":
        headers["Authorization"] = "Bearer synthetic-not-supported"
    elif kind == "legacy_cookie":
        c.client.cookies.set("dubai_portal_session", "synthetic-not-supported")
    elif kind == "other_org":
        c.selected_org[0] = c.f.other.organization_id
    elif kind == "revoked":
        await c.f.s.store.revoke(c.f.issued.token, organization_id=c.f.actor.organization_id)
    elif kind == "no_grant":
        async with c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(FacilitiesGrant.organization_id == c.f.actor.organization_id)
                .values(active=False)
            )
    response = await c.client.post(INCIDENTS, headers=headers, json=payload(c))
    assert response.status_code in {400, 401, 403}
    private(response)
    assert c.f.issued.token not in response.text
    assert await facility_counts(c.f) == (0, 0)


@pytest.mark.parametrize(
    "kind",
    [
        "injected_actor",
        "bool_version",
        "duplicates",
        "oversized",
        "wrong_type",
        "unknown_query",
        "foreign_location",
    ],
)
async def test_malformed_and_out_of_scope_requests_leave_no_incident(http_case, kind):
    c = http_case
    body = payload(c)
    url = INCIDENTS
    kwargs = {"json": body}
    expected = {422}
    if kind == "injected_actor":
        body["organization_id"] = str(uuid4())
    elif kind == "bool_version":
        url += "/" + str(uuid4()) + "/revision"
        kwargs["json"] = {"version": True, "report": body["report"]}
    elif kind == "duplicates":
        kwargs = {
            "content": '{"request_id":"a","request_id":"b"}',
            "headers": {**c.headers, "Content-Type": "application/json"},
        }
    elif kind == "oversized":
        kwargs = {
            "content": b" " * 16385,
            "headers": {**c.headers, "Content-Type": "application/json"},
        }
    elif kind == "wrong_type":
        kwargs = {"content": "x", "headers": {**c.headers, "Content-Type": "text/plain"}}
        expected = {400}
    elif kind == "unknown_query":
        url += "?organization_id=" + str(uuid4())
        expected = {400}
    elif kind == "foreign_location":
        body["report"]["location_id"] = str(c.f.second_unit)
        expected = {403}
    kwargs.setdefault("headers", c.headers)
    response = await c.client.post(url, **kwargs)
    assert response.status_code in expected, response.text
    private(response)
    assert await facility_counts(c.f) == (0, 0)


async def test_maximum_arabic_description_survives_http_byte_bound(http_case):
    c = http_case
    response = await c.client.post(INCIDENTS, headers=c.headers, json=payload(c, "م" * 3000))
    assert response.status_code == 200 and response.json()["incident"]["description"] == "م" * 3000


async def test_conflicts_private_errors_and_read_request_validation(http_case):
    c = http_case
    body = payload(c)
    first = await c.client.post(INCIDENTS, headers=c.headers, json=body)
    url = INCIDENTS + "/" + first.json()["incident"]["id"]
    changed = {**body, "report": {**body["report"], "description": "Different report"}}
    assert (await c.client.post(INCIDENTS, headers=c.headers, json=changed)).status_code == 409
    assert (
        await c.client.post(
            url + "/revision", headers=c.headers, json={"version": 2, "report": body["report"]}
        )
    ).status_code == 409
    for target in (url + "?role=owner",):
        response = await c.client.get(target)
        assert response.status_code == 400
        private(response)
    assert (await c.client.request("GET", url, content=b"x")).status_code == 400
    for target in ("invalid", str(uuid4()).upper(), "00000000-0000-0000-0000-000000000000"):
        response = await c.client.get(INCIDENTS + "/" + target)
        assert response.status_code == 422
        private(response)
    assert (await c.client.get(INCIDENTS + "/" + str(uuid4()))).status_code == 404
    with patch.object(FacilitiesIntake, "get", side_effect=RuntimeError("PRIVATE_INTERNAL_DETAIL")):
        response = await c.client.get(url)
    assert response.status_code == 503 and "PRIVATE_INTERNAL_DETAIL" not in response.text
    private(response)
    assert await facility_counts(c.f) == (1, 1)
