"""Local operator expiry/revocation and trusted HTTP cookie boundary."""

import secrets
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from apps.api.app.dependencies.operator_authentication import operator_authentication_dependency
from apps.api.app.membership_http import PrivateMockAuthRoute
from core.exceptions.errors import AuthenticationError
from core.security.operator_authentication import MockOperatorSessions
from core.security.organization_setup import VerifiedSetupOperator


@pytest.fixture
def auth_case():
    c = SimpleNamespace(org=uuid4(), other=uuid4(), clock=[datetime(2026, 12, 11, 10, tzinfo=UTC)])
    c.actor = VerifiedSetupOperator(uuid4(), c.clock[0])
    c.auth = MockOperatorSessions(
        environment="test", organizations=frozenset({c.org, c.other}), clock=lambda: c.clock[0]
    )
    c.token = c.auth.seed(c.org, c.actor)
    return c


@pytest.mark.asyncio
async def test_opaque_session_is_pinned_non_sliding_and_hash_only(auth_case):
    c = auth_case
    assert await c.auth.verify(c.token, organization_id=c.org) == c.actor
    assert c.token not in repr(c.auth._rows)
    c.clock[0] += timedelta(minutes=4)
    assert await c.auth.verify(c.token, organization_id=c.org) == c.actor
    c.clock[0] += timedelta(minutes=1)
    with pytest.raises(AuthenticationError):
        await c.auth.verify(c.token, organization_id=c.org)


@pytest.mark.asyncio
async def test_scoped_revocation_does_not_affect_other_session_and_cannot_replay(auth_case):
    c = auth_case
    second = c.auth.seed(c.org, c.actor)
    await c.auth.revoke(c.token, organization_id=c.other)
    assert await c.auth.verify(c.token, organization_id=c.org) == c.actor
    await c.auth.revoke(c.token, organization_id=c.org)
    await c.auth.revoke(c.token, organization_id=c.org)
    with pytest.raises(AuthenticationError):
        await c.auth.verify(c.token, organization_id=c.org)
    assert await c.auth.verify(second, organization_id=c.org) == c.actor
    restarted = MockOperatorSessions(
        environment="test", organizations=frozenset({c.org}), clock=lambda: c.clock[0]
    )
    with pytest.raises(AuthenticationError):
        await restarted.verify(second, organization_id=c.org)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", ["unknown", "wrong_org", "malformed", "future", "mfa_deadline", "short_lifetime"]
)
async def test_session_failures_return_no_identity(auth_case, failure):
    c = auth_case
    token, org = c.token, c.org
    if failure == "unknown":
        token = secrets.token_urlsafe(32)
    elif failure == "wrong_org":
        org = c.other
    elif failure == "malformed":
        token = "not-a-session"
    elif failure == "future":
        c.clock[0] -= timedelta(seconds=1)
    elif failure == "mfa_deadline":
        c.clock[0] += timedelta(minutes=4)
        token = c.auth.seed(c.org, c.actor)
        c.clock[0] += timedelta(minutes=1)
    else:
        c.auth = MockOperatorSessions(
            environment="test",
            organizations=frozenset({c.org}),
            clock=lambda: c.clock[0],
            lifetime=timedelta(seconds=10),
        )
        token = c.auth.seed(c.org, c.actor)
        c.clock[0] += timedelta(seconds=10)
    with pytest.raises(AuthenticationError):
        await c.auth.verify(token, organization_id=org)


@pytest.mark.parametrize(
    "configuration",
    ["production", "staging", "mutable", "empty", "too_many", "zero_ttl", "long_ttl"],
)
def test_mock_requires_explicit_local_bounded_configuration(configuration):
    options = dict(environment="test", organizations=frozenset({uuid4()}))
    if configuration in {"production", "staging"}:
        options["environment"] = configuration
    elif configuration == "mutable":
        options["organizations"] = set(options["organizations"])
    elif configuration == "empty":
        options["organizations"] = frozenset()
    elif configuration == "too_many":
        options["organizations"] = frozenset(uuid4() for _ in range(26))
    else:
        options["lifetime"] = timedelta(minutes=6 if configuration == "long_ttl" else 0)
    with pytest.raises(ValueError):
        MockOperatorSessions(**options)


def test_seeding_requires_trusted_fresh_mfa_and_capacity_is_bounded(auth_case):
    c = auth_case
    for actor in [
        None,
        VerifiedSetupOperator(uuid4(), c.clock[0] + timedelta(seconds=1)),
        VerifiedSetupOperator(uuid4(), c.clock[0] - timedelta(minutes=5)),
    ]:
        with pytest.raises(AuthenticationError):
            c.auth.seed(c.org, actor)
    with pytest.raises(AuthenticationError):
        c.auth.seed(uuid4(), c.actor)
    for _ in range(127):
        c.auth.seed(c.org, c.actor)
    with pytest.raises(AuthenticationError):
        c.auth.seed(c.org, c.actor)
    c.clock[0] += timedelta(minutes=5)
    c.auth.seed(c.org, VerifiedSetupOperator(c.actor.user_id, c.clock[0]))
    assert len(c.auth._rows) == 1


@pytest.fixture
def http_case(auth_case):
    c = auth_case
    c.verifier = SimpleNamespace(verify=AsyncMock(wraps=c.auth.verify))
    dependency = operator_authentication_dependency(
        c.verifier,
        get_organization=lambda: c.org,
        trusted_origins={c.org: "https://portal.example.com"},
    )
    app = FastAPI()
    app.router.route_class = PrivateMockAuthRoute

    @app.get("/operator-test")
    async def protected(actor=Depends(dependency)):
        return {"operator_id": str(actor.user_id)}

    c.client = TestClient(app, base_url="https://portal.example.com")
    c.cookie = "__Host-dpd_operator_" + c.org.hex
    return c


def test_http_resolves_only_current_server_verified_identity(http_case):
    c = http_case
    c.client.cookies.set(c.cookie, c.token)
    response = c.client.get("/operator-test")
    assert response.status_code == 200 and response.json() == {"operator_id": str(c.actor.user_id)}
    assert response.headers["cache-control"] == "no-store" and "set-cookie" not in response.headers
    c.clock[0] += timedelta(minutes=5)
    response = c.client.get("/operator-test")
    assert response.status_code == 401 and c.token not in response.text


@pytest.mark.parametrize(
    "attack",
    [
        "missing",
        "malformed",
        "duplicate",
        "duplicate_header",
        "bearer",
        "host",
        "member_only",
        "other_org",
    ],
)
def test_http_refuses_ambiguous_or_wrong_credentials_before_verifier(http_case, attack):
    c = http_case
    headers = {"Cookie": c.cookie + "=" + c.token}
    if attack == "missing":
        headers = {}
    elif attack == "malformed":
        headers["Cookie"] = c.cookie + "=fictional"
    elif attack == "duplicate":
        headers["Cookie"] += "; " + headers["Cookie"]
    elif attack == "duplicate_header":
        headers = [("Cookie", headers["Cookie"]), ("Cookie", headers["Cookie"])]
    elif attack == "bearer":
        headers["Authorization"] = "Bearer fictional"
    elif attack == "host":
        headers["Host"] = "wrong.example.com"
    elif attack == "member_only":
        headers["Cookie"] = "__Host-dpd_member_" + c.org.hex + "=" + c.token
    else:
        headers["Cookie"] = "__Host-dpd_operator_" + c.other.hex + "=" + c.token
    response = c.client.get("/operator-test", headers=headers)
    assert response.status_code == 401 and response.headers["cache-control"] == "no-store"
    c.verifier.verify.assert_not_awaited()


def test_verifier_must_return_the_trusted_operator_contract(http_case):
    c = http_case
    c.verifier.verify.return_value = {"user_id": str(c.actor.user_id), "role": "owner"}
    assert (
        c.client.get("/operator-test", headers={"Cookie": c.cookie + "=" + c.token}).status_code
        == 401
    )
