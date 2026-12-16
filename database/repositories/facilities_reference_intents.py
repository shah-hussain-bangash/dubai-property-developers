"""Atomic held reference intent, reusing encrypted jobs/outbox; no sender or API activation."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid5

import sqlalchemy as sa

from apps.worker.jobs.envelope import JobEnvelope
from core.exceptions.errors import ConflictError
from core.security.account_contracts import SessionFactory
from core.security.job_encryption import JobEnvelopeCipher
from core.security.organization_membership import SessionMembershipActor
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.models.identity import Organization
from database.models.job_outbox import JobOutbox
from database.repositories.facilities_intake import SessionAuthority
from database.repositories.facilities_work_orders import FacilitiesWorkOrders
from database.repositories.postgres_job_outbox_store import PostgresJobOutboxStore
from integrations.maintenance.contracts import ReferenceOrder, order_digest
from schemas.facilities.reference_delivery import PrepareReferenceIntent


@dataclass(frozen=True, slots=True)
class ReferenceIntentSnapshot:
    source_reference: UUID
    organization_id: UUID
    incident_id: UUID
    work_order_id: UUID
    assignment_review_id: UUID
    request_digest: str
    approval_expires_at: datetime
    status: str = "held_reference"
    operational_dispatch: bool = False


class FacilitiesReferenceIntents(FacilitiesWorkOrders):
    def __init__(
        self,
        factory: SessionFactory,
        *,
        environment: str,
        session_authority: SessionAuthority,
        cipher: JobEnvelopeCipher,
    ):
        super().__init__(factory, environment=environment, session_authority=session_authority)
        if not isinstance(cipher, JobEnvelopeCipher):
            raise ValueError("Explicit reference outbox encryption required")
        self._publisher = PostgresJobOutboxStore(factory, cipher)

    async def prepare_reference(
        self, actor: SessionMembershipActor, incident_id: UUID, command: PrepareReferenceIntent
    ) -> ReferenceIntentSnapshot:
        if not isinstance(command, PrepareReferenceIntent):
            raise ValueError("Validated reference intent command required")
        command = PrepareReferenceIntent.model_validate(command.model_dump())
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
                raise ConflictError("Reload current report and reviewed work order")
            view = await self._view(session, actor, row, order)
            if view.draft_proof != command.draft_proof:
                raise ConflictError("Reviewed draft changed")
            saved = await session.scalar(
                sa.select(ApprovalRequestRecord).where(
                    ApprovalRequestRecord.organization_id == row.organization_id,
                    ApprovalRequestRecord.idempotency_key == self._assignment_key(view),
                )
            )
            if saved is None or saved.id != command.assignment_review_id:
                raise ConflictError("Exact assignment review required")
            reviewer_current = await self._assignment_reviewer_current(
                session, view, saved.decided_by_user_id
            )
            decision = self._assignment_snapshot(
                view, saved, await self._decision_now(session), reviewer_current
            )
            if not decision.current:
                raise ConflictError("Current source, assignment and assignee scope required")
            # One stable reservation per exact work order; retries do not generate new intent IDs.
            source = uuid5(row.organization_id, "facilities:maintenance-reference:" + str(order.id))
            request = ReferenceOrder(
                mode="reference",
                operational_dispatch=False,
                organization_id=row.organization_id,
                source_reference=source,
                work_order_id=order.id,
                incident_id=row.id,
                incident_version=row.version,
                location_id=row.location_id,
                assignee_id=order.assignee_id,
                assignment_review_id=saved.id,
                draft_proof=view.draft_proof,
                proposed_action=view.proposed_action,
            )
            slug = await session.scalar(
                sa.select(Organization.slug).where(Organization.id == row.organization_id)
            )
            if not slug:
                raise ConflictError("Current organization unavailable")
            envelope = JobEnvelope(
                job_id=str(source),
                job_type="facilities.maintenance_reference.v1",
                tenant_id=slug,
                payload=request.model_dump(mode="json"),
                max_attempts=1,
                correlation_id=str(row.id),
                enqueued_at=decision.decided_at,
            )
            existing = await session.scalar(
                sa.select(JobOutbox.id).where(
                    JobOutbox.organization_id == row.organization_id,
                    JobOutbox.job_id == str(source),
                )
            )
            await self._publisher.hold_reference(session, envelope)
            if existing is None:
                session.add(
                    AuditLog(
                        organization_id=row.organization_id,
                        actor=str(actor.user_id),
                        action="facilities.reference_intent_prepared",
                        resource_type="facilities_incident",
                        resource_id=str(row.id),
                        outcome="held_reference",
                        details={
                            "source_reference": str(source),
                            "work_order_id": str(order.id),
                            "assignment_review_id": str(saved.id),
                            "version": row.version,
                            "request_digest": order_digest(request),
                            "operational_dispatch": False,
                        },
                    )
                )
            await session.flush()
            # Recheck current expiry/scope after persistence; any failure rolls back records/audit.
            fresh = await self._view(session, actor, row, order)
            current = await self._assignment_reviewer_current(
                session, fresh, saved.decided_by_user_id
            )
            if not self._assignment_snapshot(
                fresh, saved, await self._decision_now(session), current
            ).current:
                raise ConflictError("Reference approval changed before commit")
            return ReferenceIntentSnapshot(
                source,
                row.organization_id,
                row.id,
                order.id,
                saved.id,
                order_digest(request),
                decision.expires_at,
            )
