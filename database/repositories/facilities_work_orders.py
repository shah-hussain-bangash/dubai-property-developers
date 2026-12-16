"""Local preparation only; assignment approval, availability and dispatch remain pending."""

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthorizationError, ConflictError
from core.security.organization_membership import SessionMembershipActor, valid_id
from database.models.facilities import (
    FacilitiesAssessment,
    FacilitiesGrant,
    FacilitiesIncident,
    FacilitiesWorkOrder,
)
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.models.identity import User
from database.models.organization_membership import OrganizationMembership
from database.repositories.account_sessions import users
from database.repositories.facilities_intake import FacilitiesIntake
from schemas.facilities.work_orders import PrepareWorkOrder


@dataclass(frozen=True, slots=True)
class WorkerCandidate:
    user_id: UUID
    display_name: str
    membership_version: int
    work_grant_id: UUID
    work_grant_version: int


@dataclass(frozen=True, slots=True)
class WorkerPage:
    incident_id: UUID
    organization_id: UUID
    current_version: int
    items: list[WorkerCandidate]
    next_after: UUID | None


@dataclass(frozen=True, slots=True)
class WorkOrderSnapshot:
    id: UUID
    incident_id: UUID
    organization_id: UUID
    location_id: UUID
    incident_version: int
    approval_id: UUID
    assignee_id: UUID
    created_by: UUID
    status: str
    proposed_action: str = field(repr=False)
    created_at: datetime
    approval_current: bool
    assignee_scope_current: bool


@dataclass(frozen=True, slots=True)
class WorkOrderView:
    incident_id: UUID
    organization_id: UUID
    current_version: int
    work_order: WorkOrderSnapshot | None


class FacilitiesWorkOrders(FacilitiesIntake):
    @staticmethod
    async def _member(session: AsyncSession, org: UUID, user: UUID) -> OrganizationMembership:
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
                    OrganizationMembership.organization_id == org,
                    OrganizationMembership.user_id == user,
                )
                .with_for_update()
            )
        ).first()
        if (
            target is None
            or target[0].status != "active"
            or not target[1]
            or target[2] != "approved"
        ):
            raise AuthorizationError("Active approved organization member required")
        member = target[0]
        if not isinstance(member, OrganizationMembership):
            raise AuthorizationError("Current organization membership required")
        return member

    async def workers(
        self,
        actor: SessionMembershipActor,
        incident_id: UUID,
        *,
        limit: int = 25,
        after: UUID | None = None,
    ) -> WorkerPage:
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("Bounded candidate page required")
        if after is not None:
            valid_id(after)
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(session, actor, row.location_id, "review")
            chain = await self._location_chain(session, actor.organization_id, row.location_id)
            grant = sa.exists(
                sa.select(FacilitiesGrant.id).where(
                    FacilitiesGrant.organization_id == actor.organization_id,
                    FacilitiesGrant.user_id == OrganizationMembership.user_id,
                    FacilitiesGrant.permission == "work",
                    FacilitiesGrant.active.is_(True),
                    FacilitiesGrant.location_id.in_(chain),
                )
            )
            account = users.alias("candidate_account")
            query = (
                sa.select(OrganizationMembership, User.full_name)
                .join(
                    User,
                    sa.and_(
                        User.id == OrganizationMembership.user_id,
                        User.organization_id == OrganizationMembership.organization_id,
                    ),
                )
                .join(
                    account,
                    sa.and_(
                        account.c.id == OrganizationMembership.user_id,
                        account.c.organization_id == OrganizationMembership.organization_id,
                    ),
                )
                .where(
                    OrganizationMembership.organization_id == actor.organization_id,
                    OrganizationMembership.status == "active",
                    account.c.is_active.is_(True),
                    account.c.approval_status == "approved",
                    grant,
                )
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
            for member, name in rows[:limit]:
                grants = await self._location_grants(
                    session, actor.organization_id, member.user_id, row.location_id, "work"
                )
                chosen = grants[0]
                items.append(
                    WorkerCandidate(member.user_id, name, member.version, chosen.id, chosen.version)
                )
            return WorkerPage(
                row.id,
                actor.organization_id,
                row.version,
                items,
                items[-1].user_id if len(rows) > limit else None,
            )

    async def _view(
        self,
        session: AsyncSession,
        actor: SessionMembershipActor,
        row: FacilitiesIncident,
        saved: FacilitiesWorkOrder,
    ) -> WorkOrderSnapshot:
        review = await session.get(FacilitiesAssessment, (row.organization_id, row.id, row.version))
        approval = await session.get(ApprovalRequestRecord, saved.approval_id)
        if review is None or approval is None:
            raise ConflictError("Draft source unavailable")
        decision = self._decision(approval, row, review, await self._decision_now(session))
        approval_current = decision.status == "approved"
        try:
            await self._member(session, actor.organization_id, decision.actor_id)
            await self._location_grants(
                session, actor.organization_id, decision.actor_id, row.location_id, "review"
            )
        except AuthorizationError:
            approval_current = False
        scope_current = True
        try:
            member = await self._member(session, actor.organization_id, saved.assignee_id)
            grants = await self._location_grants(
                session, actor.organization_id, saved.assignee_id, row.location_id, "work"
            )
            scope_current = member.version == saved.assignee_membership_version and any(
                g.id == saved.work_grant_id and g.version == saved.work_grant_version
                for g in grants
            )
        except AuthorizationError:
            scope_current = False
        return WorkOrderSnapshot(
            saved.id,
            row.id,
            row.organization_id,
            row.location_id,
            row.version,
            saved.approval_id,
            saved.assignee_id,
            saved.created_by,
            saved.status,
            review.proposed_action,
            saved.created_at,
            approval_current,
            scope_current,
        )

    async def get_draft(self, actor: SessionMembershipActor, incident_id: UUID) -> WorkOrderView:
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(
                session,
                actor,
                row.location_id,
                "report" if row.reporter_id == actor.user_id else "review",
            )
            saved = await session.scalar(
                sa.select(FacilitiesWorkOrder).where(
                    FacilitiesWorkOrder.organization_id == row.organization_id,
                    FacilitiesWorkOrder.incident_id == row.id,
                    FacilitiesWorkOrder.incident_version == row.version,
                )
            )
            return WorkOrderView(
                row.id,
                row.organization_id,
                row.version,
                await self._view(session, actor, row, saved) if saved else None,
            )

    async def prepare(
        self, actor: SessionMembershipActor, incident_id: UUID, command: PrepareWorkOrder
    ) -> WorkOrderSnapshot:
        if not isinstance(command, PrepareWorkOrder):
            raise ValueError("Validated draft command required")
        command = PrepareWorkOrder.model_validate(command.model_dump())
        digest = sha256(command.model_dump_json(exclude={"request_id"}).encode()).hexdigest()
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(session, actor, row.location_id, "review")
            if row.version != command.version or row.status != "reported":
                raise ConflictError("Report version changed")
            review = await session.get(
                FacilitiesAssessment, (row.organization_id, row.id, row.version)
            )
            approval = await session.get(ApprovalRequestRecord, command.approval_id)
            if review is None or approval is None:
                raise ConflictError("Current reviewed approval required")
            decision = self._decision(approval, row, review, await self._decision_now(session))
            if decision.status != "approved":
                raise ConflictError("Current approval required")
            await self._member(session, actor.organization_id, decision.actor_id)
            await self._location_grants(
                session, actor.organization_id, decision.actor_id, row.location_id, "review"
            )
            member = await self._member(session, actor.organization_id, command.assignee_id)
            grants = await self._location_grants(
                session, actor.organization_id, command.assignee_id, row.location_id, "work"
            )
            if member.version != command.assignee_membership_version or not any(
                g.id == command.work_grant_id and g.version == command.work_grant_version
                for g in grants
            ):
                raise ConflictError("Candidate access changed; refresh candidates")
            existing = await session.scalar(
                sa.select(FacilitiesWorkOrder).where(
                    FacilitiesWorkOrder.organization_id == actor.organization_id,
                    FacilitiesWorkOrder.created_by == actor.user_id,
                    FacilitiesWorkOrder.request_id == command.request_id,
                )
            )
            if existing is not None:
                if existing.incident_id != row.id or existing.input_digest != digest:
                    raise ConflictError("Draft request already used differently")
                snapshot = await self._view(session, actor, row, existing)
                if not snapshot.approval_current or not snapshot.assignee_scope_current:
                    raise ConflictError("Draft source or candidate changed")
                return snapshot
            duplicate = await session.scalar(
                sa.select(FacilitiesWorkOrder.id).where(
                    FacilitiesWorkOrder.organization_id == actor.organization_id,
                    FacilitiesWorkOrder.incident_id == row.id,
                    FacilitiesWorkOrder.incident_version == row.version,
                )
            )
            if duplicate is not None:
                raise ConflictError("This version already has a prepared draft")
            saved = FacilitiesWorkOrder(
                id=uuid4(),
                organization_id=row.organization_id,
                incident_id=row.id,
                incident_version=row.version,
                approval_id=approval.id,
                assignee_id=member.user_id,
                assignee_membership_version=member.version,
                work_grant_id=command.work_grant_id,
                work_grant_version=command.work_grant_version,
                created_by=actor.user_id,
                request_id=command.request_id,
                input_digest=digest,
                status="draft_requires_assignment_review",
            )
            session.add(saved)
            session.add(
                AuditLog(
                    organization_id=row.organization_id,
                    actor=str(actor.user_id),
                    action="facilities.work_order_prepared",
                    resource_type="facilities_incident",
                    resource_id=str(row.id),
                    outcome="draft",
                    details={
                        "work_order_id": str(saved.id),
                        "version": row.version,
                        "approval_id": str(approval.id),
                        "assignee_id": str(member.user_id),
                        "dispatch_authorized": False,
                    },
                )
            )
            await session.flush()
            snapshot = await self._view(session, actor, row, saved)
            if not snapshot.approval_current or not snapshot.assignee_scope_current:
                raise ConflictError("Draft source or candidate changed before commit")
            return snapshot
