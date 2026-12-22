"""Explicit mock-only public-key lifecycle; no live discovery or secret/key custody.

One registry belongs to one event loop. Refresh/invalidate are trusted composition
operations, never callback/query/header actions. No disk or stale-key fallback.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from uuid import UUID

import httpx

from core.exceptions.errors import AuthenticationError
from core.security.oidc_attempts import OIDCProviderConfig
from core.security.oidc_callback import trusted_endpoint
from core.security.oidc_mock_http import read_mock_oidc_json
from core.security.oidc_verification import NonceConsumer, OIDCIDTokenVerifier, OIDCLoginAttempt
from core.security.organization_membership import valid_id
from core.security.organization_setup import aware

VerifierFactory = Callable[[UUID, NonceConsumer], OIDCIDTokenVerifier]


@dataclass(frozen=True, slots=True)
class MockOIDCKeySource:
    provider: OIDCProviderConfig
    jwks_endpoint: str
    lifetime_seconds: int = 300

    def __post_init__(self) -> None:
        if not isinstance(self.provider, OIDCProviderConfig):
            raise ValueError("Reviewed provider context required")
        trusted_endpoint(self.jwks_endpoint)
        if type(self.lifetime_seconds) is not int or not 30 <= self.lifetime_seconds <= 3600:
            raise ValueError("Bounded explicit key lifetime required")


@dataclass(frozen=True, slots=True)
class MockOIDCKeyStatus:
    generation: int
    available: bool
    expires_at: datetime | None
    fingerprint: str | None


@dataclass(frozen=True, slots=True)
class _Snapshot:
    generation: int
    fetched_at: datetime
    expires_at: datetime
    deadline: float
    public_json: str = field(repr=False)
    fingerprint: str


class _UnavailableNonce:
    async def consume(
        self, *, issuer: str, client_id: str, attempt_id: str, browser_binding: str
    ) -> OIDCLoginAttempt | None:
        return None


class _GenerationNonce:
    def __init__(
        self, registry: MockOIDCKeyRegistry, org: UUID, generation: int, consumer: NonceConsumer
    ):
        self._registry, self._org = registry, org
        self._generation, self._consumer = generation, consumer

    async def consume(
        self, *, issuer: str, client_id: str, attempt_id: str, browser_binding: str
    ) -> OIDCLoginAttempt | None:
        self._registry._require(self._org, self._generation)
        result = await self._consumer.consume(
            issuer=issuer,
            client_id=client_id,
            attempt_id=attempt_id,
            browser_binding=browser_binding,
        )
        self._registry._require(self._org, self._generation)
        return result


class MockOIDCKeyRegistry:
    """No automatic unknown-kid refresh, retries, enrollment or app mounting."""

    def __init__(
        self,
        sources: Mapping[UUID, MockOIDCKeySource],
        *,
        transport: httpx.MockTransport,
        clock: Callable[[], datetime] | None = None,
        elapsed: Callable[[], float] | None = None,
    ):
        if not isinstance(transport, httpx.MockTransport):
            raise ValueError("Explicit mock transport required; network is disabled")
        copied = {}
        for org, source in sources.items():
            valid_id(org)
            if not isinstance(source, MockOIDCKeySource):
                raise ValueError("Reviewed mock key source required")
            copied[org] = source
        if not copied:
            raise ValueError("At least one reviewed organization required")
        self.sources = MappingProxyType(copied)
        self._transport, self._clock = transport, clock or (lambda: datetime.now(UTC))
        self._elapsed = elapsed or time.monotonic
        self._generations = dict.fromkeys(copied, 0)
        self._snapshots: dict[UUID, _Snapshot] = {}
        self._inflight: set[UUID] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def _organization(self, org: UUID) -> MockOIDCKeySource:
        valid_id(org)
        source = self.sources.get(org)
        if source is None:
            raise AuthenticationError("Mock provider keys unavailable")
        return source

    def _same_loop(self) -> None:
        current = asyncio.get_running_loop()
        if self._loop is None:
            self._loop = current
        elif current is not self._loop:
            raise ValueError("Mock key registry belongs to a single event loop")

    def status(self, org: UUID) -> MockOIDCKeyStatus:
        self._organization(org)
        snapshot = self._snapshots.get(org)
        now = aware(self._clock())
        return MockOIDCKeyStatus(
            self._generations[org],
            snapshot is not None
            and snapshot.fetched_at <= now < snapshot.expires_at
            and self._elapsed() < snapshot.deadline,
            snapshot.expires_at if snapshot else None,
            snapshot.fingerprint if snapshot else None,
        )

    def invalidate(self, org: UUID) -> int:
        self._same_loop()
        self._organization(org)
        self._generations[org] += 1
        self._snapshots.pop(org, None)
        return self._generations[org]

    def _require(self, org: UUID, generation: int) -> _Snapshot:
        self._same_loop()
        self._organization(org)
        snapshot = self._snapshots.get(org)
        now = aware(self._clock())
        if (
            snapshot is None
            or self._generations[org] != generation
            or snapshot.generation != generation
            or not snapshot.fetched_at <= now < snapshot.expires_at
            or not self._elapsed() < snapshot.deadline
        ):
            raise AuthenticationError("Mock provider keys unavailable")
        return snapshot

    async def refresh(self, org: UUID, *, expected_generation: int) -> MockOIDCKeyStatus:
        self._same_loop()
        source = self._organization(org)
        if (
            type(expected_generation) is not int
            or expected_generation != self._generations[org]
            or org in self._inflight
        ):
            raise AuthenticationError("Mock provider key refresh refused")
        # Claim before I/O. Failure/cancellation never retains old authority.
        generation = self.invalidate(org)
        self._inflight.add(org)
        try:
            fetched = aware(self._clock())
            expires = fetched + timedelta(seconds=source.lifetime_seconds)
            deadline = self._elapsed() + source.lifetime_seconds
            async with (
                asyncio.timeout(5),
                httpx.AsyncClient(
                    transport=self._transport, trust_env=False, follow_redirects=False, timeout=3
                ) as client,
                client.stream(
                    "GET",
                    source.jwks_endpoint,
                    headers={"Accept": "application/json", "Accept-Encoding": "identity"},
                ) as response,
            ):
                body = await read_mock_oidc_json(response)
            keys = body.get("keys")
            if (
                set(body) != {"keys"}
                or not isinstance(keys, list)
                or any(
                    not isinstance(key, dict)
                    or set(key) - {"kty", "kid", "n", "e", "alg", "use", "key_ops"}
                    for key in keys
                )
            ):
                raise ValueError("Narrow public RSA key-set profile required")
            # Reuse the signature verifier's full public-key validation policy.
            OIDCIDTokenVerifier(
                issuer=source.provider.issuer,
                client_id=source.provider.client_id,
                jwks=body,
                keys_fetched_at=fetched,
                keys_expires_at=expires,
                nonce_consumer=_UnavailableNonce(),
                clock=self._clock,
            )
            if (
                self._generations[org] != generation
                or not fetched <= aware(self._clock()) < expires
                or not self._elapsed() < deadline
            ):
                raise ValueError("Key refresh was invalidated or expired")
            public_json = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
            self._snapshots[org] = _Snapshot(
                generation,
                fetched,
                expires,
                deadline,
                public_json,
                hashlib.sha256(public_json.encode()).hexdigest(),
            )
            return self.status(org)
        except Exception:
            if self._generations[org] == generation:
                self._snapshots.pop(org, None)
            raise AuthenticationError("Mock provider key refresh failed") from None
        finally:
            self._inflight.discard(org)

    def bind(self, providers: Mapping[UUID, OIDCProviderConfig]) -> VerifierFactory:
        pinned = dict(providers)
        if set(pinned) != set(self.sources) or any(
            self.sources[org].provider != provider for org, provider in pinned.items()
        ):
            raise ValueError("Key registry and callback provider contexts must match exactly")

        def verifier(org: UUID, consumer: NonceConsumer) -> OIDCIDTokenVerifier:
            source = self._organization(org)
            snapshot = self._require(org, self._generations[org])
            return OIDCIDTokenVerifier(
                issuer=source.provider.issuer,
                client_id=source.provider.client_id,
                jwks=json.loads(snapshot.public_json),
                keys_fetched_at=snapshot.fetched_at,
                keys_expires_at=snapshot.expires_at,
                nonce_consumer=_GenerationNonce(self, org, snapshot.generation, consumer),
                clock=self._clock,
            )

        return verifier
