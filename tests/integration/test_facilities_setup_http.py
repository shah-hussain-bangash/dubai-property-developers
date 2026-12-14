"""Explicit setup HTTP controls with actual sessions and distinct synthetic users."""

import os
import secrets
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from apps.api.app.dependencies.membership_browser import create_mock_membership_transport
from apps.api.app.facilities_http import create_mock_facilities_routes
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]
ROOT = "/api/v1/membership-auth"
PREFIX = ROOT + "/facilities"
ORIGIN = "https://facilities.example.com"


@pytest.fixture
async def setup_http_case(provision_case):
    p = provision_case

    async def org():
        return p.f.actor.organization_id

    async def guard():
        return None

    transport = create_mock_membership_transport(
        sessions=p.f.s.store,
        trusted_origins={p.f.actor.organization_id: ORIGIN},
        csrf_secret=secrets.token_bytes(32),
        get_organization=org,
        rate_guard=guard,
        clock=lambda: p.f.c.clock[0],
        workspace_navigation_enabled=True,
    )
    app = FastAPI()
    app.include_router(transport["router"], prefix=ROOT)
    app.include_router(
        create_mock_facilities_routes(
            store=p.f.s.store.facilities_intake(environment="test"),
            directory=p.f.s.store.facilities_directory(environment="test"),
            workspace_enabled=True,
            setup=p.store,
            get_actor=transport["get_actor"],
        ),
        prefix=ROOT,
    )
    clients = []
    try:
        contexts = []
        for token in (p.f.issued.token, p.token.token):
            client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN)
            clients.append(client)
            client.cookies.set(
                "__Host-dpd_member_" + p.f.actor.organization_id.hex,
                token,
                domain="facilities.example.com",
                path="/",
            )
            response = await client.get(ROOT + "/session/csrf")
            assert response.status_code == 200
            contexts.append(
                SimpleNamespace(
                    client=client,
                    headers={"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]},
                )
            )
        yield SimpleNamespace(p=p, admin=contexts[0], agent=contexts[1])
    finally:
        for client in clients:
            await client.aclose()


def grant(c, *, version=0, active=True):
    return {
        "user_id": str(c.p.user),
        "location_id": str(c.p.f.unit),
        "permission": "report",
        "active": active,
        "version": version,
        "membership_version": 1,
    }


async def test_admin_grants_distinct_reporter_then_revokes_without_changing_commercial_role(
    setup_http_case,
):
    c = setup_http_case
    inspect = PREFIX + "/setup/grants/" + str(c.p.user) + "/" + str(c.p.f.unit) + "/report"
    assert (await c.admin.client.get(inspect)).json()["grant"] is None
    assert (await c.agent.client.get(inspect)).status_code == 403
    report = {
        "request_id": str(uuid4()),
        "report": {"location_id": str(c.p.f.unit), "description": "Fictional water leak · تسرب"},
    }
    assert (
        await c.agent.client.post(PREFIX + "/incidents", headers=c.agent.headers, json=report)
    ).status_code == 403
    created = await c.admin.client.post(
        PREFIX + "/setup/grants", headers=c.admin.headers, json=grant(c)
    )
    assert created.status_code == 200 and created.json()["grant"]["version"] == 1
    response = await c.agent.client.post(
        PREFIX + "/incidents", headers=c.agent.headers, json=report
    )
    assert response.status_code == 200, response.text
    incident = response.json()["incident"]
    assert incident["reporter_id"] == str(c.p.user)
    read = PREFIX + "/incidents/" + incident["id"]
    assert (await c.admin.client.get(read)).status_code == 200
    revoked = await c.admin.client.post(
        PREFIX + "/setup/grants", headers=c.admin.headers, json=grant(c, version=1, active=False)
    )
    assert revoked.status_code == 200 and revoked.json()["grant"]["version"] == 2
    current = await c.admin.client.get(inspect)
    assert current.status_code == 200 and current.json()["grant"]["version"] == 2
    assert current.headers["cache-control"] == "no-store"
    denied = await c.agent.client.get(read)
    assert denied.status_code == 403 and denied.headers["cache-control"] == "no-store"
    assert (await c.admin.client.get(read)).status_code == 200
    me = await c.agent.client.get(ROOT + "/session/me")
    assert me.json()["role"] == "agent" and me.json()["membership_version"] == 1


@pytest.mark.parametrize("page", ["/setup/workspace", "/setup/locations/new", "/setup/permissions"])
@pytest.mark.parametrize(
    "kind,expected",
    [("owner", 200), ("agent", 403), ("query", 400), ("body", 400), ("cross_site", 403)],
)
async def test_registry_shell_requires_current_owner_and_fixed_same_origin_route(
    setup_http_case, kind, expected, page
):
    c = setup_http_case
    client = c.agent.client if kind == "agent" else c.admin.client
    response = await client.request(
        "GET",
        PREFIX + page + ("?return_to=/other" if kind == "query" else ""),
        **(
            {"content": b"unsupported"}
            if kind == "body"
            else {"headers": {"Sec-Fetch-Site": "cross-site"}}
            if kind == "cross_site"
            else {}
        ),
    )
    assert response.status_code == expected
    assert response.headers["cache-control"] == "no-store"
    if expected == 200:
        title = {
            "/setup/workspace": "Your buildings, units and assets",
            "/setup/locations/new": "Add an operational location",
            "/setup/permissions": "Review location access",
        }[page]
        assert title in response.text
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    else:
        assert "Your buildings, units and assets" not in response.text
        assert "Add an operational location" not in response.text
        assert "Review location access" not in response.text


async def test_owner_member_projection_is_paginated_scoped_and_minimal(setup_http_case):
    c = setup_http_case
    response = await c.admin.client.get(PREFIX + "/setup/members?limit=1")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    first = response.json()["page"]
    assert len(first["items"]) == 1 and first["next_after"] == first["items"][0]["user_id"]
    response = await c.admin.client.get(
        PREFIX + "/setup/members?limit=1&after=" + first["next_after"]
    )
    second = response.json()["page"]
    assert len(second["items"]) == 1 and second["next_after"] is None
    rows = first["items"] + second["items"]
    assert {row["user_id"] for row in rows} == {str(c.p.user), str(c.p.f.actor.user_id)}
    assert all(row["organization_id"] == str(c.p.f.actor.organization_id) for row in rows)
    assert all(
        set(row) == {"organization_id", "user_id", "role", "status", "version", "display_name"}
        for row in rows
    )
    assert (await c.agent.client.get(PREFIX + "/setup/members")).status_code == 403


@pytest.mark.parametrize(
    "query,expected",
    [
        ("?limit=0", 422),
        ("?limit=51", 422),
        ("?limit=1&limit=2", 400),
        ("?after=invalid", 422),
        ("?organization_id=other", 400),
    ],
)
async def test_member_projection_rejects_invalid_or_scope_selecting_queries(
    setup_http_case, query, expected
):
    response = await setup_http_case.admin.client.get(PREFIX + "/setup/members" + query)
    assert response.status_code == expected
    assert response.headers["cache-control"] == "no-store"


async def test_admin_http_creates_idempotent_location_hierarchy(setup_http_case):
    c = setup_http_case
    parent = None
    for kind, code in (
        ("building", "Fictional Tower · مبنى"),
        ("unit", "Fictional 201"),
        ("asset", "Fictional pipe"),
    ):
        id_ = uuid4()
        c.p.locations.append(id_)
        body = {
            "id": str(id_),
            "kind": kind,
            "code": code,
            "parent_id": str(parent) if parent else None,
        }
        response = await c.admin.client.post(
            PREFIX + "/setup/locations", headers=c.admin.headers, json=body
        )
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store" and response.json()["mode"] == "mock"
        repeated = await c.admin.client.post(
            PREFIX + "/setup/locations", headers=c.admin.headers, json=body
        )
        assert repeated.json() == response.json()
        parent = id_


@pytest.mark.parametrize(
    "kind",
    [
        "agent_self_grant",
        "agent_location",
        "missing_csrf",
        "injected_org",
        "bool_version",
        "stale_membership",
        "stale_grant",
    ],
)
async def test_setup_http_rejects_unauthorized_or_stale_requests(setup_http_case, kind):
    c = setup_http_case
    context, path, body, expected = c.admin, "/setup/grants", grant(c), 422
    if kind == "agent_self_grant":
        context, expected = c.agent, 403
    elif kind == "agent_location":
        context, path, expected = c.agent, "/setup/locations", 403
        body = {"id": str(uuid4()), "kind": "building", "code": "Unauthorized"}
    elif kind == "missing_csrf":
        expected = 403
    elif kind == "injected_org":
        body["organization_id"] = str(uuid4())
    elif kind == "bool_version":
        body["version"] = True
    elif kind == "stale_membership":
        body["membership_version"] = 2
        expected = 409
    elif kind == "stale_grant":
        body["version"] = 1
        expected = 409
    response = await context.client.post(
        PREFIX + path, headers={} if kind == "missing_csrf" else context.headers, json=body
    )
    assert response.status_code == expected, response.text
    assert response.headers["cache-control"] == "no-store"
