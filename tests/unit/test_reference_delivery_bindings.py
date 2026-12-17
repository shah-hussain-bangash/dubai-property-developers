"""Receipt encryption and durable-ledger binding validation without database substitutes."""

import base64
import os
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from apps.worker.jobs.envelope import JobEnvelope
from core.exceptions.errors import ConflictError
from core.security.job_encryption import JobEnvelopeCipher
from database.models.tool_execution import ToolExecutionLedger
from database.repositories.facilities_reference_delivery import TOOL, FacilitiesReferenceDelivery
from integrations.maintenance.contracts import order_digest
from integrations.maintenance.delivery import ReferenceAttempt
from schemas.facilities.reference_delivery import PrepareReferenceIntent
from tests.unit.test_maintenance_reference import receiver as receiver


def bound(c):
    store = FacilitiesReferenceDelivery(
        Mock(),
        environment="test",
        session_authority=Mock(),
        cipher=JobEnvelopeCipher({"ephemeral": os.urandom(32)}, "ephemeral"),
    )
    command = PrepareReferenceIntent(
        work_order_id=c.item.work_order_id,
        assignment_review_id=c.item.assignment_review_id,
        version=c.item.incident_version,
        draft_proof=c.item.draft_proof,
        reference_only_confirmed=True,
    )
    return store.attempts(Mock(), c.item.incident_id, command)


def row(c, **values):
    return ToolExecutionLedger(
        id=uuid4(),
        tool_name=TOOL,
        state="in_progress",
        request_fingerprint=order_digest(c.item),
        owner_token=uuid4().hex,
        claimed_at=datetime.now(UTC),
        **values,
    )


@pytest.mark.parametrize(
    "kind", ["tool", "fingerprint", "state", "missing", "owner", "identity", "order"]
)
def test_reference_attempt_metadata_cannot_be_rebound(receiver, kind):
    b = bound(receiver)
    saved = row(receiver)
    attempt = ReferenceAttempt(saved.id, UUID(saved.owner_token), receiver.item, False)
    if kind in {"tool", "fingerprint", "state"}:
        setattr(
            saved,
            {"tool": "tool_name", "fingerprint": "request_fingerprint", "state": "state"}[kind],
            "invalid",
        )
    elif kind == "missing":
        saved = None
    elif kind == "owner":
        saved.owner_token = uuid4().hex
    elif kind == "identity":
        saved.id = uuid4()
    else:
        attempt = ReferenceAttempt(
            saved.id,
            attempt.owner,
            receiver.item.model_copy(update={"proposed_action": "Different action"}),
            False,
        )
    with pytest.raises(ConflictError):
        b._owned(saved, receiver.item, attempt)


@pytest.mark.parametrize(
    "kind",
    ["valid", "pending", "unexpected_result", "missing_result", "corrupt", "purpose", "binding"],
)
def test_saved_reference_receipts_require_authenticated_purpose_and_request_binding(receiver, kind):
    b = bound(receiver)
    saved = row(receiver)
    receipt = receiver.store.accept(receiver.item)
    if kind == "pending":
        assert b._receipt(saved, receiver.item, "fictional") is None
        return
    if kind == "unexpected_result":
        saved.result_json = {"unexpected": True}
    else:
        saved.state = "completed"
        if kind != "missing_result":
            if kind == "binding":
                receipt = receipt.model_copy(update={"work_order_id": uuid4()})
            job = JobEnvelope(
                job_id=str(receiver.item.source_reference),
                tenant_id="fictional",
                job_type="wrong"
                if kind == "purpose"
                else "facilities.maintenance_reference_receipt.v1",
                payload=receipt.model_dump(mode="json"),
            )
            ciphertext, key = b.store._publisher.cipher.encrypt(job)
            saved.result_json = {
                "ciphertext": base64.b64encode(
                    b"bad" if kind == "corrupt" else ciphertext
                ).decode(),
                "key_id": key,
            }
    if kind == "valid":
        assert b._receipt(saved, receiver.item, "fictional") == receipt
    else:
        with pytest.raises((ConflictError, ValueError)):
            b._receipt(saved, receiver.item, "fictional")


def test_delivery_binding_requires_typed_confirmed_command(receiver):
    b = bound(receiver)
    with pytest.raises(ValueError):
        b.store.attempts(Mock(), receiver.item.incident_id, {})


def test_reference_attempt_audit_excludes_proposed_action_and_owner_secret(receiver):
    b = bound(receiver)
    b.actor.user_id = uuid4()
    saved = row(receiver)
    session = Mock()
    b._audit(session, saved, receiver.item)
    event = session.add.call_args.args[0]
    assert event.action == "facilities.reference_attempt_in_progress"
    assert event.details["operational_dispatch"] is False
    assert event.details["request_digest"] == order_digest(receiver.item)
    assert receiver.item.proposed_action not in str(event.details)
    assert saved.owner_token not in str(event.details)
