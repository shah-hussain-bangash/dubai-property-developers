"""Durable, tenant/browser/provider-bound OIDC attempts; no enabled callbacks.

No in-memory fallback. A callback claims once before code exchange; an uncertain
exchange/crash starts a new login, never releases the PKCE verifier again.
"""

from __future__ import annotations

import asyncio
import hmac
import secrets
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthenticationError
from core.security.account_contracts import SessionFactory
from core.security.oidc_attempts import (
    ClaimedOIDCAttempt,
    OIDCProviderConfig,
    PKCECipher,
    StartedOIDCAttempt,
    pkce_challenge,
)
from core.security.oidc_verification import OIDCLoginAttempt, nonce_digest
from core.security.organization_membership import valid_id
from core.security.organization_setup import aware
from database.models.identity import Organization
from database.repositories.account_sessions import table

attempts = table(
    "oidc_login_attempts",
    id=sa.Uuid(),
    organization_id=sa.Uuid(),
    issuer=sa.String(255),
    client_id=sa.String(255),
    redirect_uri=sa.String(2048),
    provider_fingerprint=sa.String(64),
    state_hash=sa.String(64),
    browser_hash=sa.String(64),
    nonce_hash=sa.String(64),
    pkce_challenge=sa.String(43),
    pkce_ciphertext=sa.LargeBinary(),
    pkce_key_id=sa.String(64),
    receipt_hash=sa.String(64),
    status=sa.String(16),
    created_at=sa.DateTime(timezone=True),
    expires_at=sa.DateTime(timezone=True),
    claimed_at=sa.DateTime(timezone=True),
    finished_at=sa.DateTime(timezone=True),
)


class PostgreSQLOIDCAttempts:
    def __init__(
        self,
        factory: SessionFactory,
        *,
        providers: Mapping[UUID, OIDCProviderConfig],
        cipher: PKCECipher,
        clock: Callable[[], datetime] | None = None,
        max_active_per_browser: int = 5,
    ):
        if (
            not callable(factory)
            or not isinstance(cipher, PKCECipher)
            or type(max_active_per_browser) is not int
            or not 1 <= max_active_per_browser <= 20
        ):
            raise ValueError("Trusted storage, cipher and bounded attempt cap required")
        copied = {}
        for org, provider in providers.items():
            valid_id(org)
            if not isinstance(provider, OIDCProviderConfig):
                raise ValueError("Immutable reviewed provider configuration required")
            copied[org] = provider
        self._factory, self._providers, self._cipher = factory, MappingProxyType(copied), cipher
        self._clock = clock or (lambda: datetime.now(UTC))
        self._cap = max_active_per_browser

    def _now(self) -> datetime:
        return aware(self._clock())

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[AsyncSession]:
        try:
            async with asyncio.timeout(2), self._factory() as session, session.begin():
                yield session
        except (SQLAlchemyError, TimeoutError):
            raise AuthenticationError("Login attempt unavailable") from None

    @staticmethod
    async def _organization(
        session: AsyncSession, org: UUID, *, active: bool = True, exclusive: bool = False
    ) -> bool:
        query = sa.select(Organization.id).where(Organization.id == org)
        if active:
            query = query.where(Organization.is_active.is_(True))
        return await session.scalar(query.with_for_update(read=not exclusive)) is not None

    def _provider(
        self, org: UUID, row: Mapping[Any, Any] | None = None
    ) -> OIDCProviderConfig | None:
        provider = self._providers.get(org)
        if provider is None or (
            row is not None
            and (
                row["provider_fingerprint"] != provider.fingerprint()
                or row["issuer"] != provider.issuer
                or row["client_id"] != provider.client_id
                or row["redirect_uri"] != provider.redirect_uri
            )
        ):
            return None
        return provider

    @staticmethod
    def _context(row: Mapping[Any, Any]) -> dict[str, str]:
        fields = (
            "id",
            "organization_id",
            "provider_fingerprint",
            "state_hash",
            "browser_hash",
            "nonce_hash",
            "pkce_challenge",
        )
        result = {key: str(row[key]) for key in fields}
        result.update({key: aware(row[key]).isoformat() for key in ("created_at", "expires_at")})
        return result

    def _live(self, row: Mapping[Any, Any]) -> datetime:
        now = self._now()
        if not row["created_at"] <= now < row["expires_at"]:
            raise AuthenticationError("Login attempt unavailable")
        return now

    async def start(self, organization_id: UUID, browser_binding: str) -> StartedOIDCAttempt:
        valid_id(organization_id)
        nonce_digest(browser_binding)
        if self._provider(organization_id) is None:
            raise AuthenticationError("Login provider unavailable")
        async with self._transaction() as session:
            return await self._start_locked(session, organization_id, browser_binding)

    async def _start_locked(
        self, session: AsyncSession, organization_id: UUID, browser_binding: str
    ) -> StartedOIDCAttempt:
        valid_id(organization_id)
        browser_hash = nonce_digest(browser_binding)
        provider = self._provider(organization_id)
        if provider is None:
            raise AuthenticationError("Login provider unavailable")
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        if not await self._organization(session, organization_id, exclusive=True):
            raise AuthenticationError("Login organization unavailable")
        now = self._now()
        count = await session.scalar(
            sa.select(sa.func.count())
            .select_from(attempts)
            .where(
                attempts.c.organization_id == organization_id,
                attempts.c.browser_hash == browser_hash,
                attempts.c.expires_at > now,
                attempts.c.status.in_(["pending", "exchanging"]),
            )
        )
        if count is None or count >= self._cap:
            raise AuthenticationError("Active login attempt limit reached")
        row: dict[str, Any] = {
            "id": uuid4(),
            "organization_id": organization_id,
            "issuer": provider.issuer,
            "client_id": provider.client_id,
            "redirect_uri": provider.redirect_uri,
            "provider_fingerprint": provider.fingerprint(),
            "state_hash": nonce_digest(state),
            "browser_hash": browser_hash,
            "nonce_hash": nonce_digest(nonce),
            "pkce_challenge": pkce_challenge(verifier),
            "created_at": now,
            "expires_at": now + timedelta(minutes=5),
            "status": "pending",
            "receipt_hash": None,
            "claimed_at": None,
            "finished_at": None,
        }
        row["pkce_ciphertext"], row["pkce_key_id"] = self._cipher.encrypt(
            verifier, self._context(row)
        )
        await session.execute(sa.insert(attempts).values(**row))
        self._live(row)
        return StartedOIDCAttempt(
            organization_id, provider, state, nonce, row["pkce_challenge"], row["expires_at"]
        )

    async def claim(
        self, organization_id: UUID, attempt_id: str, browser_binding: str
    ) -> ClaimedOIDCAttempt | None:
        valid_id(organization_id)
        state_hash, browser_hash = nonce_digest(attempt_id), nonce_digest(browser_binding)
        async with self._transaction() as session:
            if not await self._organization(session, organization_id):
                return None
            row = (
                (
                    await session.execute(
                        sa.select(attempts)
                        .where(
                            attempts.c.organization_id == organization_id,
                            attempts.c.state_hash == state_hash,
                            attempts.c.browser_hash == browser_hash,
                            attempts.c.status == "pending",
                        )
                        .with_for_update()
                    )
                )
                .mappings()
                .first()
            )
            if (
                row is None
                or self._provider(organization_id, row) is None
                or not row["created_at"] <= self._now() < row["expires_at"]
            ):
                return None
            provider = self._providers[organization_id]
            verifier = self._cipher.decrypt(
                row["pkce_ciphertext"], row["pkce_key_id"], self._context(row)
            )
            if not hmac.compare_digest(pkce_challenge(verifier), row["pkce_challenge"]):
                raise AuthenticationError("Login attempt unavailable")
            receipt, now = secrets.token_urlsafe(32), self._live(row)
            await session.execute(
                sa.update(attempts)
                .where(attempts.c.id == row["id"])
                .values(
                    status="exchanging",
                    claimed_at=now,
                    receipt_hash=nonce_digest(receipt),
                    pkce_ciphertext=None,
                    pkce_key_id=None,
                )
            )
            self._live(row)
        return ClaimedOIDCAttempt(
            organization_id, provider, attempt_id, receipt, verifier, row["expires_at"]
        )

    def nonce_consumer(self, organization_id: UUID, exchange_receipt: str) -> ExchangeNonceConsumer:
        valid_id(organization_id)
        return ExchangeNonceConsumer(self, organization_id, nonce_digest(exchange_receipt))

    async def _consume(
        self,
        org: UUID,
        receipt_hash: str,
        *,
        issuer: str,
        client_id: str,
        attempt_id: str,
        browser_binding: str,
    ) -> OIDCLoginAttempt | None:
        state_hash, browser_hash = nonce_digest(attempt_id), nonce_digest(browser_binding)
        async with self._transaction() as session:
            if not await self._organization(session, org):
                return None
            row = (
                (
                    await session.execute(
                        sa.select(attempts)
                        .where(
                            attempts.c.organization_id == org,
                            attempts.c.state_hash == state_hash,
                            attempts.c.browser_hash == browser_hash,
                            attempts.c.receipt_hash == receipt_hash,
                            attempts.c.issuer == issuer,
                            attempts.c.client_id == client_id,
                            attempts.c.status == "exchanging",
                        )
                        .with_for_update()
                    )
                )
                .mappings()
                .first()
            )
            if (
                row is None
                or self._provider(org, row) is None
                or not row["created_at"] <= self._now() < row["expires_at"]
            ):
                return None
            context = OIDCLoginAttempt(
                row["issuer"],
                row["client_id"],
                row["nonce_hash"],
                row["created_at"],
                row["expires_at"],
                org,
            )
            await session.execute(
                sa.update(attempts)
                .where(attempts.c.id == row["id"])
                .values(status="consumed", finished_at=self._live(row))
            )
            self._live(row)
        return context

    async def fail(
        self, organization_id: UUID, attempt_id: str, browser_binding: str, exchange_receipt: str
    ) -> bool:
        valid_id(organization_id)
        state_hash, browser_hash, receipt_hash = (
            nonce_digest(attempt_id),
            nonce_digest(browser_binding),
            nonce_digest(exchange_receipt),
        )
        async with self._transaction() as session:
            if not await self._organization(session, organization_id, active=False):
                return False
            row = (
                await session.execute(
                    sa.update(attempts)
                    .where(
                        attempts.c.organization_id == organization_id,
                        attempts.c.state_hash == state_hash,
                        attempts.c.browser_hash == browser_hash,
                        attempts.c.receipt_hash == receipt_hash,
                        attempts.c.status == "exchanging",
                    )
                    .values(
                        status="failed",
                        finished_at=sa.func.greatest(self._now(), attempts.c.claimed_at),
                    )
                    .returning(attempts.c.id)
                )
            ).first()
        return row is not None

    async def prune_expired(self, organization_id: UUID, *, limit: int = 100) -> int:
        valid_id(organization_id)
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Bounded cleanup limit required")
        async with self._transaction() as session:
            if not await self._organization(session, organization_id, active=False):
                return 0
            ids = (
                await session.scalars(
                    sa.select(attempts.c.id)
                    .where(
                        attempts.c.organization_id == organization_id,
                        attempts.c.expires_at <= self._now(),
                    )
                    .order_by(attempts.c.expires_at, attempts.c.id)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            if ids:
                await session.execute(
                    sa.delete(attempts).where(
                        attempts.c.organization_id == organization_id, attempts.c.id.in_(ids)
                    )
                )
        return len(ids)


class ExchangeNonceConsumer:
    """Server-internal receipt-scoped adapter; never accept a receipt from a client body."""

    def __init__(self, store: PostgreSQLOIDCAttempts, organization_id: UUID, receipt_hash: str):
        self._store, self._org, self._receipt_hash = store, organization_id, receipt_hash

    async def consume(
        self, *, issuer: str, client_id: str, attempt_id: str, browser_binding: str
    ) -> OIDCLoginAttempt | None:
        return await self._store._consume(
            self._org,
            self._receipt_hash,
            issuer=issuer,
            client_id=client_id,
            attempt_id=attempt_id,
            browser_binding=browser_binding,
        )
