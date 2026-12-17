"""Isolated browser-only composition: signed mock exchange and fake persistence.

Never imported by application startup. No real provider or PostgreSQL acceptance.
"""

import secrets
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
from fastapi import FastAPI

from apps.api.app.membership_application import PREFIX as MEMBER_PREFIX
from apps.api.app.membership_application import install_mock_membership_auth
from apps.api.app.recipient_application import PREFIX, install_mock_recipient_auth
from core.security.identity_enrollment import ReviewedIdentityEnrollment
from core.security.invitation_redemption import ReviewedInvitationRedemption
from core.security.oidc_attempts import OIDCProviderConfig, PKCECipher
from core.security.oidc_callback import MockOIDCCallbackFlow, MockOIDCCodeExchange, MockOIDCProvider
from core.security.oidc_verification import OIDCIDTokenVerifier
from core.security.organization_setup import VerifiedSetupOperator
from core.security.recipient_flow import MockRecipientFlow
from database.repositories.invitation_redemption import ControlledInvitationRedemption
from tests.oidc_test_support import sign, signing_key
from tests.test_oidc_callback import FakeAttempts
from tests.unit.test_recipient_flow import MemoryIntents


def browser_app(origin):
    c = SimpleNamespace(
        org=uuid4(),
        now=datetime.now(UTC).replace(microsecond=0),
        token=secrets.token_urlsafe(32),
        calls=[],
        timeout=False,
        finish_failure=False,
    )
    provider = OIDCProviderConfig(
        uuid4(),
        "https://accounts.google.com",
        "fictional-recipient-client",
        origin + PREFIX + "/callback",
    )
    c.config = MockOIDCProvider(
        provider, "https://mock.example.com/authorize", "https://mock.example.com/token"
    )
    private, jwk = signing_key()
    c.operator = VerifiedSetupOperator(uuid4(), c.now)
    c.plan = ReviewedInvitationRedemption(
        ReviewedIdentityEnrollment(
            uuid4(),
            c.operator.user_id,
            c.org,
            uuid4(),
            1,
            provider.issuer,
            "fictional-recipient",
            c.now,
            c.now + timedelta(hours=1),
        ),
        uuid4(),
        provider.client_id,
    )
    coordinator = ControlledInvitationRedemption(
        lambda: None,
        plans=[c.plan],
        trusted_issuers={c.org: frozenset({provider.issuer})},
        clock=lambda: c.now,
    )

    async def redeem(operator, review_id, proof, token):
        assert review_id == c.plan.enrollment.review_id and token == c.token
        assert proof.email == "recipient@example.com"
        coordinator._proof(c.plan, proof, operator)

    coordinator.redeem = AsyncMock(side_effect=redeem)
    c.redemption = coordinator
    c.store = MemoryIntents(c)

    def verifier(org, consumer):
        return OIDCIDTokenVerifier(
            issuer=provider.issuer,
            client_id=provider.client_id,
            jwks={"keys": [jwk]},
            keys_fetched_at=c.now,
            keys_expires_at=c.now + timedelta(minutes=30),
            nonce_consumer=consumer,
            clock=lambda: c.now,
        )

    def transport(request):
        c.calls.append(request)
        if c.timeout:
            raise httpx.ReadTimeout("synthetic lost response")
        form = parse_qs(request.content.decode())
        item = next(item for item in c.store.attempts.items.values() if item.status == "exchanging")
        assert form["code_verifier"] == [item.verifier] and form["code"] == ["fictional-code"]
        return httpx.Response(
            200,
            json={
                "id_token": sign(
                    private,
                    jwk,
                    dict(
                        iss=provider.issuer,
                        aud=provider.client_id,
                        sub="fictional-recipient",
                        nonce=item.nonce,
                        iat=int(c.now.timestamp()),
                        auth_time=int(c.now.timestamp()),
                        exp=int((c.now + timedelta(minutes=5)).timestamp()),
                        email="recipient@example.com",
                        email_verified=True,
                    ),
                )
            },
        )

    normal_config = replace(
        c.config,
        provider=replace(
            provider,
            configuration_id=uuid4(),
            client_id="fictional-member-client",
            redirect_uri=origin + MEMBER_PREFIX + "/callback",
        ),
    )

    class NoSessions:
        async def issue(self, *args):
            raise AssertionError("Browser fixture must never issue a member session")

    normal = MockOIDCCallbackFlow(
        attempts=FakeAttempts(SimpleNamespace(config=normal_config, now=c.now)),
        sessions=NoSessions(),
        exchanges={
            c.org: MockOIDCCodeExchange(normal_config, transport=httpx.MockTransport(transport))
        },
        verifier_factory=verifier,
        clock=lambda: c.now,
    )
    flow = MockRecipientFlow(
        store=c.store,
        redemption=coordinator,
        normal_flow=normal,
        exchanges={c.org: MockOIDCCodeExchange(c.config, transport=httpx.MockTransport(transport))},
        verifier_factory=verifier,
        code_cipher=PKCECipher({"cookie": secrets.token_bytes(32)}, "cookie"),
        clock=lambda: c.now,
    )
    app = FastAPI()
    install_mock_membership_auth(
        app,
        enabled=True,
        environment="test",
        flow=normal,
        trusted_origins={c.org: origin},
        get_organization=lambda: c.org,
        rate_guard=lambda: None,
        clock=lambda: c.now,
    )
    install_mock_recipient_auth(
        app,
        enabled=True,
        environment="test",
        flow=flow,
        review_page_enabled=True,
        trusted_origins={c.org: origin},
        get_organization=lambda: c.org,
        get_operator=lambda: c.operator,
        rate_guard=lambda: None,
        csrf_secret=secrets.token_bytes(32),
        clock=lambda: c.now,
    )
    return app, c
