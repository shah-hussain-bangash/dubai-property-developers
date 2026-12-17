"""Local explicit Facilities setup under current organization-owner session authority."""

from dataclasses import dataclass
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthorizationError, ConflictError, NotFoundError
from core.security.organization_membership import (
    MembershipSnapshot,
    SessionMembershipActor,
    valid_id,
)
from database.models.facilities import FacilitiesGrant, FacilitiesLocation
from database.models.governance import AuditLog
from database.models.identity import User
from database.models.organization_membership import OrganizationMembership
from database.repositories.account_sessions import users
from database.repositories.facilities_intake import FacilitiesIntake
from database.repositories.organization_memberships import snapshot
from schemas.facilities.provisioning import ChangeGrant, CreateLocation


@dataclass(frozen=True, slots=True)
class LocationSnapshot:
    id: UUID
    organization_id: UUID
    kind: str
    code: str
    parent_id: UUID | None


@dataclass(frozen=True, slots=True)
class GrantSnapshot:
    id: UUID
    organization_id: UUID
    user_id: UUID
    location_id: UUID
    permission: str
    active: bool
    version: int


@dataclass(frozen=True, slots=True)
class FacilitiesMemberSummary(MembershipSnapshot):
    display_name: str


@dataclass(frozen=True, slots=True)
class FacilitiesMemberPage:
    items: list[FacilitiesMemberSummary]
    next_after: UUID | None


@dataclass(frozen=True, slots=True)
class GrantSource:
    grant_id: UUID
    location_id: UUID
    location_code: str
    version: int
    direct: bool


@dataclass(frozen=True, slots=True)
class AccessExplanation:
    organization_id: UUID
    user_id: UUID
    location_id: UUID
    permission: str
    membership_version: int
    member_eligible: bool
    location_allowed: bool
    sources: list[GrantSource]


class FacilitiesProvisioning(FacilitiesIntake):
    async def explain_access(
        self, actor: SessionMembershipActor, user_id: UUID, location_id: UUID, permission: str
    ) -> AccessExplanation:
        valid_id(user_id)
        valid_id(location_id)
        if permission not in {"report", "review", "work"}:
            raise ValueError("Known Facilities permission required")
        async with self._transaction(actor) as session:
            await self._admin(session, actor)
            target = (
                await session.execute(
                    sa.select(OrganizationMembership, users.c.is_active, users.c.approval_status)
                    .join(
                        users,
                        sa.and_(
                            users.c.id == OrganizationMembership.user_id,
                            users.c.organization_id == OrganizationMembership.organization_id,
                        ),
                    )
                    .where(
                        OrganizationMembership.organization_id == actor.organization_id,
                        OrganizationMembership.user_id == user_id,
                    )
                )
            ).first()
            if target is None:
                raise NotFoundError("Organization member unavailable")
            try:
                grants = await self._location_grants(
                    session, actor.organization_id, user_id, location_id, permission
                )
            except AuthorizationError:
                grants = []
            names = dict(
                (
                    await session.execute(
                        sa.select(FacilitiesLocation.id, FacilitiesLocation.code).where(
                            FacilitiesLocation.organization_id == actor.organization_id,
                            FacilitiesLocation.id.in_([g.location_id for g in grants]),
                        )
                    )
                ).all()
            )
            return AccessExplanation(
                actor.organization_id,
                user_id,
                location_id,
                permission,
                target[0].version,
                target[0].status == "active" and bool(target[1]) and target[2] == "approved",
                bool(grants),
                [
                    GrantSource(
                        g.id,
                        g.location_id,
                        names[g.location_id],
                        g.version,
                        g.location_id == location_id,
                    )
                    for g in grants
                ],
            )

    async def members(
        self, actor: SessionMembershipActor, *, limit: int = 25, after: UUID | None = None
    ) -> FacilitiesMemberPage:
        """Minimal owner-only projection of existing memberships, including revocation targets."""
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("Bounded member page required")
        if after is not None:
            valid_id(after)
        async with self._transaction(actor) as session:
            await self._admin(session, actor)
            query = (
                sa.select(OrganizationMembership, User.full_name)
                .join(
                    User,
                    sa.and_(
                        User.id == OrganizationMembership.user_id,
                        User.organization_id == OrganizationMembership.organization_id,
                    ),
                )
                .where(OrganizationMembership.organization_id == actor.organization_id)
            )
            if after is not None:
                query = query.where(OrganizationMembership.user_id > after)
            rows = list(
                (
                    await session.execute(
                        query.order_by(OrganizationMembership.user_id).limit(limit + 1)
                    )
                ).all()
            )
            items = []
            for row, name in rows[:limit]:
                member = snapshot(row)
                items.append(
                    FacilitiesMemberSummary(
                        member.organization_id,
                        member.user_id,
                        member.role,
                        member.status,
                        member.version,
                        name,
                    )
                )
            return FacilitiesMemberPage(
                items,
                rows[limit - 1][0].user_id if len(rows) > limit else None,
            )

    async def inspect_grant(
        self, actor: SessionMembershipActor, user_id: UUID, location_id: UUID, permission: str
    ) -> GrantSnapshot | None:
        valid_id(user_id)
        valid_id(location_id)
        if permission not in {"report", "review", "work"}:
            raise ValueError("Known Facilities permission required")
        async with self._transaction(actor) as session:
            await self._admin(session, actor)
            row = await session.scalar(
                sa.select(FacilitiesGrant).where(
                    FacilitiesGrant.organization_id == actor.organization_id,
                    FacilitiesGrant.user_id == user_id,
                    FacilitiesGrant.location_id == location_id,
                    FacilitiesGrant.permission == permission,
                )
            )
            return (
                None
                if row is None
                else GrantSnapshot(
                    row.id,
                    row.organization_id,
                    row.user_id,
                    row.location_id,
                    row.permission,
                    row.active,
                    row.version,
                )
            )

    @staticmethod
    async def _admin(session: AsyncSession, actor: SessionMembershipActor) -> None:
        member = await session.scalar(
            sa.select(OrganizationMembership)
            .where(
                OrganizationMembership.organization_id == actor.organization_id,
                OrganizationMembership.user_id == actor.user_id,
                OrganizationMembership.version == actor.membership_version,
                OrganizationMembership.status == "active",
                OrganizationMembership.role == "owner",
            )
            .with_for_update()
        )
        if member is None:
            raise AuthorizationError("Current organization administrator required")

    @staticmethod
    async def _location(session: AsyncSession, org: UUID, id_: UUID) -> FacilitiesLocation:
        row = await session.scalar(
            sa.select(FacilitiesLocation)
            .where(
                FacilitiesLocation.organization_id == org,
                FacilitiesLocation.id == id_,
                FacilitiesLocation.active.is_(True),
            )
            .with_for_update()
        )
        if row is None:
            raise AuthorizationError("Active organization location required")
        return row

    async def _hierarchy(self, session: AsyncSession, org: UUID, id_: UUID) -> FacilitiesLocation:
        first = await self._location(session, org, id_)
        kinds: list[str] = []
        seen: set[UUID] = set()
        current = first
        while True:
            if current.id in seen or len(seen) >= 3:
                raise AuthorizationError("Valid operational hierarchy required")
            seen.add(current.id)
            kinds.append(current.kind)
            if current.parent_id is None:
                break
            current = await self._location(session, org, current.parent_id)
        if kinds not in (
            ["building"],
            ["unit", "building"],
            ["asset", "building"],
            ["asset", "unit", "building"],
        ):
            raise AuthorizationError("Valid operational hierarchy required")
        return first

    @staticmethod
    def _setup_audit(
        session: AsyncSession,
        actor: SessionMembershipActor,
        action: str,
        id_: UUID,
        details: dict[str, str | int | bool],
    ) -> None:
        session.add(
            AuditLog(
                organization_id=actor.organization_id,
                actor=str(actor.user_id),
                action="facilities.setup." + action,
                resource_type="facilities_setup",
                resource_id=str(id_),
                outcome="success",
                details=details,
            )
        )

    async def create_location(
        self, actor: SessionMembershipActor, command: CreateLocation
    ) -> LocationSnapshot:
        if not isinstance(command, CreateLocation):
            raise ValueError("Validated location command required")
        command = CreateLocation.model_validate(command.model_dump())
        async with self._transaction(actor) as session:
            await self._admin(session, actor)
            if command.parent_id is not None:
                parent = await self._hierarchy(session, actor.organization_id, command.parent_id)
                if parent.kind not in (
                    {"building"} if command.kind == "unit" else {"building", "unit"}
                ):
                    raise AuthorizationError("Invalid location parent kind")
            row = await session.scalar(
                sa.select(FacilitiesLocation).where(
                    FacilitiesLocation.organization_id == actor.organization_id,
                    FacilitiesLocation.id == command.id,
                )
            )
            if row is not None:
                if not row.active or (row.kind, row.code, row.parent_id) != (
                    command.kind,
                    command.code,
                    command.parent_id,
                ):
                    raise ConflictError("Location ID already represents a different location")
            else:
                row = FacilitiesLocation(
                    id=command.id,
                    organization_id=actor.organization_id,
                    kind=command.kind,
                    code=command.code,
                    parent_id=command.parent_id,
                    active=True,
                )
                session.add(row)
                self._setup_audit(
                    session, actor, "location_created", row.id, {"kind": command.kind}
                )
                await session.flush()
            return LocationSnapshot(row.id, row.organization_id, row.kind, row.code, row.parent_id)

    async def change_grant(
        self, actor: SessionMembershipActor, command: ChangeGrant
    ) -> GrantSnapshot:
        if not isinstance(command, ChangeGrant):
            raise ValueError("Validated grant command required")
        command = ChangeGrant.model_validate(command.model_dump())
        async with self._transaction(actor) as session:
            await self._admin(session, actor)
            # Revocation also works when a location or target account is inactive.
            if command.active:
                await self._hierarchy(session, actor.organization_id, command.location_id)
            target = (
                await session.execute(
                    sa.select(OrganizationMembership, users.c.is_active, users.c.approval_status)
                    .join(
                        users,
                        sa.and_(
                            users.c.id == OrganizationMembership.user_id,
                            users.c.organization_id == OrganizationMembership.organization_id,
                        ),
                    )
                    .where(
                        OrganizationMembership.organization_id == actor.organization_id,
                        OrganizationMembership.user_id == command.user_id,
                    )
                    .with_for_update()
                )
            ).first()
            if target is None or target[0].version != command.membership_version:
                raise ConflictError("Target membership changed or is unavailable")
            if command.active and (
                target[0].status != "active" or not target[1] or target[2] != "approved"
            ):
                raise AuthorizationError("Approved active target membership required")
            row = await session.scalar(
                sa.select(FacilitiesGrant)
                .where(
                    FacilitiesGrant.organization_id == actor.organization_id,
                    FacilitiesGrant.user_id == command.user_id,
                    FacilitiesGrant.location_id == command.location_id,
                    FacilitiesGrant.permission == command.permission,
                )
                .with_for_update()
            )
            if row is None:
                if command.version != 0 or not command.active:
                    raise ConflictError("Reload the current grant before changing it")
                row = FacilitiesGrant(
                    id=uuid4(),
                    organization_id=actor.organization_id,
                    user_id=command.user_id,
                    location_id=command.location_id,
                    permission=command.permission,
                    active=True,
                    version=1,
                )
                session.add(row)
            else:
                if command.version != row.version:
                    raise ConflictError("Facilities grant changed; reload before retrying")
                if command.active == row.active:
                    return GrantSnapshot(
                        row.id,
                        row.organization_id,
                        row.user_id,
                        row.location_id,
                        row.permission,
                        row.active,
                        row.version,
                    )
                row.active = command.active
                row.version += 1
            self._setup_audit(
                session,
                actor,
                "grant_changed",
                row.id,
                {
                    "target_user_id": str(row.user_id),
                    "location_id": str(row.location_id),
                    "permission": row.permission,
                    "active": row.active,
                    "version": row.version,
                    "target_membership_version": command.membership_version,
                },
            )
            await session.flush()
            return GrantSnapshot(
                row.id,
                row.organization_id,
                row.user_id,
                row.location_id,
                row.permission,
                row.active,
                row.version,
            )
