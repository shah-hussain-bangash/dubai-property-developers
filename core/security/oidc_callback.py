"""Mock-only authorization-code transport/composition. No live provider adapter.

Explicit opt-in API mounting is separate. Enrollment is never automatic.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, Protocol
from urllib.parse import quote_plus, urlencode, urlsplit
from uuid import UUID

import httpx

from core.exceptions.errors import AuthenticationError
from core.security.membership_sessions import IssuedMembershipSession, VerifiedOrganizationIdentity
from core.security.oidc_attempts import ClaimedOIDCAttempt, OIDCProviderConfig, StartedOIDCAttempt
from core.security.oidc_verification import NonceConsumer, OIDCIDTokenVerifier, nonce_digest
from core.security.organization_membership import valid_id
from core.security.organization_setup import aware


def trusted_endpoint(value: str) -> None:
    if not isinstance(value, str) or not 1 <= len(value) <= 2048:
        raise ValueError("Trusted HTTPS endpoint required")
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
        raise ValueError("Exact trusted HTTPS endpoint required")


@dataclass(frozen=True, slots=True)
class MockOIDCProvider:
    provider: OIDCProviderConfig
    authorization_endpoint: str
    token_endpoint: str
    client_secret: str | None = field(default=None, repr=False)
    client_auth_method: str = "none"

    def __post_init__(self) -> None:
        if not isinstance(self.provider, OIDCProviderConfig):
            raise ValueError("Reviewed provider context required")
        trusted_endpoint(self.authorization_endpoint)
        trusted_endpoint(self.token_endpoint)
        if self.client_auth_method not in {"none", "client_secret_basic"}:
            raise ValueError("Explicit supported client authentication required")
        if self.client_auth_method == "none" and self.client_secret is not None:
            raise ValueError("Public client cannot carry a secret")
        if self.client_auth_method == "client_secret_basic" and (
            not isinstance(self.client_secret, str)
            or not 16 <= len(self.client_secret) <= 512
            or any(ord(c) < 32 or ord(c) == 127 for c in self.client_secret)
        ):
            raise ValueError("Private client secret required")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate token response member")
        result[key] = value
    return result


def _invalid_number(value: str) -> None:
    raise ValueError("Non-finite token response")


class MockOIDCCodeExchange:
    """HTTPX form exchange with only MockTransport; network transports refused."""

    def __init__(self, config: MockOIDCProvider, *, transport: httpx.MockTransport):
        if not isinstance(config, MockOIDCProvider) or not isinstance(
            transport, httpx.MockTransport
        ):
            raise ValueError("Explicit mock provider/transport required; network is disabled")
        self.config, self._transport = config, transport

    async def exchange(self, claimed: ClaimedOIDCAttempt, code: str) -> str:
        try:
            if (
                claimed.provider != self.config.provider
                or not isinstance(code, str)
                or not 1 <= len(code) <= 2048
                or any(not 33 <= ord(c) <= 126 for c in code)
            ):
                raise ValueError("Bounded provider authorization code required")
            nonce_digest(claimed.code_verifier)
            data = {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": claimed.provider.redirect_uri,
                "code_verifier": claimed.code_verifier,
            }
            auth = None
            if self.config.client_auth_method == "client_secret_basic":
                auth = httpx.BasicAuth(
                    quote_plus(claimed.provider.client_id),
                    quote_plus(self.config.client_secret or ""),
                )
            else:
                data["client_id"] = claimed.provider.client_id
            async with (
                asyncio.timeout(5),
                httpx.AsyncClient(
                    transport=self._transport, trust_env=False, follow_redirects=False, timeout=3
                ) as client,
                client.stream(
                    "POST",
                    self.config.token_endpoint,
                    data=data,
                    auth=auth,
                    headers={"Accept": "application/json", "Accept-Encoding": "identity"},
                ) as response,
            ):
                if (
                    response.status_code != 200
                    or response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    != "application/json"
                    or response.headers.get("content-encoding", "identity").lower() != "identity"
                ):
                    raise ValueError("Token endpoint refused")
                length = response.headers.get("content-length")
                if length is not None and not 0 <= int(length) <= 32768:
                    raise ValueError("Oversized token response")
                raw = bytearray()
                async for chunk in response.aiter_bytes(4096):
                    raw.extend(chunk)
                    if len(raw) > 32768:
                        raise ValueError("Oversized token response")
            body = json.loads(
                bytes(raw), object_pairs_hook=_unique_object, parse_constant=_invalid_number
            )
            if (
                not isinstance(body, dict)
                or "error" in body
                or not isinstance(body.get("id_token"), str)
                or not 1 <= len(body["id_token"]) <= 16384
            ):
                raise ValueError("Valid ID token response required")
            if "token_type" in body and (
                not isinstance(body["token_type"], str) or body["token_type"].lower() != "bearer"
            ):
                raise ValueError("Unsupported token response")
            return str(body["id_token"])
        except Exception:
            # Never return endpoint bodies, codes, tokens or client credentials.
            raise AuthenticationError("Mock provider code exchange failed") from None


class CallbackAttempts(Protocol):
    async def start(self, organization_id: UUID, browser_binding: str) -> StartedOIDCAttempt: ...
    async def claim(
        self, organization_id: UUID, attempt_id: str, browser_binding: str
    ) -> ClaimedOIDCAttempt | None: ...
    def nonce_consumer(self, organization_id: UUID, exchange_receipt: str) -> NonceConsumer: ...
    async def fail(
        self, organization_id: UUID, attempt_id: str, browser_binding: str, exchange_receipt: str
    ) -> bool: ...


class CallbackSessionIssuer(Protocol):
    async def issue(
        self, organization_id: UUID, identity: VerifiedOrganizationIdentity
    ) -> IssuedMembershipSession: ...


class MockOIDCCallbackFlow:
    """No default services or automatic registration/enrollment/legacy bridging."""

    def __init__(
        self,
        *,
        attempts: CallbackAttempts,
        sessions: CallbackSessionIssuer,
        exchanges: Mapping[UUID, MockOIDCCodeExchange],
        verifier_factory: Callable[[UUID, NonceConsumer], OIDCIDTokenVerifier],
        clock: Callable[[], datetime] | None = None,
    ):
        if (
            not all(
                callable(getattr(attempts, name, None))
                for name in ("start", "claim", "nonce_consumer", "fail")
            )
            or not callable(getattr(sessions, "issue", None))
            or not callable(verifier_factory)
        ):
            raise ValueError("Complete reviewed callback services required")
        copied = {}
        for org, exchange in exchanges.items():
            valid_id(org)
            if not isinstance(exchange, MockOIDCCodeExchange):
                raise ValueError("Only explicit mock exchanges are supported")
            copied[org] = exchange
        self._attempts, self._sessions = attempts, sessions
        self.exchanges = MappingProxyType(copied)
        self._verifier_factory = verifier_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    async def start(self, organization_id: UUID, browser_binding: str) -> str:
        valid_id(organization_id)
        exchange = self.exchanges.get(organization_id)
        if exchange is None:
            raise AuthenticationError("Mock membership sign-in unavailable")
        started = await self._attempts.start(organization_id, browser_binding)
        if (
            not isinstance(started, StartedOIDCAttempt)
            or started.organization_id != organization_id
            or started.provider != exchange.config.provider
            or not aware(self._clock()) < started.expires_at
        ):
            raise AuthenticationError("Mock membership sign-in unavailable")
        return (
            exchange.config.authorization_endpoint
            + "?"
            + urlencode(
                {
                    "response_type": "code",
                    "response_mode": "query",
                    "scope": "openid",
                    "client_id": started.provider.client_id,
                    "redirect_uri": started.provider.redirect_uri,
                    "state": started.state,
                    "nonce": started.nonce,
                    "code_challenge": started.code_challenge,
                    "code_challenge_method": "S256",
                    "max_age": "300",
                }
            )
        )

    async def complete(
        self, organization_id: UUID, *, state: str, code: str, issuer: str, browser_binding: str
    ) -> IssuedMembershipSession:
        valid_id(organization_id)
        exchange = self.exchanges.get(organization_id)
        if exchange is None or issuer != exchange.config.provider.issuer:
            raise AuthenticationError("Mock membership sign-in unavailable")
        nonce_digest(state)
        nonce_digest(browser_binding)
        if (
            not isinstance(code, str)
            or not 1 <= len(code) <= 2048
            or any(not 33 <= ord(c) <= 126 for c in code)
        ):
            raise AuthenticationError("Mock membership sign-in unavailable")
        claimed = await self._attempts.claim(organization_id, state, browser_binding)
        if claimed is None:
            raise AuthenticationError("Mock membership sign-in unavailable")
        try:
            async with asyncio.timeout(10):
                if (
                    claimed.organization_id != organization_id
                    or claimed.provider != exchange.config.provider
                    or not aware(self._clock()) < claimed.expires_at
                ):
                    raise ValueError("Callback provider context changed")
                token = await exchange.exchange(claimed, code)
                if not aware(self._clock()) < claimed.expires_at:
                    raise ValueError("Callback expired during exchange")
                consumer = self._attempts.nonce_consumer(organization_id, claimed.exchange_receipt)
                verifier = self._verifier_factory(organization_id, consumer)
                if not isinstance(verifier, OIDCIDTokenVerifier):
                    raise ValueError("Trusted token verifier required")
                proof = await verifier.verify(
                    token, attempt_id=state, browser_binding=browser_binding
                )
                return await self._sessions.issue(organization_id, proof)
        except Exception:
            try:
                async with asyncio.timeout(2):
                    await self._attempts.fail(
                        organization_id, state, browser_binding, claimed.exchange_receipt
                    )
            except Exception:
                logging.getLogger(__name__).warning(
                    "Mock callback cleanup unavailable; fresh login required"
                )
            raise AuthenticationError("Mock membership sign-in unavailable") from None
