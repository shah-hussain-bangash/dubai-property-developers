"""Local reviewed replacement transactions. No public issuance, recovery or MFA adapter."""

import asyncio
import secrets
from collections.abc import Mapping, Sequence
from datetime import datetime
from types import MappingProxyType
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthenticationError
from core.security.operator_session_recovery import (
    OperatorReplacementMode,
    ReviewedOperatorReplacement,
)
from core.security.operator_session_review import IssuedOperatorSession, ReviewedOperatorAccess
from core.security.organization_setup import VerifiedSetupOperator
from database.models.governance import AuditLog
from database.repositories.account_registration import table, users
from database.repositories.operator_sessions import ReviewedOperatorSessions, sessions

receipts = table(
    "operator_session_replacements",
    review_id=sa.Uuid(),
    organization_id=sa.Uuid(),
    predecessor_id=sa.Uuid(),
    successor_id=sa.Uuid(),
    review_fingerprint=sa.String(64),
    mode=sa.String(16),
    completed_at=sa.DateTime(timezone=True),
)


class ReviewedOperatorRecovery:
    def __init__(
        self, store: ReviewedOperatorSessions, *, reviews: Sequence[ReviewedOperatorReplacement]
    ):
        if (
            not isinstance(store, ReviewedOperatorSessions)
            or not 1 <= len(reviews) <= 25
            or any(not isinstance(review, ReviewedOperatorReplacement) for review in reviews)
        ):
            raise ValueError("Bounded local durable store and replacement reviews required")
        if len({r.review_id for r in reviews}) != len(reviews) or len(
            {r.predecessor_id for r in reviews}
        ) != len(reviews):
            raise ValueError("Ambiguous replacement reviews")
        for review in reviews:
            access = store.review(review.access_review_id)
            if (
                review.reviewer_id == access.operator_id
                or review.review_id == access.review_id
                or review.reviewed_at < access.reviewed_at
                or review.expires_at > access.expires_at
            ):
                raise ValueError("Separate reviewer and bounded canonical access review required")
        self._store = store
        self._reviews = MappingProxyType({review.review_id: review for review in reviews})

    def _authorize(
        self, review: ReviewedOperatorReplacement, actor: VerifiedSetupOperator
    ) -> tuple[ReviewedOperatorAccess, datetime]:
        access = self._store.review(review.access_review_id)
        now = self._store._authorize(access, actor)
        if not review.reviewed_at <= actor.mfa_verified_at <= now < review.expires_at:
            raise AuthenticationError("Reviewed operator replacement unavailable")
        return access, now

    @staticmethod
    def _audit(
        session: AsyncSession,
        review: ReviewedOperatorReplacement,
        old: Mapping[str, Any],
        new: Mapping[str, Any],
    ) -> None:
        session.add(
            AuditLog(
                organization_id=new["organization_id"],
                actor=str(new["operator_id"]),
                action="operator_session."
                + (
                    "reauthenticated"
                    if review.mode == OperatorReplacementMode.REAUTHENTICATE
                    else "recovered"
                ),
                resource_type="operator_replacement_review",
                resource_id=str(review.review_id),
                outcome="success",
                details={
                    "review_fingerprint": review.fingerprint(),
                    "reviewer_id": str(review.reviewer_id),
                    "predecessor_id": str(old["id"]),
                    "successor_id": str(new["id"]),
                },
            )
        )

    async def replace(
        self, actor: VerifiedSetupOperator, review_id: UUID, *, prior_token: str | None = None
    ) -> IssuedOperatorSession:
        review = self._reviews.get(review_id)
        if review is None:
            raise AuthenticationError("Reviewed operator replacement unavailable")
        access, _ = self._authorize(review, actor)
        prior_digest = None
        if review.mode == OperatorReplacementMode.REAUTHENTICATE:
            prior_digest = self._store._digest(prior_token) if prior_token is not None else None
            if prior_digest is None:
                raise AuthenticationError("Reviewed operator replacement unavailable")
        elif prior_token is not None:
            raise AuthenticationError("Reviewed operator replacement unavailable")
        token = secrets.token_urlsafe(32)
        try:
            async with asyncio.timeout(3), self._store._factory() as session, session.begin():
                await self._store._authority(session, access)
                reviewer = await session.scalar(
                    sa.select(users.c.id)
                    .where(
                        users.c.id == review.reviewer_id,
                        users.c.organization_id == access.platform_organization_id,
                        users.c.is_active.is_(True),
                        users.c.approval_status == "approved",
                    )
                    .with_for_update()
                )
                if reviewer is None:
                    raise AuthenticationError("Reviewed operator replacement unavailable")
                old = (
                    (
                        await session.execute(
                            sa.select(sessions)
                            .where(
                                sessions.c.organization_id == access.organization_id,
                                sessions.c.id == review.predecessor_id,
                            )
                            .with_for_update()
                        )
                    )
                    .mappings()
                    .first()
                )
                access, now = self._authorize(review, actor)
                if (
                    old is None
                    or self._store._plan(dict(old)) != access
                    or now < old["issued_at"]
                    or actor.mfa_verified_at <= old["mfa_verified_at"]
                ):
                    raise AuthenticationError("Reviewed operator replacement unavailable")
                active = old["revoked_at"] is None and now < old["expires_at"]
                if review.mode == OperatorReplacementMode.REAUTHENTICATE:
                    if (
                        not active
                        or prior_digest is None
                        or not isinstance(old["token_digest"], str)
                        or not secrets.compare_digest(prior_digest, old["token_digest"])
                    ):
                        raise AuthenticationError("Reviewed operator replacement unavailable")
                elif active:
                    raise AuthenticationError("Reviewed operator replacement unavailable")
                used = await session.scalar(
                    sa.select(receipts.c.review_id).where(
                        sa.or_(
                            receipts.c.review_id == review.review_id,
                            receipts.c.predecessor_id == old["id"],
                        )
                    )
                )
                if used is not None:
                    raise AuthenticationError("Reviewed operator replacement unavailable")
                new = self._store._new_row(access, actor, token, now)
                await session.execute(sessions.insert().values(**new))
                if old["revoked_at"] is None:
                    await session.execute(
                        sessions.update().where(sessions.c.id == old["id"]).values(revoked_at=now)
                    )
                    self._store._audit(session, dict(old), "operator_session.revoked")
                self._store._audit(session, new, "operator_session.issued")
                await session.execute(
                    receipts.insert().values(
                        review_id=review.review_id,
                        organization_id=access.organization_id,
                        predecessor_id=old["id"],
                        successor_id=new["id"],
                        review_fingerprint=review.fingerprint(),
                        mode=review.mode.value,
                        completed_at=now,
                    )
                )
                self._audit(session, review, dict(old), new)
                await session.flush()
                self._authorize(review, actor)
            return IssuedOperatorSession(
                new["id"], access.organization_id, new["expires_at"], token
            )
        except (SQLAlchemyError, TimeoutError):
            raise AuthenticationError("Reviewed operator replacement unavailable") from None
