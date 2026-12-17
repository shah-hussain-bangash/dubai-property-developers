"""Test-only generated signing keys and in-memory nonce consumer; never production."""

import asyncio
import base64
import hashlib
import secrets
from datetime import timedelta

from authlib.jose import JsonWebToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from core.security.oidc_verification import OIDCLoginAttempt, nonce_digest


def b64(value):
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def signing_key(kid="synthetic-rs256-1", size=2048):
    private = rsa.generate_private_key(public_exponent=65537, key_size=size)
    numbers = private.public_key().public_numbers()

    def encode(value):
        return b64(value.to_bytes((value.bit_length() + 7) // 8, "big"))

    jwk = {
        "kty": "RSA",
        "kid": kid,
        "alg": "RS256",
        "use": "sig",
        "n": encode(numbers.n),
        "e": encode(numbers.e),
    }
    return private, jwk


def sign(private, jwk, claims, **headers):
    return (
        JsonWebToken(["RS256"])
        .encode(
            {"alg": "RS256", "typ": "JWT", "kid": jwk["kid"], **headers},
            claims.copy(),
            private,
            check=False,
        )
        .decode()
    )


def sign_raw(private, header_json, payload_json):
    message = (b64(header_json.encode()) + "." + b64(payload_json.encode())).encode()
    return message.decode() + "." + b64(private.sign(message, padding.PKCS1v15(), hashes.SHA256()))


class MemoryNonceConsumer:
    """Isolated test double with atomic consume and browser/provider namespaces."""

    def __init__(self, clock):
        self.clock, self.items, self.calls = clock, {}, 0
        self.lock = asyncio.Lock()

    def add(self, issuer, client, nonce, *, created=None, expires=None):
        attempt_id, binding = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        context = OIDCLoginAttempt(
            issuer,
            client,
            nonce_digest(nonce),
            created or self.clock[0],
            expires or self.clock[0] + timedelta(minutes=5),
        )
        key = (issuer, client, attempt_id, hashlib.sha256(binding.encode()).hexdigest())
        self.items[key] = context
        return attempt_id, binding

    async def consume(self, *, issuer, client_id, attempt_id, browser_binding):
        async with self.lock:
            self.calls += 1
            key = (
                issuer,
                client_id,
                attempt_id,
                hashlib.sha256(browser_binding.encode()).hexdigest(),
            )
            context = self.items.pop(key, None)
            if context is None or context.expires_at <= self.clock[0]:
                return None
            return context
