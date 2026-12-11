"""Transactional membership foundation, not an enabled onboarding/authentication API.

All writes lock the organization first. Existing accounts and roles are never
backfilled, approved, matched or linked by email. Trusted identity composition
and an explicitly reviewed first-owner bootstrap are still required.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthorizationError, ConflictError, NotFoundError
from core.security.account_contracts import SessionFactory
from core.security.organization_membership import (
    InvitationSnapshot,
    IssuedInvitation,
    MembershipActor,
    MembershipSnapshot,
    MembershipStatus,
    OrganizationRole,
    SessionMembershipActor,
    VerifiedInvitationRecipient,
    invitation_digest,
    normalize_invitation_email,
    valid_id,
    valid_version,
)
from database.models.governance import AuditLog
from database.models.identity import Organization, User
from database.models.organization_membership import OrganizationInvitation, OrganizationMembership


def snapshot(row: OrganizationMembership) -> MembershipSnapshot:
    return MembershipSnapshot(
        row.organization_id,
        row.user_id,
        OrganizationRole(row.role),
        MembershipStatus(row.status),
        row.version,
    )


class OrganizationMembershipStore:
    def __init__(
        self,
        factory: SessionFactory,
        *,
        clock: Callable[[], datetime] | None = None,
        session_authority: Callable[[AsyncSession, SessionMembershipActor], Awaitable[None]]
        | None = None,
    ):
        self._factory = factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._session_authority = session_authority

    async def _request_authority(self, session: AsyncSession, actor: MembershipActor) -> None:
        if self._session_authority is not None:
            if not isinstance(actor, SessionMembershipActor):
                raise AuthorizationError("Session-bound membership actor required")
            await self._session_authority(session, actor)
        elif isinstance(actor, SessionMembershipActor):
            raise AuthorizationError("Request session policy is unavailable")

    @asynccontextmanager
    async def _actor_transaction(self, actor: MembershipActor) -> AsyncIterator[AsyncSession]:
        async with self._transaction(actor.organization_id) as session:
            await self._request_authority(session, actor)
            yield session
            # Recheck expiry/MFA/approval after any awaited command work, before commit.
            await self._request_authority(session, actor)

    def _now(self) -> datetime:
        value = self._clock()
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("An aware server clock is required")
        return value.astimezone(UTC)

    @asynccontextmanager
    async def _transaction(self, organization_id: UUID) -> AsyncIterator[AsyncSession]:
        valid_id(organization_id)
        try:
            async with self._factory() as session, session.begin():
                organization = await session.scalar(
                    select(Organization.id)
                    .where(Organization.id == organization_id, Organization.is_active.is_(True))
                    .with_for_update()
                )
                if organization is None:
                    raise AuthorizationError("Organization access unavailable")
                yield session
        except IntegrityError:
            raise ConflictError(
                "Membership or invitation changed; reload before retrying"
            ) from None

    async def _member(
        self,
        session: AsyncSession,
        actor: MembershipActor,
        *,
        owner: bool = False,
        lock: bool = False,
    ) -> OrganizationMembership:
        if not isinstance(actor, MembershipActor):
            raise ValueError("Verified membership actor required")
        query = (
            select(OrganizationMembership)
            .join(
                User,
                and_(
                    User.id == OrganizationMembership.user_id,
                    User.organization_id == OrganizationMembership.organization_id,
                ),
            )
            .join(Organization, Organization.id == OrganizationMembership.organization_id)
            .where(
                OrganizationMembership.organization_id == actor.organization_id,
                OrganizationMembership.user_id == actor.user_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE.value,
                OrganizationMembership.version == actor.membership_version,
                User.is_active.is_(True),
                Organization.is_active.is_(True),
            )
        )
        if lock:
            query = query.with_for_update(of=(OrganizationMembership, User))
        member = await session.scalar(query)
        if member is None or (owner and member.role != OrganizationRole.OWNER.value):
            raise AuthorizationError("Current membership does not permit this action")
        await self._request_authority(session, actor)
        return member

    @staticmethod
    def _audit(
        session: AsyncSession,
        actor: MembershipActor,
        action: str,
        resource_id: UUID,
        details: dict[str, str | int],
    ) -> None:
        session.add(
            AuditLog(
                organization_id=actor.organization_id,
                actor=str(actor.user_id),
                action=action,
                resource_type=(
                    "organization_invitation"
                    if action.startswith("invitation_")
                    else "organization_membership"
                ),
                resource_id=str(resource_id),
                outcome="success",
                details=details,
            )
        )

    async def require_membership(self, actor: MembershipActor) -> MembershipSnapshot:
        """Recheck current active account/org/membership and its session version."""
        async with self._actor_transaction(actor) as session:
            return snapshot(await self._member(session, actor))

    async def list_memberships(
        self, actor: MembershipActor, *, limit: int = 50
    ) -> list[MembershipSnapshot]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Bounded membership limit required")
        async with self._actor_transaction(actor) as session:
            await self._member(session, actor, owner=True, lock=True)
            rows = (
                await session.scalars(
                    select(OrganizationMembership)
                    .where(OrganizationMembership.organization_id == actor.organization_id)
                    .order_by(OrganizationMembership.user_id)
                    .limit(limit)
                )
            ).all()
            return [snapshot(row) for row in rows]

    async def list_invitations(
        self, actor: MembershipActor, *, limit: int = 50
    ) -> list[InvitationSnapshot]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Bounded invitation limit required")
        async with self._actor_transaction(actor) as session:
            await self._member(session, actor, owner=True, lock=True)
            rows = (
                await session.scalars(
                    select(OrganizationInvitation)
                    .where(OrganizationInvitation.organization_id == actor.organization_id)
                    .order_by(
                        OrganizationInvitation.created_at.desc(), OrganizationInvitation.id.desc()
                    )
                    .limit(limit)
                )
            ).all()
            now = self._now()
            return [
                InvitationSnapshot(
                    row.id,
                    row.organization_id,
                    row.email,
                    OrganizationRole(row.role),
                    "expired" if row.status == "pending" and row.expires_at <= now else row.status,
                    row.version,
                    row.created_at,
                    row.expires_at,
                )
                for row in rows
            ]

    async def invite(
        self,
        actor: MembershipActor,
        *,
        email: str,
        role: OrganizationRole,
        lifetime: timedelta = timedelta(hours=48),
    ) -> IssuedInvitation:
        email = normalize_invitation_email(email)
        if not isinstance(role, OrganizationRole):
            raise ValueError("Known organization role required")
        if not isinstance(lifetime, timedelta) or not timedelta(minutes=1) <= lifetime <= timedelta(
            days=7
        ):
            raise ValueError("Invitation lifetime must be between one minute and seven days")
        async with self._actor_transaction(actor) as session:
            await self._member(session, actor, owner=True, lock=True)
            now = self._now()
            old = await session.scalar(
                select(OrganizationInvitation).where(
                    OrganizationInvitation.organization_id == actor.organization_id,
                    OrganizationInvitation.email == email,
                    OrganizationInvitation.status == "pending",
                )
            )
            if old is not None:
                if old.expires_at > now:
                    raise ConflictError(
                        "A pending invitation already exists; revoke it before reissuing"
                    )
                old.status, old.revoked_at, old.version = "revoked", now, old.version + 1
                self._audit(session, actor, "invitation_expired_replaced", old.id, {})
                await session.flush()
            count = await session.scalar(
                select(func.count())
                .select_from(OrganizationInvitation)
                .where(
                    OrganizationInvitation.organization_id == actor.organization_id,
                    OrganizationInvitation.status == "pending",
                    OrganizationInvitation.expires_at > now,
                )
            )
            if count is not None and count >= 100:
                raise ConflictError("Pending invitation capacity reached")
            token = secrets.token_urlsafe(32)
            row = OrganizationInvitation(
                id=uuid4(),
                organization_id=actor.organization_id,
                email=email,
                role=role.value,
                token_digest=invitation_digest(token),
                status="pending",
                version=1,
                created_by=actor.user_id,
                inviter_version=actor.membership_version,
                created_at=now,
                expires_at=now + lifetime,
            )
            session.add(row)
            self._audit(session, actor, "invitation_created", row.id, {"role": role.value})
            return IssuedInvitation(row.id, actor.organization_id, role, row.expires_at, token)

    async def revoke(self, actor: MembershipActor, invitation_id: UUID, *, version: int) -> int:
        valid_id(invitation_id)
        valid_version(version)
        async with self._actor_transaction(actor) as session:
            await self._member(session, actor, owner=True, lock=True)
            row = await session.scalar(
                select(OrganizationInvitation).where(
                    OrganizationInvitation.organization_id == actor.organization_id,
                    OrganizationInvitation.id == invitation_id,
                )
            )
            if row is None:
                raise NotFoundError("Invitation not found")
            if row.status == "revoked":
                return row.version  # Replay cannot restore or issue access.
            if row.status != "pending" or row.version != version:
                raise ConflictError("Invitation changed; refresh before revoking")
            row.status, row.revoked_at, row.version = "revoked", self._now(), row.version + 1
            self._audit(session, actor, "invitation_revoked", row.id, {"version": row.version})
            return row.version

    async def redeem(
        self, recipient: VerifiedInvitationRecipient, token: str
    ) -> MembershipSnapshot:
        if not isinstance(recipient, VerifiedInvitationRecipient):
            raise ValueError("Verified invitation recipient required")
        invitation_digest(token)
        async with self._transaction(recipient.organization_id) as session:
            return await self._redeem_locked(session, recipient, token)

    async def _redeem_locked(
        self, session: AsyncSession, recipient: VerifiedInvitationRecipient, token: str
    ) -> MembershipSnapshot:
        if not isinstance(recipient, VerifiedInvitationRecipient):
            raise ValueError("Verified invitation recipient required")
        digest = invitation_digest(token)
        row = await session.scalar(
            select(OrganizationInvitation).where(
                OrganizationInvitation.organization_id == recipient.organization_id,
                OrganizationInvitation.token_digest == digest,
            )
        )
        if row is None:
            raise NotFoundError("Invitation unavailable")
        now = self._now()
        if row.status != "pending" or row.expires_at <= now:
            raise ConflictError("Invitation is expired or no longer pending")
        user = await session.scalar(
            select(User)
            .where(
                User.id == recipient.user_id,
                User.organization_id == recipient.organization_id,
                User.is_active.is_(True),
            )
            .with_for_update()
        )
        if (
            user is None
            or row.email != recipient.email
            or normalize_invitation_email(user.email) != recipient.email
        ):
            raise AuthorizationError("Invitation recipient does not match verified account")
        await self._member(
            session,
            MembershipActor(row.organization_id, row.created_by, row.inviter_version),
            owner=True,
            lock=True,
        )
        existing = await session.scalar(
            select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == recipient.organization_id,
                OrganizationMembership.user_id == recipient.user_id,
            )
        )
        if existing is not None:
            raise ConflictError("Membership already exists; use reviewed membership changes")
        # Account/authority locks may have waited beyond the earlier check.
        now = self._now()
        if row.expires_at <= now:
            raise ConflictError("Invitation expired during verification")
        member = OrganizationMembership(
            id=uuid4(),
            organization_id=recipient.organization_id,
            user_id=recipient.user_id,
            role=row.role,
            status=MembershipStatus.ACTIVE.value,
            version=1,
        )
        session.add(member)
        row.status, row.accepted_by, row.accepted_at, row.version = (
            "accepted",
            recipient.user_id,
            now,
            row.version + 1,
        )
        self._audit(
            session,
            MembershipActor(recipient.organization_id, recipient.user_id, 1),
            "invitation_redeemed",
            row.id,
            {"role": row.role},
        )
        return snapshot(member)

    async def change(
        self,
        actor: MembershipActor,
        user_id: UUID,
        *,
        version: int,
        role: OrganizationRole,
        status: MembershipStatus,
    ) -> MembershipSnapshot:
        valid_id(user_id)
        valid_version(version)
        if not isinstance(role, OrganizationRole) or not isinstance(status, MembershipStatus):
            raise ValueError("Known membership role and status required")
        async with self._actor_transaction(actor) as session:
            await self._member(session, actor, owner=True, lock=True)
            target = await session.scalar(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == actor.organization_id,
                    OrganizationMembership.user_id == user_id,
                )
            )
            if target is None:
                raise NotFoundError("Membership not found")
            if target.version != version:
                raise ConflictError("Membership changed; refresh before updating")
            if target.role == role.value and target.status == status.value:
                return snapshot(target)
            if (
                target.role == OrganizationRole.OWNER.value
                and target.status == MembershipStatus.ACTIVE.value
                and (
                    await session.scalar(
                        select(User.is_active).where(
                            User.organization_id == actor.organization_id, User.id == target.user_id
                        )
                    )
                )
                is True
            ):
                owners = await session.scalar(
                    select(func.count())
                    .select_from(OrganizationMembership)
                    .join(
                        User,
                        and_(
                            User.id == OrganizationMembership.user_id,
                            User.organization_id == OrganizationMembership.organization_id,
                        ),
                    )
                    .where(
                        OrganizationMembership.organization_id == actor.organization_id,
                        OrganizationMembership.role == OrganizationRole.OWNER.value,
                        OrganizationMembership.status == MembershipStatus.ACTIVE.value,
                        User.is_active.is_(True),
                    )
                )
                if (role != OrganizationRole.OWNER or status != MembershipStatus.ACTIVE) and (
                    owners or 0
                ) <= 1:
                    raise ConflictError("The last active owner cannot be removed or demoted")
            before_role, before_status = target.role, target.status
            target.role, target.status, target.version = (
                role.value,
                status.value,
                target.version + 1,
            )
            target.updated_at = self._now()
            self._audit(
                session,
                actor,
                "membership_changed",
                target.id,
                {
                    "previous_role": before_role,
                    "previous_status": before_status,
                    "role": role.value,
                    "status": status.value,
                    "version": target.version,
                },
            )
            return snapshot(target)
