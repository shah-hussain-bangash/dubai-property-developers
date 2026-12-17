"""Fresh mock provider callback to Facilities, without imported portal authority."""

import os
import secrets
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from fastapi import FastAPI

from apps.api.app.membership_application import PREFIX, install_mock_membership_auth
from database.models.facilities import FacilitiesGrant as Grant
from database.models.facilities import FacilitiesIncident as Incident
from database.models.facilities import FacilitiesIncidentRevision as Revision
from database.models.facilities import FacilitiesLocation as Location
from database.repositories.membership_sessions import sessions
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_oidc_attempts import attempt_case as attempt_case
from tests.integration.test_oidc_callback import callback_db_case as callback_db_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]
ENTRY = PREFIX + "/facilities/entry"
WORKSPACE = PREFIX + "/facilities/workspace"


@pytest.fixture
async def entry_case(callback_db_case):
    d = callback_db_case
    clients, apps = {}, {}
    locations = {org: uuid4() for org in d.c.orgs}
    try:
        # Synthetic prerequisite only: a reviewed member/location grant, not sign-in behavior.
        async with d.c.e.c.factory() as session, session.begin():
            for review in d.c.e.reviews:
                session.add(
                    Location(
                        id=locations[review.organization_id],
                        organization_id=review.organization_id,
                        kind="building",
                        code="Fictional member entry building",
                        active=True,
                    )
                )
            await session.flush()
            for review in d.c.e.reviews:
                session.add(
                    Grant(
                        organization_id=review.organization_id,
                        user_id=review.user_id,
                        location_id=locations[review.organization_id],
                        permission="report",
                        active=True,
                    )
                )
        for org in d.c.orgs:
            app = FastAPI()
            install_mock_membership_auth(
                app,
                enabled=True,
                environment="test",
                flow=d.member_flow,
                trusted_origins=d.origins,
                get_organization=lambda org=org: org,
                rate_guard=lambda: None,
                clock=lambda: d.c.e.c.clock[0],
                session_routes_enabled=True,
                facilities_routes_enabled=True,
                facilities_workspace_enabled=True,
                sessions=d.member_sessions,
                csrf_secret=secrets.token_bytes(32),
            )
            apps[org] = app
            clients[org] = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=d.origins[org],
                follow_redirects=False,
            )
        yield SimpleNamespace(d=d, clients=clients, apps=apps, locations=locations)
    finally:
        for client in clients.values():
            await client.aclose()
        async with d.c.e.c.factory() as session, session.begin():
            for model in (Revision, Incident, Grant, Location):
                await session.execute(sa.delete(model).where(model.organization_id.in_(d.c.orgs)))


async def signin(c, org):
    response = await c.clients[org].post(
        PREFIX + "/start", headers={"Origin": c.d.origins[org], "X-DPD-Login": "1"}
    )
    assert response.status_code == 200
    auth = parse_qs(urlsplit(response.json()["authorization_url"]).query)
    c.d.authorization[org] = auth
    params = {
        "state": auth["state"][0],
        "code": "fictional-entry-code",
        "iss": c.d.providers[org].issuer,
    }
    return await c.clients[org].get(PREFIX + "/callback", params=params), params


async def test_fresh_mock_signin_lands_on_fixed_workspace_and_retains_owned_report(entry_case):
    c = entry_case
    for review in c.d.c.e.reviews:
        org = review.organization_id
        client = c.clients[org]
        page = await client.get(
            ENTRY,
            headers={
                "Sec-Fetch-Site": "cross-site",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Dest": "document",
            },
        )
        assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
        assert (await client.get(WORKSPACE)).status_code == 401
        async with c.d.c.e.c.factory() as session:
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(sessions)
                    .where(sessions.c.organization_id == org)
                )
                == 0
            )
        callback, params = await signin(c, org)
        assert callback.status_code == 303 and callback.headers["location"] == ENTRY
        returned = await client.get(
            ENTRY,
            headers={
                "Sec-Fetch-Site": "cross-site",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Dest": "document",
            },
        )
        assert returned.status_code == 200
        token = client.cookies.get("__Host-dpd_member_" + org.hex)
        verified = await c.d.member_sessions.verify(token, organization_id=org)
        assert verified.membership.user_id == review.user_id and verified.membership.role == "agent"
        assert (
            await client.get(
                WORKSPACE,
                headers={
                    "Sec-Fetch-Site": "none",
                    "Sec-Fetch-Mode": "navigate",
                    "Sec-Fetch-Dest": "document",
                },
            )
        ).status_code == 200
        csrf = (await client.get(PREFIX + "/session/csrf")).json()["csrf_token"]
        response = await client.post(
            PREFIX + "/facilities/incidents",
            headers={"Origin": c.d.origins[org], "X-CSRF-Token": csrf},
            json={
                "request_id": str(uuid4()),
                "report": {
                    "location_id": str(c.locations[org]),
                    "description": "Fictional fresh sign-in report",
                },
            },
        )
        assert response.status_code == 200 and response.json()["incident"]["reporter_id"] == str(
            review.user_id
        )
        replay = await client.get(PREFIX + "/callback", params=params)
        assert replay.status_code == 401
        async with c.d.c.e.c.factory() as session:
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(sessions)
                    .where(sessions.c.organization_id == org)
                )
                == 1
            )
        assert token not in page.text and csrf not in page.text


async def test_entry_does_not_accept_or_remove_an_existing_portal_session(entry_case):
    c = entry_case
    org = c.d.c.orgs[0]
    client = c.clients[org]
    client.cookies.set("dubai_portal_session", "fictional-legacy-session")
    assert (await client.get(ENTRY)).status_code == 200
    assert (await client.get(WORKSPACE)).status_code == 400
    assert client.cookies.get("dubai_portal_session") == "fictional-legacy-session"
    assert not client.cookies.get("__Host-dpd_member_" + org.hex)


@pytest.mark.parametrize("kind,expected", [("query", 400), ("body", 400), ("wrong_host", 401)])
async def test_entry_rejects_unsupported_or_untrusted_routing(entry_case, kind, expected):
    c = entry_case
    client = c.clients[c.d.c.orgs[0]]
    response = await client.request(
        "GET",
        ENTRY + ("?return_to=https://other.example.com" if kind == "query" else ""),
        **(
            {"content": b"x"}
            if kind == "body"
            else {"headers": {"Host": "other.example.com"}}
            if kind == "wrong_host"
            else {}
        ),
    )
    assert response.status_code == expected and response.headers["cache-control"] == "no-store"


async def test_provider_failure_never_enters_workspace(entry_case):
    c = entry_case
    org = c.d.c.orgs[0]
    c.d.failure = "unknown_subject"
    response, _ = await signin(c, org)
    assert response.status_code == 401
    assert not c.clients[org].cookies.get("__Host-dpd_member_" + org.hex)
    assert (await c.clients[org].get(WORKSPACE)).status_code == 401


async def test_successful_member_signin_does_not_create_facilities_grants(entry_case):
    c = entry_case
    org = c.d.c.orgs[0]
    async with c.d.c.e.c.factory() as session, session.begin():
        await session.execute(sa.delete(Grant).where(Grant.organization_id == org))
    callback, _ = await signin(c, org)
    assert callback.status_code == 303
    client = c.clients[org]
    assert (await client.get(WORKSPACE)).status_code == 200
    assert (await client.get(PREFIX + "/facilities/directory/locations")).json()["page"][
        "items"
    ] == []
    csrf = (await client.get(PREFIX + "/session/csrf")).json()["csrf_token"]
    response = await client.post(
        PREFIX + "/facilities/incidents",
        headers={"Origin": c.d.origins[org], "X-CSRF-Token": csrf},
        json={
            "request_id": str(uuid4()),
            "report": {
                "location_id": str(c.locations[org]),
                "description": "Fictional denied report",
            },
        },
    )
    assert response.status_code == 403
