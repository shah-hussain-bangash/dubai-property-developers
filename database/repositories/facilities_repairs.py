"""Durable fictional repair attestations; no HTTP registration or incident closure."""

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthorizationError, ConflictError
from core.security.organization_membership import SessionMembershipActor
from database.models.facilities import FacilitiesWorkOrder
from database.models.facilities_repair import FacilitiesRepair
from database.models.governance import AuditLog
from database.repositories.facilities_reference_tracking import (
    FacilitiesReferenceTracking,
    ReferenceTracking,
)
from schemas.facilities.repairs import SubmitRepair, VerifyRepair


@dataclass(frozen=True, slots=True)
class RepairSnapshot:
    id: UUID
    organization_id: UUID
    work_order_id: UUID
    incident_version: int
    receipt_id: UUID
    sequence: int
    submitted_by: UUID
    notes: str = field(repr=False)
    evidence_note: str = field(repr=False)
    status: str
    submitted_at: datetime
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    reason: str | None = field(repr=False)


@dataclass(frozen=True, slots=True)
class RepairWorkspaceView:
    incident_id: UUID
    organization_id: UUID
    current_version: int
    work_order_id: UUID
    receipt_id: UUID
    may_submit: bool
    may_verify: bool
    latest: RepairSnapshot | None


class FacilitiesRepairs(FacilitiesReferenceTracking):
    async def workspace_view(
        self, actor: SessionMembershipActor, incident_id: UUID
    ) -> RepairWorkspaceView:
        async with self._transaction(actor) as session:
            order, tracking = await self._repair_context(
                session, actor, incident_id, worker=None, write=False
            )
            incident = await self._incident(session, actor, incident_id)
            latest = await self._latest_repair(session, actor.organization_id, order.id)
            current = tracking.source_current and incident.status == "reported"
            worker = order.assignee_id == actor.user_id
            assert tracking.receipt_id is not None
            return RepairWorkspaceView(
                incident_id,
                actor.organization_id,
                order.incident_version,
                order.id,
                tracking.receipt_id,
                current
                and worker
                and (latest is None or (latest.status == "rejected" and latest.sequence < 50)),
                current and not worker and latest is not None and latest.status == "submitted",
                self._repair_view(latest) if latest is not None else None,
            )

    @staticmethod
    def _repair_view(row: FacilitiesRepair) -> RepairSnapshot:
        return RepairSnapshot(
            row.id,
            row.organization_id,
            row.work_order_id,
            row.incident_version,
            row.receipt_id,
            row.sequence,
            row.submitted_by,
            row.notes,
            row.evidence_note,
            row.status,
            row.submitted_at,
            row.reviewed_by,
            row.reviewed_at,
            row.reason,
        )

    async def _repair_context(
        self,
        session: AsyncSession,
        actor: SessionMembershipActor,
        incident_id: UUID,
        *,
        worker: bool | None,
        write: bool,
    ) -> tuple[FacilitiesWorkOrder, ReferenceTracking]:
        row = await self._incident(session, actor, incident_id)
        order = await self._order(session, row)
        if order is None:
            raise ConflictError("Current saved work order required")
        is_worker = order.assignee_id == actor.user_id
        if worker is True and not is_worker:
            raise AuthorizationError("Only the assigned worker may submit repair notes")
        await self._scope(
            session,
            actor,
            row.location_id,
            "work" if (worker is True or (worker is None and is_worker)) else "review",
        )
        view = await self._view(session, actor, row, order)
        if is_worker and not view.assignee_scope_current:
            raise AuthorizationError("Current assigned-worker scope required")
        tracking = await self._tracking_view(session, actor, row)
        if tracking.state != "reference_received" or tracking.receipt_id is None:
            raise ConflictError("Authenticated fictional reference receipt required")
        if write and (not tracking.source_current or row.status != "reported"):
            raise ConflictError("Current report, approval and assignment required")
        return order, tracking

    @staticmethod
    async def _latest_repair(
        session: AsyncSession, org: UUID, order: UUID
    ) -> FacilitiesRepair | None:
        return await session.scalar(
            sa.select(FacilitiesRepair)
            .where(
                FacilitiesRepair.organization_id == org,
                FacilitiesRepair.work_order_id == order,
            )
            .order_by(FacilitiesRepair.sequence.desc())
            .limit(1)
        )

    @staticmethod
    def _repair_binding(
        order: FacilitiesWorkOrder,
        tracking: ReferenceTracking,
        command: SubmitRepair | VerifyRepair,
    ) -> None:
        if (
            command.work_order_id != order.id
            or command.version != order.incident_version
            or command.receipt_id != tracking.receipt_id
        ):
            raise ConflictError("Repair work-order, version or receipt binding changed")

    @staticmethod
    def _repair_audit(
        session: AsyncSession,
        actor: SessionMembershipActor,
        incident_id: UUID,
        row: FacilitiesRepair,
    ) -> None:
        session.add(
            AuditLog(
                organization_id=actor.organization_id,
                actor=str(actor.user_id),
                action="facilities.reference_repair_" + row.status,
                resource_type="facilities_incident",
                resource_id=str(incident_id),
                outcome=row.status,
                details={
                    "submission_id": str(row.id),
                    "work_order_id": str(row.work_order_id),
                    "version": row.incident_version,
                    "sequence": row.sequence,
                    "operational_dispatch": False,
                    "incident_closed": False,
                },
            )
        )

    async def latest(
        self, actor: SessionMembershipActor, incident_id: UUID
    ) -> RepairSnapshot | None:
        async with self._transaction(actor) as session:
            order, _ = await self._repair_context(
                session, actor, incident_id, worker=None, write=False
            )
            row = await self._latest_repair(session, actor.organization_id, order.id)
            return self._repair_view(row) if row is not None else None

    async def submit(
        self, actor: SessionMembershipActor, incident_id: UUID, command: SubmitRepair
    ) -> RepairSnapshot:
        if not isinstance(command, SubmitRepair):
            raise ValueError("Validated fictional repair submission required")
        command = SubmitRepair.model_validate(command.model_dump())
        digest = sha256(command.model_dump_json(exclude={"request_id"}).encode()).hexdigest()
        async with self._transaction(actor) as session:
            order, tracking = await self._repair_context(
                session, actor, incident_id, worker=True, write=True
            )
            self._repair_binding(order, tracking, command)
            saved = await session.scalar(
                sa.select(FacilitiesRepair).where(
                    FacilitiesRepair.organization_id == actor.organization_id,
                    FacilitiesRepair.submitted_by == actor.user_id,
                    FacilitiesRepair.request_id == command.request_id,
                )
            )
            if saved is not None:
                if saved.input_digest != digest or saved.work_order_id != order.id:
                    raise ConflictError("Repair request reference already has different content")
                return self._repair_view(saved)
            previous = await self._latest_repair(session, actor.organization_id, order.id)
            if previous is not None and (previous.status != "rejected" or previous.sequence >= 50):
                raise ConflictError("Current repair requires review or is already verified")
            now = await self._decision_now(session)
            saved = FacilitiesRepair(
                id=uuid4(),
                organization_id=actor.organization_id,
                work_order_id=order.id,
                incident_version=order.incident_version,
                receipt_id=command.receipt_id,
                sequence=previous.sequence + 1 if previous is not None else 1,
                submitted_by=actor.user_id,
                request_id=command.request_id,
                input_digest=digest,
                notes=command.notes,
                evidence_note=command.evidence_note,
                status="submitted",
                submitted_at=now,
            )
            session.add(saved)
            self._repair_audit(session, actor, incident_id, saved)
            await session.flush()
            return self._repair_view(saved)

    async def verify(
        self, actor: SessionMembershipActor, incident_id: UUID, command: VerifyRepair
    ) -> RepairSnapshot:
        if not isinstance(command, VerifyRepair):
            raise ValueError("Validated fictional repair verification required")
        command = VerifyRepair.model_validate(command.model_dump())
        async with self._transaction(actor) as session:
            order, tracking = await self._repair_context(
                session, actor, incident_id, worker=False, write=True
            )
            self._repair_binding(order, tracking, command)
            saved = await session.scalar(
                sa.select(FacilitiesRepair).where(
                    FacilitiesRepair.organization_id == actor.organization_id,
                    FacilitiesRepair.work_order_id == order.id,
                    FacilitiesRepair.id == command.submission_id,
                )
            )
            if (
                saved is None
                or saved.receipt_id != tracking.receipt_id
                or saved.incident_version != order.incident_version
            ):
                raise ConflictError("Current repair submission unavailable")
            if saved.submitted_by == actor.user_id:
                raise AuthorizationError("A separate supervisor must verify repair notes")
            if saved.status != "submitted":
                if (
                    saved.reviewed_by != actor.user_id
                    or saved.status != command.decision
                    or saved.reason != command.reason
                ):
                    raise ConflictError("Repair already has an immutable supervisor verdict")
                return self._repair_view(saved)
            latest = await self._latest_repair(session, actor.organization_id, order.id)
            if latest is None or latest.id != saved.id:
                raise ConflictError("Review the latest repair submission")
            saved.status, saved.reason = command.decision, command.reason
            saved.reviewed_by, saved.reviewed_at = actor.user_id, await self._decision_now(session)
            self._repair_audit(session, actor, incident_id, saved)
            await session.flush()
            return self._repair_view(saved)
