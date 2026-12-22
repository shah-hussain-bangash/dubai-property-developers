"""Controlled atomic rehearsal, never registered as an HTTP/public recipient flow.

Existing approved accounts and immutable operator reviews only. Legacy shared
identity cutover must precede real activation. No account creation or email link.
"""

import asyncio
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from types import MappingProxyType
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthorizationError, ConflictError
from core.security.account_contracts import SessionFactory
from core.security.invitation_redemption import (
    RedeemedInvitationIdentity,
    ReviewedInvitationRedemption,
)
from core.security.membership_sessions import VerifiedInvitationIdentity
from core.security.organization_membership import (
    OrganizationRole,
    VerifiedInvitationRecipient,
    invitation_digest,
    valid_id,
)
from core.security.organization_setup import VerifiedSetupOperator
from database.models.governance import AuditLog
from database.models.organization_membership import OrganizationInvitation
from database.repositories.account_sessions import users
from database.repositories.identity_enrollment import IdentityEnrollment
from database.repositories.organization_memberships import OrganizationMembershipStore

ACTION = "invitation.initial_identity_redeemed"


class ControlledInvitationRedemption:
    def __init__(
        self,
        factory: SessionFactory,
        *,
        plans: Sequence[ReviewedInvitationRedemption],
        trusted_issuers: Mapping[UUID, frozenset[str]],
        clock: Callable[[], datetime] | None = None,
    ):
        if (
            not callable(factory)
            or not plans
            or any(not isinstance(p, ReviewedInvitationRedemption) for p in plans)
        ):
            raise ValueError("Explicit reviewed invitation plans and storage required")
        if len({p.invitation_id for p in plans}) != len(plans):
            raise ValueError("Duplicate invitation reviews are ambiguous")
        self._factory = factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._enrollment = IdentityEnrollment(
            factory,
            plans=[p.enrollment for p in plans],
            trusted_issuers=trusted_issuers,
            clock=self._clock,
        )
        self._membership = OrganizationMembershipStore(factory, clock=self._clock)
        self._plans = MappingProxyType({p.enrollment.review_id: p for p in plans})

    def review(self, organization_id: UUID, review_id: UUID) -> ReviewedInvitationRedemption:
        valid_id(organization_id)
        valid_id(review_id)
        plan = self._plans.get(review_id)
        if plan is None or plan.enrollment.organization_id != organization_id:
            raise AuthorizationError("Reviewed invitation unavailable")
        return plan

    def authorize_operator(
        self, plan: ReviewedInvitationRedemption, operator: VerifiedSetupOperator
    ) -> None:
        self._enrollment._authorize(operator, plan.enrollment)

    async def authorize_inspection(
        self,
        session: AsyncSession,
        organization_id: UUID,
        review_id: UUID,
        operator: VerifiedSetupOperator,
    ) -> ReviewedInvitationRedemption:
        """Same reviewed/fresh operator and current account locks; grants no access."""
        plan = self.review(organization_id, review_id)
        self.authorize_operator(plan, operator)
        await self._enrollment._lock_accounts(session, operator, plan.enrollment)
        self.authorize_operator(plan, operator)
        return plan

    def _proof(
        self,
        plan: ReviewedInvitationRedemption,
        proof: VerifiedInvitationIdentity,
        operator: VerifiedSetupOperator,
    ) -> None:
        if (
            not isinstance(proof, VerifiedInvitationIdentity)
            or proof.organization_id != plan.enrollment.organization_id
            or proof.client_id != plan.client_id
        ):
            raise AuthorizationError("Verified signed recipient identity required")
        now = self._enrollment._authorize(operator, plan.enrollment)
        if not proof.identity.authenticated_at <= now < proof.expires_at:
            raise AuthorizationError("Recipient proof expired or future")
        self._enrollment._proof(plan.enrollment, proof.identity, OrganizationRole.AGENT, now)

    @staticmethod
    async def _require_inviter(session: AsyncSession, organization_id: UUID, user_id: UUID) -> None:
        approved = await session.scalar(
            sa.select(users.c.id)
            .where(
                users.c.id == user_id,
                users.c.organization_id == organization_id,
                users.c.approval_status == "approved",
            )
            .with_for_update()
        )
        if approved is None:
            raise AuthorizationError("Approved invitation issuer required")

    @staticmethod
    def _audit(
        session: AsyncSession, plan: ReviewedInvitationRedemption, identity_id: UUID
    ) -> None:
        session.add(
            AuditLog(
                organization_id=plan.enrollment.organization_id,
                actor=str(plan.enrollment.operator_id),
                action=ACTION,
                resource_type="invitation_redemption_review",
                resource_id=str(plan.enrollment.review_id),
                outcome="success",
                details={
                    "fingerprint": plan.fingerprint(),
                    "invitation_id": str(plan.invitation_id),
                    "identity_id": str(identity_id),
                    "user_id": str(plan.enrollment.user_id),
                },
            )
        )

    async def redeem(
        self,
        operator: VerifiedSetupOperator,
        review_id: UUID,
        proof: VerifiedInvitationIdentity,
        token: str,
    ) -> RedeemedInvitationIdentity:
        valid_id(review_id)
        plan = self._plans.get(review_id)
        if plan is None:
            raise AuthorizationError("Reviewed invitation redemption unavailable")
        self._proof(plan, proof, operator)
        hashed = invitation_digest(token)
        recipient = VerifiedInvitationRecipient(
            plan.enrollment.organization_id, plan.enrollment.user_id, proof.email, True
        )
        try:
            async with asyncio.timeout(3), self._factory() as session, session.begin():
                # Reuse enrollment's ordered platform/target organization and account locks.
                await self._enrollment._lock_accounts(session, operator, plan.enrollment)
                row = await session.scalar(
                    sa.select(OrganizationInvitation)
                    .where(
                        OrganizationInvitation.organization_id == plan.enrollment.organization_id,
                        OrganizationInvitation.id == plan.invitation_id,
                        OrganizationInvitation.token_digest == hashed,
                    )
                    .with_for_update()
                )
                if row is None or row.role not in {"agent", "auditor"}:
                    raise AuthorizationError("Reviewed nonprivileged invitation required")
                await self._require_inviter(
                    session, plan.enrollment.organization_id, row.created_by
                )
                self._proof(plan, proof, operator)
                member = await self._membership._redeem_locked(session, recipient, token)
                await session.flush()
                enrolled = await self._enrollment._enroll_locked(
                    session, operator, plan.enrollment, proof.identity
                )
                self._audit(session, plan, enrolled.identity_id)
                await session.flush()
                self._proof(plan, proof, operator)
                result = RedeemedInvitationIdentity(member, enrolled.identity_id, review_id)
            return result
        except IntegrityError:
            raise ConflictError("Reviewed invitation conflicts with existing access") from None
