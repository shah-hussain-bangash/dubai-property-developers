from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from core.exceptions.errors import AuthorizationError
from core.security.organization_setup import (
    ReviewedOrganizationSetup,
    SetupMode,
    VerifiedSetupOperator,
)
from database.repositories.organization_setup import OrganizationSetupStore

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)


@pytest.fixture
def plan():
    return ReviewedOrganizationSetup(
        review_id=UUID(int=1),
        operator_id=UUID(int=2),
        organization_id=UUID(int=3),
        owner_id=UUID(int=4),
        name="Fictional agency",
        slug="fictional-agency",
        owner_email="Owner@Example.COM",
        owner_name="Fictional owner",
        mode=SetupMode.NEW,
        reviewed_at=NOW,
        expires_at=NOW + timedelta(hours=1),
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("review_id", UUID(int=0)),
        ("operator_id", "2"),
        ("owner_id", UUID(int=2)),
        ("organization_id", None),
        ("name", "  "),
        ("owner_name", "name\n"),
        ("slug", "Tenant.X"),
        ("slug", "a" * 81),
        ("slug", "a--b"),
        ("owner_email", "invalid"),
        ("mode", "new"),
        ("expires_at", NOW),
        ("expires_at", NOW + timedelta(days=8)),
        ("reviewed_at", NOW.replace(tzinfo=None)),
    ],
)
def test_review_rejects_ambiguous_or_unbounded_values(plan, field, value):
    with pytest.raises(ValueError):
        replace(plan, **{field: value})


def test_review_fingerprint_pins_owner_mode_and_address_without_leaking_pii(plan):
    assert plan.owner_email == "Owner@example.com"
    assert plan.owner_email not in repr(plan)
    assert plan.owner_name not in repr(plan)
    assert len(plan.fingerprint()) == 64
    assert replace(plan).fingerprint() == plan.fingerprint()
    for changed in (
        replace(plan, owner_email="owner@example.com"),
        replace(plan, owner_id=UUID(int=5)),
        replace(plan, mode=SetupMode.EXISTING),
    ):
        assert changed.fingerprint() != plan.fingerprint()


@pytest.mark.parametrize("plans", [None, ["request body"]])
def test_only_review_objects_can_configure_setup(plans):
    with pytest.raises((ValueError, TypeError)):
        OrganizationSetupStore(MagicMock(), plans=plans)


def test_duplicate_reviews_and_target_organizations_are_refused(plan):
    for plans in (
        [plan, plan],
        [plan, replace(plan, review_id=UUID(int=5))],
        [plan, replace(plan, organization_id=UUID(int=5))],
    ):
        with pytest.raises(ValueError, match="Duplicate"):
            OrganizationSetupStore(MagicMock(), plans=plans)


@pytest.mark.asyncio
async def test_no_plans_means_no_setup_even_for_verified_actor(plan):
    factory = MagicMock()
    store = OrganizationSetupStore(factory)
    with pytest.raises(AuthorizationError):
        await store.execute(VerifiedSetupOperator(plan.operator_id, NOW), plan.review_id)
    factory.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind",
    [
        "different_actor",
        "role_string",
        "expired_mfa",
        "future_mfa",
        "expired_review",
        "future_review",
    ],
)
async def test_untrusted_stale_or_out_of_scope_setup_never_opens_storage(plan, kind):
    actor = VerifiedSetupOperator(plan.operator_id, NOW)
    if kind == "different_actor":
        actor = VerifiedSetupOperator(UUID(int=5), NOW)
    elif kind == "role_string":
        actor = "admin"
    elif kind == "expired_mfa":
        actor = VerifiedSetupOperator(plan.operator_id, NOW - timedelta(minutes=5))
    elif kind == "future_mfa":
        actor = VerifiedSetupOperator(plan.operator_id, NOW + timedelta(seconds=1))
    elif kind == "expired_review":
        plan = replace(plan, reviewed_at=NOW - timedelta(hours=1), expires_at=NOW)
    elif kind == "future_review":
        plan = replace(plan, reviewed_at=NOW + timedelta(minutes=1))
    factory = MagicMock()
    store = OrganizationSetupStore(factory, plans=[plan], clock=lambda: NOW)
    with pytest.raises(AuthorizationError):
        await store.execute(actor, plan.review_id)
    factory.assert_not_called()


@pytest.mark.parametrize(
    "user_id,stamp", [(UUID(int=0), NOW), (UUID(int=2), NOW.replace(tzinfo=None))]
)
def test_operator_assertion_requires_canonical_id_and_aware_mfa_time(user_id, stamp):
    with pytest.raises(ValueError):
        VerifiedSetupOperator(user_id, stamp)
