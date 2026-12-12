"""Synthetic recipient transport with signed tokens; no provider or database acceptance."""

import base64
import os
import secrets
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from apps.api.app.recipient_application import PREFIX, install_mock_recipient_auth
from core.exceptions.errors import AuthenticationError
from core.security.identity_enrollment import ReviewedIdentityEnrollment
from core.security.invitation_redemption import ReviewedInvitationRedemption
from core.security.oidc_attempts import PKCECipher
from core.security.oidc_callback import MockOIDCCodeExchange, MockOIDCProvider
from core.security.oidc_verification import OIDCIDTokenVerifier, nonce_digest
from core.security.organization_membership import invitation_digest
from core.security.organization_setup import VerifiedSetupOperator
from core.security.recipient_flow import MockRecipientFlow
from database.repositories.invitation_redemption import ControlledInvitationRedemption
from database.repositories.recipient_intents import PostgreSQLRecipientIntents
from tests.oidc_test_support import sign
from tests.test_oidc_callback import FakeAttempts, private
from tests.test_oidc_callback import callback_case as callback_case
from tests.test_oidc_callback import route_case as route_case

ORIGIN = "https://portal.example.com"


class ScopedAttempts(FakeAttempts):
    def nonce_consumer(self, org, receipt):
        original = super().nonce_consumer(org, receipt)

        class Consumer:
            async def consume(self, **kwargs):
                value = await original.consume(**kwargs)
                return replace(value, organization_id=org) if value else None

        return Consumer()


class MemoryIntents:
    """Test double only; actual transactions are covered in PostgreSQL integration tests."""

    context = staticmethod(PostgreSQLRecipientIntents.context)

    def __init__(self, c):
        self.c, self.rows = c, {}
        self.providers = {c.org: c.config.provider}
        self.attempts = ScopedAttempts(c)

    async def begin(self, org, browser, plan, token):
        if invitation_digest(token) != invitation_digest(self.c.token):
            raise AuthenticationError("Private invalid invitation")
        started = await self.attempts.start(org, browser)
        self.rows[started.state] = dict(
            id=uuid4(),
            organization_id=org,
            purpose="invitation-redemption-v1",
            state_hash=nonce_digest(started.state),
            browser_hash=nonce_digest(browser),
            provider_fingerprint=started.provider.fingerprint(),
            review_id=plan.enrollment.review_id,
            review_fingerprint=plan.fingerprint(),
            invitation_id=plan.invitation_id,
            invitation_hash=invitation_digest(token),
            status="pending",
            code_hash=None,
            created_at=self.c.now,
            expires_at=started.expires_at,
        )
        return started

    async def get(self, org, state, browser):
        row = self.rows.get(state)
        if (
            row is None
            or row["organization_id"] != org
            or row["browser_hash"] != nonce_digest(browser)
            or not row["created_at"] <= self.c.now < row["expires_at"]
        ):
            raise AuthenticationError("Private intent unavailable")
        return dict(row)

    async def callback(self, org, state, browser, code_hash):
        row = await self.get(org, state, browser)
        if row["status"] == "ready" and row["code_hash"] == code_hash:
            return row
        if row["status"] != "pending":
            raise AuthenticationError("Private callback unavailable")
        self.rows[state].update(status="ready", code_hash=code_hash)
        return dict(self.rows[state])

    async def claim(self, org, state, browser, expected_code_hash):
        row = await self.get(org, state, browser)
        if row["status"] != "ready" or row["code_hash"] != expected_code_hash:
            raise AuthenticationError("Private claim unavailable")
        self.rows[state].update(status="accepting", code_hash=None)
        return row

    async def finish(self, org, state, browser, *, accepted):
        row = self.rows[state]
        if row["status"] != "accepting" or (accepted and self.c.finish_failure):
            raise AuthenticationError("Private outcome uncertain")
        row.update(status="accepted" if accepted else "failed", code_hash=None)


@pytest.fixture
def recipient_case(route_case):
    n = route_case
    provider = replace(
        n.config.provider,
        configuration_id=uuid4(),
        client_id="fictional-recipient-client",
        redirect_uri=ORIGIN + PREFIX + "/callback",
    )
    c = SimpleNamespace(
        org=n.org,
        now=n.now,
        token=secrets.token_urlsafe(32),
        calls=[],
        normal=n,
        timeout=False,
        finish_failure=False,
        wrong_email=False,
        config=MockOIDCProvider(provider, n.config.authorization_endpoint, n.config.token_endpoint),
    )
    c.operator = VerifiedSetupOperator(uuid4(), c.now)
    enrollment = ReviewedIdentityEnrollment(
        uuid4(),
        c.operator.user_id,
        c.org,
        uuid4(),
        1,
        provider.issuer,
        "fictional-recipient",
        c.now,
        c.now + timedelta(hours=1),
    )
    c.plan = ReviewedInvitationRedemption(enrollment, uuid4(), provider.client_id)
    c.redemption = ControlledInvitationRedemption(
        lambda: None,
        plans=[c.plan],
        trusted_issuers={c.org: frozenset({provider.issuer})},
        clock=lambda: c.now,
    )
    c.redemption.redeem = AsyncMock()
    c.store = MemoryIntents(c)

    def transport(request):
        c.calls.append(request)
        if c.timeout:
            raise httpx.ReadTimeout("private provider timeout")
        item = next(item for item in c.store.attempts.items.values() if item.status == "exchanging")
        form = parse_qs(request.content.decode())
        assert form["code_verifier"] == [item.verifier]
        assert form["client_id"] == [provider.client_id]
        assert form["redirect_uri"] == [provider.redirect_uri]
        assert form["code"] == ["fictional-code"]
        claims = dict(
            iss=provider.issuer,
            aud=provider.client_id,
            sub="fictional-recipient",
            iat=int(c.now.timestamp()),
            auth_time=int(c.now.timestamp()),
            exp=int((c.now + timedelta(minutes=5)).timestamp()),
            nonce=item.nonce,
            email="recipient@example.com",
            email_verified=not c.wrong_email,
        )
        return httpx.Response(200, json={"id_token": sign(n.private, n.jwk, claims)})

    def verifier(org, consumer):
        return OIDCIDTokenVerifier(
            issuer=provider.issuer,
            client_id=provider.client_id,
            jwks={"keys": [n.jwk]},
            keys_fetched_at=c.now,
            keys_expires_at=c.now + timedelta(minutes=30),
            nonce_consumer=consumer,
            clock=lambda: c.now,
        )

    c.exchange = MockOIDCCodeExchange(c.config, transport=httpx.MockTransport(transport))
    c.flow = MockRecipientFlow(
        store=c.store,
        redemption=c.redemption,
        normal_flow=n.flow,
        exchanges={c.org: c.exchange},
        verifier_factory=verifier,
        code_cipher=PKCECipher({"test": os.urandom(32)}, "test"),
        clock=lambda: c.now,
    )
    c.options = dict(
        enabled=True,
        environment="test",
        flow=c.flow,
        trusted_origins={c.org: ORIGIN},
        get_organization=lambda: c.org,
        get_operator=lambda: c.operator,
        rate_guard=lambda: None,
        csrf_secret=secrets.token_bytes(32),
        clock=lambda: c.now,
    )
    install_mock_recipient_auth(n.app, **c.options)
    c.client = n.client
    return c


def begin(c):
    response = c.client.post(
        PREFIX + "/start",
        headers={"Origin": ORIGIN, "X-DPD-Recipient": "1"},
        json={"review_id": str(c.plan.enrollment.review_id), "token": c.token},
    )
    assert response.status_code == 200, response.text
    private(response)
    assert c.token not in response.text
    auth = parse_qs(urlsplit(response.json()["authorization_url"]).query)
    assert auth["scope"] == ["openid email"] and auth["client_id"] == [c.config.provider.client_id]
    return auth["state"][0]


def callback(c, state, **extra):
    return c.client.get(
        PREFIX + "/callback",
        params=dict(state=state, code="fictional-code", iss=c.config.provider.issuer, **extra),
    )


def ready(c):
    state = begin(c)
    response = callback(c, state)
    assert response.status_code == 303 and response.headers["location"] == "/recipient-review"
    assert "fictional-code" not in response.text and c.token not in response.headers["location"]
    private(response)
    assert not c.calls
    response = c.client.get(PREFIX + "/intent")
    assert response.json()["status"] == "ready"
    private(response)
    return state, {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


def test_explicit_acceptance_verifies_signed_recipient_once_without_issuing_session(recipient_case):
    c = recipient_case
    state, headers = ready(c)
    sealed = c.client.cookies.get("__Host-dpd_rc_" + c.org.hex)
    assert "fictional-code" not in sealed and c.token not in repr(c.store.rows)
    response = c.client.post(PREFIX + "/accept", headers=headers, json={"token": c.token})
    assert response.status_code == 200 and response.json()["next"] == "fresh_member_sign_in"
    private(response)
    assert c.store.rows[state]["status"] == "accepted" and len(c.calls) == 1
    assert c.store.attempts.items[state].status == "consumed"
    c.redemption.redeem.assert_awaited_once()
    operator, review, proof, token = c.redemption.redeem.call_args.args
    assert (operator, review, token) == (c.operator, c.plan.enrollment.review_id, c.token)
    assert proof.organization_id == c.org and proof.client_id == c.plan.client_id
    assert proof.email == "recipient@example.com"
    assert not c.normal.identities and not any("member_" in key for key in c.client.cookies)
    assert (
        c.client.post(PREFIX + "/accept", headers=headers, json={"token": c.token}).status_code
        == 401
    )
    assert len(c.calls) == 1


@pytest.mark.parametrize(
    "change",
    [
        "origin",
        "csrf",
        "duplicate_csrf",
        "token",
        "cookie",
        "member",
        "bearer",
        "operator",
        "expired",
    ],
)
def test_invalid_acceptance_never_exchanges_or_redeems(recipient_case, change):
    c = recipient_case
    state, headers = ready(c)
    token = c.token
    if change == "origin":
        headers["Origin"] = "https://evil.example.com"
    elif change == "csrf":
        headers["X-CSRF-Token"] = "f" * 64
    elif change == "duplicate_csrf":
        headers = [*headers.items(), ("X-CSRF-Token", headers["X-CSRF-Token"])]
    elif change == "token":
        token = secrets.token_urlsafe(32)
    elif change == "cookie":
        c.client.cookies.set(
            "__Host-dpd_rc_" + c.org.hex, "tampered", domain="portal.example.com", path="/"
        )
    elif change == "member":
        headers["Cookie"] = "__Host-dpd_member_" + c.org.hex + "=" + secrets.token_urlsafe(32)
    elif change == "bearer":
        headers["Authorization"] = "Bearer fictional"
    elif change == "operator":
        c.operator = replace(c.operator, mfa_verified_at=c.now - timedelta(minutes=6))
    else:
        c.now += timedelta(minutes=6)
    response = c.client.post(PREFIX + "/accept", headers=headers, json={"token": token})
    assert response.status_code in {400, 401, 403}
    private(response)
    assert not c.calls and c.store.rows[state]["status"] == "ready"
    c.redemption.redeem.assert_not_awaited()
    assert "private" not in response.text


@pytest.mark.parametrize("failure", ["timeout", "wrong_email", "redemption", "finish_failure"])
def test_uncertain_or_failed_acceptance_is_terminal_without_session_or_retry(
    recipient_case, failure
):
    c = recipient_case
    state, headers = ready(c)
    if failure == "redemption":
        c.redemption.redeem.side_effect = RuntimeError("private audit failure")
    else:
        setattr(c, failure, True)
    response = c.client.post(PREFIX + "/accept", headers=headers, json={"token": c.token})
    assert response.status_code == 401 and "private" not in response.text
    assert c.store.rows[state]["status"] == "failed" and len(c.calls) == 1
    assert not c.normal.identities and "set-cookie" not in response.headers
    assert (
        c.client.post(PREFIX + "/accept", headers=headers, json={"token": c.token}).status_code
        == 401
    )
    assert len(c.calls) == 1


@pytest.mark.parametrize("change", ["issuer", "state", "browser", "duplicate", "normal_state"])
def test_callback_cannot_exchange_or_use_normal_login_state(recipient_case, change):
    c = recipient_case
    state = begin(c)
    params = dict(state=state, code="fictional-code", iss=c.config.provider.issuer)
    if change == "issuer":
        params["iss"] = "https://evil.example.com"
    elif change == "state":
        params["state"] = secrets.token_urlsafe(32)
    elif change == "browser":
        c.client.cookies.clear()
    elif change == "duplicate":
        params = [*params.items(), ("state", state)]
    elif change == "normal_state":
        from tests.test_oidc_callback import begin as normal_begin

        params["state"] = normal_begin(c.normal)
    response = c.client.get(PREFIX + "/callback", params=params)
    assert response.status_code == 401
    assert not c.calls and c.store.rows[state]["status"] == "pending"
    c.redemption.redeem.assert_not_awaited()


def test_same_callback_recovers_cookie_but_different_code_cannot_replace_it(recipient_case):
    c = recipient_case
    state, _ = ready(c)
    original = c.client.cookies.get("__Host-dpd_rc_" + c.org.hex)
    assert callback(c, state).status_code == 303
    assert c.client.cookies.get("__Host-dpd_rc_" + c.org.hex) != original
    response = c.client.get(
        PREFIX + "/callback",
        params=dict(state=state, code="other-code", iss=c.config.provider.issuer),
    )
    assert response.status_code == 401 and not c.calls


@pytest.mark.parametrize(
    "body",
    ['{"token":"one","token":"two"}', '{"token":NaN}', '{"token":"x","role":"owner"}', "x" * 4097],
)
def test_acceptance_body_is_strict_and_bounded_before_exchange(recipient_case, body):
    c = recipient_case
    state, headers = ready(c)
    response = c.client.post(
        PREFIX + "/accept", headers={**headers, "Content-Type": "application/json"}, content=body
    )
    assert response.status_code == 422 and not c.calls
    assert c.store.rows[state]["status"] == "ready"


def test_opt_in_installer_rejects_live_partial_or_duplicate_composition(recipient_case):
    c = recipient_case
    assert install_mock_recipient_auth(FastAPI()) is False
    for change in (
        {"environment": "production"},
        {"csrf_secret": b"short"},
        {"landing_path": "//evil.example.com"},
        {"trusted_origins": {}},
    ):
        with pytest.raises(ValueError):
            install_mock_recipient_auth(c.normal.app, **{**c.options, **change})
    with pytest.raises(ValueError):
        install_mock_recipient_auth(c.normal.app, **c.options)
    with pytest.raises(ValueError):
        install_mock_recipient_auth(FastAPI(), **c.options)


@pytest.mark.parametrize("code", ["x", "fictional-code", "x" * 2048])
def test_code_cookie_roundtrip_is_randomized_and_purpose_bound(code):
    cipher = PKCECipher({"a": os.urandom(32)}, "a")
    context = {"organization_id": str(uuid4()), "browser_hash": "a" * 64}
    sealed = cipher.seal_code(code, context)
    assert len(sealed) < 3000 and cipher.open_code(sealed, context) == code
    assert sealed != cipher.seal_code(code, context)
    with pytest.raises(AuthenticationError):
        cipher.open_code(sealed, {**context, "organization_id": str(uuid4())})
    raw = base64.urlsafe_b64decode(sealed.split(".")[1] + "==")
    with pytest.raises(AuthenticationError):
        cipher.decrypt(raw, "a", context)
    pkce, key_id = cipher.encrypt(secrets.token_urlsafe(32), context)
    with pytest.raises(AuthenticationError):
        cipher.open_code(
            key_id + "." + base64.urlsafe_b64encode(pkce).decode().rstrip("="), context
        )


@pytest.mark.parametrize("code", ["", "has space", "line\nbreak", "x" * 2049, "é", None])
def test_invalid_code_cannot_be_sealed(code):
    with pytest.raises(ValueError):
        PKCECipher({"a": os.urandom(32)}, "a").seal_code(code, {})


def test_code_cookie_rotation_tampering_and_missing_keys():
    key, new_key = os.urandom(32), os.urandom(32)
    old = PKCECipher({"old": key}, "old").seal_code("fictional-code", {})
    rotated = PKCECipher({"old": key, "new": new_key}, "new")
    assert rotated.open_code(old, {}) == "fictional-code"
    for value in (
        old[:-8] + "AAAAAAAA",
        "unknown." + old.split(".")[1],
        "x" * 3001,
        "a..b",
        "a.!",
        "a.",
    ):
        with pytest.raises(AuthenticationError):
            rotated.open_code(value, {})
    with pytest.raises(AuthenticationError):
        PKCECipher({"new": new_key}, "new").open_code(old, {})
