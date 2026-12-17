"""Request-boundary tests; no database, technician credentials or provider calls."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from core.exceptions.errors import AuthorizationError
from database.models.organization_membership import OrganizationMembership
from database.repositories.facilities_work_orders import FacilitiesWorkOrders
from schemas.facilities.provisioning import ChangeGrant
from schemas.facilities.work_orders import PrepareWorkOrder


def draft_body():
    return dict(
        request_id=uuid4(),
        version=1,
        approval_id=uuid4(),
        assignee_id=uuid4(),
        assignee_membership_version=1,
        work_grant_id=uuid4(),
        work_grant_version=1,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("version", True),
        ("version", 0),
        ("version", "1"),
        ("assignee_membership_version", False),
        ("work_grant_version", 0),
        ("assignee_id", UUID(int=0)),
        ("approval_id", UUID(int=0)),
        ("request_id", UUID(int=0)),
        ("dispatch_authorized", True),
    ],
)
def test_draft_request_rejects_ambiguous_versions_ids_and_dispatch_claims(field, value):
    with pytest.raises(ValidationError):
        PrepareWorkOrder(**{**draft_body(), field: value})


def test_work_permission_is_explicit_and_keeps_existing_grant_contract():
    body = dict(user_id=uuid4(), location_id=uuid4(), active=True, membership_version=1, version=0)
    assert ChangeGrant(**body, permission="work").permission == "work"
    assert ChangeGrant(**body, permission="report").permission == "report"
    with pytest.raises(ValidationError):
        ChangeGrant(**body, permission="dispatch")


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [True, 0, 51, "25"])
async def test_invalid_candidate_pages_do_not_open_database(limit):
    factory = Mock(side_effect=AssertionError("Database must not open"))
    store = FacilitiesWorkOrders(factory, environment="test", session_authority=AsyncMock())
    with pytest.raises(ValueError):
        await store.workers(Mock(), uuid4(), limit=limit)
    factory.assert_not_called()


@pytest.mark.asyncio
async def test_forged_role_cannot_prepare_draft_without_current_session():
    factory = Mock(side_effect=AssertionError("Database must not open"))
    store = FacilitiesWorkOrders(factory, environment="test", session_authority=AsyncMock())
    with pytest.raises(AuthorizationError):
        await store.prepare(
            SimpleNamespace(role="owner", user_id=uuid4(), organization_id=uuid4()),
            uuid4(),
            PrepareWorkOrder(**draft_body()),
        )
    factory.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["missing", "suspended", "disabled", "unapproved", "active"])
async def test_candidate_membership_requires_active_approved_account(kind):
    member = OrganizationMembership(
        organization_id=uuid4(),
        user_id=uuid4(),
        role="agent",
        status="suspended" if kind == "suspended" else "active",
        version=1,
    )
    result = Mock()
    result.first.return_value = (
        None
        if kind == "missing"
        else (member, kind != "disabled", "pending" if kind == "unapproved" else "approved")
    )
    session = SimpleNamespace(execute=AsyncMock(return_value=result))
    if kind == "active":
        assert (
            await FacilitiesWorkOrders._member(session, member.organization_id, member.user_id)
            is member
        )
    else:
        with pytest.raises(AuthorizationError):
            await FacilitiesWorkOrders._member(session, member.organization_id, member.user_id)
