"""Mock HTTP callback → real durable attempts/session in disposable PostgreSQL."""

import os
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from fastapi import FastAPI

from apps.api.app.membership_application import PREFIX, install_mock_membership_auth
from core.security.oidc_attempts import pkce_challenge
from core.security.oidc_callback import MockOIDCCallbackFlow, MockOIDCCodeExchange, MockOIDCProvider
from core.security.oidc_verification import OIDCIDTokenVerifier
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
        token = sign(private, jwk, claims)
        if state.failure == "bad_signature":
            token = token[:-10] + "A" * 10
        return httpx.Response(200, json={"id_token": token})

    def verifier(org, consumer):
        return OIDCIDTokenVerifier(
            issuer=providers[org].issuer,
            client_id=providers[org].client_id,
            jwks={"keys": [jwk]},
            keys_fetched_at=c.e.c.clock[0],
            keys_expires_at=c.e.c.clock[0] + timedelta(minutes=30),
            nonce_consumer=consumer,
            clock=lambda: c.e.c.clock[0],
        )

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
        verifier_factory=verifier,
        clock=lambda: c.e.c.clock[0],
    )
    clients = {}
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
        )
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
