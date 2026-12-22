"""Disposable PostgreSQL outcome inspection, current authority and atomic audit checks."""

import os
import re
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.exc import SQLAlchemyError

from apps.api.app.operator_application import PAGE, PREFIX
from apps.api.app.recipient_application import PREFIX as RECIPIENT
from core.exceptions.errors import AuthenticationError, AuthorizationError
from database.models.governance import AuditLog
from database.models.organization_membership import OrganizationInvitation as Invite
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.account_registration import users
from database.repositories.invitation_outcomes import ACTION, InvitationOutcomeReview
from database.repositories.invitation_redemption import ACTION as REDEMPTION
from database.repositories.membership_sessions import sessions
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_invitation_redemption import counts
from tests.integration.test_invitation_redemption import redemption_case as redemption_case
from tests.integration.test_oidc_attempts import attempt_case as attempt_case
from tests.integration.test_oidc_callback import callback_db_case as callback_db_case
from tests.integration.test_organization_setup import setup_case as setup_case
from tests.integration.test_recipient_flow import ready
from tests.integration.test_recipient_flow import recipient_db_case as recipient_db_case
from tests.operator_review_support import install_operator_fixture

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def inspection_case(recipient_db_case):
    r = recipient_db_case
    r.operator = r.d.c.e.c.actor
    r.review, r.operator_tokens = install_operator_fixture(
        r.apps, r.flow, r.plans, r.d.c.e.c.factory, r.d.origins, lambda: r.operator, r.clock
    )
    r.operators = {
        org: httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=r.d.origins[org],
            follow_redirects=False,
        )
        for org, app in r.apps.items()
    }
    for org, client in r.operators.items():
        client.cookies.set("__Host-dpd_operator_" + org.hex, r.operator_tokens[org])
    try:
        yield r
    finally:
        for client in r.operators.values():
            await client.aclose()


async def inspection_headers(r, org):
    response = await r.operators[org].get(
        PAGE.replace("{review_id}", str(r.plans[org].enrollment.review_id))
    )
    assert response.status_code == 200, response.text
    return {
        "Origin": r.d.origins[org],
        "X-CSRF-Token": re.search('name="review-csrf" content="([a-f0-9]+)"', response.text)[1],
    }


async def inspect(r, org, headers=None):
    return await r.operators[org].post(
        PREFIX + "/reviews/" + str(r.plans[org].enrollment.review_id) + "/inspect",
        headers=headers or await inspection_headers(r, org),
        json={},
    )


async def audits(r, org):
    async with r.d.c.e.c.factory() as session:
        return list(
            (
                await session.scalars(
                    sa.select(AuditLog).where(
                        AuditLog.organization_id == org, AuditLog.action == ACTION
                    )
                )
            ).all()
        )


async def test_pending_and_committed_acceptance_have_distinct_audited_reads(inspection_case):
    r = inspection_case
    for org in r.d.c.orgs:
        r.calls.clear()
        response = await inspect(r, org)
        assert response.status_code == 200 and response.json()["outcome"] == "pending"
        assert await counts(r.c, org) == (0, 0, "pending", 0)
        _, headers = await ready(r, org)
        accepted = await r.clients[org].post(
            RECIPIENT + "/accept", headers=headers, json={"token": r.c.tokens[org]}
        )
        assert accepted.status_code == 200
        response = await inspect(r, org)
        data = response.json()
        assert response.status_code == 200 and data["outcome"] == "accepted_recorded"
        assert await counts(r.c, org) == (1, 1, "accepted", 1)
        assert not data["acceptance_retry_allowed"] and not data["member_session_created"]
        assert "set-cookie" not in response.headers
        assert len(await audits(r, org)) == 2
        assert r.c.tokens[org] not in str(data) and r.plans[org].enrollment.subject not in str(data)
        async with r.d.c.e.c.factory() as session:
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(sessions)
                    .where(
                        sessions.c.organization_id == org, sessions.c.user_id == r.c.targets[org]
                    )
                )
                == 0
            )


async def test_failed_acknowledgement_reconciles_then_reports_current_suspension(inspection_case):
    r, org = inspection_case, inspection_case.d.c.orgs[0]
    _, headers = await ready(r, org)
    original = r.store.finish

    async def finish(*args, accepted):
        if accepted:
            raise AuthenticationError("synthetic lost acknowledgement")
        return await original(*args, accepted=accepted)

    with patch.object(r.store, "finish", side_effect=finish):
        response = await r.clients[org].post(
            RECIPIENT + "/accept", headers=headers, json={"token": r.c.tokens[org]}
        )
    assert response.status_code == 401
    data = (await inspect(r, org)).json()
    assert data["outcome"] == "accepted_recorded" and data["intent_counts"] == {"failed": 1}
    async with r.d.c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member)
            .where(Member.organization_id == org, Member.user_id == r.c.targets[org])
            .values(status="suspended", version=2)
        )
    data = (await inspect(r, org)).json()
    assert data["outcome"] == "accepted_recorded" and data["membership_status"] == "suspended"
    assert data["membership_version"] == 2 and r.calls == [org]


@pytest.mark.parametrize("denial", ["stale", "future", "wrong_operator", "unapproved", "inactive"])
async def test_authority_is_rechecked_after_page_load_before_data_or_audit(inspection_case, denial):
    r, org = inspection_case, inspection_case.d.c.orgs[0]
    headers = await inspection_headers(r, org)
    if denial in {"stale", "future"}:
        r.d.c.e.c.clock[0] += timedelta(minutes=-1 if denial == "future" else 6)
    elif denial == "wrong_operator":
        token = r.apps[org].state.operator_mock_authentication.seed(
            org, replace(r.operator, user_id=uuid4())
        )
        r.operators[org].cookies.set("__Host-dpd_operator_" + org.hex, token)
    else:
        async with r.d.c.e.c.factory() as session, session.begin():
            await session.execute(
                sa.update(users)
                .where(users.c.id == r.operator.user_id)
                .values(
                    **(
                        {"is_active": False}
                        if denial == "inactive"
                        else {
                            "approval_status": "pending",
                            "approval_decided_by": None,
                            "approval_decided_at": None,
                        }
                    )
                )
            )
    response = await inspect(r, org, headers)
    assert response.status_code in {401, 403} and "outcome" not in response.json()
    assert not await audits(r, org) and await counts(r.c, org) == (0, 0, "pending", 0)


async def test_audit_failure_returns_no_snapshot_and_rolls_back(inspection_case):
    r, org = inspection_case, inspection_case.d.c.orgs[0]
    headers = await inspection_headers(r, org)
    with patch.object(
        InvitationOutcomeReview, "_audit", side_effect=SQLAlchemyError("private failure")
    ):
        response = await inspect(r, org, headers)
    assert response.status_code == 401 and "private failure" not in response.text
    assert not await audits(r, org) and await counts(r.c, org) == (0, 0, "pending", 0)


async def test_revoked_and_conflicting_acceptance_records_fail_closed(inspection_case):
    r, org = inspection_case, inspection_case.d.c.orgs[0]
    async with r.d.c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Invite)
            .where(Invite.id == r.plans[org].invitation_id)
            .values(status="revoked", revoked_at=r.clock())
        )
    assert (await inspect(r, org)).json()["outcome"] == "revoked"
    async with r.d.c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Invite)
            .where(Invite.id == r.plans[org].invitation_id)
            .values(status="pending", revoked_at=None)
        )
    _, headers = await ready(r, org)
    assert (
        await r.clients[org].post(
            RECIPIENT + "/accept", headers=headers, json={"token": r.c.tokens[org]}
        )
    ).status_code == 200
    async with r.d.c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(AuditLog)
            .where(AuditLog.organization_id == org, AuditLog.action == REDEMPTION)
            .values(details={"fingerprint": "conflicting"})
        )
    data = (await inspect(r, org)).json()
    assert data["outcome"] == "unconfirmed" and data["redemption_audit_id"] is None


async def test_nonallowlisted_org_or_review_rejected_before_storage(inspection_case):
    r, org = inspection_case, inspection_case.d.c.orgs[0]
    for organization, review in [(uuid4(), r.plans[org].enrollment.review_id), (org, uuid4())]:
        with pytest.raises(AuthorizationError):
            await r.review.inspect(organization, review, r.operator)
    assert not await audits(r, org)


@pytest.mark.parametrize("change", ["revoked", "expired"])
async def test_existing_page_cannot_inspect_after_operator_session_ends(inspection_case, change):
    r, org = inspection_case, inspection_case.d.c.orgs[0]
    headers = await inspection_headers(r, org)
    if change == "revoked":
        await r.apps[org].state.operator_mock_authentication.revoke(
            r.operator_tokens[org], organization_id=org
        )
    else:
        r.d.c.e.c.clock[0] += timedelta(minutes=5)
    response = await inspect(r, org, headers)
    assert response.status_code == 401 and "outcome" not in response.json()
    assert not await audits(r, org) and await counts(r.c, org) == (0, 0, "pending", 0)
    page = await r.operators[org].get(
        PAGE.replace("{review_id}", str(r.plans[org].enrollment.review_id))
    )
    assert page.status_code == 401 and "review-csrf" not in page.text
