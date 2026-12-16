"""Local draft preparation and assignment review; no dispatch or technician access."""

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthorizationError, ConflictError
from core.policies.approvals import ApprovalRequest, ApprovalStatus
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
from schemas.facilities.work_orders import PrepareWorkOrder, ReviewAssignment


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
    draft_proof: str


@dataclass(frozen=True, slots=True)
class AssignmentSnapshot:
    id: UUID
    work_order_id: UUID
    incident_id: UUID
    organization_id: UUID
    location_id: UUID
    version: int
    assignee_id: UUID
    actor_id: UUID
    status: str
    reason: str = field(repr=False)
    availability_confirmed: bool
    skills_confirmed: bool
    decided_at: datetime
    expires_at: datetime
    current: bool


@dataclass(frozen=True, slots=True)
class AssignmentView:
    incident_id: UUID
    organization_id: UUID
    current_version: int
    work_order_id: UUID | None
    assignment_review: AssignmentSnapshot | None


@dataclass(frozen=True, slots=True)
class WorkOrderView:
    incident_id: UUID
    organization_id: UUID
    current_version: int
    work_order: WorkOrderSnapshot | None


class FacilitiesWorkOrders(FacilitiesIntake):
    @staticmethod
    def _draft_proof(row: FacilitiesIncident, order: FacilitiesWorkOrder, action: str) -> str:
        payload = {
            "organization_id": str(row.organization_id),
            "incident_id": str(row.id),
            "version": row.version,
            "location_id": str(row.location_id),
            "work_order_id": str(order.id),
            "approval_id": str(order.approval_id),
            "assignee_id": str(order.assignee_id),
            "membership_version": order.assignee_membership_version,
            "work_grant_id": str(order.work_grant_id),
            "work_grant_version": order.work_grant_version,
            "action_digest": sha256(action.encode()).hexdigest(),
            "input_digest": order.input_digest,
        }
        return sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    @staticmethod
    def _assignment_key(view: WorkOrderSnapshot) -> str:
        return f"facilities:assignment:{view.organization_id.hex}:{view.id.hex}"

    @staticmethod
    def _assignment_binding(
        view: WorkOrderSnapshot, availability: bool, skills: bool
    ) -> dict[str, object]:
        return {
            "work_order_id": str(view.id),
            "incident_id": str(view.incident_id),
            "version": view.incident_version,
            "location_id": str(view.location_id),
            "source_approval_id": str(view.approval_id),
            "assignee_id": str(view.assignee_id),
            "draft_proof": view.draft_proof,
            "availability_confirmed": availability,
            "skills_confirmed": skills,
        }

    def _assignment_snapshot(
        self,
        view: WorkOrderSnapshot,
        saved: ApprovalRequestRecord,
        now: datetime,
        reviewer_current: bool,
    ) -> AssignmentSnapshot:
        availability = saved.payload.get("availability_confirmed")
        skills = saved.payload.get("skills_confirmed")
        if (
            type(availability) is not bool
            or type(skills) is not bool
            or saved.tool_name != "facilities.assignment_review"
            or saved.action_category != "facilities"
            or saved.organization_id != view.organization_id
            or saved.idempotency_key != self._assignment_key(view)
            or saved.requested_by != str(view.created_by)
            or saved.payload != self._assignment_binding(view, availability, skills)
            or saved.status not in {ApprovalStatus.APPROVED, ApprovalStatus.REJECTED}
            or saved.decided_by_user_id is None
            or saved.decided_at is None
            or not saved.decision_note
            or (saved.status == ApprovalStatus.APPROVED and not (availability and skills))
        ):
            raise ConflictError("Saved assignment review binding unavailable")
        status = (
            ApprovalStatus.EXPIRED
            if saved.status == ApprovalStatus.APPROVED and saved.expires_at <= now
            else saved.status
        )
        current = (
            status == ApprovalStatus.APPROVED
            and view.approval_current
            and view.assignee_scope_current
            and reviewer_current
        )
        return AssignmentSnapshot(
            saved.id,
            view.id,
            view.incident_id,
            view.organization_id,
            view.location_id,
            view.incident_version,
            view.assignee_id,
            saved.decided_by_user_id,
            status,
            saved.decision_note,
            availability,
            skills,
            saved.decided_at,
            saved.expires_at,
            current,
        )

    async def _assignment_reviewer_current(
        self, session: AsyncSession, view: WorkOrderSnapshot, user: UUID | None
    ) -> bool:
        if user is None:
            return False
        try:
            await self._member(session, view.organization_id, user)
            await self._location_grants(
                session, view.organization_id, user, view.location_id, "review"
            )
        except AuthorizationError:
            return False
        return True

    @staticmethod
    async def _order(session: AsyncSession, row: FacilitiesIncident) -> FacilitiesWorkOrder | None:
        return await session.scalar(
            sa.select(FacilitiesWorkOrder).where(
                FacilitiesWorkOrder.organization_id == row.organization_id,
                FacilitiesWorkOrder.incident_id == row.id,
                FacilitiesWorkOrder.incident_version == row.version,
            )
        )

    async def assignment(self, actor: SessionMembershipActor, incident_id: UUID) -> AssignmentView:
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(
                session,
                actor,
                row.location_id,
                "report" if row.reporter_id == actor.user_id else "review",
            )
            order = await self._order(session, row)
            if order is None:
                return AssignmentView(row.id, row.organization_id, row.version, None, None)
            view = await self._view(session, actor, row, order)
            saved = await session.scalar(
                sa.select(ApprovalRequestRecord).where(
                    ApprovalRequestRecord.organization_id == row.organization_id,
                    ApprovalRequestRecord.idempotency_key == self._assignment_key(view),
                )
            )
            snapshot = None
            if saved is not None:
                current = await self._assignment_reviewer_current(
                    session, view, saved.decided_by_user_id
                )
                snapshot = self._assignment_snapshot(
                    view, saved, await self._decision_now(session), current
                )
            return AssignmentView(row.id, row.organization_id, row.version, order.id, snapshot)

    async def review_assignment(
        self, actor: SessionMembershipActor, incident_id: UUID, command: ReviewAssignment
    ) -> AssignmentSnapshot:
        if not isinstance(command, ReviewAssignment):
            raise ValueError("Validated assignment review required")
        command = ReviewAssignment.model_validate(command.model_dump())
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(session, actor, row.location_id, "review")
            order = await self._order(session, row)
            if (
                row.version != command.version
                or row.status != "reported"
                or order is None
                or order.id != command.work_order_id
            ):
                raise ConflictError("Reload the current report and draft before assignment review")
            view = await self._view(session, actor, row, order)
            if view.draft_proof != command.draft_proof:
                raise ConflictError("The reviewed draft changed")
            if command.decision == "approved" and not (
                view.approval_current and view.assignee_scope_current
            ):
                raise ConflictError("Current source approval and assignee scope required")
            saved = await session.scalar(
                sa.select(ApprovalRequestRecord).where(
                    ApprovalRequestRecord.organization_id == row.organization_id,
                    ApprovalRequestRecord.idempotency_key == self._assignment_key(view),
                )
            )
            now = await self._decision_now(session)
            if saved is not None:
                current = await self._assignment_reviewer_current(
                    session, view, saved.decided_by_user_id
                )
                snapshot = self._assignment_snapshot(view, saved, now, current)
                if (
                    snapshot.actor_id != actor.user_id
                    or snapshot.status != command.decision
                    or snapshot.reason != command.reason
                    or snapshot.availability_confirmed != command.availability_confirmed
                    or snapshot.skills_confirmed != command.skills_confirmed
                    or (command.decision == "approved" and not snapshot.current)
                ):
                    raise ConflictError(
                        "Draft already has an immutable or outdated assignment review"
                    )
                return snapshot
            source = await session.get(ApprovalRequestRecord, order.approval_id)
            if source is None:
                raise ConflictError("Source approval unavailable")
            expiry = (
                min(now + timedelta(hours=48), source.expires_at)
                if command.decision == "approved"
                else now + timedelta(hours=48)
            )
            request = ApprovalRequest(
                tenant_id=str(row.organization_id),
                tool_name="facilities.assignment_review",
                action_category="facilities",
                requested_by=str(order.created_by),
                reason="Local assignment review",
                payload=self._assignment_binding(
                    view, command.availability_confirmed, command.skills_confirmed
                ),
                idempotency_key=self._assignment_key(view),
                correlation_id=str(row.id),
                status=ApprovalStatus(command.decision),
                created_at=now,
                expires_at=expiry,
                decided_by=str(actor.user_id),
                decided_at=now,
                decision_note=command.reason,
            )
            saved = ApprovalRequestRecord(
                id=UUID(request.approval_id),
                organization_id=row.organization_id,
                tool_name=request.tool_name,
                action_category=request.action_category,
                requested_by=request.requested_by,
                requested_by_agent=None,
                reason=request.reason,
                payload=request.payload,
                idempotency_key=request.idempotency_key,
                correlation_id=request.correlation_id,
                status=request.status,
                expires_at=request.expires_at,
                decided_by_user_id=actor.user_id,
                decided_at=now,
                decision_note=command.reason,
            )
            session.add(saved)
            session.add(
                AuditLog(
                    organization_id=row.organization_id,
                    actor=str(actor.user_id),
                    action="facilities.assignment_reviewed",
                    resource_type="facilities_incident",
                    resource_id=str(row.id),
                    outcome=command.decision,
                    details={
                        "work_order_id": str(order.id),
                        "assignment_review_id": str(saved.id),
                        "version": row.version,
                        "assignee_id": str(order.assignee_id),
                        "dispatch_authorized": False,
                    },
                )
            )
            await session.flush()
            fresh = await self._view(session, actor, row, order)
            current = await self._assignment_reviewer_current(
                session, fresh, saved.decided_by_user_id
            )
            snapshot = self._assignment_snapshot(
                fresh, saved, await self._decision_now(session), current
            )
            if command.decision == "approved" and not snapshot.current:
                raise ConflictError("Assignment scope changed before commit")
            return snapshot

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
            self._draft_proof(row, saved, review.proposed_action),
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
