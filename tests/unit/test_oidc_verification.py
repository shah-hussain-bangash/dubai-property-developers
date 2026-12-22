import asyncio
import copy
import json
import secrets
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.exceptions.errors import AuthenticationError
from core.security.membership_sessions import VerifiedOrganizationIdentity
from core.security.oidc_verification import (
    OIDCIDTokenVerifier,
    OIDCLoginAttempt,
    TrustedMFAMapping,
    nonce_digest,
)
from tests.oidc_test_support import MemoryNonceConsumer, b64, sign, sign_raw, signing_key

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
ISSUER = "https://identity.example.com/realms/portfolio"
CLIENT = "portfolio-client"
POLICY = TrustedMFAMapping(
    frozenset({"urn:portfolio:mfa"}), frozenset({"pwd", "otp"}), "dpd_mfa_verified_at"
)


@pytest.fixture(scope="session")
def keys():
    return signing_key()


@pytest.fixture
def h(keys):
    private, jwk = keys
    clock, nonce = [NOW], secrets.token_urlsafe(32)
    consumer = MemoryNonceConsumer(clock)
    attempt, binding = consumer.add(ISSUER, CLIENT, nonce)
    claims = {
        "iss": ISSUER,
        "sub": "fictional-subject",
        "aud": CLIENT,
        "iat": int(NOW.timestamp()),
        "exp": int(NOW.timestamp()) + 120,
        "auth_time": int(NOW.timestamp()),
        "nonce": nonce,
    }
    config = {
        "issuer": ISSUER,
        "client_id": CLIENT,
        "jwks": {"keys": [copy.deepcopy(jwk)]},
        "keys_fetched_at": NOW - timedelta(minutes=1),
        "keys_expires_at": NOW + timedelta(minutes=30),
        "nonce_consumer": consumer,
        "clock": lambda: clock[0],
    }
    return SimpleNamespace(
        private=private,
        jwk=jwk,
        clock=clock,
        nonce=nonce,
        consumer=consumer,
        attempt=attempt,
        binding=binding,
        claims=claims,
        config=config,
    )


async def verify(h, *, claims=None, token=None, config=None, attempt=None, binding=None):
    verifier = OIDCIDTokenVerifier(**(config or h.config))
    return await verifier.verify(
        token or sign(h.private, h.jwk, h.claims if claims is None else claims),
        attempt_id=attempt or h.attempt,
        browser_binding=binding or h.binding,
    )


@pytest.mark.asyncio
async def test_real_rs256_signature_yields_exact_identity_without_inventing_mfa(h):
    value = await verify(
        h,
        claims={
            **h.claims,
            "acr": "mfa",
            "amr": ["pwd", "otp"],
            "dpd_mfa_verified_at": int(NOW.timestamp()),
        },
    )
    assert value == VerifiedOrganizationIdentity(ISSUER, h.claims["sub"], NOW)
    assert value.subject not in repr(value)


@pytest.mark.asyncio
async def test_explicit_signed_provider_mfa_mapping_requires_separate_fresh_event(h):
    claims = {
        **h.claims,
        "acr": "urn:portfolio:mfa",
        "amr": ["pwd", "otp"],
        "dpd_mfa_verified_at": int(NOW.timestamp()),
    }
    value = await verify(h, claims=claims, config={**h.config, "mfa_mapping": POLICY})
    assert value.mfa_verified_at == NOW


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["iss", "sub", "aud", "iat", "exp", "auth_time", "nonce"])
async def test_required_id_token_claims_cannot_be_omitted(h, missing):
    claims = h.claims.copy()
    del claims[missing]
    with pytest.raises(AuthenticationError):
        await verify(h, claims=claims)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,value",
    [
        ("iss", ISSUER + "/other"),
        ("iss", "https://attacker.example.com"),
        ("sub", ""),
        ("sub", " x"),
        ("sub", "s\n"),
        ("sub", "s" * 256),
        ("aud", "other-client"),
        ("aud", []),
        ("aud", [CLIENT, CLIENT]),
        ("aud", [CLIENT, 1]),
        ("aud", [CLIENT, "other-client"]),
        ("azp", "other-client"),
        ("exp", int(NOW.timestamp())),
        ("exp", int(NOW.timestamp()) + 3601),
        ("iat", int(NOW.timestamp()) + 1),
        ("iat", True),
        ("exp", False),
        ("exp", float("nan")),
        ("exp", float("inf")),
        ("auth_time", "now"),
        ("auth_time", True),
        ("auth_time", int(NOW.timestamp()) - 300),
        ("auth_time", int(NOW.timestamp()) + 1),
        ("nbf", int(NOW.timestamp()) + 1),
        ("nbf", True),
        ("nonce", "not-a-random-nonce"),
        ("nonce", None),
    ],
)
async def test_signed_but_invalid_claims_fail_closed(h, name, value):
    with pytest.raises(AuthenticationError):
        await verify(h, claims={**h.claims, name: value})


@pytest.mark.asyncio
async def test_multi_audience_requires_matching_authorized_party(h):
    assert (
        await verify(h, claims={**h.claims, "aud": [CLIENT, "other-client"], "azp": CLIENT})
    ).subject == h.claims["sub"]


@pytest.mark.asyncio
async def test_payload_tampering_or_other_private_key_does_not_verify(h):
    token = sign(h.private, h.jwk, h.claims).split(".")
    token[1] = b64(json.dumps({**h.claims, "sub": "attacker"}).encode())
    with pytest.raises(AuthenticationError):
        await verify(h, token=".".join(token))
    other, _ = signing_key()
    with pytest.raises(AuthenticationError):
        await verify(h, token=sign(other, h.jwk, h.claims))
    assert h.consumer.calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "extra",
    [
        {"alg": "none"},
        {"alg": "HS256"},
        {"kid": "unknown-key"},
        {"typ": "at+jwt"},
        {"jku": "https://attacker.example.com/keys"},
        {"jwk": {"kty": "oct", "k": "fake"}},
        {"x5u": "https://attacker.example.com/cert"},
        {"crit": ["other"]},
        {"b64": False},
        {"enc": "A256GCM"},
    ],
)
async def test_header_cannot_select_other_algorithms_keys_or_network_locations(h, extra):
    header = {"alg": "RS256", "typ": "JWT", "kid": h.jwk["kid"], **extra}
    token = sign_raw(h.private, json.dumps(header), json.dumps(h.claims))
    with pytest.raises(AuthenticationError):
        await verify(h, token=token)
    assert h.consumer.calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind",
    [
        "header_duplicate",
        "payload_duplicate",
        "nested_duplicate",
        "header_array",
        "payload_array",
        "oversize",
        "unsigned",
        "noncanonical_signature",
    ],
)
async def test_ambiguous_or_unbounded_serialization_is_refused(h, kind):
    header = json.dumps({"alg": "RS256", "typ": "JWT", "kid": h.jwk["kid"]})
    payload = json.dumps(h.claims)
    if kind == "header_duplicate":
        header = header[:-1] + ', "alg": "RS256"}'
    elif kind == "payload_duplicate":
        payload = payload[:-1] + ', "sub": "fictional-subject"}'
    elif kind == "nested_duplicate":
        payload = payload[:-1] + ', "extra": {"key": 1, "key": 2}}'
    elif kind == "header_array":
        header = "[]"
    elif kind == "payload_array":
        payload = "[]"
    token = sign_raw(h.private, header, payload)
    if kind == "oversize":
        token += "a" * 16384
    elif kind == "unsigned":
        token = token.rsplit(".", 1)[0] + "."
    elif kind == "noncanonical_signature":
        token += "="
    with pytest.raises(AuthenticationError):
        await verify(h, token=token)


@pytest.mark.asyncio
async def test_browser_binding_and_one_time_state_are_enforced(h):
    with pytest.raises(AuthenticationError):
        await verify(h, binding=secrets.token_urlsafe(32))
    assert (await verify(h)).subject == h.claims["sub"]
    with pytest.raises(AuthenticationError):
        await verify(h)


@pytest.mark.asyncio
async def test_concurrent_replay_can_return_only_one_verified_identity(h):
    results = await asyncio.gather(verify(h), verify(h), return_exceptions=True)
    assert sum(isinstance(r, VerifiedOrganizationIdentity) for r in results) == 1
    assert sum(isinstance(r, AuthenticationError) for r in results) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind",
    [
        "wrong_nonce",
        "wrong_issuer",
        "wrong_client",
        "before_attempt",
        "expired_attempt",
        "future_attempt",
        "missing_attempt",
    ],
)
async def test_consumed_state_must_match_exact_provider_client_nonce_and_time(h, kind):
    context = OIDCLoginAttempt(
        ISSUER, CLIENT, nonce_digest(h.nonce), NOW, NOW + timedelta(minutes=5)
    )
    claims = h.claims.copy()
    if kind == "wrong_nonce":
        context = OIDCLoginAttempt(
            ISSUER, CLIENT, nonce_digest(secrets.token_urlsafe(32)), NOW, NOW + timedelta(minutes=5)
        )
    elif kind == "wrong_issuer":
        context = OIDCLoginAttempt(
            "https://other.example.com", CLIENT, context.nonce_hash, NOW, context.expires_at
        )
    elif kind == "wrong_client":
        context = OIDCLoginAttempt(
            ISSUER, "other-client", context.nonce_hash, NOW, context.expires_at
        )
    elif kind == "before_attempt":
        claims.update(iat=int(NOW.timestamp()) - 1, auth_time=int(NOW.timestamp()) - 2)
    elif kind == "expired_attempt":
        context = OIDCLoginAttempt(
            ISSUER, CLIENT, context.nonce_hash, NOW - timedelta(minutes=1), NOW
        )
    elif kind == "future_attempt":
        context = OIDCLoginAttempt(
            ISSUER,
            CLIENT,
            context.nonce_hash,
            NOW + timedelta(seconds=1),
            NOW + timedelta(minutes=5),
        )
    elif kind == "missing_attempt":
        context = None
    consumer = SimpleNamespace(consume=AsyncMock(return_value=context))
    with pytest.raises(AuthenticationError):
        await verify(h, claims=claims, config={**h.config, "nonce_consumer": consumer})


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["token", "keys", "attempt", "authentication", "mfa"])
async def test_time_checks_are_repeated_after_awaited_nonce_consumption(h, kind):
    claims, config = h.claims.copy(), h.config.copy()
    advance = timedelta(seconds=120)
    if kind == "keys":
        config["keys_expires_at"] = NOW + timedelta(seconds=60)
        advance = timedelta(seconds=60)
    elif kind == "attempt":
        h.attempt, h.binding = h.consumer.add(
            ISSUER, CLIENT, h.nonce, expires=NOW + timedelta(seconds=30)
        )
        advance = timedelta(seconds=30)
    elif kind == "authentication":
        claims.update(exp=int(NOW.timestamp()) + 600, auth_time=int(NOW.timestamp()) - 100)
        advance = timedelta(seconds=200)
    elif kind == "mfa":
        claims.update(
            exp=int(NOW.timestamp()) + 600,
            acr="urn:portfolio:mfa",
            amr=["pwd", "otp"],
            dpd_mfa_verified_at=int(NOW.timestamp()) - 10,
        )
        config["mfa_mapping"] = POLICY
        advance = timedelta(seconds=290)
    original = h.consumer.consume

    async def delayed(**kwargs):
        context = await original(**kwargs)
        h.clock[0] += advance
        return context

    config["nonce_consumer"] = SimpleNamespace(consume=delayed)
    with pytest.raises(AuthenticationError):
        await verify(h, claims=claims, config=config)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"acr": "wrong"},
        {"amr": ["pwd"]},
        {"amr": ["pwd", "otp", "otp"]},
        {"dpd_mfa_verified_at": True},
        {"dpd_mfa_verified_at": int(NOW.timestamp()) + 1},
        {"dpd_mfa_verified_at": int(NOW.timestamp()) - 300},
    ],
)
async def test_mfa_needs_exact_signed_assurance_factors_and_fresh_event(h, change):
    claims = {
        **h.claims,
        "acr": "urn:portfolio:mfa",
        "amr": ["pwd", "otp"],
        "dpd_mfa_verified_at": int(NOW.timestamp()),
        **change,
    }
    with pytest.raises(AuthenticationError):
        await verify(h, claims=claims, config={**h.config, "mfa_mapping": POLICY})


@pytest.mark.asyncio
async def test_profile_without_server_mfa_timestamp_does_not_assert_mfa(h):
    result = await verify(
        h,
        claims={**h.claims, "acr": "urn:portfolio:mfa", "amr": ["pwd", "otp"]},
        config={**h.config, "mfa_mapping": POLICY},
    )
    assert result.mfa_verified_at is None


@pytest.mark.asyncio
async def test_store_errors_and_timeout_are_bounded_and_redacted(h):
    consumer = SimpleNamespace(consume=AsyncMock(side_effect=RuntimeError("private-provider-code")))
    with pytest.raises(AuthenticationError) as error:
        await verify(h, config={**h.config, "nonce_consumer": consumer})
    assert str(error.value) == "Provider authentication could not be verified"

    async def stalled(**kwargs):
        await asyncio.Event().wait()

    with pytest.raises(AuthenticationError):
        await asyncio.wait_for(
            verify(h, config={**h.config, "nonce_consumer": SimpleNamespace(consume=stalled)}),
            timeout=3,
        )


@pytest.mark.parametrize(
    "kind",
    [
        "http",
        "issuer_userinfo",
        "issuer_fragment",
        "no_consumer",
        "no_keys",
        "duplicate_kid",
        "private_key",
        "symmetric",
        "bad_ops",
        "weak_key",
        "bad_window",
        "google_mfa",
    ],
)
def test_untrusted_or_ambiguous_provider_configuration_fails_closed(h, kind):
    config = copy.copy(h.config)
    config["jwks"] = copy.deepcopy(h.config["jwks"])
    if kind == "http":
        config["issuer"] = "http://identity.example.com"
    elif kind == "issuer_userinfo":
        config["issuer"] = "https://@identity.example.com"
    elif kind == "issuer_fragment":
        config["issuer"] = ISSUER + "#"
    elif kind == "no_consumer":
        config["nonce_consumer"] = None
    elif kind == "no_keys":
        config["jwks"] = {"keys": []}
    elif kind == "duplicate_kid":
        config["jwks"]["keys"] *= 2
    elif kind == "private_key":
        config["jwks"]["keys"][0]["d"] = "not-allowed"
    elif kind == "symmetric":
        config["jwks"]["keys"][0].update(kty="oct", k="not-allowed")
    elif kind == "bad_ops":
        config["jwks"]["keys"][0]["key_ops"] = ["sign"]
    elif kind == "weak_key":
        config["jwks"] = {"keys": [signing_key(size=1024)[1]]}
    elif kind == "bad_window":
        config["keys_expires_at"] = NOW + timedelta(hours=2)
    elif kind == "google_mfa":
        config.update(issuer="https://accounts.google.com", mfa_mapping=POLICY)
    with pytest.raises(ValueError):
        OIDCIDTokenVerifier(**config)


@pytest.mark.asyncio
async def test_key_snapshots_are_immutable_and_rotation_removes_old_keys(h):
    config = copy.deepcopy(
        {k: v for k, v in h.config.items() if k not in {"nonce_consumer", "clock"}}
    )
    config.update(nonce_consumer=h.consumer, clock=h.config["clock"])
    verifier = OIDCIDTokenVerifier(**config)
    config["jwks"]["keys"].clear()
    assert (
        await verifier.verify(
            sign(h.private, h.jwk, h.claims), attempt_id=h.attempt, browser_binding=h.binding
        )
    ).subject == h.claims["sub"]
    new_private, new_jwk = signing_key("synthetic-rs256-2")
    h.attempt, h.binding = h.consumer.add(ISSUER, CLIENT, h.nonce)
    rotated = {**h.config, "jwks": {"keys": [new_jwk]}}
    with pytest.raises(AuthenticationError):
        await verify(h, config=rotated)
    assert (
        await verify(h, config=rotated, token=sign(new_private, new_jwk, h.claims))
    ).subject == h.claims["sub"]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["expired", "future"])
async def test_out_of_window_key_snapshots_are_rejected(h, kind):
    config = (
        {**h.config, "keys_fetched_at": NOW - timedelta(minutes=30), "keys_expires_at": NOW}
        if kind == "expired"
        else {**h.config, "keys_fetched_at": NOW + timedelta(seconds=1)}
    )
    with pytest.raises(AuthenticationError):
        await verify(h, config=config)
