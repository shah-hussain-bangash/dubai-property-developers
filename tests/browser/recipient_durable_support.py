"""Actual browser + durable PostgreSQL composition, never application startup."""

import base64
import hashlib
import secrets
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
from fastapi import APIRouter, FastAPI
from fastapi.responses import HTMLResponse

from apps.api.app.membership_application import PREFIX as MEMBER_PREFIX
from apps.api.app.membership_application import install_mock_membership_auth
from apps.api.app.membership_http import PrivateMockAuthRoute
from apps.api.app.recipient_application import PREFIX, install_mock_recipient_auth
from core.security.oidc_attempts import OIDCProviderConfig, PKCECipher, pkce_challenge
from core.security.oidc_callback import MockOIDCCallbackFlow, MockOIDCCodeExchange, MockOIDCProvider
from core.security.oidc_verification import OIDCIDTokenVerifier
from core.security.recipient_flow import MockRecipientFlow
from database.repositories.invitation_redemption import ControlledInvitationRedemption
from database.repositories.membership_sessions import MembershipSessions
from database.repositories.oidc_attempts import PostgreSQLOIDCAttempts
from database.repositories.recipient_intents import PostgreSQLRecipientIntents
from tests.oidc_test_support import sign, signing_key
from tests.operator_review_support import install_durable_operator_fixture, install_operator_fixture


def durable_apps(c, origins, *, durable_operator=False):
    def clock():
        return c.d.c.e.c.clock[0]

    factory = c.d.c.e.c.factory
    key, jwk = signing_key()
    state = SimpleNamespace(
        authorization={},
        calls=[],
        origins=origins,
        c=c,
        truncate_acceptance=False,
        truncated_responses=0,
    )
    providers = {}
    for profile, prefix in [("member", MEMBER_PREFIX), ("recipient", PREFIX)]:
        providers[profile] = {
            org: OIDCProviderConfig(
                uuid4(),
                c.plans[org].enrollment.issuer,
                "fictional-" + profile + "-browser",
                origin + prefix + "/callback",
            )
            for org, origin in origins.items()
        }
    plans = {
        org: replace(plan, client_id=providers["recipient"][org].client_id)
        for org, plan in c.plans.items()
    }
    redemption = ControlledInvitationRedemption(
        factory, plans=list(plans.values()), trusted_issuers=c.d.c.e.allowed, clock=clock
    )
    cipher = PKCECipher({"fixture": secrets.token_bytes(32)}, "fixture")
    member_attempts = PostgreSQLOIDCAttempts(
        factory, providers=providers["member"], cipher=cipher, clock=clock
    )
    recipient_store = PostgreSQLRecipientIntents(
        factory, providers=providers["recipient"], cipher=cipher, clock=clock
    )
    sessions = MembershipSessions(factory, trusted_issuers=c.d.c.e.allowed, clock=clock)

    def exchanges(profile):
        def transport(org, request):
            form = parse_qs(request.content.decode())
            code = form["code"][0]
            assert code.startswith(profile + ".")
            browser_state = code.removeprefix(profile + ".")
            auth = state.authorization[(org, profile, browser_state)]
            provider = providers[profile][org]
            assert form["client_id"] == [provider.client_id] and form["redirect_uri"] == [
                provider.redirect_uri
            ]
            assert pkce_challenge(form["code_verifier"][0]) == auth["code_challenge"][0]
            state.calls.append((org, profile))
            now = clock()
            claims = dict(
                iss=provider.issuer,
                aud=provider.client_id,
                sub=plans[org].enrollment.subject,
                iat=int(now.timestamp()),
                auth_time=int(now.timestamp()),
                exp=int((now + timedelta(minutes=5)).timestamp()),
                nonce=auth["nonce"][0],
            )
            if profile == "recipient":
                claims.update(email="recipient@example.com", email_verified=True)
            return httpx.Response(200, json={"id_token": sign(key, jwk, claims)})

        return {
            org: MockOIDCCodeExchange(
                MockOIDCProvider(
                    provider, "https://mock.example.com/authorize", "https://mock.example.com/token"
                ),
                transport=httpx.MockTransport(lambda request, org=org: transport(org, request)),
            )
            for org, provider in providers[profile].items()
        }

    def verifier(profile):
        def create(org, consumer):
            provider = providers[profile][org]
            return OIDCIDTokenVerifier(
                issuer=provider.issuer,
                client_id=provider.client_id,
                jwks={"keys": [jwk]},
                keys_fetched_at=clock(),
                keys_expires_at=clock() + timedelta(minutes=30),
                nonce_consumer=consumer,
                clock=clock,
            )

        return create

    normal = MockOIDCCallbackFlow(
        attempts=member_attempts,
        sessions=sessions,
        exchanges=exchanges("member"),
        verifier_factory=verifier("member"),
        clock=clock,
    )
    recipient = MockRecipientFlow(
        store=recipient_store,
        redemption=redemption,
        normal_flow=normal,
        exchanges=exchanges("recipient"),
        verifier_factory=verifier("recipient"),
        code_cipher=PKCECipher({"cookie": secrets.token_bytes(32)}, "cookie"),
        clock=clock,
    )
    # Public fixture shell: callback redirects can have Sec-Fetch-Site:none/cross-site.
    # All actual member data comes from the existing protected same-origin API read.
    script = """fetch('MEMBER_PREFIX/session/me',{credentials:'same-origin',cache:'no-store'})
.then(async r=>{if(!r.ok)throw Error('sign-in required');return r.json();})
.then(me=>{document.getElementById('identity').textContent='Organization: '+me.organization_id+' | Member: '+me.user_id+' | Role: '+me.role;})
.catch(()=>{document.getElementById('identity').textContent='Fresh member sign-in required';});""".replace(
        "MEMBER_PREFIX", MEMBER_PREFIX
    )
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()

    async def member_page():
        return HTMLResponse(
            '<!doctype html><html lang="en"><title>Fictional member workspace</title><h1>Fictional member workspace</h1><p id="identity">Checking session...</p><script>'
            + script
            + "</script></html>",
            headers={
                "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; connect-src 'self'; script-src 'sha256-"
                + digest
                + "'"
            },
        )

    class LostAcceptanceAcknowledgement:
        """Test-only transport fault after the real transaction and response preparation."""

        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            truncate = False

            async def intercept(message):
                nonlocal truncate
                if (
                    scope.get("path") == PREFIX + "/accept"
                    and message["type"] == "http.response.start"
                    and message["status"] == 200
                    and state.truncate_acceptance
                ):
                    truncate = True
                    state.truncate_acceptance = False
                if truncate and message["type"] == "http.response.body":
                    state.truncated_responses += 1
                    await send({"type": "http.response.body", "body": b"{", "more_body": True})
                    raise ConnectionResetError("Injected fictional acknowledgement interruption")
                await send(message)

            await self.app(scope, receive, intercept)

    apps = {}
    for org in origins:
        app = FastAPI()
        app.add_middleware(LostAcceptanceAcknowledgement)
        install_mock_membership_auth(
            app,
            enabled=True,
            environment="test",
            flow=normal,
            trusted_origins=origins,
            get_organization=lambda org=org: org,
            rate_guard=lambda: None,
            clock=clock,
            post_login_path="/member-test",
            session_routes_enabled=True,
            sessions=sessions,
            csrf_secret=secrets.token_bytes(32),
        )
        install_mock_recipient_auth(
            app,
            enabled=True,
            environment="test",
            flow=recipient,
            trusted_origins=origins,
            get_organization=lambda org=org: org,
            get_operator=lambda: c.d.c.e.c.actor,
            rate_guard=lambda: None,
            csrf_secret=secrets.token_bytes(32),
            clock=clock,
            review_page_enabled=True,
        )
        pages = APIRouter(route_class=PrivateMockAuthRoute)
        pages.get("/member-test")(member_page)
        app.include_router(pages)
        apps[org] = app
    state.apps, state.plans, state.providers, state.sessions = apps, plans, providers, sessions
    if durable_operator:
        state.operator_compositions, state.operator_access = install_durable_operator_fixture(
            apps, recipient, plans, factory, origins, c.d.c.e.c.actor, c.d.c.e.c.platform, clock
        )
    else:
        state.outcome_review, state.operator_tokens = install_operator_fixture(
            apps, recipient, plans, factory, origins, lambda: c.d.c.e.c.actor, clock
        )
    return state
