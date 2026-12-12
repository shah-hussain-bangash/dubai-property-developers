"""Staged platform setup ceremony. No router, runtime registration or CLI.

Uses the existing approval schema and 0011 memberships without a new migration.
Only a separately reviewed, server-held plan can select the first owner.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, String, column, func, literal, select, table, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthorizationError, ConflictError
from core.security.account_contracts import SessionFactory
from core.security.organization_membership import MembershipSnapshot, valid_id
from core.security.organization_setup import (
    ReviewedOrganizationSetup,
    SetupMode,
    VerifiedSetupOperator,
    aware,
)
from database.models.governance import AuditLog
from database.models.identity import Organization, User
from database.models.organization_membership import OrganizationInvitation, OrganizationMembership
from database.repositories.organization_memberships import snapshot

# Approval columns already exist in 0009 but are deliberately absent from the
# legacy User ORM. Do not infer approval from is_active or legacy UserRole.
approval_users = table(
    "users",
    column("id", User.__table__.c.id.type),
    column("approval_status", String(16)),
    column("approval_decided_by", User.__table__.c.id.type),
    column("approval_decided_at", User.__table__.c.last_login_at.type),
)


class OrganizationSetupStore:
    def __init__(
        self,
        factory: SessionFactory,
        *,
        plans: Sequence[ReviewedOrganizationSetup] = (),
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not callable(factory) or any(
            not isinstance(p, ReviewedOrganizationSetup) for p in plans
        ):
            raise ValueError("Trusted session factory and reviewed plans required")
        if len({p.review_id for p in plans}) != len(plans) or len(
            {p.organization_id for p in plans}
        ) != len(plans):
            raise ValueError("Duplicate review or organization plans are ambiguous")
        self._factory = factory
        self._plans = MappingProxyType({p.review_id: p for p in plans})
        self._clock = clock or (lambda: datetime.now(UTC))

    def _authorize(self, actor: VerifiedSetupOperator, plan: ReviewedOrganizationSetup) -> datetime:
        now = aware(self._clock())
        if (
            not isinstance(actor, VerifiedSetupOperator)
            or actor.user_id != plan.operator_id
            or not plan.reviewed_at <= now < plan.expires_at
            or not timedelta(0) <= now - actor.mfa_verified_at < timedelta(minutes=5)
        ):
            raise AuthorizationError("Reviewed setup and fresh verified MFA required")
        return now

    @staticmethod
    async def _approved(session: AsyncSession, user_id: UUID) -> bool:
        return (
            await session.scalar(
                select(approval_users.c.approval_status).where(approval_users.c.id == user_id)
            )
        ) == "approved"

    @staticmethod
    def _audit(session: AsyncSession, plan: ReviewedOrganizationSetup) -> None:
        session.add(
            AuditLog(
                organization_id=plan.organization_id,
                actor=str(plan.operator_id),
                action="organization_first_owner_provisioned",
                resource_type="organization_setup",
                resource_id=str(plan.review_id),
                outcome="success",
                details={
                    "fingerprint": plan.fingerprint(),
                    "owner_id": str(plan.owner_id),
                    "mode": plan.mode.value,
                },
            )
        )

    async def execute(self, actor: VerifiedSetupOperator, review_id: UUID) -> MembershipSnapshot:
        valid_id(review_id)
        plan = self._plans.get(review_id)
        if plan is None:
            raise AuthorizationError("Reviewed setup unavailable")
        self._authorize(actor, plan)
        try:
            async with self._factory() as session, session.begin():
                # Serialize absent as well as existing organizations. Truncation
                # collisions only serialize unrelated ceremonies, never grant access.
                key = int.from_bytes(plan.organization_id.bytes[:8], "big", signed=True)
                await session.execute(
                    select(func.pg_advisory_xact_lock(literal(key, BigInteger())))
                )
                operator_org = await session.scalar(
                    select(User.organization_id).where(User.id == actor.user_id)
                )
                if operator_org is None or operator_org == plan.organization_id:
                    raise AuthorizationError("Separate active platform account required")
                # Cooperating membership/account services lock organization then
                # account. Multiple organization locks always use UUID order.
                orgs = (
                    await session.scalars(
                        select(Organization)
                        .where(Organization.id.in_([operator_org, plan.organization_id]))
                        .order_by(Organization.id)
                        .with_for_update()
                    )
                ).all()
                current = {o.id: o for o in orgs}
                platform_org = current.get(operator_org)
                operator = await session.scalar(
                    select(User)
                    .where(User.id == actor.user_id, User.organization_id == operator_org)
                    .with_for_update()
                )
                if (
                    platform_org is None
                    or not platform_org.is_active
                    or operator is None
                    or not operator.is_active
                    or not await self._approved(session, operator.id)
                ):
                    raise AuthorizationError("Active approved platform account required")
                existing_event = await session.scalar(
                    select(AuditLog).where(
                        AuditLog.organization_id == plan.organization_id,
                        AuditLog.action == "organization_first_owner_provisioned",
                    )
                )
                if existing_event is not None:
                    if (
                        existing_event.resource_id != str(plan.review_id)
                        or existing_event.details.get("fingerprint") != plan.fingerprint()
                    ):
                        raise ConflictError("Organization setup already has a different review")
                    # Do not resurrect a revoked/demoted owner on replay.
                    member = await session.scalar(
                        select(OrganizationMembership).where(
                            OrganizationMembership.organization_id == plan.organization_id,
                            OrganizationMembership.user_id == plan.owner_id,
                        )
                    )
                    target = current.get(plan.organization_id)
                    owner = await session.scalar(
                        select(User)
                        .where(
                            User.id == plan.owner_id, User.organization_id == plan.organization_id
                        )
                        .with_for_update()
                    )
                    if (
                        target is None
                        or not target.is_active
                        or owner is None
                        or not owner.is_active
                        or not await self._approved(session, owner.id)
                        or member is None
                        or member.role != "owner"
                        or member.status != "active"
                        or member.version != 1
                    ):
                        raise ConflictError(
                            "Provisioned authority changed; use reviewed membership management"
                        )
                    self._authorize(actor, plan)
                    return snapshot(member)
                target = current.get(plan.organization_id)
                if plan.mode is SetupMode.NEW:
                    if (
                        target is not None
                        or await session.scalar(select(User.id).where(User.id == plan.owner_id))
                        is not None
                    ):
                        raise ConflictError("New setup requires unused canonical IDs")
                else:
                    if (
                        target is None
                        or not target.is_active
                        or target.name != plan.name
                        or target.slug != plan.slug
                    ):
                        raise ConflictError(
                            "Existing organization does not match reviewed snapshot"
                        )
                    if (
                        await session.scalar(
                            select(OrganizationMembership.id)
                            .where(OrganizationMembership.organization_id == plan.organization_id)
                            .limit(1)
                        )
                        is not None
                        or await session.scalar(
                            select(OrganizationInvitation.id)
                            .where(OrganizationInvitation.organization_id == plan.organization_id)
                            .limit(1)
                        )
                        is not None
                    ):
                        raise ConflictError(
                            "First-owner setup cannot overwrite membership or invitation history"
                        )
                    owner = await session.scalar(
                        select(User)
                        .where(
                            User.id == plan.owner_id, User.organization_id == plan.organization_id
                        )
                        .with_for_update()
                    )
                    if (
                        owner is None
                        or not owner.is_active
                        or owner.email != plan.owner_email
                        or owner.full_name != plan.owner_name
                        or not await self._approved(session, owner.id)
                    ):
                        raise AuthorizationError("Exact active approved owner account required")
                now = self._authorize(actor, plan)
                if plan.mode is SetupMode.NEW:
                    session.add(
                        Organization(
                            id=plan.organization_id, name=plan.name, slug=plan.slug, is_active=True
                        )
                    )
                    await session.flush()
                    session.add(
                        User(
                            id=plan.owner_id,
                            organization_id=plan.organization_id,
                            email=plan.owner_email,
                            full_name=plan.owner_name,
                            is_active=True,
                            password_hash=None,
                        )
                    )
                    await session.flush()
                    now = self._authorize(actor, plan)
                    await session.execute(
                        update(approval_users)
                        .where(approval_users.c.id == plan.owner_id)
                        .values(
                            approval_status="approved",
                            approval_decided_by=actor.user_id,
                            approval_decided_at=now,
                        )
                    )
                # The approval write is awaited too; no grant may follow an
                # expired review/MFA window even if that write completed late.
                self._authorize(actor, plan)
                member = OrganizationMembership(
                    id=uuid4(),
                    organization_id=plan.organization_id,
                    user_id=plan.owner_id,
                    role="owner",
                    status="active",
                    version=1,
                )
                session.add(member)
                self._audit(session, plan)
                result = snapshot(member)
            return result
        except IntegrityError:
            raise ConflictError(
                "Setup conflicts with existing records; review canonical IDs and slug"
            ) from None
