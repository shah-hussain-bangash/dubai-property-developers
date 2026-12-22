"""Bounded location discovery and incident summaries under current session authority."""

from dataclasses import dataclass
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import aliased

from core.security.organization_membership import SessionMembershipActor, valid_id
from database.models.facilities import (
    FacilitiesGrant,
    FacilitiesIncident,
    FacilitiesIncidentRevision,
    FacilitiesLocation,
)
from database.repositories.facilities_intake import FacilitiesIntake
from database.repositories.facilities_provisioning import FacilitiesProvisioning, LocationSnapshot


@dataclass(frozen=True, slots=True)
class DirectoryPage[T]:
    items: list[T]
    next_after: UUID | None


@dataclass(frozen=True, slots=True)
class IncidentSummary:
    id: UUID
    location_id: UUID
    reporter_id: UUID
    version: int
    status: str
    reported_urgent: bool


def page_arguments(limit: int, after: UUID | None) -> None:
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Page size must be between 1 and 50")
    if after is not None:
        valid_id(after)


def permitted_locations(actor: SessionMembershipActor, permission: str) -> sa.Select[UUID]:
    """Match intake's bounded active ancestry and explicit-grant policy in SQL."""
    if permission not in {"report", "review", "work"}:
        raise ValueError("Known Facilities permission required")
    location = aliased(FacilitiesLocation)
    parent = aliased(FacilitiesLocation)
    root = aliased(FacilitiesLocation)
    grant = aliased(FacilitiesGrant)
    valid_parent = sa.and_(
        parent.active.is_(True), parent.kind == "building", parent.parent_id.is_(None)
    )
    valid_unit_parent = sa.and_(
        parent.active.is_(True),
        parent.kind == "unit",
        root.active.is_(True),
        root.kind == "building",
        root.parent_id.is_(None),
    )
    valid_hierarchy = sa.or_(
        sa.and_(location.kind == "building", location.parent_id.is_(None)),
        sa.and_(location.kind == "unit", valid_parent),
        sa.and_(location.kind == "asset", sa.or_(valid_parent, valid_unit_parent)),
    )
    grant_match = sa.exists(
        sa.select(grant.id)
        .where(
            grant.organization_id == actor.organization_id,
            grant.user_id == actor.user_id,
            grant.active.is_(True),
            grant.permission == permission,
            sa.or_(
                grant.location_id == location.id,
                grant.location_id == parent.id,
                grant.location_id == root.id,
            ),
        )
        .correlate(location, parent, root)
    )
    return (
        sa.select(location.id)
        .outerjoin(
            parent,
            sa.and_(
                parent.id == location.parent_id, parent.organization_id == location.organization_id
            ),
        )
        .outerjoin(
            root,
            sa.and_(root.id == parent.parent_id, root.organization_id == location.organization_id),
        )
        .where(
            location.organization_id == actor.organization_id,
            location.active.is_(True),
            valid_hierarchy,
            grant_match,
        )
    )


class FacilitiesDirectory(FacilitiesIntake):
    async def locations(
        self,
        actor: SessionMembershipActor,
        *,
        permission: str = "report",
        limit: int = 25,
        after: UUID | None = None,
    ) -> DirectoryPage[LocationSnapshot]:
        page_arguments(limit, after)
        async with self._transaction(actor) as session:
            query = sa.select(FacilitiesLocation).where(
                FacilitiesLocation.organization_id == actor.organization_id,
                FacilitiesLocation.id.in_(permitted_locations(actor, permission)),
            )
            if after is not None:
                query = query.where(FacilitiesLocation.id > after)
            rows = list(
                (
                    await session.scalars(query.order_by(FacilitiesLocation.id).limit(limit + 1))
                ).all()
            )
            return DirectoryPage(
                [
                    LocationSnapshot(r.id, r.organization_id, r.kind, r.code, r.parent_id)
                    for r in rows[:limit]
                ],
                rows[limit - 1].id if len(rows) > limit else None,
            )

    async def admin_locations(
        self, actor: SessionMembershipActor, *, limit: int = 25, after: UUID | None = None
    ) -> DirectoryPage[LocationSnapshot]:
        page_arguments(limit, after)
        async with self._transaction(actor) as session:
            await FacilitiesProvisioning._admin(session, actor)
            query = sa.select(FacilitiesLocation).where(
                FacilitiesLocation.organization_id == actor.organization_id,
                FacilitiesLocation.active.is_(True),
            )
            if after is not None:
                query = query.where(FacilitiesLocation.id > after)
            rows = list(
                (
                    await session.scalars(query.order_by(FacilitiesLocation.id).limit(limit + 1))
                ).all()
            )
            return DirectoryPage(
                [
                    LocationSnapshot(r.id, r.organization_id, r.kind, r.code, r.parent_id)
                    for r in rows[:limit]
                ],
                rows[limit - 1].id if len(rows) > limit else None,
            )

    async def incidents(
        self, actor: SessionMembershipActor, *, limit: int = 25, after: UUID | None = None
    ) -> DirectoryPage[IncidentSummary]:
        page_arguments(limit, after)
        async with self._transaction(actor) as session:
            incident, revision = FacilitiesIncident, FacilitiesIncidentRevision
            readable = sa.or_(
                sa.and_(
                    incident.reporter_id == actor.user_id,
                    incident.location_id.in_(permitted_locations(actor, "report")),
                ),
                sa.and_(
                    incident.reporter_id != actor.user_id,
                    incident.location_id.in_(permitted_locations(actor, "review")),
                ),
            )
            query = (
                sa.select(incident, revision.reported_urgent)
                .join(
                    revision,
                    sa.and_(
                        revision.organization_id == incident.organization_id,
                        revision.incident_id == incident.id,
                        revision.version == incident.version,
                    ),
                )
                .where(incident.organization_id == actor.organization_id, readable)
            )
            if after is not None:
                query = query.where(incident.id > after)
            rows = list((await session.execute(query.order_by(incident.id).limit(limit + 1))).all())
            return DirectoryPage(
                [
                    IncidentSummary(r.id, r.location_id, r.reporter_id, r.version, r.status, urgent)
                    for r, urgent in rows[:limit]
                ],
                rows[limit - 1][0].id if len(rows) > limit else None,
            )
