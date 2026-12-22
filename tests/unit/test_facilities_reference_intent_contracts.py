"""Reference preparation cannot be mistaken for operational dispatch authorization."""

from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from apps.worker.jobs.envelope import JobEnvelope
from core.security.job_encryption import JobEnvelopeCipher
from database.repositories.facilities_reference_intents import FacilitiesReferenceIntents
from database.repositories.postgres_job_outbox_store import PostgresJobOutboxStore
from schemas.facilities.reference_delivery import PrepareReferenceIntent


def command(**changes):
    return PrepareReferenceIntent.model_validate(
        {
            "work_order_id": uuid4(),
            "assignment_review_id": uuid4(),
            "version": 1,
            "draft_proof": "1" * 64,
            "reference_only_confirmed": True,
            **changes,
        }
    )


@pytest.mark.parametrize(
    "change",
    [
        {"reference_only_confirmed": False},
        {"reference_only_confirmed": 1},
        {"reference_only_confirmed": "true"},
        {"version": True},
        {"version": 0},
        {"work_order_id": UUID(int=0)},
        {"assignment_review_id": UUID(int=0)},
        {"draft_proof": "bad"},
        {"dispatch_authorized": True},
    ],
)
def test_reference_intent_requires_explicit_strict_current_binding(change):
    with pytest.raises(ValidationError):
        command(**change)


@pytest.mark.asyncio
async def test_reserved_reference_type_cannot_use_normal_publication():
    factory = Mock(side_effect=AssertionError("No transaction may open"))
    store = PostgresJobOutboxStore(factory, Mock())
    with pytest.raises(ValueError, match="remain held"):
        await store.publish(
            JobEnvelope(job_type="facilities.maintenance_reference.v1", tenant_id="fictional")
        )
    factory.assert_not_called()


@pytest.mark.asyncio
async def test_held_reference_requires_caller_transaction_and_typed_preparation():
    factory = Mock(side_effect=AssertionError("No transaction may open"))
    authority = Mock()
    cipher = JobEnvelopeCipher({"ephemeral": b"x" * 32}, "ephemeral")
    store = FacilitiesReferenceIntents(
        factory, environment="test", session_authority=authority, cipher=cipher
    )
    session = Mock()
    session.in_transaction.return_value = False
    with pytest.raises(ValueError, match="Caller-owned"):
        await store._publisher.hold_reference(
            session, JobEnvelope(job_type="x", tenant_id="fictional")
        )
    with pytest.raises(ValueError, match="Validated"):
        await store.prepare_reference(Mock(), uuid4(), {})
    with pytest.raises(ValueError):
        FacilitiesReferenceIntents(
            factory, environment="production", session_authority=authority, cipher=cipher
        )
    with pytest.raises(ValueError, match="encryption"):
        FacilitiesReferenceIntents(
            factory, environment="test", session_authority=authority, cipher=None
        )
    factory.assert_not_called()
