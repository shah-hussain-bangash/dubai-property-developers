"""Local review contracts and stored-decision binding; no database/provider acceptance."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from core.exceptions.errors import AuthorizationError, ConflictError
from database.models.governance import ApprovalRequestRecord
from database.repositories.facilities_work_orders import FacilitiesWorkOrders, WorkOrderSnapshot
from schemas.facilities.work_orders import ReviewAssignment

NOW = datetime(2026, 12, 16, tzinfo=UTC)


def view():
    return WorkOrderSnapshot(
        id=uuid4(),
        incident_id=uuid4(),
        organization_id=uuid4(),
        location_id=uuid4(),
        incident_version=3,
        approval_id=uuid4(),
        assignee_id=uuid4(),
        created_by=uuid4(),
        status="draft_requires_assignment_review",
        proposed_action="Fictional pipe inspection",
        created_at=NOW,
        approval_current=True,
        assignee_scope_current=True,
        draft_proof="1" * 64,
    )


def command():
    return dict(
        work_order_id=uuid4(),
        version=3,
        draft_proof="1" * 64,
        decision="approved",
        reason="Fictional local review",
        availability_confirmed=True,
        skills_confirmed=True,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("version", True),
        ("version", 0),
        ("availability_confirmed", 1),
        ("skills_confirmed", "true"),
        ("availability_confirmed", False),
        ("skills_confirmed", False),
        ("reason", "  "),
        ("draft_proof", "invalid"),
        ("dispatch_authorized", True),
        ("decision", "dispatch"),
    ],
)
def test_assignment_requires_explicit_confirmations_and_exact_draft_contract(field, value):
    with pytest.raises(ValidationError):
        ReviewAssignment(**{**command(), field: value})


def test_rejection_can_record_unconfirmed_availability_and_skills():
    result = ReviewAssignment(
        **{
            **command(),
            "decision": "rejected",
            "availability_confirmed": False,
            "skills_confirmed": False,
        }
    )
    assert result.decision == "rejected" and not result.skills_confirmed


def saved(store, item):
    return ApprovalRequestRecord(
        id=uuid4(),
        organization_id=item.organization_id,
        tool_name="facilities.assignment_review",
        action_category="facilities",
        requested_by=str(item.created_by),
        reason="Local assignment review",
        payload=store._assignment_binding(item, True, True),
        idempotency_key=store._assignment_key(item),
        status="approved",
        expires_at=NOW + timedelta(hours=1),
        decided_at=NOW,
        decided_by_user_id=uuid4(),
        decision_note="Fictional private review reason",
    )


@pytest.mark.parametrize(
    "kind",
    ["approved", "expired", "source_stale", "candidate_stale", "reviewer_revoked", "rejected"],
)
def test_effective_assignment_is_current_only_while_all_authority_and_source_checks_hold(kind):
    store = FacilitiesWorkOrders(Mock(), environment="test", session_authority=AsyncMock())
    item = view()
    record = saved(store, item)
    if kind == "expired":
        record.expires_at = NOW - timedelta(seconds=1)
    elif kind == "source_stale":
        item = replace(item, approval_current=False)
    elif kind == "candidate_stale":
        item = replace(item, assignee_scope_current=False)
    elif kind == "rejected":
        record.status = "rejected"
        record.payload = store._assignment_binding(item, False, False)
    result = store._assignment_snapshot(item, record, NOW, kind != "reviewer_revoked")
    assert result.current == (kind == "approved")
    assert result.status == (
        "expired" if kind == "expired" else "rejected" if kind == "rejected" else "approved"
    )
    assert record.decision_note not in repr(result)


@pytest.mark.parametrize(
    "kind",
    [
        "organization",
        "draft_proof",
        "assignee",
        "requester",
        "tool",
        "claims",
        "actor",
        "status",
        "reason",
        "approval_without_confirmations",
    ],
)
def test_assignment_read_rejects_mismatched_or_incomplete_stored_binding(kind):
    store = FacilitiesWorkOrders(Mock(), environment="test", session_authority=AsyncMock())
    item = view()
    record = saved(store, item)
    if kind == "organization":
        record.organization_id = uuid4()
    elif kind == "draft_proof":
        record.payload = {**record.payload, "draft_proof": "2" * 64}
    elif kind == "assignee":
        record.payload = {**record.payload, "assignee_id": str(uuid4())}
    elif kind == "requester":
        record.requested_by = str(uuid4())
    elif kind == "tool":
        record.tool_name = "unrelated.tool"
    elif kind == "claims":
        record.payload = {**record.payload, "skills_confirmed": "true"}
    elif kind == "actor":
        record.decided_by_user_id = None
    elif kind == "status":
        record.status = "pending"
    elif kind == "reason":
        record.decision_note = ""
    elif kind == "approval_without_confirmations":
        record.payload = store._assignment_binding(item, False, False)
    with pytest.raises(ConflictError):
        store._assignment_snapshot(item, record, NOW, True)


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "approval_id",
        "assignee_id",
        "assignee_membership_version",
        "work_grant_id",
        "work_grant_version",
        "input_digest",
        "action",
    ],
)
def test_draft_proof_changes_when_reviewed_identity_or_action_changes(field):
    row = SimpleNamespace(id=uuid4(), organization_id=uuid4(), version=3, location_id=uuid4())
    order = SimpleNamespace(
        id=uuid4(),
        approval_id=uuid4(),
        assignee_id=uuid4(),
        assignee_membership_version=1,
        work_grant_id=uuid4(),
        work_grant_version=1,
        input_digest="0" * 64,
    )
    original = FacilitiesWorkOrders._draft_proof(row, order, "Fictional action")
    action = "Fictional action"
    if field == "action":
        action = "Different fictional action"
    else:
        setattr(
            order,
            field,
            2 if field.endswith("version") else "2" * 64 if field == "input_digest" else uuid4(),
        )
    assert FacilitiesWorkOrders._draft_proof(row, order, action) != original


@pytest.mark.asyncio
async def test_forged_owner_cannot_review_assignment_without_current_session():
    factory = Mock(side_effect=AssertionError("Database must not open"))
    store = FacilitiesWorkOrders(factory, environment="test", session_authority=AsyncMock())
    with pytest.raises(AuthorizationError):
        await store.review_assignment(
            SimpleNamespace(role="owner"), uuid4(), ReviewAssignment(**command())
        )
    factory.assert_not_called()
