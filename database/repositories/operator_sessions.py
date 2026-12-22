"""Reviewed local PostgreSQL operator sessions. No routes, provider or startup registration."""

import asyncio
import secrets
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthenticationError
from core.security.account_contracts import SessionFactory
from core.security.oidc_verification import nonce_digest
from core.security.operator_session_review import IssuedOperatorSession, ReviewedOperatorAccess
from core.security.organization_setup import VerifiedSetupOperator, aware
from database.models.governance import AuditLog
from database.models.identity import Organization
from database.repositories.account_registration import table, users

PURPOSE = "operator-inspection-v1"
sessions = table(
    "operator_sessions",
    id=sa.Uuid(),
    organization_id=sa.Uuid(),
    platform_organization_id=sa.Uuid(),
    operator_id=sa.Uuid(),
    review_id=sa.Uuid(),
    review_fingerprint=sa.String(64),
    purpose=sa.String(40),
    token_digest=sa.String(64),
    mfa_verified_at=sa.DateTime(timezone=True),
    issued_at=sa.DateTime(timezone=True),
    expires_at=sa.DateTime(timezone=True),
    revoked_at=sa.DateTime(timezone=True),
)


class ReviewedOperatorSessions:
    def __init__(
        self,
        factory: SessionFactory,
        *,
        environment: str,
        plans: Sequence[ReviewedOperatorAccess],
        clock: Callable[[], datetime] | None = None,
        lifetime: timedelta = timedelta(minutes=5),
    ):
        if (
            environment not in {"development", "test"}
            or not callable(factory)
            or not 1 <= len(plans) <= 25
            or any(not isinstance(p, ReviewedOperatorAccess) for p in plans)
            or not isinstance(lifetime, timedelta)
            or not timedelta(0) < lifetime <= timedelta(minutes=5)
            or (clock is not None and not callable(clock))
        ):
            raise ValueError("Explicit bounded local reviewed session configuration required")
        if len({p.review_id for p in plans}) != len(plans) or len(
            {(p.organization_id, p.operator_id) for p in plans}
        ) != len(plans):
            raise ValueError("Ambiguous reviewed operator access")
        self._plans = MappingProxyType({p.review_id: p for p in plans})
        self._factory = factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._lifetime = lifetime

    def review(self, review_id: UUID) -> ReviewedOperatorAccess:
        plan = self._plans.get(review_id)
        if plan is None:
            raise AuthenticationError("Reviewed operator session unavailable")
        return plan

    def _authorize(self, plan: ReviewedOperatorAccess, actor: VerifiedSetupOperator) -> datetime:
        now = aware(self._clock())
        if (
            not isinstance(actor, VerifiedSetupOperator)
            or actor.user_id != plan.operator_id
            or not plan.reviewed_at <= now < plan.expires_at
            or not actor.mfa_verified_at <= now < actor.mfa_verified_at + timedelta(minutes=5)
        ):
            raise AuthenticationError("Reviewed operator session unavailable")
        return now

    def _plan(self, row: Mapping[str, Any]) -> ReviewedOperatorAccess:
        plan = self._plans.get(row["review_id"])
        if (
            plan is None
            or row["review_fingerprint"] != plan.fingerprint()
            or row["organization_id"] != plan.organization_id
            or row["operator_id"] != plan.operator_id
            or row["platform_organization_id"] != plan.platform_organization_id
            or row["purpose"] != PURPOSE
        ):
            raise AuthenticationError("Reviewed operator session unavailable")
        return plan

    async def _authority(self, session: AsyncSession, plan: ReviewedOperatorAccess) -> None:
        orgs = (
            await session.scalars(
                sa.select(Organization)
                .where(Organization.id.in_([plan.platform_organization_id, plan.organization_id]))
                .order_by(Organization.id)
                .with_for_update()
            )
        ).all()
        if len(orgs) != 2 or not all(org.is_active for org in orgs):
            raise AuthenticationError("Reviewed operator session unavailable")
        operator = await session.scalar(
            sa.select(users.c.id)
            .where(
                users.c.id == plan.operator_id,
                users.c.organization_id == plan.platform_organization_id,
                users.c.is_active.is_(True),
                users.c.approval_status == "approved",
            )
            .with_for_update()
        )
        if operator is None:
            raise AuthenticationError("Reviewed operator session unavailable")

    @staticmethod
    def _audit(session: AsyncSession, row: Mapping[str, Any], action: str) -> None:
        session.add(
            AuditLog(
                organization_id=row["organization_id"],
                actor=str(row["operator_id"]),
                action=action,
                resource_type="operator_session",
                resource_id=str(row["id"]),
                outcome="success",
                details={
                    "review_id": str(row["review_id"]),
                    "review_fingerprint": row["review_fingerprint"],
                },
            )
        )

    def _new_row(
        self, plan: ReviewedOperatorAccess, actor: VerifiedSetupOperator, token: str, now: datetime
    ) -> dict[str, Any]:
        return dict(
            id=uuid4(),
            organization_id=plan.organization_id,
            platform_organization_id=plan.platform_organization_id,
            operator_id=actor.user_id,
            review_id=plan.review_id,
            review_fingerprint=plan.fingerprint(),
            purpose=PURPOSE,
            token_digest=nonce_digest(token),
            mfa_verified_at=actor.mfa_verified_at,
            issued_at=now,
            expires_at=min(
                now + self._lifetime,
                actor.mfa_verified_at + timedelta(minutes=5),
                plan.expires_at,
            ),
            revoked_at=None,
        )

    async def issue(self, actor: VerifiedSetupOperator, review_id: UUID) -> IssuedOperatorSession:
        plan = self._plans.get(review_id)
        if plan is None:
            raise AuthenticationError("Reviewed operator session unavailable")
        self._authorize(plan, actor)
        token = secrets.token_urlsafe(32)
        try:
            async with asyncio.timeout(3), self._factory() as session, session.begin():
                await self._authority(session, plan)
                now = self._authorize(plan, actor)
                row = self._new_row(plan, actor, token, now)
                await session.execute(sessions.insert().values(**row))
                self._audit(session, dict(row), "operator_session.issued")
                await session.flush()
                self._authorize(plan, actor)
            return IssuedOperatorSession(row["id"], plan.organization_id, row["expires_at"], token)
        except (SQLAlchemyError, TimeoutError):
            raise AuthenticationError("Reviewed operator session unavailable") from None

    @staticmethod
    def _digest(token: str) -> str:
        try:
            return nonce_digest(token)
        except ValueError:
            raise AuthenticationError("Reviewed operator session unavailable") from None

    async def verify(self, token: str, *, organization_id: UUID) -> VerifiedSetupOperator:
        digest = self._digest(token)
        try:
            async with asyncio.timeout(3), self._factory() as session, session.begin():
                query = sa.select(sessions).where(
                    sessions.c.organization_id == organization_id, sessions.c.token_digest == digest
                )
                row = (await session.execute(query)).mappings().first()
                if row is None:
                    raise AuthenticationError("Reviewed operator session unavailable")
                plan = self._plan(dict(row))
                await self._authority(session, plan)
                row = (await session.execute(query.with_for_update(read=True))).mappings().one()
                actor = VerifiedSetupOperator(row["operator_id"], row["mfa_verified_at"])
                now = self._authorize(self._plan(dict(row)), actor)
                if row["revoked_at"] is not None or not row["issued_at"] <= now < row["expires_at"]:
                    raise AuthenticationError("Reviewed operator session unavailable")
            return actor
        except (SQLAlchemyError, TimeoutError):
            raise AuthenticationError("Reviewed operator session unavailable") from None

    async def revoke(
        self, token: str, *, organization_id: UUID, operator: VerifiedSetupOperator
    ) -> None:
        digest = self._digest(token)
        try:
            async with asyncio.timeout(3), self._factory() as session, session.begin():
                query = sa.select(sessions).where(
                    sessions.c.organization_id == organization_id, sessions.c.token_digest == digest
                )
                row = (await session.execute(query)).mappings().first()
                if row is None:
                    return
                plan = self._plan(dict(row))
                self._authorize(plan, operator)
                await self._authority(session, plan)
                row = (await session.execute(query.with_for_update())).mappings().one()
                now = self._authorize(self._plan(dict(row)), operator)
                if row["revoked_at"] is not None:
                    return
                if now < row["issued_at"]:
                    raise AuthenticationError("Reviewed operator session unavailable")
                await session.execute(
                    sessions.update().where(sessions.c.id == row["id"]).values(revoked_at=now)
                )
                self._audit(session, dict(row), "operator_session.revoked")
                await session.flush()
                self._authorize(plan, operator)
        except (SQLAlchemyError, TimeoutError):
            raise AuthenticationError("Reviewed operator session unavailable") from None
