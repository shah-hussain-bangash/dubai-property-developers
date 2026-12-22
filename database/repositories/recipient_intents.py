"""Durable recipient-purpose receipts; no provider code or invitation token at rest."""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthenticationError
from core.security.account_contracts import SessionFactory
from core.security.invitation_redemption import ReviewedInvitationRedemption
from core.security.oidc_attempts import OIDCProviderConfig, PKCECipher, StartedOIDCAttempt
from core.security.oidc_verification import nonce_digest
from core.security.organization_membership import invitation_digest, valid_id
from core.security.organization_setup import aware
from database.models.organization_membership import OrganizationInvitation
from database.repositories.account_sessions import table
from database.repositories.oidc_attempts import PostgreSQLOIDCAttempts

PURPOSE = "invitation-redemption-v1"
intents = table(
    "recipient_intents",
    id=sa.Uuid(),
    organization_id=sa.Uuid(),
    purpose=sa.String(32),
    state_hash=sa.String(64),
    browser_hash=sa.String(64),
    provider_fingerprint=sa.String(64),
    review_id=sa.Uuid(),
    review_fingerprint=sa.String(64),
    invitation_id=sa.Uuid(),
    invitation_hash=sa.String(64),
    status=sa.String(16),
    code_hash=sa.String(64),
    created_at=sa.DateTime(timezone=True),
    expires_at=sa.DateTime(timezone=True),
    finished_at=sa.DateTime(timezone=True),
)


class PostgreSQLRecipientIntents:
    def __init__(
        self,
        factory: SessionFactory,
        *,
        providers: Mapping[UUID, OIDCProviderConfig],
        cipher: PKCECipher,
        clock: Callable[[], datetime] | None = None,
    ):
        self._clock = clock or (lambda: datetime.now(UTC))
        self.attempts = PostgreSQLOIDCAttempts(
            factory, providers=providers, cipher=cipher, clock=self._clock
        )
        self.providers = MappingProxyType(dict(providers))

    @staticmethod
    def context(row: Mapping[str, Any]) -> dict[str, str]:
        fields = (
            "id",
            "organization_id",
            "purpose",
            "state_hash",
            "browser_hash",
            "provider_fingerprint",
            "review_id",
            "review_fingerprint",
            "invitation_id",
            "invitation_hash",
        )
        result = {key: str(row[key]) for key in fields}
        result.update({key: aware(row[key]).isoformat() for key in ("created_at", "expires_at")})
        return result

    def _live(self, row: Mapping[str, Any]) -> None:
        provider = self.providers.get(row["organization_id"])
        if (
            row["purpose"] != PURPOSE
            or provider is None
            or row["provider_fingerprint"] != provider.fingerprint()
            or not row["created_at"] <= aware(self._clock()) < row["expires_at"]
        ):
            raise AuthenticationError("Recipient intent unavailable")

    async def begin(
        self, organization_id: UUID, browser: str, plan: ReviewedInvitationRedemption, token: str
    ) -> StartedOIDCAttempt:
        valid_id(organization_id)
        provider = self.providers.get(organization_id)
        if (
            plan.enrollment.organization_id != organization_id
            or provider is None
            or provider.client_id != plan.client_id
        ):
            raise AuthenticationError("Recipient provider/review unavailable")
        async with self.attempts._transaction() as session:
            started = await self.attempts._start_locked(session, organization_id, browser)
            invitation = await session.scalar(
                sa.select(OrganizationInvitation)
                .where(
                    OrganizationInvitation.organization_id == organization_id,
                    OrganizationInvitation.id == plan.invitation_id,
                    OrganizationInvitation.token_digest == invitation_digest(token),
                    OrganizationInvitation.status == "pending",
                )
                .with_for_update()
            )
            now = aware(self._clock())
            if (
                invitation is None
                or invitation.role not in {"agent", "auditor"}
                or not plan.enrollment.reviewed_at
                <= now
                < min(invitation.expires_at, plan.enrollment.expires_at)
            ):
                raise AuthenticationError("Recipient invitation unavailable")
            row = dict(
                id=uuid4(),
                organization_id=organization_id,
                purpose=PURPOSE,
                state_hash=nonce_digest(started.state),
                browser_hash=nonce_digest(browser),
                provider_fingerprint=provider.fingerprint(),
                review_id=plan.enrollment.review_id,
                review_fingerprint=plan.fingerprint(),
                invitation_id=plan.invitation_id,
                invitation_hash=invitation_digest(token),
                status="pending",
                code_hash=None,
                created_at=now,
                expires_at=min(
                    started.expires_at, invitation.expires_at, plan.enrollment.expires_at
                ),
                finished_at=None,
            )
            self._live(row)
            await session.execute(sa.insert(intents).values(**row))
        return started

    async def _row(
        self, session: AsyncSession, org: UUID, state: str, browser: str
    ) -> dict[str, Any]:
        valid_id(org)
        if not await self.attempts._organization(session, org, exclusive=True):
            raise AuthenticationError("Recipient intent unavailable")
        row = (
            (
                await session.execute(
                    sa.select(intents)
                    .where(
                        intents.c.organization_id == org,
                        intents.c.state_hash == nonce_digest(state),
                        intents.c.browser_hash == nonce_digest(browser),
                    )
                    .with_for_update()
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise AuthenticationError("Recipient intent unavailable")
        result = dict(row)
        self._live(result)
        return result

    async def get(self, org: UUID, state: str, browser: str) -> dict[str, Any]:
        async with self.attempts._transaction() as session:
            return await self._row(session, org, state, browser)

    async def callback(self, org: UUID, state: str, browser: str, code_hash: str) -> dict[str, Any]:
        async with self.attempts._transaction() as session:
            row = await self._row(session, org, state, browser)
            if row["status"] == "ready" and row["code_hash"] == code_hash:
                return row  # Same response can recover a lost cookie before acceptance.
            if row["status"] != "pending":
                raise AuthenticationError("Recipient callback unavailable")
            await session.execute(
                sa.update(intents)
                .where(intents.c.id == row["id"])
                .values(status="ready", code_hash=code_hash)
            )
            row.update(status="ready", code_hash=code_hash)
            self._live(row)
            return row

    async def claim(
        self, org: UUID, state: str, browser: str, expected_code_hash: str
    ) -> dict[str, Any]:
        async with self.attempts._transaction() as session:
            row = await self._row(session, org, state, browser)
            if row["status"] != "ready" or row["code_hash"] != expected_code_hash:
                raise AuthenticationError("Recipient acceptance unavailable")
            await session.execute(
                sa.update(intents)
                .where(intents.c.id == row["id"])
                .values(status="accepting", code_hash=None)
            )
            self._live(row)
            return row

    async def finish(self, org: UUID, state: str, browser: str, *, accepted: bool) -> None:
        async with self.attempts._transaction() as session:
            if not await self.attempts._organization(session, org, exclusive=True):
                raise AuthenticationError("Recipient outcome unavailable")
            now = aware(self._clock())
            condition = [
                intents.c.organization_id == org,
                intents.c.state_hash == nonce_digest(state),
                intents.c.browser_hash == nonce_digest(browser),
                intents.c.status == "accepting",
            ]
            if accepted:
                condition.append(intents.c.expires_at > now)
            row = (
                await session.execute(
                    sa.update(intents)
                    .where(*condition)
                    .values(
                        status="accepted" if accepted else "failed",
                        finished_at=sa.func.greatest(now, intents.c.created_at),
                    )
                    .returning(intents.c.id)
                )
            ).first()
            if row is None:
                raise AuthenticationError("Recipient outcome unavailable")
