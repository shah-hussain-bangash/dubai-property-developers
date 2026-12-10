from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from core.exceptions.errors import AuthorizationError
from core.security.identity_enrollment import ENROLLMENT_ISSUER, ReviewedIdentityEnrollment
from core.security.membership_sessions import VerifiedOrganizationIdentity
from core.security.organization_setup import VerifiedSetupOperator
from database.repositories.identity_enrollment import IdentityEnrollment

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)


@pytest.fixture
def plan():
    return ReviewedIdentityEnrollment(
        UUID(int=1),
        UUID(int=2),
        UUID(int=3),
        UUID(int=4),
        1,
        ENROLLMENT_ISSUER,
        "private-provider-subject",
        NOW,
        NOW + timedelta(hours=1),
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("review_id", UUID(int=0)),
        ("operator_id", "2"),
        ("user_id", UUID(int=2)),
        ("organization_id", None),
        ("membership_version", True),
        ("membership_version", 0),
        ("subject", ""),
        ("subject", "s" * 256),
        ("subject", "s\n"),
        ("issuer", "https://unapproved.example.com"),
        ("expires_at", NOW),
        ("expires_at", NOW + timedelta(days=8)),
        ("reviewed_at", NOW.replace(tzinfo=None)),
    ],
)
def test_review_requires_exact_canonical_bounded_values(plan, field, value):
    with pytest.raises(ValueError):
        replace(plan, **{field: value})


def test_subject_is_private_and_review_fingerprint_pins_account_and_version(plan):
    assert plan.subject not in repr(plan) and plan.issuer not in repr(plan)
    assert plan.fingerprint() == replace(plan).fingerprint()
    for changed in (
        replace(plan, user_id=UUID(int=5)),
        replace(plan, subject="Other-subject"),
        replace(plan, membership_version=2),
    ):
        assert changed.fingerprint() != plan.fingerprint()


def test_ambiguous_or_untyped_review_configuration_is_refused(plan):
    for plans in ([plan, plan], [plan, replace(plan, review_id=UUID(int=5))], ["request body"]):
        with pytest.raises(ValueError):
            IdentityEnrollment(MagicMock(), trusted_issuers={}, plans=plans)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind",
    [
        "no_plan",
        "no_issuer",
        "wrong_actor",
        "stale_operator",
        "future_operator",
        "expired_review",
        "wrong_subject",
        "wrong_issuer",
        "stale_subject",
        "future_subject",
        "raw_proof",
    ],
)
async def test_unapproved_or_stale_enrollment_opens_no_storage(plan, kind):
    factory = MagicMock()
    actor = VerifiedSetupOperator(plan.operator_id, NOW)
    proof = VerifiedOrganizationIdentity(plan.issuer, plan.subject, NOW, NOW)
    plans, allowed = [plan], {plan.organization_id: frozenset({plan.issuer})}
    if kind == "no_plan":
        plans = []
    elif kind == "no_issuer":
        allowed = {}
    elif kind == "wrong_actor":
        actor = VerifiedSetupOperator(UUID(int=5), NOW)
    elif kind == "stale_operator":
        actor = VerifiedSetupOperator(plan.operator_id, NOW - timedelta(minutes=5))
    elif kind == "future_operator":
        actor = VerifiedSetupOperator(plan.operator_id, NOW + timedelta(seconds=1))
    elif kind == "expired_review":
        plan = replace(plan, reviewed_at=NOW - timedelta(hours=1), expires_at=NOW)
        plans = [plan]
    elif kind == "wrong_subject":
        proof = VerifiedOrganizationIdentity(plan.issuer, "other-subject", NOW)
    elif kind == "wrong_issuer":
        proof = VerifiedOrganizationIdentity("https://untrusted.example.com", plan.subject, NOW)
    elif kind == "stale_subject":
        proof = VerifiedOrganizationIdentity(plan.issuer, plan.subject, NOW - timedelta(minutes=5))
    elif kind == "future_subject":
        proof = VerifiedOrganizationIdentity(plan.issuer, plan.subject, NOW + timedelta(seconds=1))
    elif kind == "raw_proof":
        proof = {"subject": plan.subject, "mfa": True}
    store = IdentityEnrollment(factory, plans=plans, trusted_issuers=allowed, clock=lambda: NOW)
    with pytest.raises(AuthorizationError):
        await store.enroll(actor, plan.review_id, proof)
    factory.assert_not_called()


def test_allowed_issuers_are_copied_and_require_immutable_values(plan):
    allowed = {plan.organization_id: frozenset({plan.issuer})}
    store = IdentityEnrollment(
        MagicMock(), plans=[plan], trusted_issuers=allowed, clock=lambda: NOW
    )
    allowed.clear()
    assert store._authorize(VerifiedSetupOperator(plan.operator_id, NOW), plan) == NOW
    with pytest.raises(ValueError):
        IdentityEnrollment(MagicMock(), trusted_issuers={plan.organization_id: {plan.issuer}})
