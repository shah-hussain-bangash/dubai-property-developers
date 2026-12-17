"""One-shot local reference delivery; existing attempts only reconcile by read."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from core.security.organization_membership import valid_id
from integrations.maintenance.client import ReferenceMaintenanceClient
from integrations.maintenance.contracts import (
    DeliveryOutcome,
    ReferenceOrder,
    ReferenceReceipt,
    validate_receipt,
)


@dataclass(frozen=True, slots=True)
class ReferenceAttempt:
    id: UUID
    owner: UUID
    order: ReferenceOrder
    new: bool
    receipt: ReferenceReceipt | None = None


class ReferenceAttempts(Protocol):
    async def begin(self) -> ReferenceAttempt: ...
    async def authorize(self, attempt: ReferenceAttempt) -> ReferenceReceipt | None: ...
    async def record(
        self, attempt: ReferenceAttempt, outcome: DeliveryOutcome
    ) -> DeliveryOutcome: ...


async def deliver_reference(
    attempts: ReferenceAttempts, receiver: ReferenceMaintenanceClient
) -> DeliveryOutcome:
    if not isinstance(receiver, ReferenceMaintenanceClient):
        raise ValueError("Explicit local reference client required")
    attempt = await attempts.begin()
    if not isinstance(attempt, ReferenceAttempt) or type(attempt.new) is not bool:
        raise ValueError("Durable reference attempt required")
    valid_id(attempt.id)
    valid_id(attempt.owner)
    order = ReferenceOrder.model_validate(attempt.order.model_dump())
    if order.organization_id != receiver.org:
        raise ValueError("Reference receiver organization mismatch")
    if attempt.receipt is not None:
        receipt = ReferenceReceipt.model_validate(attempt.receipt.model_dump())
        validate_receipt(order, receipt)
        return DeliveryOutcome(state="confirmed_reference", receipt=receipt)
    # Recheck current permission immediately before I/O. Receipt persistence rechecks it again.
    completed = await attempts.authorize(attempt)
    if completed is not None:
        completed = ReferenceReceipt.model_validate(completed.model_dump())
        validate_receipt(order, completed)
        return DeliveryOutcome(state="confirmed_reference", receipt=completed)
    outcome = await (receiver.deliver(order) if attempt.new else receiver.reconcile(order))
    outcome = DeliveryOutcome.model_validate(outcome.model_dump())
    if outcome.state == "confirmed_reference":
        if outcome.receipt is None:
            raise ValueError("A confirmed reference requires its bound receipt")
        validate_receipt(order, outcome.receipt)
    elif outcome.receipt is not None:
        raise ValueError("Unconfirmed reference cannot carry a receipt")
    return await attempts.record(attempt, outcome)
