"""Owned synthetic enrollment → membership-session journey in disposable PostgreSQL."""

import asyncio
import os
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Insert

from core.exceptions.errors import AuthorizationError, ConflictError
from core.security.identity_enrollment import ENROLLMENT_ISSUER, ReviewedIdentityEnrollment
from core.security.membership_sessions import VerifiedOrganizationIdentity
from database.models.governance import AuditLog
from database.models.identity import Organization, User
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.account_registration import identities
from database.repositories.account_sessions import sessions as legacy_sessions
from database.repositories.identity_enrollment import ACTION, IdentityEnrollment
from database.repositories.membership_sessions import MembershipSessions, sessions
from database.repositories.organization_setup import approval_users
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def enrollment_case(setup_case):
    c = setup_case
    setup = c.store(c.new, c.existing)
    await setup.execute(c.actor, c.new.review_id)
    await setup.execute(c.actor, c.existing.review_id)
    reviews = [
        ReviewedIdentityEnrollment(
            uuid4(),
            c.operator,
            p.organization_id,
            p.owner_id,
            1,
            ENROLLMENT_ISSUER,
            "fictional-enrollment-subject",
            c.clock[0],
            c.clock[0] + timedelta(hours=1),
        )
        for p in (c.new, c.existing)
    ]
    allowed = {p.organization_id: frozenset({ENROLLMENT_ISSUER}) for p in (c.new, c.existing)}

    def store(*plans):
        return IdentityEnrollment(
            c.factory, plans=plans, trusted_issuers=allowed, clock=lambda: c.clock[0]
        )

    try:
        yield SimpleNamespace(
            c=c,
            reviews=reviews,
            store=store,
            allowed=allowed,
            proof=VerifiedOrganizationIdentity(
                ENROLLMENT_ISSUER, reviews[0].subject, c.clock[0], c.clock[0]
            ),
        )
    finally:
        async with c.factory() as session, session.begin():
            await session.execute(sa.delete(sessions).where(sessions.c.organization_id.in_(c.orgs)))
            await session.execute(
                sa.delete(legacy_sessions).where(legacy_sessions.c.organization_id.in_(c.orgs))
            )
            await session.execute(
                sa.delete(identities).where(identities.c.organization_id.in_(c.orgs))
            )


async def extra_account(case):
    user_id = uuid4()
    async with case.c.factory() as session, session.begin():
        session.add(
            User(
                id=user_id,
                organization_id=case.c.new.organization_id,
                email="alternate-" + user_id.hex + "@example.com",
                full_name="Fictional alternate",
                is_active=True,
            )
        )
        await session.flush()
        await session.execute(
            sa.update(approval_users)
            .where(approval_users.c.id == user_id)
            .values(
                approval_status="approved",
                approval_decided_by=case.c.operator,
                approval_decided_at=case.c.clock[0],
            )
        )
        session.add(
            Member(
                organization_id=case.c.new.organization_id,
                user_id=user_id,
                role="agent",
                status="active",
                version=1,
            )
        )
    return user_id


async def test_two_organizations_enroll_same_subject_and_issue_distinct_owned_sessions(
    enrollment_case,
):
    e = enrollment_case
    store = e.store(*e.reviews)
    async with e.c.factory() as session:
        before = [
            dict(row)
            for row in (
                await session.execute(
                    sa.select(approval_users)
                    .where(approval_users.c.id.in_([r.user_id for r in e.reviews]))
                    .order_by(approval_users.c.id)
                )
            )
            .mappings()
            .all()
        ]
    results = await asyncio.gather(
        *(store.enroll(e.c.actor, r.review_id, e.proof) for r in e.reviews)
    )
    assert len({r.identity_id for r in results}) == 2
    boundary = MembershipSessions(
        e.c.factory, trusted_issuers=e.allowed, clock=lambda: e.c.clock[0]
    )
    for result, review in zip(results, e.reviews, strict=True):
        issued = await boundary.issue(review.organization_id, e.proof)
        checked = await boundary.verify(issued.token)
        assert (
            checked.membership.organization_id == result.organization_id == review.organization_id
        )
        assert checked.membership.user_id == result.user_id == review.user_id
        assert (
            checked.membership.role == "owner"
            and checked.membership.version == review.membership_version
        )
    async with e.c.factory() as session:
        after = [
            dict(row)
            for row in (
                await session.execute(
                    sa.select(approval_users)
                    .where(approval_users.c.id.in_([r.user_id for r in e.reviews]))
                    .order_by(approval_users.c.id)
                )
            )
            .mappings()
            .all()
        ]
        assert after == before
        events = (
            await session.scalars(
                sa.select(AuditLog).where(
                    AuditLog.organization_id.in_(e.c.orgs), AuditLog.action == ACTION
                )
            )
        ).all()
        assert len(events) == 2
        assert all(
            e.proof.subject not in str(event.details) and event.actor == str(e.c.operator)
            for event in events
        )


async def test_concurrent_replay_creates_only_one_link_and_one_receipt(enrollment_case):
    e, review = enrollment_case, enrollment_case.reviews[0]
    store = e.store(review)
    one, two = await asyncio.gather(
        store.enroll(e.c.actor, review.review_id, e.proof),
        store.enroll(e.c.actor, review.review_id, e.proof),
    )
    assert one == two
    async with e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(identities)
                .where(identities.c.organization_id == review.organization_id)
            )
            == 1
        )
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.organization_id == review.organization_id, AuditLog.action == ACTION
                )
            )
            == 1
        )


@pytest.mark.parametrize(
    "kind",
    [
        "operator",
        "platform",
        "organization",
        "user",
        "operator_approval",
        "user_approval",
        "membership",
    ],
)
async def test_current_account_organization_and_membership_state_is_required(enrollment_case, kind):
    e, r = enrollment_case, enrollment_case.reviews[0]
    async with e.c.factory() as session, session.begin():
        if kind in {"platform", "organization"}:
            await session.execute(
                sa.update(Organization)
                .where(
                    Organization.id == (e.c.platform if kind == "platform" else r.organization_id)
                )
                .values(is_active=False)
            )
        elif kind in {"operator", "user"}:
            await session.execute(
                sa.update(User)
                .where(User.id == (r.operator_id if kind == "operator" else r.user_id))
                .values(is_active=False)
            )
        elif kind in {"operator_approval", "user_approval"}:
            await session.execute(
                sa.update(approval_users)
                .where(
                    approval_users.c.id
                    == (r.operator_id if kind == "operator_approval" else r.user_id)
                )
                .values(
                    approval_status="pending", approval_decided_by=None, approval_decided_at=None
                )
            )
        else:
            await session.execute(
                sa.update(Member)
                .where(Member.user_id == r.user_id)
                .values(status="suspended", version=2)
            )
    with pytest.raises(AuthorizationError):
        await e.store(r).enroll(e.c.actor, r.review_id, e.proof)
    async with e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(identities.c.id).where(identities.c.organization_id == r.organization_id)
            )
            is None
        )


async def test_cross_tenant_account_id_cannot_be_selected_even_with_same_email(enrollment_case):
    e = enrollment_case
    review = replace(e.reviews[0], user_id=e.reviews[1].user_id)
    with pytest.raises(AuthorizationError):
        await e.store(review).enroll(e.c.actor, review.review_id, e.proof)


async def test_enrollment_cannot_target_operator_platform_organization(enrollment_case):
    e = enrollment_case
    review = replace(e.reviews[0], organization_id=e.c.platform)
    store = IdentityEnrollment(
        e.c.factory,
        trusted_issuers={e.c.platform: frozenset({review.issuer})},
        plans=[review],
        clock=lambda: e.c.clock[0],
    )
    with pytest.raises(AuthorizationError, match="Separate active platform"):
        await store.enroll(e.c.actor, review.review_id, e.proof)


async def test_changed_membership_version_requires_a_new_review(enrollment_case):
    e, review = enrollment_case, enrollment_case.reviews[0]
    async with e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member).where(Member.user_id == review.user_id).values(version=2)
        )
    with pytest.raises(ConflictError, match="Membership changed"):
        await e.store(review).enroll(e.c.actor, review.review_id, e.proof)


@pytest.mark.parametrize("role", ["owner", "manager"])
async def test_privileged_enrollment_requires_subject_mfa_not_just_operator_mfa(
    enrollment_case, role
):
    e, review = enrollment_case, enrollment_case.reviews[0]
    async with e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member).where(Member.user_id == review.user_id).values(role=role)
        )
    proof = VerifiedOrganizationIdentity(e.proof.issuer, e.proof.subject, e.c.clock[0])
    with pytest.raises(AuthorizationError, match="privileged MFA"):
        await e.store(review).enroll(e.c.actor, review.review_id, proof)


async def test_agent_enrollment_does_not_invent_privileged_mfa(enrollment_case):
    e = enrollment_case
    user_id = await extra_account(e)
    review = replace(e.reviews[0], user_id=user_id)
    proof = VerifiedOrganizationIdentity(e.proof.issuer, e.proof.subject, e.c.clock[0])
    assert (await e.store(review).enroll(e.c.actor, review.review_id, proof)).user_id == user_id


@pytest.mark.parametrize("kind", ["same_subject", "other_subject", "other_user"])
async def test_existing_identity_is_not_adopted_or_reassigned(enrollment_case, kind):
    e, review = enrollment_case, enrollment_case.reviews[0]
    user_id = await extra_account(e) if kind == "other_user" else review.user_id
    subject = "different-subject" if kind == "other_subject" else review.subject
    link_id = uuid4()
    async with e.c.factory() as session, session.begin():
        await session.execute(
            sa.insert(identities).values(
                id=link_id,
                organization_id=review.organization_id,
                user_id=user_id,
                issuer=review.issuer,
                subject=subject,
            )
        )
    with pytest.raises(ConflictError):
        await e.store(review).enroll(e.c.actor, review.review_id, e.proof)
    async with e.c.factory() as session:
        row = (
            (await session.execute(sa.select(identities).where(identities.c.id == link_id)))
            .mappings()
            .one()
        )
        assert row["user_id"] == user_id and row["subject"] == subject


async def test_audit_failure_rolls_back_identity_before_retry(enrollment_case):
    e, review = enrollment_case, enrollment_case.reviews[0]
    store = e.store(review)
    with (
        patch.object(store, "_audit", side_effect=RuntimeError("synthetic audit failure")),
        pytest.raises(RuntimeError),
    ):
        await store.enroll(e.c.actor, review.review_id, e.proof)
    async with e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(identities.c.id).where(
                    identities.c.organization_id == review.organization_id
                )
            )
            is None
        )
        assert (
            await session.scalar(
                sa.select(AuditLog.id).where(
                    AuditLog.organization_id == review.organization_id, AuditLog.action == ACTION
                )
            )
            is None
        )
    assert (await store.enroll(e.c.actor, review.review_id, e.proof)).user_id == review.user_id


@pytest.mark.parametrize(
    "kind",
    [
        "new_review",
        "changed_subject",
        "unlinked",
        "new_review_after_unlink",
        "reused_review_account",
    ],
)
async def test_review_replay_cannot_change_or_recreate_identity(enrollment_case, kind):
    e, review = enrollment_case, enrollment_case.reviews[0]
    enrolled = await e.store(review).enroll(e.c.actor, review.review_id, e.proof)
    proof = e.proof
    if kind in {"unlinked", "new_review_after_unlink"}:
        async with e.c.factory() as session, session.begin():
            await session.execute(
                sa.delete(identities).where(identities.c.id == enrolled.identity_id)
            )
    if kind in {"new_review", "new_review_after_unlink"}:
        review = replace(review, review_id=uuid4())
    elif kind == "changed_subject":
        review = replace(review, subject="new-subject")
        proof = VerifiedOrganizationIdentity(
            review.issuer, review.subject, e.c.clock[0], e.c.clock[0]
        )
    elif kind == "reused_review_account":
        review = replace(review, user_id=await extra_account(e), subject="other-account-subject")
        proof = VerifiedOrganizationIdentity(
            review.issuer, review.subject, e.c.clock[0], e.c.clock[0]
        )
    with pytest.raises(ConflictError):
        await e.store(review).enroll(e.c.actor, review.review_id, proof)


@pytest.mark.parametrize("kind", ["review", "subject"])
async def test_expiry_during_identity_insert_rolls_back_link_and_receipt(enrollment_case, kind):
    e, review = enrollment_case, enrollment_case.reviews[0]
    proof = e.proof
    if kind == "review":
        review = replace(review, expires_at=e.c.clock[0] + timedelta(minutes=1))
    else:
        proof = VerifiedOrganizationIdentity(
            review.issuer,
            review.subject,
            e.c.clock[0] - timedelta(minutes=1),
            e.c.clock[0] - timedelta(minutes=1),
        )
    original = AsyncSession.execute

    async def delayed(session, statement, *args, **kwargs):
        result = await original(session, statement, *args, **kwargs)
        if isinstance(statement, Insert) and statement.table.name == "user_external_identities":
            e.c.clock[0] += timedelta(minutes=1 if kind == "review" else 4)
        return result

    with patch.object(AsyncSession, "execute", delayed), pytest.raises(AuthorizationError):
        await e.store(review).enroll(e.c.actor, review.review_id, proof)
    async with e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(identities.c.id).where(
                    identities.c.organization_id == review.organization_id
                )
            )
            is None
        )
        assert (
            await session.scalar(
                sa.select(AuditLog.id).where(
                    AuditLog.organization_id == review.organization_id, AuditLog.action == ACTION
                )
            )
            is None
        )
