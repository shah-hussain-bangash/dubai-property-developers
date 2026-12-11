"""Reviewed replacement policy and pre-storage denials; no identity-provider acceptance."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from core.exceptions.errors import AuthenticationError
from core.security.operator_session_recovery import OperatorReplacementMode as Mode
from core.security.operator_session_recovery import ReviewedOperatorReplacement
from core.security.operator_session_review import ReviewedOperatorAccess
from core.security.organization_setup import VerifiedSetupOperator
from database.repositories.operator_session_recovery import ReviewedOperatorRecovery
from database.repositories.operator_sessions import ReviewedOperatorSessions


@pytest.fixture
def recovery_case():
    c = SimpleNamespace(now=datetime(2026, 12, 11, 12, tzinfo=UTC), factory=Mock())
    c.access = ReviewedOperatorAccess(
        uuid4(), uuid4(), uuid4(), uuid4(), c.now, c.now + timedelta(hours=1)
    )
    c.actor = VerifiedSetupOperator(c.access.operator_id, c.now)
    c.review = ReviewedOperatorReplacement(
        uuid4(),
        c.access.review_id,
        uuid4(),
        uuid4(),
        Mode.REAUTHENTICATE,
        c.now,
        c.now + timedelta(minutes=5),
    )
    c.store = ReviewedOperatorSessions(
        c.factory, environment="test", plans=[c.access], clock=lambda: c.now
    )
    return c


@pytest.mark.parametrize(
    "failure", ["zero", "string", "mode", "naive", "empty_window", "long_window"]
)
def test_replacement_review_is_canonical_and_bounded(recovery_case, failure):
    c = recovery_case
    changes = {
        "zero": {"review_id": UUID(int=0)},
        "string": {"predecessor_id": "fictional"},
        "mode": {"mode": "recover"},
        "naive": {"reviewed_at": c.now.replace(tzinfo=None)},
        "empty_window": {"expires_at": c.now},
        "long_window": {"expires_at": c.now + timedelta(minutes=11)},
    }
    with pytest.raises(ValueError):
        replace(c.review, **changes[failure])


def test_fingerprint_pins_review_access_predecessor_reviewer_and_mode(recovery_case):
    c = recovery_case
    for name in ["review_id", "access_review_id", "predecessor_id", "reviewer_id"]:
        assert replace(c.review, **{name: uuid4()}).fingerprint() != c.review.fingerprint()
    assert replace(c.review, mode=Mode.RECOVER).fingerprint() != c.review.fingerprint()
    assert (
        replace(c.review, expires_at=c.review.expires_at + timedelta(seconds=1)).fingerprint()
        != c.review.fingerprint()
    )


@pytest.mark.parametrize(
    "failure",
    [
        "empty",
        "duplicates",
        "predecessor",
        "self_review",
        "same_review",
        "unknown_access",
        "before_access",
        "after_access",
    ],
)
def test_ambiguous_or_unapproved_configuration_never_opens_storage(recovery_case, failure):
    c = recovery_case
    reviews = [c.review]
    if failure == "empty":
        reviews = []
    elif failure == "duplicates":
        reviews *= 2
    elif failure == "predecessor":
        reviews += [replace(c.review, review_id=uuid4())]
    elif failure == "self_review":
        reviews = [replace(c.review, reviewer_id=c.actor.user_id)]
    elif failure == "same_review":
        reviews = [replace(c.review, review_id=c.access.review_id)]
    elif failure == "unknown_access":
        reviews = [replace(c.review, access_review_id=uuid4())]
    elif failure == "before_access":
        reviews = [replace(c.review, reviewed_at=c.now - timedelta(seconds=1))]
    else:
        reviews = [
            replace(
                c.review,
                reviewed_at=c.access.expires_at - timedelta(minutes=1),
                expires_at=c.access.expires_at + timedelta(seconds=1),
            )
        ]
    with pytest.raises((ValueError, AuthenticationError)):
        ReviewedOperatorRecovery(c.store, reviews=reviews)
    c.factory.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [
        "unknown",
        "wrong_actor",
        "old_mfa",
        "future_mfa",
        "future_review",
        "expired_review",
        "missing_token",
        "malformed_token",
        "recovery_with_token",
    ],
)
async def test_untrusted_or_stale_requests_fail_before_storage(recovery_case, failure):
    c = recovery_case
    actor, review, identifier = c.actor, c.review, c.review.review_id
    token = "A" * 43
    if failure == "unknown":
        identifier = uuid4()
    elif failure == "wrong_actor":
        actor = VerifiedSetupOperator(uuid4(), c.now)
    elif failure == "old_mfa":
        actor = VerifiedSetupOperator(c.actor.user_id, c.now - timedelta(seconds=1))
    elif failure == "future_mfa":
        actor = VerifiedSetupOperator(c.actor.user_id, c.now + timedelta(seconds=1))
    elif failure == "future_review":
        review = replace(review, reviewed_at=c.now + timedelta(seconds=1))
    elif failure == "expired_review":
        c.now = review.expires_at
        actor = VerifiedSetupOperator(c.actor.user_id, c.now)
    elif failure == "missing_token":
        token = None
    elif failure == "malformed_token":
        token = "fictional"
    else:
        review = replace(review, mode=Mode.RECOVER)
    recovery = ReviewedOperatorRecovery(c.store, reviews=[review])
    with pytest.raises(AuthenticationError):
        await recovery.replace(actor, identifier, prior_token=token)
    c.factory.assert_not_called()
