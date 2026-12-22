"""Local one-use replacement transactions, independent review and atomic audit rollback."""

import asyncio
import os
import re
import secrets
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.exc import SQLAlchemyError

from apps.api.app.operator_application import PAGE, PREFIX
from core.exceptions.errors import AuthenticationError
from core.security.operator_session_recovery import OperatorReplacementMode as Mode
from core.security.operator_session_recovery import ReviewedOperatorReplacement
from core.security.organization_setup import VerifiedSetupOperator
from database.models.governance import AuditLog
from database.models.identity import User
from database.repositories.account_registration import users
from database.repositories.operator_session_recovery import ReviewedOperatorRecovery, receipts
from database.repositories.operator_sessions import sessions
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_invitation_redemption import redemption_case as redemption_case
from tests.integration.test_oidc_attempts import attempt_case as attempt_case
from tests.integration.test_oidc_callback import callback_db_case as callback_db_case
from tests.integration.test_operator_sessions import operator_db_case as operator_db_case
from tests.integration.test_operator_sessions import records
from tests.integration.test_organization_setup import setup_case as setup_case
from tests.integration.test_recipient_flow import recipient_db_case as recipient_db_case
from tests.operator_review_support import install_durable_operator_fixture

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def replacement_case(operator_db_case):
    r = operator_db_case
    r.old = await r.store().issue(r.c.actor, r.plan.review_id)
    r.reviewer = uuid4()
    async with r.c.factory() as session, session.begin():
        session.add(
            User(
                id=r.reviewer,
                organization_id=r.c.platform,
                email="reviewer@example.com",
                full_name="Fictional reviewer",
                is_active=True,
            )
        )
        await session.flush()
        await session.execute(
            users.update()
            .where(users.c.id == r.reviewer)
            .values(
                approval_status="approved",
                approval_decided_by=r.c.operator,
                approval_decided_at=r.c.clock[0],
            )
        )
    r.c.clock[0] += timedelta(seconds=1)
    r.actor = VerifiedSetupOperator(r.c.operator, r.c.clock[0])
    r.review = ReviewedOperatorReplacement(
        uuid4(),
        r.plan.review_id,
        r.old.session_id,
        r.reviewer,
        Mode.REAUTHENTICATE,
        r.c.clock[0],
        r.c.clock[0] + timedelta(minutes=9),
    )
    r.recovery = lambda review=None: ReviewedOperatorRecovery(
        r.store(), reviews=[review or r.review]
    )
    return r


async def replacement_records(r):
    rows, audits = await records(r)
    async with r.c.factory() as session:
        receipt = (
            (
                await session.execute(
                    sa.select(receipts).where(receipts.c.organization_id == r.plan.organization_id)
                )
            )
            .mappings()
            .all()
        )
        review_audits = list(
            (
                await session.scalars(
                    sa.select(AuditLog).where(
                        AuditLog.organization_id == r.plan.organization_id,
                        AuditLog.resource_type == "operator_replacement_review",
                    )
                )
            ).all()
        )
    return rows, audits, [dict(value) for value in receipt], review_audits


async def test_reauthentication_rotates_atomically_and_old_cookie_never_revives(replacement_case):
    r = replacement_case
    new = await r.recovery().replace(r.actor, r.review.review_id, prior_token=r.old.token)
    assert new.token != r.old.token and new.session_id != r.old.session_id
    assert await r.store().verify(new.token, organization_id=r.plan.organization_id) == r.actor
    with pytest.raises(AuthenticationError):
        await r.store().verify(r.old.token, organization_id=r.plan.organization_id)
    with pytest.raises(AuthenticationError):
        await r.recovery().replace(r.actor, r.review.review_id, prior_token=r.old.token)
    rows, audits, used, review_audits = await replacement_records(r)
    assert len(rows) == 2 and len(audits) == 3 and len(used) == len(review_audits) == 1
    assert (
        used[0]["predecessor_id"] == r.old.session_id and used[0]["successor_id"] == new.session_id
    )
    assert review_audits[0].action == "operator_session.reauthenticated"
    assert r.old.token not in str(used) + str(review_audits[0].details)
    assert new.token not in str(used) + str(review_audits[0].details)


@pytest.mark.parametrize("prior_state", ["expired", "revoked"])
async def test_reviewed_recovery_uses_fresh_mfa_and_separate_approved_reviewer(
    replacement_case, prior_state
):
    r = replacement_case
    if prior_state == "revoked":
        await r.store().revoke(
            r.old.token, organization_id=r.plan.organization_id, operator=r.actor
        )
    else:
        r.c.clock[0] = r.old.expires_at
        r.actor = VerifiedSetupOperator(r.c.operator, r.c.clock[0])
    review = replace(r.review, mode=Mode.RECOVER)
    new = await r.recovery(review).replace(r.actor, review.review_id)
    assert await r.store().verify(new.token, organization_id=r.plan.organization_id) == r.actor
    with pytest.raises(AuthenticationError):
        await r.store().verify(r.old.token, organization_id=r.plan.organization_id)
    rows, audits, used, review_audits = await replacement_records(r)
    assert len(rows) == 2 and len(audits) == 3 and len(used) == len(review_audits) == 1
    assert review_audits[0].action == "operator_session.recovered"


async def test_concurrent_reauthentication_has_one_success_and_one_receipt(replacement_case):
    r = replacement_case
    outcomes = await asyncio.gather(
        *[
            r.recovery().replace(r.actor, r.review.review_id, prior_token=r.old.token)
            for _ in range(2)
        ],
        return_exceptions=True,
    )
    assert sum(isinstance(result, AuthenticationError) for result in outcomes) == 1
    assert sum(not isinstance(result, BaseException) for result in outcomes) == 1
    rows, _, used, review_audits = await replacement_records(r)
    assert len(rows) == 2 and len(used) == len(review_audits) == 1


@pytest.mark.parametrize(
    "denial",
    [
        "wrong_cookie",
        "same_mfa",
        "active_recovery",
        "revoked_reauthentication",
        "expired_reauthentication",
        "reviewer_inactive",
        "reviewer_unapproved",
        "reviewer_other_platform",
        "subject_inactive",
        "subject_unapproved",
        "changed_access",
        "wrong_predecessor",
    ],
)
async def test_policy_denials_preserve_old_state_without_receipt(replacement_case, denial):
    r = replacement_case
    review, actor, token = r.review, r.actor, r.old.token
    if denial == "wrong_cookie":
        token = secrets.token_urlsafe(32)
    elif denial == "same_mfa":
        actor = r.c.actor
        review = replace(review, reviewed_at=r.plan.reviewed_at)
    elif denial == "active_recovery":
        review, token = replace(review, mode=Mode.RECOVER), None
    elif denial == "revoked_reauthentication":
        await r.store().revoke(token, organization_id=r.plan.organization_id, operator=actor)
    elif denial == "expired_reauthentication":
        r.c.clock[0] = r.old.expires_at
        actor = VerifiedSetupOperator(r.c.operator, r.c.clock[0])
    elif denial == "changed_access":
        store = r.store(replace(r.plan, expires_at=r.plan.expires_at + timedelta(seconds=1)))
        r.recovery = lambda review=None: ReviewedOperatorRecovery(
            store, reviews=[review or r.review]
        )
    elif denial == "wrong_predecessor":
        review = replace(review, predecessor_id=uuid4())
    else:
        async with r.c.factory() as session, session.begin():
            identifier = r.c.operator if denial.startswith("subject") else r.reviewer
            changes = (
                {"is_active": False}
                if denial.endswith("inactive")
                else (
                    {"organization_id": r.plan.organization_id}
                    if denial == "reviewer_other_platform"
                    else {
                        "approval_status": "pending",
                        "approval_decided_by": None,
                        "approval_decided_at": None,
                    }
                )
            )
            await session.execute(users.update().where(users.c.id == identifier).values(**changes))
    before = await replacement_records(r)
    with pytest.raises(AuthenticationError):
        await r.recovery(review).replace(actor, review.review_id, prior_token=token)
    rows, _, used, review_audits = await replacement_records(r)
    assert len(rows) == len(before[0]) == 1 and not used and not review_audits
    assert rows[0]["revoked_at"] == before[0][0]["revoked_at"]


@pytest.mark.parametrize("failure", ["receipt", "replacement_audit", "session_audit"])
async def test_persistence_failure_rolls_back_old_revocation_new_session_and_receipt(
    replacement_case, failure
):
    r = replacement_case
    if failure == "replacement_audit":
        target = patch.object(
            ReviewedOperatorRecovery, "_audit", side_effect=SQLAlchemyError("private failure")
        )
    elif failure == "session_audit":
        target = patch.object(
            type(r.store()), "_audit", side_effect=SQLAlchemyError("private failure")
        )
    else:

        def broken():
            raise SQLAlchemyError("private receipt failure")

        target = patch.object(receipts, "insert", side_effect=broken)
    with target, pytest.raises(AuthenticationError):
        await r.recovery().replace(r.actor, r.review.review_id, prior_token=r.old.token)
    rows, audits, used, review_audits = await replacement_records(r)
    assert (
        len(rows) == len(audits) == 1
        and rows[0]["revoked_at"] is None
        and not used
        and not review_audits
    )
    assert await r.store().verify(r.old.token, organization_id=r.plan.organization_id) == r.c.actor


async def test_new_recovery_review_cannot_reuse_consumed_predecessor_after_lost_ack(
    replacement_case,
):
    r = replacement_case
    await r.recovery().replace(r.actor, r.review.review_id, prior_token=r.old.token)
    another = replace(r.review, review_id=uuid4(), mode=Mode.RECOVER)
    with pytest.raises(AuthenticationError):
        await r.recovery(another).replace(r.actor, another.review_id)
    rows, _, used, review_audits = await replacement_records(r)
    assert len(rows) == 2 and len(used) == len(review_audits) == 1


async def test_reauthentication_preserves_other_independent_sessions(replacement_case):
    r = replacement_case
    independent = await r.store().issue(r.actor, r.plan.review_id)
    new = await r.recovery().replace(r.actor, r.review.review_id, prior_token=r.old.token)
    assert (
        await r.store().verify(independent.token, organization_id=r.plan.organization_id) == r.actor
    )
    assert await r.store().verify(new.token, organization_id=r.plan.organization_id) == r.actor
    with pytest.raises(AuthenticationError):
        await r.store().verify(r.old.token, organization_id=r.plan.organization_id)


async def test_review_page_requires_new_cookie_and_new_csrf_after_reauthentication(
    recipient_db_case,
):
    r = recipient_db_case
    c = r.d.c.e.c
    org = r.d.c.orgs[0]
    compositions, _ = install_durable_operator_fixture(
        r.apps, r.flow, r.plans, c.factory, r.d.origins, c.actor, c.platform, r.clock
    )
    auth = compositions[org].authentication
    old = await auth.issue(c.actor, r.plans[org].enrollment.review_id)
    reviewer = uuid4()
    try:
        async with c.factory() as session, session.begin():
            session.add(
                User(
                    id=reviewer,
                    organization_id=c.platform,
                    email="reviewer@example.com",
                    full_name="Fictional reviewer",
                    is_active=True,
                )
            )
            await session.flush()
            await session.execute(
                users.update()
                .where(users.c.id == reviewer)
                .values(
                    approval_status="approved",
                    approval_decided_by=c.operator,
                    approval_decided_at=c.clock[0],
                )
            )
        page = PAGE.replace("{review_id}", str(r.plans[org].enrollment.review_id))
        endpoint = PREFIX + "/reviews/" + str(r.plans[org].enrollment.review_id) + "/inspect"

        def csrf(response):
            assert response.status_code == 200, response.text
            return {
                "Origin": r.d.origins[org],
                "X-CSRF-Token": re.search(
                    'name="review-csrf" content="([a-f0-9]+)"', response.text
                )[1],
            }

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=r.apps[org]), base_url=r.d.origins[org]
        ) as client:
            cookie = "__Host-dpd_operator_" + org.hex
            client.cookies.set(cookie, old.token)
            headers = csrf(await client.get(page))
            assert (await client.post(endpoint, headers=headers, json={})).status_code == 200
            c.clock[0] += timedelta(seconds=1)
            actor = VerifiedSetupOperator(c.operator, c.clock[0])
            review = ReviewedOperatorReplacement(
                uuid4(),
                r.plans[org].enrollment.review_id,
                old.session_id,
                reviewer,
                Mode.REAUTHENTICATE,
                c.clock[0],
                c.clock[0] + timedelta(minutes=5),
            )
            new = await ReviewedOperatorRecovery(auth, reviews=[review]).replace(
                actor, review.review_id, prior_token=old.token
            )
            assert (await client.post(endpoint, headers=headers, json={})).status_code == 401
            client.cookies.set(cookie, new.token)
            assert (await client.post(endpoint, headers=headers, json={})).status_code == 403
            fresh = csrf(await client.get(page))
            assert fresh["X-CSRF-Token"] != headers["X-CSRF-Token"]
            response = await client.post(endpoint, headers=fresh, json={})
            assert response.status_code == 200 and response.json()["outcome"] == "pending"
            assert old.token not in response.text and new.token not in response.text
    finally:
        async with c.factory() as session, session.begin():
            await session.execute(
                receipts.delete().where(receipts.c.organization_id.in_(r.d.c.orgs))
            )
            await session.execute(
                sessions.delete().where(sessions.c.organization_id.in_(r.d.c.orgs))
            )
