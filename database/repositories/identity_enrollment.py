"""Staged initial enrollment only. No route, CLI, real verifier or runtime wiring.

Never invoke against primary identities before legacy authentication/session
cutover: old browser sign-in can also honor this shared identity mapping table.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthorizationError, ConflictError
from core.security.account_contracts import SessionFactory
from core.security.identity_enrollment import (
    EnrolledOrganizationIdentity,
    ReviewedIdentityEnrollment,
)
from core.security.membership_sessions import VerifiedOrganizationIdentity, valid_issuer
from core.security.organization_membership import OrganizationRole, valid_id
from core.security.organization_setup import VerifiedSetupOperator, aware
from database.models.governance import AuditLog
from database.models.identity import Organization, User
from database.models.organization_membership import OrganizationMembership
from database.repositories.account_registration import identities
from database.repositories.organization_setup import approval_users

ACTION = "organization.identity.enrolled"


class IdentityEnrollment:
    def __init__(
        self,
        factory: SessionFactory,
        *,
        trusted_issuers: Mapping[UUID, frozenset[str]],
        plans: Sequence[ReviewedIdentityEnrollment] = (),
        clock: Callable[[], datetime] | None = None,
    ):
        if not callable(factory) or any(
            not isinstance(p, ReviewedIdentityEnrollment) for p in plans
        ):
            raise ValueError("Trusted storage and reviewed enrollment plans required")
        if len({p.review_id for p in plans}) != len(plans) or len(
            {(p.organization_id, p.user_id) for p in plans}
        ) != len(plans):
            raise ValueError("Duplicate review or target account plans are ambiguous")
        issuers = {}
        for org, allowed in trusted_issuers.items():
            valid_id(org)
            if not isinstance(allowed, frozenset):
                raise ValueError("Immutable issuer sets required")
            for issuer in allowed:
                valid_issuer(issuer)
            issuers[org] = allowed
        self._factory = factory
        self._plans = MappingProxyType({p.review_id: p for p in plans})
        self._issuers = MappingProxyType(issuers)
        self._clock = clock or (lambda: datetime.now(UTC))

    def _authorize(
        self, actor: VerifiedSetupOperator, plan: ReviewedIdentityEnrollment
    ) -> datetime:
        now = aware(self._clock())
        if (
            not isinstance(actor, VerifiedSetupOperator)
            or actor.user_id != plan.operator_id
            or plan.issuer not in self._issuers.get(plan.organization_id, frozenset())
            or not plan.reviewed_at <= now < plan.expires_at
            or not timedelta(0) <= now - actor.mfa_verified_at < timedelta(minutes=5)
        ):
            raise AuthorizationError("Current enrollment review and verified operator MFA required")
        return now

    @staticmethod
    def _proof(
        plan: ReviewedIdentityEnrollment,
        proof: VerifiedOrganizationIdentity,
        role: OrganizationRole,
        now: datetime,
    ) -> None:
        if (
            not isinstance(proof, VerifiedOrganizationIdentity)
            or proof.issuer != plan.issuer
            or proof.subject != plan.subject
            or not timedelta(0) <= now - proof.authenticated_at < timedelta(minutes=5)
        ):
            raise AuthorizationError("Fresh exact verified provider subject required")
        if role in {OrganizationRole.OWNER, OrganizationRole.MANAGER} and (
            proof.mfa_verified_at is None
            or not timedelta(0) <= now - proof.mfa_verified_at < timedelta(minutes=5)
        ):
            raise AuthorizationError("Fresh verified privileged MFA required")

    @staticmethod
    def _audit(session: AsyncSession, plan: ReviewedIdentityEnrollment, identity_id: UUID) -> None:
        session.add(
            AuditLog(
                organization_id=plan.organization_id,
                actor=str(plan.operator_id),
                action=ACTION,
                resource_type="identity_enrollment",
                resource_id=str(plan.review_id),
                outcome="success",
                details={
                    "fingerprint": plan.fingerprint(),
                    "identity_id": str(identity_id),
                    "user_id": str(plan.user_id),
                    "membership_version": plan.membership_version,
                },
            )
        )

    async def enroll(
        self, actor: VerifiedSetupOperator, review_id: UUID, proof: VerifiedOrganizationIdentity
    ) -> EnrolledOrganizationIdentity:
        valid_id(review_id)
        plan = self._plans.get(review_id)
        if plan is None:
            raise AuthorizationError("Reviewed enrollment unavailable")
        self._proof(plan, proof, OrganizationRole.AGENT, self._authorize(actor, plan))
        try:
            async with self._factory() as session, session.begin():
                operator_org = await session.scalar(
                    sa.select(User.organization_id).where(User.id == actor.user_id)
                )
                if operator_org is None or operator_org == plan.organization_id:
                    raise AuthorizationError("Separate active platform account required")
                orgs = (
                    await session.scalars(
                        sa.select(Organization)
                        .where(Organization.id.in_([operator_org, plan.organization_id]))
                        .order_by(Organization.id)
                        .with_for_update()
                    )
                ).all()
                if len(orgs) != 2 or not all(o.is_active for o in orgs):
                    raise AuthorizationError("Active platform and target organizations required")
                locked = (
                    await session.scalars(
                        sa.select(User)
                        .where(
                            sa.or_(
                                sa.and_(
                                    User.id == actor.user_id, User.organization_id == operator_org
                                ),
                                sa.and_(
                                    User.id == plan.user_id,
                                    User.organization_id == plan.organization_id,
                                ),
                            )
                        )
                        .order_by(User.id)
                        .with_for_update()
                    )
                ).all()
                if len(locked) != 2 or not all(u.is_active for u in locked):
                    raise AuthorizationError("Exact active operator and target accounts required")
                statuses = (
                    await session.scalars(
                        sa.select(approval_users.c.approval_status).where(
                            approval_users.c.id.in_([u.id for u in locked])
                        )
                    )
                ).all()
                if len(statuses) != 2 or any(status != "approved" for status in statuses):
                    raise AuthorizationError("Approved operator and target accounts required")
                member = await session.scalar(
                    sa.select(OrganizationMembership)
                    .where(
                        OrganizationMembership.organization_id == plan.organization_id,
                        OrganizationMembership.user_id == plan.user_id,
                    )
                    .with_for_update()
                )
                if member is None or member.status != "active":
                    raise AuthorizationError("Active reviewed target membership required")
                if member.version != plan.membership_version:
                    raise ConflictError("Membership changed; enrollment needs a new review")
                role = OrganizationRole(member.role)
                receipts = (
                    await session.scalars(
                        sa.select(AuditLog).where(
                            AuditLog.organization_id == plan.organization_id,
                            AuditLog.action == ACTION,
                            sa.or_(
                                AuditLog.details["user_id"].as_string() == str(plan.user_id),
                                AuditLog.resource_id == str(plan.review_id),
                            ),
                        )
                    )
                ).all()
                links = (
                    (
                        await session.execute(
                            sa.select(identities)
                            .where(
                                identities.c.organization_id == plan.organization_id,
                                sa.or_(
                                    identities.c.user_id == plan.user_id,
                                    sa.and_(
                                        identities.c.issuer == plan.issuer,
                                        identities.c.subject == plan.subject,
                                    ),
                                ),
                            )
                            .with_for_update()
                        )
                    )
                    .mappings()
                    .all()
                )
                self._proof(plan, proof, role, self._authorize(actor, plan))
                if receipts:
                    receipt = receipts[0]
                    if (
                        len(receipts) != 1
                        or receipt.resource_id != str(plan.review_id)
                        or receipt.details.get("fingerprint") != plan.fingerprint()
                        or len(links) != 1
                        or links[0]["user_id"] != plan.user_id
                        or links[0]["issuer"] != plan.issuer
                        or links[0]["subject"] != plan.subject
                        or str(links[0]["id"]) != receipt.details.get("identity_id")
                    ):
                        raise ConflictError("Enrollment history changed; use reviewed recovery")
                    result = EnrolledOrganizationIdentity(
                        links[0]["id"], plan.organization_id, plan.user_id, member.version
                    )
                else:
                    if links:
                        raise ConflictError("Existing identity requires explicit reconciliation")
                    identity_id = uuid4()
                    await session.execute(
                        sa.insert(identities).values(
                            id=identity_id,
                            organization_id=plan.organization_id,
                            user_id=plan.user_id,
                            issuer=plan.issuer,
                            subject=plan.subject,
                        )
                    )
                    # The insert may have waited; expire the whole transaction,
                    # including the new binding, before recording enrollment.
                    self._proof(plan, proof, role, self._authorize(actor, plan))
                    self._audit(session, plan, identity_id)
                    result = EnrolledOrganizationIdentity(
                        identity_id, plan.organization_id, plan.user_id, member.version
                    )
            return result
        except IntegrityError:
            raise ConflictError("Identity enrollment conflicts with existing records") from None
