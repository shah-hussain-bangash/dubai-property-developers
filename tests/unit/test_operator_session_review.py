"""Server review validation and pre-storage authority checks; no provider acceptance."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from core.exceptions.errors import AuthenticationError
from core.security.operator_session_review import ReviewedOperatorAccess
from core.security.organization_setup import VerifiedSetupOperator
from database.repositories.operator_sessions import ReviewedOperatorSessions

NOW = datetime(2026, 12, 11, 11, tzinfo=UTC)


@pytest.fixture
def plan():
    return ReviewedOperatorAccess(uuid4(), uuid4(), uuid4(), uuid4(), NOW, NOW + timedelta(hours=1))


@pytest.mark.parametrize(
    "change", ["same_org", "zero_id", "string_id", "naive", "empty_window", "long_window"]
)
def test_review_rejects_ambiguous_or_unbounded_authority(plan, change):
    changes = {
        "same_org": {"organization_id": plan.platform_organization_id},
        "zero_id": {"review_id": UUID(int=0)},
        "string_id": {"operator_id": "fictional"},
        "naive": {"reviewed_at": NOW.replace(tzinfo=None)},
        "empty_window": {"expires_at": NOW},
        "long_window": {"expires_at": NOW + timedelta(days=8)},
    }
    with pytest.raises(ValueError):
        replace(plan, **changes[change])


def test_review_fingerprint_pins_all_authority_and_window_fields(plan):
    for name in ("review_id", "operator_id", "platform_organization_id", "organization_id"):
        assert replace(plan, **{name: uuid4()}).fingerprint() != plan.fingerprint()
    assert (
        replace(plan, expires_at=plan.expires_at + timedelta(seconds=1)).fingerprint()
        != plan.fingerprint()
    )


@pytest.mark.parametrize(
    "change", ["production", "empty", "duplicate", "ambiguous", "long_ttl", "zero_ttl", "factory"]
)
def test_storage_requires_explicit_local_bounded_review(plan, change):
    options = dict(environment="test", plans=[plan], clock=lambda: NOW)
    factory = Mock()
    if change == "production":
        options["environment"] = "production"
    elif change == "empty":
        options["plans"] = []
    elif change == "duplicate":
        options["plans"] = [plan, plan]
    elif change == "ambiguous":
        options["plans"] = [plan, replace(plan, review_id=uuid4())]
    elif change in {"long_ttl", "zero_ttl"}:
        options["lifetime"] = timedelta(minutes=6 if change == "long_ttl" else 0)
    else:
        factory = None
    with pytest.raises(ValueError):
        ReviewedOperatorSessions(factory, **options)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    ["wrong_actor", "stale_mfa", "future_mfa", "expired_review", "future_review", "unknown_review"],
)
async def test_issue_denies_unreviewed_or_stale_authority_before_storage(plan, change):
    factory = Mock()
    actor = VerifiedSetupOperator(plan.operator_id, NOW)
    review = plan.review_id
    if change == "wrong_actor":
        actor = VerifiedSetupOperator(uuid4(), NOW)
    elif change == "stale_mfa":
        actor = VerifiedSetupOperator(plan.operator_id, NOW - timedelta(minutes=5))
    elif change == "future_mfa":
        actor = VerifiedSetupOperator(plan.operator_id, NOW + timedelta(seconds=1))
    elif change == "expired_review":
        plan = replace(plan, reviewed_at=NOW - timedelta(hours=1), expires_at=NOW)
    elif change == "future_review":
        plan = replace(plan, reviewed_at=NOW + timedelta(seconds=1))
    else:
        review = uuid4()
    store = ReviewedOperatorSessions(factory, environment="test", plans=[plan], clock=lambda: NOW)
    with pytest.raises(AuthenticationError):
        await store.issue(actor, review)
    factory.assert_not_called()


@pytest.mark.asyncio
async def test_malformed_tokens_do_not_open_storage(plan):
    factory = Mock()
    store = ReviewedOperatorSessions(factory, environment="test", plans=[plan], clock=lambda: NOW)
    with pytest.raises(AuthenticationError):
        await store.verify("fictional", organization_id=plan.organization_id)
    with pytest.raises(AuthenticationError):
        await store.revoke(
            "fictional",
            organization_id=plan.organization_id,
            operator=VerifiedSetupOperator(plan.operator_id, NOW),
        )
    factory.assert_not_called()
