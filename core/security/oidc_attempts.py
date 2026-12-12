"""OIDC/PKCE values and purpose-bound encryption. No routes or key provisioning."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from types import MappingProxyType
from urllib.parse import urlsplit
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.exceptions.errors import AuthenticationError
from core.security.membership_sessions import identity_text, valid_issuer
from core.security.oidc_verification import decode_segment, nonce_digest
from core.security.organization_membership import valid_id


def pkce_challenge(verifier: str) -> str:
    nonce_digest(verifier)  # Our profile generates a canonical 256-bit verifier.
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .decode()
        .rstrip("=")
    )


@dataclass(frozen=True, slots=True)
class OIDCProviderConfig:
    configuration_id: UUID
    issuer: str
    client_id: str
    redirect_uri: str

    def __post_init__(self) -> None:
        valid_id(self.configuration_id)
        valid_issuer(self.issuer)
        identity_text(self.client_id)
        for value in (self.issuer, self.redirect_uri):
            if not isinstance(value, str) or len(value) > 2048:
                raise ValueError("Bounded trusted HTTPS URL required")
            parsed = urlsplit(value)
            _port = parsed.port
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or "?" in value
                or "#" in value
                or "\\" in value
                or any(c.isspace() for c in value)
            ):
                raise ValueError("Exact trusted HTTPS URL required")
        if not urlsplit(self.redirect_uri).path.startswith("/"):
            raise ValueError("Explicit callback path required")

    def fingerprint(self) -> str:
        return hashlib.sha256(
            json.dumps(asdict(self), sort_keys=True, default=str).encode()
        ).hexdigest()


@dataclass(frozen=True, slots=True)
class StartedOIDCAttempt:
    organization_id: UUID
    provider: OIDCProviderConfig
    state: str = field(repr=False)
    nonce: str = field(repr=False)
    code_challenge: str
    expires_at: datetime

    @property
    def code_challenge_method(self) -> str:
        return "S256"


@dataclass(frozen=True, slots=True)
class ClaimedOIDCAttempt:
    organization_id: UUID
    provider: OIDCProviderConfig
    state: str = field(repr=False)
    exchange_receipt: str = field(repr=False)
    code_verifier: str = field(repr=False)
    expires_at: datetime


class PKCECipher:
    """Caller-supplied AES-256 keys, separate from stored ciphertext/key IDs.

    Context authenticates tenant, row, browser/state hashes, provider epoch,
    nonce/challenge and lifetime. Keys never belong in PostgreSQL/source.
    """

    def __init__(self, keys: Mapping[str, bytes], active_key_id: str):
        copied = {}
        for key_id, key in keys.items():
            if (
                not isinstance(key_id, str)
                or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key_id) is None
                or not isinstance(key, bytes)
                or len(key) != 32
            ):
                raise ValueError("Named AES-256 keys required")
            copied[key_id] = key
        if not copied or active_key_id not in copied:
            raise ValueError("Active PKCE encryption key required")
        self._keys = MappingProxyType(copied)
        self.active_key_id = active_key_id

    @staticmethod
    def _aad(context: Mapping[str, str], key_id: str, purpose: str = "oidc-pkce-v1") -> bytes:
        return json.dumps(
            {"purpose": purpose, "key_id": key_id, "context": dict(context)},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()

    def encrypt(self, verifier: str, context: Mapping[str, str]) -> tuple[bytes, str]:
        nonce_digest(verifier)
        key_id, nonce = self.active_key_id, os.urandom(12)
        value = AESGCM(self._keys[key_id]).encrypt(
            nonce, verifier.encode("ascii"), self._aad(context, key_id)
        )
        return b"PKC1" + nonce + value, key_id

    def decrypt(self, value: bytes, key_id: str, context: Mapping[str, str]) -> str:
        try:
            if (
                key_id not in self._keys
                or not isinstance(value, bytes)
                or len(value) != 75
                or not value.startswith(b"PKC1")
            ):
                raise ValueError("PKCE encryption unavailable")
            raw = (
                AESGCM(self._keys[key_id])
                .decrypt(value[4:16], value[16:], self._aad(context, key_id))
                .decode("ascii")
            )
            nonce_digest(raw)
            return raw
        except (ValueError, InvalidTag, UnicodeError):
            raise AuthenticationError("Login attempt unavailable") from None

    @staticmethod
    def _code(code: str) -> None:
        if (
            not isinstance(code, str)
            or not 1 <= len(code) <= 2048
            or any(not 33 <= ord(c) <= 126 for c in code)
        ):
            raise ValueError("Bounded provider code required")

    def seal_code(self, code: str, context: Mapping[str, str]) -> str:
        """Purpose-separated short-lived recipient code cookie, not PKCE wire format."""
        self._code(code)
        key_id, nonce = self.active_key_id, os.urandom(12)
        encrypted = AESGCM(self._keys[key_id]).encrypt(
            nonce, code.encode("ascii"), self._aad(context, key_id, "oidc-recipient-code-v1")
        )
        return (
            key_id
            + "."
            + base64.urlsafe_b64encode(b"RCB1" + nonce + encrypted).decode().rstrip("=")
        )

    def open_code(self, value: str, context: Mapping[str, str]) -> str:
        try:
            if not isinstance(value, str) or len(value) > 3000 or value.count(".") != 1:
                raise ValueError("Code cookie unavailable")
            key_id, encoded = value.split(".")
            raw = decode_segment(encoded, 2080)
            if key_id not in self._keys or not raw.startswith(b"RCB1") or len(raw) < 33:
                raise ValueError("Code cookie unavailable")
            code = (
                AESGCM(self._keys[key_id])
                .decrypt(raw[4:16], raw[16:], self._aad(context, key_id, "oidc-recipient-code-v1"))
                .decode("ascii")
            )
            self._code(code)
            return code
        except (ValueError, InvalidTag, UnicodeError):
            raise AuthenticationError("Recipient code unavailable") from None
