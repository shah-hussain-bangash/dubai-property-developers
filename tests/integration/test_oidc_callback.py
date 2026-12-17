"""Mock HTTP callback → real durable attempts/session in disposable PostgreSQL."""

import os
import secrets
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from fastapi import APIRouter, Depends, FastAPI

from apps.api.app.membership_application import PREFIX, install_mock_membership_auth
from apps.api.app.membership_http import PrivateMockAuthRoute
from core.exceptions.errors import AuthenticationError
from core.security.oidc_attempts import pkce_challenge
from core.security.oidc_callback import MockOIDCCallbackFlow, MockOIDCCodeExchange, MockOIDCProvider
from core.security.oidc_key_registry import MockOIDCKeyRegistry, MockOIDCKeySource
from core.security.organization_membership import MembershipActor
from database.models.governance import AuditLog
from database.models.identity import Organization
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.membership_sessions import MembershipSessions, sessions
from database.repositories.oidc_attempts import attempts
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_oidc_attempts import attempt_case as attempt_case
from tests.integration.test_organization_setup import setup_case as setup_case
from tests.oidc_test_support import sign, signing_key

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def callback_db_case(attempt_case):
    c = attempt_case
    private, jwk = signing_key()
    origins = {org: "https://" + org.hex + ".example.com" for org in c.orgs}
    providers = {
        org: replace(
            provider, configuration_id=uuid4(), redirect_uri=origins[org] + PREFIX + "/callback"
        )
        for org, provider in c.providers.items()
    }
    store = c.e.store(*c.e.reviews)
    for review in c.e.reviews:
        await store.enroll(c.e.c.actor, review.review_id, c.e.proof)
    # Synthetic prerequisite only: Google tokens do not establish privileged MFA.
    async with c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member).where(Member.organization_id.in_(c.orgs)).values(role="agent")
        )
    attempt_store = c.store(providers=providers)
    member_sessions = MembershipSessions(
        c.e.c.factory, trusted_issuers=c.e.allowed, clock=lambda: c.e.c.clock[0]
    )
    state = SimpleNamespace(
        c=c,
        calls=[],
        authorization={},
        failure=None,
        origins=origins,
        providers=providers,
        member_sessions=member_sessions,
        key_calls=[],
        signer=private,
        jwk=jwk,
    )

    def transport(org, request):
        state.calls.append(org)
        if state.failure == "timeout":
            raise httpx.ReadTimeout("synthetic uncertain response")
        form = parse_qs(request.content.decode())
        auth = state.authorization[org]
        assert pkce_challenge(form["code_verifier"][0]) == auth["code_challenge"][0]
        assert form["redirect_uri"] == [providers[org].redirect_uri]
        now = c.e.c.clock[0]
        claims = {
            "iss": providers[org].issuer,
            "sub": "unlinked-fictional-subject"
            if state.failure == "unknown_subject"
            else c.e.reviews[0].subject,
            "aud": providers[org].client_id,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
            "auth_time": int(now.timestamp()),
            "nonce": auth["nonce"][0],
        }
        token = sign(state.signer, state.jwk, claims)
        if state.failure == "bad_signature":
            token = token[:-10] + "A" * 10
        return httpx.Response(200, json={"id_token": token})

    def key_transport(request):
        state.key_calls.append(request)
        assert request.method == "GET"
        return httpx.Response(200, json={"keys": [state.jwk]})

    registry = MockOIDCKeyRegistry(
        {
            org: MockOIDCKeySource(provider, "https://mock.example.com/keys/" + org.hex)
            for org, provider in providers.items()
        },
        transport=httpx.MockTransport(key_transport),
        clock=lambda: c.e.c.clock[0],
    )
    for org in c.orgs:
        await registry.refresh(org, expected_generation=0)
    state.registry = registry

    exchanges = {}
    for org in c.orgs:
        config = MockOIDCProvider(
            providers[org], "https://mock.example.com/authorize", "https://mock.example.com/token"
        )
        exchanges[org] = MockOIDCCodeExchange(
            config, transport=httpx.MockTransport(lambda request, org=org: transport(org, request))
        )
    flow = MockOIDCCallbackFlow(
        attempts=attempt_store,
        sessions=member_sessions,
        exchanges=exchanges,
        verifier_factory=registry.bind(providers),
        clock=lambda: c.e.c.clock[0],
    )
    state.member_flow = flow
    clients = {}
    csrf_secret = secrets.token_bytes(32)
    for org in c.orgs:
        app = FastAPI()
        install_mock_membership_auth(
            app,
            enabled=True,
            environment="test",
            flow=flow,
            trusted_origins=origins,
            get_organization=lambda org=org: org,
            rate_guard=lambda: None,
            clock=lambda: c.e.c.clock[0],
            session_routes_enabled=True,
            membership_routes_enabled=True,
            sessions=member_sessions,
            csrf_secret=csrf_secret,
        )
        browser_transport = app.state.membership_mock_session_transport
        protected_router = APIRouter(route_class=PrivateMockAuthRoute)

        @protected_router.post("/protected-test")
        async def protected(actor: MembershipActor = Depends(browser_transport["get_actor"])):
            return {
                "organization_id": str(actor.organization_id),
                "user_id": str(actor.user_id),
                "version": actor.membership_version,
            }

        app.include_router(protected_router)
        clients[org] = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origins[org], follow_redirects=False
        )
    state.clients = clients
    try:
        yield state
    finally:
        for client in clients.values():
            await client.aclose()


async def begin(d, org):
    response = await d.clients[org].post(
        PREFIX + "/start", headers={"Origin": d.origins[org], "X-DPD-Login": "1"}
    )
    assert response.status_code == 200
    auth = parse_qs(urlsplit(response.json()["authorization_url"]).query)
    d.authorization[org] = auth
    return {
        "code": "fictional-authorization-code",
        "state": auth["state"][0],
        "iss": d.providers[org].issuer,
    }


async def test_two_organizations_mock_http_callback_issues_distinct_durable_owned_sessions(
    callback_db_case,
):
    d, tokens = callback_db_case, []
    for org, review in zip(d.c.orgs, d.c.e.reviews, strict=True):
        params = await begin(d, org)
        response = await d.clients[org].get(PREFIX + "/callback", params=params)
        assert response.status_code == 303 and response.headers["location"] == "/"
        token = d.clients[org].cookies.get("__Host-dpd_member_" + org.hex)
        verified = await d.member_sessions.verify(token)
        assert verified.membership.organization_id == org
        assert verified.membership.user_id == review.user_id
        assert verified.membership.role == "agent" and verified.mfa_verified_at is None
        tokens.append(token)
        replay = await d.clients[org].get(PREFIX + "/callback", params=params)
        assert replay.status_code == 401 and "set-cookie" not in replay.headers
    assert len(set(tokens)) == 2 and len(d.calls) == 2
    async with d.c.e.c.factory() as session:
        rows = (
            (
                await session.execute(
                    sa.select(attempts).where(attempts.c.organization_id.in_(d.c.orgs))
                )
            )
            .mappings()
            .all()
        )
        assert len(rows) == 2 and all(
            row["status"] == "consumed" and row["pkce_ciphertext"] is None for row in rows
        )


@pytest.mark.parametrize("failure", ["timeout", "bad_signature", "unknown_subject"])
async def test_failed_mock_http_callback_has_no_durable_session_or_retry(callback_db_case, failure):
    d, org = callback_db_case, callback_db_case.c.orgs[0]
    d.failure = failure
    params = await begin(d, org)
    response = await d.clients[org].get(PREFIX + "/callback", params=params)
    assert response.status_code == 401 and "set-cookie" not in response.headers
    assert (await d.clients[org].get(PREFIX + "/callback", params=params)).status_code == 401
    assert d.calls == [org]
    async with d.c.e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(sessions)
                .where(sessions.c.organization_id == org)
            )
            == 0
        )
        row = (
            (await session.execute(sa.select(attempts).where(attempts.c.organization_id == org)))
            .mappings()
            .one()
        )
        assert row["status"] == ("consumed" if failure == "unknown_subject" else "failed")
        assert row["pkce_ciphertext"] is None


async def test_mock_http_wrong_issuer_or_browser_does_not_claim_durable_attempt(callback_db_case):
    d, org = callback_db_case, callback_db_case.c.orgs[0]
    params = await begin(d, org)
    assert (
        await d.clients[org].get(
            PREFIX + "/callback", params={**params, "iss": "https://other.example.com"}
        )
    ).status_code == 401
    d.clients[org].cookies.clear()
    assert (await d.clients[org].get(PREFIX + "/callback", params=params)).status_code == 401
    assert not d.calls
    async with d.c.e.c.factory() as session:
        row = (
            (await session.execute(sa.select(attempts).where(attempts.c.organization_id == org)))
            .mappings()
            .one()
        )
        assert row["status"] == "pending" and row["pkce_ciphertext"] is not None


async def test_rotated_signing_key_requires_explicit_refresh_before_new_durable_session(
    callback_db_case,
):
    d, org = callback_db_case, callback_db_case.c.orgs[0]
    first = await begin(d, org)
    assert (await d.clients[org].get(PREFIX + "/callback", params=first)).status_code == 303
    original = d.clients[org].cookies.get("__Host-dpd_member_" + org.hex)
    d.signer, d.jwk = signing_key("fictional-rotated-key")
    second = await begin(d, org)
    response = await d.clients[org].get(PREFIX + "/callback", params=second)
    assert response.status_code == 401 and "set-cookie" not in response.headers
    assert len(d.key_calls) == 2  # Unknown kid cannot trigger a key request.
    assert (await d.member_sessions.verify(original)).membership.organization_id == org
    async with d.c.e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(sessions)
                .where(sessions.c.organization_id == org)
            )
            == 1
        )
    await d.registry.refresh(org, expected_generation=d.registry.status(org).generation)
    third = await begin(d, org)
    assert (await d.clients[org].get(PREFIX + "/callback", params=third)).status_code == 303
    current = d.clients[org].cookies.get("__Host-dpd_member_" + org.hex)
    assert current != original
    assert (await d.member_sessions.verify(current)).membership.user_id == d.c.e.reviews[0].user_id
    assert len(d.key_calls) == 3


async def test_invalidating_one_organizations_keys_keeps_other_owned_callback_available(
    callback_db_case,
):
    d = callback_db_case
    one, two = d.c.orgs
    d.registry.invalidate(one)
    for org, expected in ((one, 401), (two, 303)):
        params = await begin(d, org)
        assert (
            await d.clients[org].get(PREFIX + "/callback", params=params)
        ).status_code == expected
    assert len(d.key_calls) == 2
    async with d.c.e.c.factory() as session:
        rows = (
            (
                await session.execute(
                    sa.select(sessions).where(sessions.c.organization_id.in_(d.c.orgs))
                )
            )
            .mappings()
            .all()
        )
        assert len(rows) == 1 and rows[0]["organization_id"] == two
        assert rows[0]["user_id"] == d.c.e.reviews[1].user_id


async def session_login(d, org):
    params = await begin(d, org)
    assert (await d.clients[org].get(PREFIX + "/callback", params=params)).status_code == 303
    csrf = await d.clients[org].get(PREFIX + "/session/csrf")
    assert csrf.status_code == 200
    return d.clients[org].cookies.get("__Host-dpd_member_" + org.hex), csrf.json()["csrf_token"]


async def test_http_current_membership_scoped_actor_csrf_and_idempotent_durable_logout(
    callback_db_case,
):
    d = callback_db_case
    credentials = {org: await session_login(d, org) for org in d.c.orgs}
    for org, review in zip(d.c.orgs, d.c.e.reviews, strict=True):
        client = d.clients[org]
        token, csrf = credentials[org]
        me = await client.get(PREFIX + "/session/me")
        assert me.status_code == 200 and me.json()["user_id"] == str(review.user_id)
        assert token not in me.text and me.headers["cache-control"] == "no-store"
        assert (
            await client.post("/protected-test", headers={"Origin": d.origins[org]})
        ).status_code == 403
        headers = {"Origin": d.origins[org], "X-CSRF-Token": csrf}
        actor = await client.post(
            "/protected-test", headers=headers, json={"user_id": "untrusted", "role": "owner"}
        )
        assert actor.status_code == 200 and actor.json() == {
            "organization_id": str(org),
            "user_id": str(review.user_id),
            "version": 1,
        }
        for _ in range(2):
            client.cookies.clear()
            client.cookies.set("__Host-dpd_member_" + org.hex, token)
            response = await client.post(PREFIX + "/session/logout", headers=headers)
            assert response.status_code == 204
        with pytest.raises(AuthenticationError):
            await d.member_sessions.verify(token, organization_id=org)
        assert (await client.get(PREFIX + "/session/me")).status_code == 401
    async with d.c.e.c.factory() as session:
        events = (
            await session.scalars(
                sa.select(AuditLog).where(
                    AuditLog.organization_id.in_(d.c.orgs),
                    AuditLog.action == "membership.session.revoked",
                )
            )
        ).all()
        assert len(events) == 2 and {event.organization_id for event in events} == set(d.c.orgs)


async def test_wrong_organization_cannot_read_csrf_or_revoke_other_tenants_token(callback_db_case):
    d = callback_db_case
    one, two = d.c.orgs
    token, csrf = await session_login(d, one)
    d.clients[two].cookies.set("__Host-dpd_member_" + two.hex, token)
    assert (await d.clients[two].get(PREFIX + "/session/csrf")).status_code == 401
    assert (await d.clients[two].get(PREFIX + "/session/me")).status_code == 401
    response = await d.clients[two].post(
        PREFIX + "/session/logout", headers={"Origin": d.origins[two], "X-CSRF-Token": csrf}
    )
    assert response.status_code == 403
    with pytest.raises(AuthenticationError):
        await d.member_sessions.verify(token, organization_id=two)
    assert await d.member_sessions.revoke(token, organization_id=two) is False
    assert (
        await d.member_sessions.verify(token, organization_id=one)
    ).membership.organization_id == one


@pytest.mark.parametrize("change", ["version", "suspension", "organization", "expiry"])
async def test_current_database_authority_is_rechecked_but_logout_stays_available(
    callback_db_case, change
):
    d, org = callback_db_case, callback_db_case.c.orgs[0]
    _token, csrf = await session_login(d, org)
    async with d.c.e.c.factory() as session, session.begin():
        if change == "version":
            await session.execute(
                sa.update(Member).where(Member.organization_id == org).values(version=2)
            )
        elif change == "suspension":
            await session.execute(
                sa.update(Member)
                .where(Member.organization_id == org)
                .values(status="suspended", version=2)
            )
        elif change == "organization":
            await session.execute(
                sa.update(Organization).where(Organization.id == org).values(is_active=False)
            )
    if change == "expiry":
        d.c.e.c.clock[0] += timedelta(hours=1)
    assert (await d.clients[org].get(PREFIX + "/session/me")).status_code == 401
    response = await d.clients[org].post(
        PREFIX + "/session/logout", headers={"Origin": d.origins[org], "X-CSRF-Token": csrf}
    )
    assert response.status_code == 204
    async with d.c.e.c.factory() as session:
        row = (
            (await session.execute(sa.select(sessions).where(sessions.c.organization_id == org)))
            .mappings()
            .one()
        )
        assert row["revoked_at"] is not None
