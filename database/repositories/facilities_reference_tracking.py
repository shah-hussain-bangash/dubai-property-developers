"""Staff-only saved reference status projection: no intent creation or receiver I/O."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid5

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import ConflictError
from core.security.account_contracts import SessionFactory
from core.security.job_encryption import JobEnvelopeCipher
from core.security.organization_membership import SessionMembershipActor
from database.models.facilities import FacilitiesIncident
from database.models.governance import ApprovalRequestRecord
from database.models.identity import Organization
from database.models.tool_execution import ToolExecutionLedger
from database.repositories.facilities_intake import SessionAuthority
from database.repositories.facilities_reference_delivery import (
    BoundReferenceAttempts,
    decode_reference_receipt,
)
from database.repositories.facilities_work_orders import FacilitiesWorkOrders
from integrations.maintenance.contracts import ReferenceOrder


@dataclass(frozen=True, slots=True)
class ReferenceTracking:
    incident_id: UUID
    organization_id: UUID
    current_version: int
    work_order_id: UUID | None
    source_reference: UUID | None
    source_current: bool
    state: str
    receipt_id: UUID | None = None
    received_at: datetime | None = None


def receipt_projection(
    view: ReferenceTracking,
    row: ToolExecutionLedger,
    order: ReferenceOrder,
    cipher: JobEnvelopeCipher | None,
    slug: str,
) -> ReferenceTracking:
    from dataclasses import replace

    BoundReferenceAttempts._binding(row, order)
    if row.state != "completed":
        if row.result_json is not None:
            raise ConflictError("Unconfirmed reference receipt unavailable")
        return replace(view, state="unresolved" if row.state == "in_progress" else "uncertain")
    if cipher is None:
        return replace(view, state="receipt_locked")
    receipt = decode_reference_receipt(cipher, row, order, slug)
    if receipt is None:
        raise ConflictError("Completed reference receipt unavailable")
    return replace(
        view,
        state="reference_received",
        receipt_id=receipt.external_order_id,
        received_at=receipt.received_at,
    )


class FacilitiesReferenceTracking(FacilitiesWorkOrders):
    def __init__(
        self,
        factory: SessionFactory,
        *,
        environment: str,
        session_authority: SessionAuthority,
        cipher: JobEnvelopeCipher | None = None,
    ):
        super().__init__(factory, environment=environment, session_authority=session_authority)
        if cipher is not None and not isinstance(cipher, JobEnvelopeCipher):
            raise ValueError("Explicit reference receipt cipher required")
        self._receipt_cipher = cipher

    async def tracking(self, actor: SessionMembershipActor, incident_id: UUID) -> ReferenceTracking:
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(session, actor, row.location_id, "review")
            return await self._tracking_view(session, actor, row)

    async def _tracking_view(
        self, session: AsyncSession, actor: SessionMembershipActor, row: FacilitiesIncident
    ) -> ReferenceTracking:
        order = await self._order(session, row)
        blank = ReferenceTracking(
            row.id, row.organization_id, row.version, None, None, False, "not_prepared"
        )
        if order is None:
            return blank
        source = uuid5(row.organization_id, "facilities:maintenance-reference:" + str(order.id))
        view = await self._view(session, actor, row, order)
        review = await session.scalar(
            sa.select(ApprovalRequestRecord).where(
                ApprovalRequestRecord.organization_id == row.organization_id,
                ApprovalRequestRecord.idempotency_key == self._assignment_key(view),
            )
        )
        current = False
        if review is not None:
            current = self._assignment_snapshot(
                view,
                review,
                await self._decision_now(session),
                await self._assignment_reviewer_current(session, view, review.decided_by_user_id),
            ).current
        projected = ReferenceTracking(
            row.id, row.organization_id, row.version, order.id, source, current, "not_attempted"
        )
        attempt = await session.scalar(
            sa.select(ToolExecutionLedger).where(
                ToolExecutionLedger.organization_id == row.organization_id,
                ToolExecutionLedger.idempotency_key
                == "facilities:reference_delivery:" + str(source),
            )
        )
        if attempt is None:
            return projected
        if review is None:
            raise ConflictError("Reference assignment binding unavailable")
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
            assignment_review_id=review.id,
            draft_proof=view.draft_proof,
            proposed_action=view.proposed_action,
        )
        slug = await session.scalar(
            sa.select(Organization.slug).where(Organization.id == row.organization_id)
        )
        if not slug:
            raise ConflictError("Reference organization unavailable")
        return receipt_projection(projected, attempt, request, self._receipt_cipher, slug)
