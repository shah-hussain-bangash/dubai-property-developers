"""Repair lifecycle decisions without a database; real authorization has DB regressions."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from core.exceptions.errors import AuthorizationError, ConflictError
from core.security.organization_membership import SessionMembershipActor
from database.models.facilities_repair import FacilitiesRepair
from database.repositories.facilities_repairs import FacilitiesRepairs
from schemas.facilities.repairs import SubmitRepair, VerifyRepair


@pytest.fixture
def repairs():
    worker = SessionMembershipActor(uuid4(), uuid4(), 1, uuid4())
    reviewer = SessionMembershipActor(worker.organization_id, uuid4(), 1, uuid4())
    order = SimpleNamespace(id=uuid4(), incident_version=1, assignee_id=worker.user_id)
    tracking = SimpleNamespace(receipt_id=uuid4(), state="reference_received", source_current=True)
    repo = FacilitiesRepairs(Mock(), environment="test", session_authority=AsyncMock())
    session = SimpleNamespace(scalar=AsyncMock(return_value=None), add=Mock(), flush=AsyncMock())

    @asynccontextmanager
    async def transaction(actor):
        yield session

    repo._transaction = transaction
    repo._repair_context = AsyncMock(return_value=(order, tracking))
    repo._latest_repair = AsyncMock(return_value=None)
    repo._has_private_evidence = AsyncMock(return_value=False)
    repo._decision_now = AsyncMock(return_value=datetime.now(UTC))
    cmd = SubmitRepair(
        work_order_id=order.id,
        version=1,
        receipt_id=tracking.receipt_id,
        request_id=uuid4(),
        notes="Fictional repair",
        evidence_note="Synthetic observation",
        reference_only_confirmed=True,
    )
    return SimpleNamespace(
        repo=repo,
        session=session,
        worker=worker,
        reviewer=reviewer,
        order=order,
        tracking=tracking,
        command=cmd,
        incident=uuid4(),
    )


def review(c, id_, **changes):
    return VerifyRepair(
        work_order_id=c.order.id,
        version=1,
        receipt_id=c.tracking.receipt_id,
        submission_id=id_,
        decision="verified",
        reason="Fictional review",
        reference_only_confirmed=True,
        **changes,
    )


@pytest.mark.asyncio
async def test_repair_submission_replay_and_separate_immutable_review(repairs):
    c = repairs
    assert await c.repo.latest(c.worker, c.incident) is None
    first = await c.repo.submit(c.worker, c.incident, c.command)
    row = next(
        call.args[0]
        for call in c.session.add.call_args_list
        if isinstance(call.args[0], FacilitiesRepair)
    )
    c.session.scalar.return_value = row
    assert await c.repo.submit(c.worker, c.incident, c.command) == first
    with pytest.raises(ConflictError):
        await c.repo.submit(
            c.worker, c.incident, SubmitRepair(**{**c.command.model_dump(), "notes": "Changed"})
        )
    c.repo._latest_repair.return_value = row
    assert await c.repo.latest(c.worker, c.incident) == first
    with pytest.raises(AuthorizationError):
        await c.repo.verify(c.worker, c.incident, review(c, first.id))
    verified = await c.repo.verify(c.reviewer, c.incident, review(c, first.id))
    assert verified.status == "verified" and verified.reviewed_by == c.reviewer.user_id
    assert await c.repo.verify(c.reviewer, c.incident, review(c, first.id)) == verified
    with pytest.raises(ConflictError):
        await c.repo.verify(
            c.reviewer,
            c.incident,
            VerifyRepair(**{**review(c, first.id).model_dump(), "reason": "Replace"}),
        )
    c.session.scalar.return_value = None
    with pytest.raises(ConflictError):
        await c.repo.submit(
            c.worker, c.incident, SubmitRepair(**{**c.command.model_dump(), "request_id": uuid4()})
        )


@pytest.mark.asyncio
async def test_repair_rejected_submission_can_be_replaced_but_not_rewritten(repairs):
    c = repairs
    c.repo._latest_repair.return_value = SimpleNamespace(status="rejected", sequence=1)
    next_ = await c.repo.submit(c.worker, c.incident, c.command)
    assert next_.sequence == 2
    c.repo._latest_repair.return_value = SimpleNamespace(status="rejected", sequence=50)
    with pytest.raises(ConflictError):
        await c.repo.submit(c.worker, c.incident, c.command)


@pytest.mark.asyncio
async def test_repair_missing_or_changed_submission_never_accepts_verdict(repairs):
    c = repairs
    with pytest.raises(ConflictError):
        await c.repo.verify(c.reviewer, c.incident, review(c, uuid4()))
    with pytest.raises(ValueError):
        await c.repo.submit(c.worker, c.incident, object())
    with pytest.raises(ValueError):
        await c.repo.verify(c.reviewer, c.incident, object())
    for command in [
        SubmitRepair(**{**c.command.model_dump(), "receipt_id": uuid4()}),
        SubmitRepair(**{**c.command.model_dump(), "version": 2}),
    ]:
        with pytest.raises(ConflictError):
            await c.repo.submit(c.worker, c.incident, command)


@pytest.mark.parametrize(
    "kind",
    [
        "no_order",
        "other_worker",
        "revoked_worker",
        "no_receipt",
        "stale_approval",
        "needs_details",
        "valid",
    ],
)
@pytest.mark.asyncio
async def test_repair_context_demands_current_assignment_and_authenticated_receipt(repairs, kind):
    c = repairs
    repo = FacilitiesRepairs(Mock(), environment="test", session_authority=AsyncMock())
    incident = SimpleNamespace(location_id=uuid4(), status="reported")
    repo._incident = AsyncMock(return_value=incident)
    repo._order = AsyncMock(return_value=c.order)
    repo._scope = AsyncMock()
    repo._view = AsyncMock(
        return_value=SimpleNamespace(assignee_scope_current=kind != "revoked_worker")
    )
    repo._tracking_view = AsyncMock(return_value=c.tracking)
    if kind == "no_order":
        repo._order.return_value = None
    elif kind == "other_worker":
        c.order.assignee_id = uuid4()
    elif kind == "no_receipt":
        c.tracking.state = "unresolved"
    elif kind == "stale_approval":
        c.tracking.source_current = False
    elif kind == "needs_details":
        incident.status = "needs_details"
    if kind == "valid":
        assert await repo._repair_context(
            c.session, c.worker, c.incident, worker=True, write=True
        ) == (c.order, c.tracking)
        repo._scope.assert_awaited_once_with(c.session, c.worker, incident.location_id, "work")
    else:
        with pytest.raises((AuthorizationError, ConflictError)):
            await repo._repair_context(c.session, c.worker, c.incident, worker=True, write=True)
