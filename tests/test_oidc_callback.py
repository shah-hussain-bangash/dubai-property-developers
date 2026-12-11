"""Synthetic mock HTTP exchanges and callback routes, never a live provider/browser."""

import base64
import secrets
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, quote_plus, urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from apps.api.app.membership_application import PREFIX, install_mock_membership_auth
from core.exceptions.errors import AuthenticationError
from core.security.membership_sessions import IssuedMembershipSession
from core.security.oidc_attempts import (
    ClaimedOIDCAttempt,
    OIDCProviderConfig,
    StartedOIDCAttempt,
    pkce_challenge,
)
from core.security.oidc_callback import MockOIDCCallbackFlow, MockOIDCCodeExchange, MockOIDCProvider
from core.security.oidc_verification import OIDCIDTokenVerifier, OIDCLoginAttempt, nonce_digest
from tests.oidc_test_support import sign, signing_key


@pytest.fixture
def callback_case():
    now = datetime.now(UTC).replace(microsecond=0)
    provider = OIDCProviderConfig(
        uuid4(),
        "https://accounts.google.com",
        "synthetic-client",
        "https://portal.example.com" + PREFIX + "/callback",
    )
    config = MockOIDCProvider(
        provider, "https://identity.example.com/authorize", "https://identity.example.com/token"
    )
    claimed = ClaimedOIDCAttempt(
        uuid4(),
        provider,
        secrets.token_urlsafe(32),
        secrets.token_urlsafe(32),
        secrets.token_urlsafe(32),
        now + timedelta(minutes=5),
    )
    return SimpleNamespace(now=now, config=config, claimed=claimed)


@pytest.mark.parametrize("private", [False, True])
async def test_exchange_sends_exact_pkce_form_and_client_authentication(callback_case, private):
    c, requests = callback_case, []
    config = (
        replace(
            c.config,
            client_auth_method="client_secret_basic",
            client_secret="synthetic +&: client secret",
        )
        if private
        else c.config
    )

    def transport(request):
        requests.append(request)
        assert request.method == "POST" and str(request.url) == config.token_endpoint
        data = parse_qs(request.content.decode())
        assert data == {
            "grant_type": ["authorization_code"],
            "code": ["fictional-code"],
            "redirect_uri": [config.provider.redirect_uri],
            "code_verifier": [c.claimed.code_verifier],
            **({} if private else {"client_id": [config.provider.client_id]}),
        }
        if private:
            assert base64.b64decode(
                request.headers["authorization"].split()[1]
            ).decode() == quote_plus(config.provider.client_id) + ":" + quote_plus(
                config.client_secret
            )
        else:
            assert "authorization" not in request.headers
        return httpx.Response(
            200,
            json={
                "id_token": "synthetic-id-token",
                "access_token": "discarded",
                "refresh_token": "discarded",
                "token_type": "Bearer",
            },
        )

    assert (
        await MockOIDCCodeExchange(config, transport=httpx.MockTransport(transport)).exchange(
            c.claimed, "fictional-code"
        )
        == "synthetic-id-token"
    )
    assert len(requests) == 1
    if private:
        assert config.client_secret not in repr(config)


@pytest.mark.parametrize(
    "status,headers,body",
    [
        (302, {"location": "https://evil.example.com"}, b"private-response"),
        (500, {}, b"private-response"),
        (400, {}, b"private-response"),
        (200, {"content-type": "text/html"}, b"private-response"),
        (200, {"content-type": "application/json", "content-length": "40000"}, b"{}"),
        (200, {"content-type": "application/json"}, b"x" * 32769),
        (200, {"content-type": "application/json"}, b'{"id_token":"first","id_token":"second"}'),
        (200, {"content-type": "application/json"}, b'{"id_token":"x","extra":NaN}'),
        (200, {"content-type": "application/json"}, b'{"id_token":null}'),
        (200, {"content-type": "application/json"}, b'{"id_token":""}'),
        (200, {"content-type": "application/json"}, b'{"error":"private-response","id_token":"x"}'),
        (200, {"content-type": "application/json"}, b'{"id_token":"x","token_type":"MAC"}'),
        (200, {"content-type": "application/json"}, b"[]"),
    ],
)
async def test_exchange_rejects_untrusted_response_without_retry_or_disclosure(
    callback_case, status, headers, body
):
    calls = []

    def transport(request):
        calls.append(request)
        return httpx.Response(status, headers=headers, content=body)

    with pytest.raises(AuthenticationError, match=r"^Mock provider code exchange failed$"):
        await MockOIDCCodeExchange(
            callback_case.config, transport=httpx.MockTransport(transport)
        ).exchange(callback_case.claimed, "private-code")
    assert len(calls) == 1


async def test_exchange_timeout_is_not_retried(callback_case):
    calls = []

    def transport(request):
        calls.append(request)
        raise httpx.ReadTimeout("private response/code", request=request)

    with pytest.raises(AuthenticationError, match=r"^Mock provider code exchange failed$"):
        await MockOIDCCodeExchange(
            callback_case.config, transport=httpx.MockTransport(transport)
        ).exchange(callback_case.claimed, "private-code")
    assert len(calls) == 1


def test_network_transport_is_never_accepted(callback_case):
    with pytest.raises(ValueError, match="network is disabled"):
        MockOIDCCodeExchange(callback_case.config, transport=None)


@pytest.mark.parametrize("code", ["", "has space", "line\nbreak", "x" * 2049, "é"])
async def test_invalid_code_never_reaches_transport(callback_case, code):
    def transport(request):
        pytest.fail("Invalid code reached provider")

    with pytest.raises(AuthenticationError):
        await MockOIDCCodeExchange(
            callback_case.config, transport=httpx.MockTransport(transport)
        ).exchange(callback_case.claimed, code)


class FakeAttempts:
    """Test-only one-use state/receipt simulator; durable adapter tested separately."""

    def __init__(self, c):
        self.c, self.items, self.failures = c, {}, 0

    async def start(self, org, binding):
        state, nonce, verifier, receipt = [secrets.token_urlsafe(32) for _ in range(4)]
        self.items[state] = SimpleNamespace(
            org=org,
            binding=binding,
            nonce=nonce,
            verifier=verifier,
            receipt=receipt,
            status="pending",
        )
        return StartedOIDCAttempt(
            org,
            self.c.config.provider,
            state,
            nonce,
            pkce_challenge(verifier),
            self.c.now + timedelta(minutes=5),
        )

    async def claim(self, org, state, binding):
        item = self.items.get(state)
        if item is None or (item.org, item.binding, item.status) != (org, binding, "pending"):
            return None
        item.status = "exchanging"
        return ClaimedOIDCAttempt(
            org,
            self.c.config.provider,
            state,
            item.receipt,
            item.verifier,
            self.c.now + timedelta(minutes=5),
        )

    def nonce_consumer(self, org, receipt):
        parent = self

        class Consumer:
            async def consume(self, *, issuer, client_id, attempt_id, browser_binding):
                item = parent.items.get(attempt_id)
                if (
                    item is None
                    or (item.org, item.receipt, item.binding, item.status)
                    != (org, receipt, browser_binding, "exchanging")
                    or (issuer, client_id)
                    != (parent.c.config.provider.issuer, parent.c.config.provider.client_id)
                ):
                    return None
                item.status = "consumed"
                return OIDCLoginAttempt(
                    issuer,
                    client_id,
                    nonce_digest(item.nonce),
                    parent.c.now,
                    parent.c.now + timedelta(minutes=5),
                )

        return Consumer()

    async def fail(self, org, state, binding, receipt):
        self.failures += 1
        item = self.items[state]
        if item.status == "exchanging":
            item.status = "failed"
            return True
        return False


@pytest.fixture
def route_case(callback_case):
    c = callback_case
    c.private, c.jwk = signing_key()
    c.calls, c.identities, c.subject = [], [], "fictional-subject"
    c.reject_subject, c.bad_signature, c.timeout = False, False, False
    c.attempts = FakeAttempts(c)
    c.org = c.claimed.organization_id
    c.session_token = secrets.token_urlsafe(32)

    class Sessions:
        async def issue(self, org, identity):
            if c.reject_subject:
                raise AuthenticationError("Unknown identity: private subject")
            c.identities.append((org, identity))
            return IssuedMembershipSession(uuid4(), c.now + timedelta(hours=8), c.session_token)

    def transport(request):
        c.calls.append(request)
        if c.timeout:
            raise httpx.ReadTimeout("private provider timeout")
        item = next(item for item in c.attempts.items.values() if item.status == "exchanging")
        form = parse_qs(request.content.decode())
        assert form["code_verifier"] == [item.verifier]
        claims = {
            "iss": c.config.provider.issuer,
            "sub": c.subject,
            "aud": c.config.provider.client_id,
            "iat": int(c.now.timestamp()),
            "exp": int((c.now + timedelta(minutes=5)).timestamp()),
            "auth_time": int(c.now.timestamp()),
            "nonce": item.nonce,
        }
        token = sign(c.private, c.jwk, claims)
        if c.bad_signature:
            token = token[:-10] + "A" * 10
        return httpx.Response(200, json={"id_token": token})

    def verifier(org, consumer):
        return OIDCIDTokenVerifier(
            issuer=c.config.provider.issuer,
            client_id=c.config.provider.client_id,
            jwks={"keys": [c.jwk]},
            keys_fetched_at=c.now,
            keys_expires_at=c.now + timedelta(minutes=30),
            nonce_consumer=consumer,
            clock=lambda: c.now,
        )

    c.flow = MockOIDCCallbackFlow(
        attempts=c.attempts,
        sessions=Sessions(),
        exchanges={c.org: MockOIDCCodeExchange(c.config, transport=httpx.MockTransport(transport))},
        verifier_factory=verifier,
        clock=lambda: c.now,
    )
    c.options = dict(
        enabled=True,
        environment="test",
        flow=c.flow,
        trusted_origins={c.org: "https://portal.example.com"},
        get_organization=lambda: c.org,
        rate_guard=lambda: None,
        clock=lambda: c.now,
    )
    c.app = FastAPI()
    install_mock_membership_auth(c.app, **c.options)
    c.client = TestClient(c.app, base_url="https://portal.example.com", follow_redirects=False)
    yield c
    c.client.close()


def begin(c):
    response = c.client.post(
        PREFIX + "/start", headers={"Origin": "https://portal.example.com", "X-DPD-Login": "1"}
    )
    assert response.status_code == 200
    assert response.json()["mode"] == "mock"
    params = parse_qs(urlsplit(response.json()["authorization_url"]).query)
    assert params["code_challenge_method"] == ["S256"] and params["scope"] == ["openid"]
    return params["state"][0]


def callback(c, state, **params):
    return c.client.get(
        PREFIX + "/callback",
        params={
            "state": state,
            "code": "fictional-code",
            "iss": c.config.provider.issuer,
            **params,
        },
    )


def private(response):
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-dpd-auth-mode"] == "mock"


def test_mock_callback_issues_cookie_for_verified_identity_once(route_case):
    c = route_case
    state = begin(c)
    response = callback(c, state)
    assert response.status_code == 303 and response.headers["location"] == "/"
    private(response)
    cookie = response.headers["set-cookie"]
    for flag in (
        "__Host-dpd_member_" + c.org.hex,
        "HttpOnly",
        "Secure",
        "SameSite=lax",
        "Path=/",
        "Max-Age=28800",
    ):
        assert flag in cookie
    assert "Domain=" not in cookie and c.session_token not in response.text
    assert c.identities[0][0] == c.org and c.identities[0][1].subject == c.subject
    assert c.identities[0][1].mfa_verified_at is None
    replay = callback(c, state)
    assert replay.status_code == 401 and "set-cookie" not in replay.headers
    assert c.client.cookies.get("__Host-dpd_member_" + c.org.hex) == c.session_token
    assert len(c.calls) == len(c.identities) == 1
    private(replay)


@pytest.mark.parametrize(
    "headers,body,query,status",
    [
        ({}, b"", "", 403),
        ({"Origin": "https://evil.example.com", "X-DPD-Login": "1"}, b"", "", 403),
        ({"Origin": "https://portal.example.com"}, b"", "", 403),
        (
            {
                "Origin": "https://portal.example.com",
                "X-DPD-Login": "1",
                "Sec-Fetch-Site": "cross-site",
            },
            b"",
            "",
            403,
        ),
        ({"Origin": "https://portal.example.com", "X-DPD-Login": "1"}, b"{}", "", 400),
        (
            {"Origin": "https://portal.example.com", "X-DPD-Login": "1"},
            b"",
            "?return_to=//evil.example.com",
            403,
        ),
    ],
)
def test_start_requires_same_origin_empty_explicit_post(route_case, headers, body, query, status):
    response = route_case.client.post(PREFIX + "/start" + query, headers=headers, content=body)
    assert response.status_code == status
    private(response)
    assert not route_case.attempts.items and not route_case.calls


@pytest.mark.parametrize(
    "extra",
    [
        {"iss": "https://evil.example.com"},
        {"iss": ""},
        {"error": "private-provider-error"},
        {"unexpected": "private-value"},
    ],
)
def test_callback_invalid_context_does_not_consume_or_exchange(route_case, extra):
    c = route_case
    state = begin(c)
    response = callback(c, state, **extra)
    assert response.status_code == 401
    assert not c.calls and c.attempts.items[state].status == "pending"
    assert "private-" not in response.text
    private(response)


def test_duplicate_query_and_missing_or_duplicate_binding_are_refused(route_case):
    c = route_case
    state = begin(c)
    response = c.client.get(
        PREFIX + "/callback",
        params=[
            ("state", state),
            ("state", state),
            ("code", "fictional-code"),
            ("iss", c.config.provider.issuer),
        ],
    )
    assert response.status_code == 401
    name = "__Host-dpd_oidc_" + c.org.hex
    binding = c.client.cookies.get(name)
    c.client.cookies.clear()
    assert callback(c, state).status_code == 401
    c.client.headers["cookie"] = f"{name}={binding}; {name}={binding}"
    assert callback(c, state).status_code == 401
    assert not c.calls


@pytest.mark.parametrize("failure", ["timeout", "bad_signature", "reject_subject"])
def test_failed_callback_cannot_retry_or_issue_session(route_case, failure):
    c = route_case
    setattr(c, failure, True)
    state = begin(c)
    response = callback(c, state)
    assert response.status_code == 401 and "set-cookie" not in response.headers
    private(response)
    assert "private" not in response.text and not c.identities
    assert c.attempts.failures == 1
    assert callback(c, state).status_code == 401 and len(c.calls) == 1


def test_disabled_installer_and_live_environments_are_refused(route_case):
    c = route_case
    app = FastAPI()
    assert install_mock_membership_auth(app) is False
    assert not any(getattr(r, "path", "").startswith(PREFIX) for r in app.routes)
    for environment in ("staging", "production"):
        with pytest.raises(ValueError):
            install_mock_membership_auth(FastAPI(), **{**c.options, "environment": environment})
    for path in ("//evil.example.com", "/?return_to=evil", "/\\evil", "https://evil.example.com"):
        with pytest.raises(ValueError):
            install_mock_membership_auth(FastAPI(), **{**c.options, "post_login_path": path})
    with pytest.raises(ValueError):
        install_mock_membership_auth(c.app, **c.options)


def test_rate_guard_failures_are_private(route_case):
    def limited():
        raise HTTPException(429, "private limiter detail")

    app = FastAPI()
    install_mock_membership_auth(app, **{**route_case.options, "rate_guard": limited})
    with TestClient(app, base_url="https://portal.example.com") as client:
        response = client.post(PREFIX + "/start")
    assert response.status_code == 429 and "private limiter" not in response.text
    private(response)


@pytest.mark.parametrize(
    "url",
    [
        "http://identity.example.com/token",
        "https://user:password@identity.example.com/token",
        "https://identity.example.com/token?target=x",
        "https://identity.example.com/token#fragment",
        "https://identity.example.com/\\token",
    ],
)
def test_provider_endpoints_must_be_exact_reviewed_https(callback_case, url):
    with pytest.raises(ValueError):
        replace(callback_case.config, token_endpoint=url)


async def test_claimed_provider_mismatch_cannot_send_code(callback_case):
    def transport(request):
        pytest.fail("Mismatched provider reached exchange")

    claimed = replace(
        callback_case.claimed,
        provider=replace(callback_case.config.provider, configuration_id=uuid4()),
    )
    with pytest.raises(AuthenticationError):
        await MockOIDCCodeExchange(
            callback_case.config, transport=httpx.MockTransport(transport)
        ).exchange(claimed, "fictional-code")


def test_missing_issuer_wrong_state_and_wrong_binding_never_exchange(route_case):
    c = route_case
    state = begin(c)
    assert (
        c.client.get(
            PREFIX + "/callback", params={"state": state, "code": "fictional-code"}
        ).status_code
        == 401
    )
    assert callback(c, secrets.token_urlsafe(32)).status_code == 401
    c.client.cookies.clear()
    c.client.headers["cookie"] = "__Host-dpd_oidc_" + c.org.hex + "=" + secrets.token_urlsafe(32)
    assert callback(c, state).status_code == 401
    assert not c.calls and c.attempts.items[state].status == "pending"


def test_wrong_host_and_plain_http_do_not_create_attempt(route_case):
    c = route_case
    for origin in ("http://portal.example.com", "https://other.example.com"):
        with TestClient(c.app, base_url=origin) as client:
            response = client.post(
                PREFIX + "/start",
                headers={"Origin": "https://portal.example.com", "X-DPD-Login": "1"},
            )
            assert response.status_code == 401
    assert not c.attempts.items


def test_legacy_routes_and_mismatched_origin_block_installation(route_case):
    c = route_case
    app = FastAPI()
    app.add_api_route("/api/v1/auth/login", lambda: {})
    with pytest.raises(ValueError, match="legacy"):
        install_mock_membership_auth(app, **c.options)
    with pytest.raises(ValueError, match="Callback URI"):
        install_mock_membership_auth(
            FastAPI(), **{**c.options, "trusted_origins": {c.org: "https://other.example.com"}}
        )


def test_cleanup_failure_is_redacted_and_cannot_revive_attempt(route_case, monkeypatch, caplog):
    c = route_case
    c.timeout = True

    async def unavailable(*args):
        raise RuntimeError("private cleanup secret")

    monkeypatch.setattr(c.attempts, "fail", unavailable)
    state = begin(c)
    response = callback(c, state)
    assert response.status_code == 401
    assert "private cleanup" not in response.text + caplog.text
    assert "fresh login required" in caplog.text
    assert c.attempts.items[state].status == "exchanging"
    assert callback(c, state).status_code == 401 and len(c.calls) == 1
