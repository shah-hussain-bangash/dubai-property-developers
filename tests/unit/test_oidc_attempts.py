import os
import secrets
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from core.exceptions.errors import AuthenticationError
from core.security.oidc_attempts import OIDCProviderConfig, PKCECipher, pkce_challenge
from database.repositories.oidc_attempts import PostgreSQLOIDCAttempts

ORG = UUID(int=1)


@pytest.fixture
def provider():
    return OIDCProviderConfig(
        UUID(int=2),
        "https://accounts.google.com",
        "fixture-client",
        "https://portal.example.com/auth/callback",
    )


def test_rfc7636_s256_public_example():
    # Public interoperability vector from RFC 7636 Appendix B, not a credential.
    assert (
        pkce_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
        == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("configuration_id", UUID(int=0)),
        ("issuer", "http://provider.example.com"),
        ("issuer", "https://@provider.example.com"),
        ("client_id", ""),
        ("redirect_uri", "http://localhost/callback"),
        ("redirect_uri", "https://portal.example.com/callback?next=evil"),
        ("redirect_uri", "https://portal.example.com/callback#fragment"),
        ("redirect_uri", "https://user:pass@portal.example.com/callback"),
        ("redirect_uri", "https://portal.example.com"),
        ("redirect_uri", "https://portal.example.com/a b"),
    ],
)
def test_provider_context_is_exact_and_requires_an_epoch(provider, field, value):
    with pytest.raises(ValueError):
        replace(provider, **{field: value})


def test_provider_epoch_and_redirect_are_part_of_the_fingerprint(provider):
    assert provider.fingerprint() == replace(provider).fingerprint()
    for changed in (
        replace(provider, configuration_id=UUID(int=3)),
        replace(provider, redirect_uri="https://portal.example.com/other"),
    ):
        assert changed.fingerprint() != provider.fingerprint()


def test_cipher_roundtrip_requires_same_purpose_context_and_external_key():
    key = os.urandom(32)
    cipher = PKCECipher({"test-key": key}, "test-key")
    verifier = secrets.token_urlsafe(32)
    context = {"organization_id": str(ORG), "state_hash": "test-state-digest"}
    ciphertext, key_id = cipher.encrypt(verifier, context)
    assert len(ciphertext) == 75 and verifier.encode() not in ciphertext
    assert cipher.decrypt(ciphertext, key_id, context) == verifier
    for changed in (
        {**context, "organization_id": str(UUID(int=3))},
        {**context, "state_hash": "other-state"},
    ):
        with pytest.raises(AuthenticationError):
            cipher.decrypt(ciphertext, key_id, changed)
    with pytest.raises(AuthenticationError):
        PKCECipher({"other-key": os.urandom(32)}, "other-key").decrypt(ciphertext, key_id, context)
    with pytest.raises(AuthenticationError):
        cipher.decrypt(ciphertext[:-1] + bytes([ciphertext[-1] ^ 1]), key_id, context)


def test_rotation_retains_old_pending_ciphertexts_only_with_the_old_key():
    old, new = os.urandom(32), os.urandom(32)
    first = PKCECipher({"old": old}, "old")
    verifier = secrets.token_urlsafe(32)
    encrypted, key_id = first.encrypt(verifier, {"attempt": "first"})
    second = PKCECipher({"old": old, "new": new}, "new")
    assert second.decrypt(encrypted, key_id, {"attempt": "first"}) == verifier
    assert second.encrypt(verifier, {"attempt": "next"})[1] == "new"


@pytest.mark.parametrize(
    "keys,active",
    [
        ({}, "missing"),
        ({"k": b"short"}, "k"),
        ({"bad key": b"x" * 32}, "bad key"),
        ({"k": b"x" * 32}, "missing"),
    ],
)
def test_missing_or_invalid_encryption_configuration_fails_closed(keys, active):
    with pytest.raises(ValueError):
        PKCECipher(keys, active)


@pytest.mark.parametrize("cap", [0, 21, True, "5"])
def test_active_attempt_cap_is_explicit_and_bounded(cap):
    with pytest.raises(ValueError):
        PostgreSQLOIDCAttempts(
            MagicMock(),
            providers={},
            cipher=PKCECipher({"k": os.urandom(32)}, "k"),
            max_active_per_browser=cap,
        )


@pytest.mark.asyncio
async def test_no_configured_provider_opens_no_storage():
    factory = MagicMock()
    store = PostgreSQLOIDCAttempts(
        factory, providers={}, cipher=PKCECipher({"k": os.urandom(32)}, "k")
    )
    with pytest.raises(AuthenticationError):
        await store.start(ORG, secrets.token_urlsafe(32))
    factory.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["start", "claim", "nonce_consumer", "fail"])
async def test_malformed_state_browser_or_receipt_opens_no_storage(provider, method):
    factory = MagicMock()
    store = PostgreSQLOIDCAttempts(
        factory,
        providers={ORG: provider},
        cipher=PKCECipher({"k": os.urandom(32)}, "k"),
        clock=lambda: datetime.now(UTC),
    )
    with pytest.raises(ValueError):
        if method == "start":
            await store.start(ORG, "bad-browser")
        elif method == "claim":
            await store.claim(ORG, "bad-state", "bad-browser")
        elif method == "fail":
            await store.fail(ORG, "bad-state", "bad-browser", "bad-receipt")
        else:
            store.nonce_consumer(ORG, "bad-receipt")
    factory.assert_not_called()
