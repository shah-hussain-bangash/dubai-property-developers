"""Durable reference attempts/receipts; no portal, queue release or operational dispatch."""

import base64
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from apps.worker.jobs.envelope import JobEnvelope
from core.exceptions.errors import ConflictError
from core.security.job_encryption import JobEnvelopeCipher
from core.security.organization_membership import SessionMembershipActor
from database.models.governance import AuditLog
from database.models.identity import Organization
from database.models.job_outbox import JobOutbox
from database.models.tool_execution import ToolExecutionLedger
from database.repositories.facilities_reference_intents import FacilitiesReferenceIntents
from integrations.maintenance.contracts import (
    DeliveryOutcome,
    ReferenceOrder,
    ReferenceReceipt,
    order_digest,
    validate_receipt,
)
from integrations.maintenance.delivery import ReferenceAttempt
from schemas.facilities.reference_delivery import PrepareReferenceIntent

TOOL = "facilities.maintenance_reference_delivery.v1"


def decode_reference_receipt(
    cipher: JobEnvelopeCipher,
    row: ToolExecutionLedger,
    order: ReferenceOrder,
    slug: str,
) -> ReferenceReceipt | None:
    if row.state != "completed":
        if row.result_json is not None:
            raise ConflictError("Unconfirmed reference receipt unavailable")
        return None
    data = row.result_json
    if not isinstance(data, dict) or set(data) != {"ciphertext", "key_id"}:
        raise ConflictError("Saved reference receipt unavailable")
    job = cipher.decrypt(
        base64.b64decode(data["ciphertext"], validate=True),
        data["key_id"],
        tenant_id=slug,
        job_id=str(order.source_reference),
    )
    if job.job_type != "facilities.maintenance_reference_receipt.v1":
        raise ConflictError("Saved reference receipt purpose unavailable")
    receipt = ReferenceReceipt.model_validate(job.payload)
    validate_receipt(order, receipt)
    return receipt


class FacilitiesReferenceDelivery(FacilitiesReferenceIntents):
    def attempts(
        self, actor: SessionMembershipActor, incident_id: UUID, command: PrepareReferenceIntent
    ) -> "BoundReferenceAttempts":
        if not isinstance(command, PrepareReferenceIntent):
            raise ValueError("Validated reference intent command required")
        return BoundReferenceAttempts(
            self, actor, incident_id, PrepareReferenceIntent.model_validate(command.model_dump())
        )


class BoundReferenceAttempts:
    def __init__(
        self,
        store: FacilitiesReferenceDelivery,
        actor: SessionMembershipActor,
        incident: UUID,
        command: PrepareReferenceIntent,
    ):
        self.store, self.actor, self.incident, self.command = store, actor, incident, command

    async def _context(self, session: AsyncSession) -> tuple[ReferenceOrder, str]:
        saved = await self.store._prepare_reference(
            session, self.actor, self.incident, self.command
        )
        outbox = await session.scalar(
            sa.select(JobOutbox).where(
                JobOutbox.organization_id == saved.organization_id,
                JobOutbox.job_id == str(saved.source_reference),
            )
        )
        slug = await session.scalar(
            sa.select(Organization.slug).where(
                Organization.id == saved.organization_id,
            )
        )
        if outbox is None or not slug or outbox.status != "held_reference":
            raise ConflictError("Held reference intent unavailable")
        job = self.store._publisher.cipher.decrypt(
            outbox.payload_ciphertext,
            outbox.encryption_key_id,
            tenant_id=slug,
            job_id=str(saved.source_reference),
        )
        order = ReferenceOrder.model_validate(job.payload)
        if order_digest(order) != saved.request_digest:
            raise ConflictError("Held reference request changed")
        return order, slug

    async def _ledger(
        self, session: AsyncSession, order: ReferenceOrder
    ) -> ToolExecutionLedger | None:
        return await session.scalar(
            sa.select(ToolExecutionLedger)
            .where(
                ToolExecutionLedger.organization_id == order.organization_id,
                ToolExecutionLedger.idempotency_key
                == "facilities:reference_delivery:" + str(order.source_reference),
            )
            .with_for_update()
        )

    @staticmethod
    def _binding(row: ToolExecutionLedger, order: ReferenceOrder) -> None:
        if (
            row.tool_name != TOOL
            or row.request_fingerprint != order_digest(order)
            or row.state not in {"in_progress", "uncertain", "completed"}
        ):
            raise ConflictError("Reference attempt binding unavailable")

    def _receipt(
        self, row: ToolExecutionLedger, order: ReferenceOrder, slug: str
    ) -> ReferenceReceipt | None:
        return decode_reference_receipt(self.store._publisher.cipher, row, order, slug)

    def _audit(
        self, session: AsyncSession, row: ToolExecutionLedger, order: ReferenceOrder
    ) -> None:
        session.add(
            AuditLog(
                organization_id=order.organization_id,
                actor=str(self.actor.user_id),
                action="facilities.reference_attempt_" + row.state,
                resource_type="facilities_incident",
                resource_id=str(order.incident_id),
                outcome=row.state,
                details={
                    "attempt_id": str(row.id),
                    "source_reference": str(order.source_reference),
                    "request_digest": order_digest(order),
                    "operational_dispatch": False,
                },
            )
        )

    async def begin(self) -> ReferenceAttempt:
        async with self.store._transaction(self.actor) as session:
            order, slug = await self._context(session)
            row = await self._ledger(session, order)
            new = row is None
            if row is None:
                row = ToolExecutionLedger(
                    id=uuid4(),
                    organization_id=order.organization_id,
                    idempotency_key="facilities:reference_delivery:" + str(order.source_reference),
                    tool_name=TOOL,
                    request_fingerprint=order_digest(order),
                    state="in_progress",
                    owner_token=uuid4().hex,
                    claimed_at=await self.store._decision_now(session),
                )
                session.add(row)
                self._audit(session, row, order)
            self._binding(row, order)
            return ReferenceAttempt(
                row.id, UUID(row.owner_token), order, new, self._receipt(row, order, slug)
            )

    async def authorize(self, attempt: ReferenceAttempt) -> ReferenceReceipt | None:
        async with self.store._transaction(self.actor) as session:
            order, slug = await self._context(session)
            row = await self._ledger(session, order)
            row = self._owned(row, order, attempt)
            return self._receipt(row, order, slug)

    def _owned(
        self, row: ToolExecutionLedger | None, order: ReferenceOrder, attempt: ReferenceAttempt
    ) -> ToolExecutionLedger:
        if (
            row is None
            or row.id != attempt.id
            or row.owner_token != attempt.owner.hex
            or order != attempt.order
        ):
            raise ConflictError("Reference attempt ownership changed")
        self._binding(row, order)
        return row

    async def record(self, attempt: ReferenceAttempt, outcome: DeliveryOutcome) -> DeliveryOutcome:
        outcome = DeliveryOutcome.model_validate(outcome.model_dump())
        async with self.store._transaction(self.actor) as session:
            order, slug = await self._context(session)
            row = self._owned(await self._ledger(session, order), order, attempt)
            receipt = self._receipt(row, order, slug)
            if receipt is not None:
                if outcome.receipt is not None and outcome.receipt != receipt:
                    raise ConflictError("Reference receipt cannot be replaced")
                return DeliveryOutcome(state="confirmed_reference", receipt=receipt)
            old_state = row.state
            if outcome.state == "confirmed_reference":
                if outcome.receipt is None:
                    raise ConflictError("Confirmed reference receipt required")
                validate_receipt(order, outcome.receipt)
                job = JobEnvelope(
                    job_id=str(order.source_reference),
                    tenant_id=slug,
                    job_type="facilities.maintenance_reference_receipt.v1",
                    payload=outcome.receipt.model_dump(mode="json"),
                    max_attempts=1,
                    correlation_id=str(order.incident_id),
                    enqueued_at=row.claimed_at,
                )
                ciphertext, key_id = self.store._publisher.cipher.encrypt(job)
                row.result_json = {
                    "ciphertext": base64.b64encode(ciphertext).decode(),
                    "key_id": key_id,
                }
                row.state, row.completed_at = "completed", await self.store._decision_now(session)
            else:
                if outcome.receipt is not None:
                    raise ConflictError("Unconfirmed receipt forbidden")
                row.state = "uncertain"
            if row.state != old_state:
                self._audit(session, row, order)
            return outcome
