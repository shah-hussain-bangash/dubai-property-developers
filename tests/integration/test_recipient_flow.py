"""Recipient ASGI journey with disposable PostgreSQL and signed synthetic tokens."""

import asyncio
import os
import secrets
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from fastapi import FastAPI

from apps.api.app.membership_application import install_mock_membership_auth
from apps.api.app.recipient_application import PREFIX, install_mock_recipient_auth
from core.exceptions.errors import AuthenticationError
from core.security.oidc_attempts import PKCECipher, pkce_challenge
from core.security.oidc_callback import MockOIDCCodeExchange, MockOIDCProvider
from core.security.oidc_verification import OIDCIDTokenVerifier, nonce_digest
from core.security.recipient_flow import MockRecipientFlow
from database.repositories.invitation_redemption import ControlledInvitationRedemption
from database.repositories.oidc_attempts import attempts
from database.repositories.recipient_intents import PostgreSQLRecipientIntents, intents
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_invitation_redemption import counts
from tests.integration.test_invitation_redemption import redemption_case as redemption_case
from tests.integration.test_oidc_attempts import attempt_case as attempt_case
from tests.integration.test_oidc_callback import callback_db_case as callback_db_case
from tests.integration.test_organization_setup import setup_case as setup_case
from tests.oidc_test_support import sign

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def recipient_db_case(redemption_case):
    c, d = redemption_case, redemption_case.d

    def clock():
        return d.c.e.c.clock[0]

    providers = {
        org: replace(
            p,
            configuration_id=uuid4(),
            client_id="fictional-recipient-client",
            redirect_uri=d.origins[org] + PREFIX + "/callback",
        )
        for org, p in d.providers.items()
    }
    plans = {
        org: replace(plan, client_id=providers[org].client_id) for org, plan in c.plans.items()
    }
    redemption = ControlledInvitationRedemption(
        d.c.e.c.factory, plans=list(plans.values()), trusted_issuers=d.c.e.allowed, clock=clock
    )
    cipher = PKCECipher({"fixture": secrets.token_bytes(32)}, "fixture")
    code_cipher = PKCECipher({"cookie": secrets.token_bytes(32)}, "cookie")
    store = PostgreSQLRecipientIntents(
        d.c.e.c.factory, providers=providers, cipher=cipher, clock=clock
    )
    r = SimpleNamespace(
        c=c,
        d=d,
        providers=providers,
        plans=plans,
        store=store,
        calls=[],
        auth={},
        failure=None,
        clients={},
        apps={},
        clock=clock,
        cipher=cipher,
        code_cipher=code_cipher,
    )

    def transport(org, request):
        r.calls.append(org)
        if r.failure == "timeout":
            raise httpx.ReadTimeout("synthetic uncertain provider outcome")
        form, auth, provider = parse_qs(request.content.decode()), r.auth[org], providers[org]
        assert form["redirect_uri"] == [provider.redirect_uri]
        assert form["client_id"] == [provider.client_id]
        assert pkce_challenge(form["code_verifier"][0]) == auth["code_challenge"][0]
        assert form["code"] == ["fictional-recipient-code"]
        now = clock()
        return httpx.Response(
            200,
            json={
                "id_token": sign(
                    d.signer,
                    d.jwk,
                    dict(
                        iss=provider.issuer,
                        aud=provider.client_id,
                        sub=plans[org].enrollment.subject,
                        iat=int(now.timestamp()),
                        auth_time=int(now.timestamp()),
                        exp=int((now + timedelta(minutes=5)).timestamp()),
                        nonce=auth["nonce"][0],
                        email="recipient@example.com",
                        email_verified=r.failure != "unsigned_email",
                    ),
                )
            },
        )

    def verifier(org, consumer):
        return OIDCIDTokenVerifier(
            issuer=providers[org].issuer,
            client_id=providers[org].client_id,
            jwks={"keys": [d.jwk]},
            keys_fetched_at=clock(),
            keys_expires_at=clock() + timedelta(minutes=30),
            nonce_consumer=consumer,
            clock=clock,
        )

    exchanges = {
        org: MockOIDCCodeExchange(
            MockOIDCProvider(
                provider, "https://mock.example.com/authorize", "https://mock.example.com/token"
            ),
            transport=httpx.MockTransport(lambda request, org=org: transport(org, request)),
        )
        for org, provider in providers.items()
    }
    flow = MockRecipientFlow(
        store=store,
        redemption=redemption,
        normal_flow=d.member_flow,
        exchanges=exchanges,
        verifier_factory=verifier,
        code_cipher=code_cipher,
        clock=clock,
    )
    r.flow = flow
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
            clock=clock,
        )
        install_mock_recipient_auth(
            app,
            enabled=True,
            environment="test",
            flow=flow,
            trusted_origins=d.origins,
            get_organization=lambda org=org: org,
            get_operator=lambda: d.c.e.c.actor,
            rate_guard=lambda: None,
            csrf_secret=secrets.token_bytes(32),
            review_page_enabled=True,
            clock=clock,
        )
        r.apps[org] = app
        r.clients[org] = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=d.origins[org], follow_redirects=False
        )
    try:
        yield r
    finally:
        for client in r.clients.values():
            await client.aclose()


async def begin(r, org):
    response = await r.clients[org].post(
        PREFIX + "/start",
        headers={"Origin": r.d.origins[org], "X-DPD-Recipient": "1"},
        json={"review_id": str(r.plans[org].enrollment.review_id), "token": r.c.tokens[org]},
    )
    assert response.status_code == 200, response.text
    r.auth[org] = parse_qs(urlsplit(response.json()["authorization_url"]).query)
    return dict(
        state=r.auth[org]["state"][0], code="fictional-recipient-code", iss=r.providers[org].issuer
    )


async def ready(r, org):
    params = await begin(r, org)
    response = await r.clients[org].get(PREFIX + "/callback", params=params)
    assert response.status_code == 303 and not r.calls
    assert response.headers["location"] == "/recipient-review"
    for value in response.headers.get_list("set-cookie"):
        assert all(flag in value for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"))
        assert "Domain=" not in value and "fictional-recipient-code" not in value
    response = await r.clients[org].get(PREFIX + "/intent")
    assert response.status_code == 200 and response.json()["status"] == "ready"
    return params, {"Origin": r.d.origins[org], "X-CSRF-Token": response.json()["csrf_token"]}


async def row(r, org):
    async with r.d.c.e.c.factory() as session:
        return dict(
            (await session.execute(sa.select(intents).where(intents.c.organization_id == org)))
            .mappings()
            .one()
        )


async def test_two_organizations_accept_once_and_require_separate_fresh_member_sign_in(
    recipient_db_case,
):
    r = recipient_db_case
    for org in r.d.c.orgs:
        r.calls.clear()
        params, headers = await ready(r, org)
        before = await row(r, org)
        assert before["state_hash"] == nonce_digest(params["state"])
        for raw in (
            params["state"],
            params["code"],
            r.c.tokens[org],
            "recipient@example.com",
            r.plans[org].enrollment.subject,
        ):
            assert raw not in str(before)
        response = await r.clients[org].post(
            PREFIX + "/accept", headers=headers, json={"token": r.c.tokens[org]}
        )
        assert response.status_code == 200 and response.json()["next"] == "fresh_member_sign_in"
        assert response.headers["cache-control"] == "no-store"
        assert (await row(r, org))["status"] == "accepted"
        assert (await row(r, org))["code_hash"] is None
        assert await counts(r.c, org) == (1, 1, "accepted", 1)
        assert r.calls == [org] and not any("member_" in name for name in r.clients[org].cookies)
        assert (
            await r.clients[org].post(
                PREFIX + "/accept", headers=headers, json={"token": r.c.tokens[org]}
            )
        ).status_code == 401
        async with r.d.c.e.c.factory() as session:
            attempt = (
                (
                    await session.execute(
                        sa.select(attempts).where(attempts.c.state_hash == before["state_hash"])
                    )
                )
                .mappings()
                .one()
            )
            assert attempt["status"] == "consumed" and attempt["pkce_ciphertext"] is None


@pytest.mark.parametrize("failure", ["timeout", "unsigned_email", "audit", "outcome"])
async def test_failed_or_uncertain_acceptance_never_retries(recipient_db_case, failure):
    r, org = recipient_db_case, recipient_db_case.d.c.orgs[0]
    _, headers = await ready(r, org)
    r.failure = failure
    if failure == "audit":
        target = patch.object(
            ControlledInvitationRedemption,
            "_audit",
            side_effect=RuntimeError("synthetic audit failure"),
        )
    elif failure == "outcome":
        original = r.store.finish

        async def finish(*args, accepted):
            if accepted:
                raise AuthenticationError("synthetic lost completion acknowledgement")
            return await original(*args, accepted=accepted)

        target = patch.object(r.store, "finish", side_effect=finish)
    else:
        from contextlib import nullcontext

        target = nullcontext()
    with target:
        response = await r.clients[org].post(
            PREFIX + "/accept", headers=headers, json={"token": r.c.tokens[org]}
        )
    assert response.status_code == 401 and "set-cookie" not in response.headers
    assert (await row(r, org))["status"] == "failed" and r.calls == [org]
    assert await counts(r.c, org) == (
        (1, 1, "accepted", 1) if failure == "outcome" else (0, 0, "pending", 0)
    )
    assert (
        await r.clients[org].post(
            PREFIX + "/accept", headers=headers, json={"token": r.c.tokens[org]}
        )
    ).status_code == 401
    assert r.calls == [org] and not any("member_" in key for key in r.clients[org].cookies)


async def test_competing_acceptance_has_one_exchange_and_one_atomic_redemption(recipient_db_case):
    r, org = recipient_db_case, recipient_db_case.d.c.orgs[0]
    _, headers = await ready(r, org)
    responses = await asyncio.gather(
        *[
            r.clients[org].post(
                PREFIX + "/accept", headers=headers, json={"token": r.c.tokens[org]}
            )
            for _ in range(2)
        ]
    )
    assert sorted(response.status_code for response in responses) == [200, 401]
    assert r.calls == [org] and await counts(r.c, org) == (1, 1, "accepted", 1)


async def test_wrong_organization_browser_and_normal_state_are_refused_before_exchange(
    recipient_db_case,
):
    r = recipient_db_case
    org, other = r.d.c.orgs
    params = await begin(r, org)
    await begin(r, other)
    assert (await r.clients[other].get(PREFIX + "/callback", params=params)).status_code == 401
    binding = r.clients[org].cookies.get("__Host-dpd_rb_" + org.hex)
    with pytest.raises(AuthenticationError):
        await r.store.get(org, params["state"], secrets.token_urlsafe(32))
    normal = await r.d.c.store(providers=r.d.providers).start(org, binding)
    assert (
        await r.clients[org].get(PREFIX + "/callback", params={**params, "state": normal.state})
    ).status_code == 401
    assert not r.calls and await counts(r.c, org) == (0, 0, "pending", 0)


async def test_new_store_recovers_ready_intent_and_old_cookie_with_supplied_keys(recipient_db_case):
    r, org = recipient_db_case, recipient_db_case.d.c.orgs[0]
    params, headers = await ready(r, org)
    recovered = PostgreSQLRecipientIntents(
        r.d.c.e.c.factory, providers=r.providers, cipher=r.cipher, clock=r.clock
    )
    r.flow.store = recovered
    response = await r.clients[org].post(
        PREFIX + "/accept", headers=headers, json={"token": r.c.tokens[org]}
    )
    assert response.status_code == 200 and await counts(r.c, org) == (1, 1, "accepted", 1)
    assert r.calls == [org]
    assert params["state"] not in str(await row(r, org))


async def test_changed_review_or_provider_epoch_refuses_ready_intent(recipient_db_case):
    r, org = recipient_db_case, recipient_db_case.d.c.orgs[0]
    params, _ = await ready(r, org)
    binding = r.clients[org].cookies.get("__Host-dpd_rb_" + org.hex)
    changed = PostgreSQLRecipientIntents(
        r.d.c.e.c.factory,
        providers={**r.providers, org: replace(r.providers[org], configuration_id=uuid4())},
        cipher=r.cipher,
        clock=r.clock,
    )
    with pytest.raises(AuthenticationError):
        await changed.get(org, params["state"], binding)
    async with r.d.c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(intents)
            .where(intents.c.organization_id == org)
            .values(review_fingerprint="f" * 64)
        )
    assert (await r.clients[org].get(PREFIX + "/intent")).status_code == 401
    assert not r.calls


async def test_invalid_start_rolls_back_attempt_and_pruning_cascades_intent(recipient_db_case):
    r, org = recipient_db_case, recipient_db_case.d.c.orgs[0]
    with pytest.raises(AuthenticationError):
        await r.store.begin(org, secrets.token_urlsafe(32), r.plans[org], secrets.token_urlsafe(32))
    async with r.d.c.e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(intents)
                .where(intents.c.organization_id == org)
            )
            == 0
        )
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(attempts)
                .where(attempts.c.organization_id == org)
            )
            == 0
        )
    params = await begin(r, org)
    async with r.d.c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.delete(attempts).where(attempts.c.state_hash == nonce_digest(params["state"]))
        )
    async with r.d.c.e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(intents)
                .where(intents.c.organization_id == org)
            )
            == 0
        )


async def test_local_review_page_reads_durable_intent_without_accepting_it(recipient_db_case):
    r, org = recipient_db_case, recipient_db_case.d.c.orgs[0]
    params, headers = await ready(r, org)
    response = await r.clients[org].get("/recipient-review")
    assert response.status_code == 200 and "Local mock only" in response.text
    assert response.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert r.c.tokens[org] not in response.text and params["state"] not in response.text
    assert (await row(r, org))["status"] == "ready" and not r.calls
    assert await counts(r.c, org) == (0, 0, "pending", 0)
    accepted = await r.clients[org].post(
        PREFIX + "/accept", headers=headers, json={"token": r.c.tokens[org]}
    )
    assert accepted.status_code == 200 and await counts(r.c, org) == (1, 1, "accepted", 1)
    assert (await r.clients[org].get(PREFIX + "/intent")).status_code == 401
    assert not any("member_" in name for name in r.clients[org].cookies)
