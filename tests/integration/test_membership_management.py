"""Disposable database management requests; owner MFA is a synthetic trusted fixture.

The Google callback does not establish MFA. These assertions do not prove provider acceptance.
"""

import os
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
import sqlalchemy as sa

from apps.api.app.membership_application import PREFIX
from core.exceptions.errors import AuthenticationError, AuthorizationError
from core.security.membership_sessions import VerifiedOrganizationIdentity
from core.security.organization_membership import (
    MembershipActor,
    OrganizationRole,
    SessionMembershipActor,
    invitation_digest,
)
from database.models.governance import AuditLog
from database.models.identity import User
from database.models.organization_membership import OrganizationInvitation as Invite
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.account_registration import identities
from database.repositories.organization_memberships import OrganizationMembershipStore
from database.repositories.organization_setup import approval_users
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_oidc_attempts import attempt_case as attempt_case
from tests.integration.test_oidc_callback import callback_db_case as callback_db_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


async def staff_session(d, org, *, role="owner"):
    async with d.c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member).where(Member.organization_id == org).values(role=role)
        )
    review = next(review for review in d.c.e.reviews if review.organization_id == org)
    now = d.c.e.c.clock[0]
    # Explicit synthetic MFA proof, not a Google/OIDC adapter claim.
    issued = await d.member_sessions.issue(
        org, VerifiedOrganizationIdentity(review.issuer, review.subject, now, now)
    )
    d.clients[org].cookies.set(
        "__Host-dpd_member_" + org.hex,
        issued.token,
        domain=urlsplit(d.origins[org]).hostname,
        path="/",
    )
    response = await d.clients[org].get(PREFIX + "/session/csrf")
    assert response.status_code == 200
    return issued.token, {"Origin": d.origins[org], "X-CSRF-Token": response.json()["csrf_token"]}


async def test_two_owner_namespaces_create_list_and_revoke_separate_invitations(callback_db_case):
    d, created, auth = callback_db_case, {}, {}
    for org in d.c.orgs:
        _token, auth[org] = await staff_session(d, org)
        response = await d.clients[org].post(
            PREFIX + "/invitations",
            headers=auth[org],
            json={"email": "fictional-staff@example.com", "role": "agent"},
        )
        assert response.status_code == 201 and response.json()["delivery"] == "not_sent"
        created[org] = response.json()
        duplicate = await d.clients[org].post(
            PREFIX + "/invitations",
            headers=auth[org],
            json={"email": "fictional-staff@example.com", "role": "agent"},
        )
        assert duplicate.status_code == 409
        listed = await d.clients[org].get(PREFIX + "/invitations")
        assert listed.status_code == 200 and len(listed.json()["items"]) == 1
        assert created[org]["token"] not in listed.text
        members = await d.clients[org].get(PREFIX + "/members")
        review = next(review for review in d.c.e.reviews if review.organization_id == org)
        assert members.json()["items"][0]["user_id"] == str(review.user_id)
    one, two = d.c.orgs
    assert created[one]["id"] != created[two]["id"]
    foreign = await d.clients[two].post(
        PREFIX + "/invitations/" + created[one]["id"] + "/revoke",
        headers=auth[two],
        json={"version": 1},
    )
    assert foreign.status_code == 404
    for _ in range(2):
        revoked = await d.clients[one].post(
            PREFIX + "/invitations/" + created[one]["id"] + "/revoke",
            headers=auth[one],
            json={"version": 1},
        )
        assert revoked.status_code == 200 and revoked.json()["version"] == 2
    async with d.c.e.c.factory() as session:
        rows = (
            await session.scalars(sa.select(Invite).where(Invite.organization_id.in_(d.c.orgs)))
        ).all()
        assert len(rows) == 2
        assert all(
            row.token_digest == invitation_digest(created[row.organization_id]["token"])
            for row in rows
        )
        assert next(row for row in rows if row.organization_id == two).status == "pending"


@pytest.mark.parametrize("role", ["manager", "agent", "auditor"])
async def test_nonowners_cannot_manage_staff_over_http(callback_db_case, role):
    d, org = callback_db_case, callback_db_case.c.orgs[0]
    _token, auth = await staff_session(d, org, role=role)
    status = await d.clients[org].get(PREFIX + "/onboarding")
    assert status.status_code == 200 and status.json()["manage_staff"] is False
    assert (await d.clients[org].get(PREFIX + "/members")).status_code == 403
    assert (await d.clients[org].get(PREFIX + "/invitations")).status_code == 403
    assert (
        await d.clients[org].post(
            PREFIX + "/invitations",
            headers=auth,
            json={"email": "fictional@example.com", "role": "owner"},
        )
    ).status_code == 403


async def test_role_change_is_scoped_versioned_and_invalidates_target_session(callback_db_case):
    d, org = callback_db_case, callback_db_case.c.orgs[0]
    _owner, auth = await staff_session(d, org)
    target, subject = uuid4(), "fictional-new-staff-subject"
    async with d.c.e.c.factory() as session, session.begin():
        session.add(
            User(
                id=target,
                organization_id=org,
                email="fictional-target@example.com",
                full_name="Fictional target",
                is_active=True,
            )
        )
        await session.flush()
        await session.execute(
            sa.update(approval_users)
            .where(approval_users.c.id == target)
            .values(
                approval_status="approved",
                approval_decided_by=d.c.e.c.operator,
                approval_decided_at=d.c.e.c.clock[0],
            )
        )
        session.add(
            Member(organization_id=org, user_id=target, role="agent", status="active", version=1)
        )
        await session.execute(
            sa.insert(identities).values(
                id=uuid4(),
                organization_id=org,
                user_id=target,
                issuer=d.providers[org].issuer,
                subject=subject,
            )
        )
    issued = await d.member_sessions.issue(
        org, VerifiedOrganizationIdentity(d.providers[org].issuer, subject, d.c.e.c.clock[0])
    )
    target_cookie = {"Cookie": "__Host-dpd_member_" + org.hex + "=" + issued.token}
    assert (
        await d.clients[org].get(PREFIX + "/session/me", headers=target_cookie)
    ).status_code == 200
    body = {"version": 1, "role": "auditor", "status": "suspended"}
    response = await d.clients[org].patch(
        PREFIX + "/members/" + str(target), headers=auth, json=body
    )
    assert response.status_code == 200 and response.json()["version"] == 2
    assert (
        await d.clients[org].get(PREFIX + "/session/me", headers=target_cookie)
    ).status_code == 401
    assert (
        await d.clients[org].patch(PREFIX + "/members/" + str(target), headers=auth, json=body)
    ).status_code == 409
    foreign = d.c.e.reviews[1].user_id
    assert (
        await d.clients[org].patch(PREFIX + "/members/" + str(foreign), headers=auth, json=body)
    ).status_code == 404


async def test_revoked_after_request_verification_cannot_authorize_invitation(callback_db_case):
    d, org = callback_db_case, callback_db_case.c.orgs[0]
    token, _auth = await staff_session(d, org)
    checked = await d.member_sessions.verify(token, organization_id=org)
    actor = SessionMembershipActor(
        org, checked.membership.user_id, checked.membership.version, checked.session_id
    )
    await d.member_sessions.revoke(token, organization_id=org)
    with pytest.raises(AuthenticationError):
        await d.member_sessions.membership_store().invite(
            actor, email="fictional@example.com", role=OrganizationRole.AGENT
        )
    async with d.c.e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count()).select_from(Invite).where(Invite.organization_id == org)
            )
            == 0
        )


@pytest.mark.parametrize("expiry", ["mfa", "session"])
async def test_authority_expiring_during_command_rolls_back_invitation_and_audit(
    callback_db_case, expiry
):
    d, org = callback_db_case, callback_db_case.c.orgs[0]
    token, _auth = await staff_session(d, org)
    checked = await d.member_sessions.verify(token, organization_id=org)
    actor = SessionMembershipActor(
        org, checked.membership.user_id, checked.membership.version, checked.session_id
    )
    store = d.member_sessions.membership_store()
    audit = store._audit

    def delayed(*args):
        audit(*args)
        d.c.e.c.clock[0] += timedelta(minutes=15 if expiry == "mfa" else 60)

    with patch.object(store, "_audit", side_effect=delayed), pytest.raises(AuthenticationError):
        await store.invite(actor, email="fictional@example.com", role=OrganizationRole.AGENT)
    async with d.c.e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count()).select_from(Invite).where(Invite.organization_id == org)
            )
            == 0
        )
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(AuditLog.organization_id == org, AuditLog.action == "invitation_created")
            )
            == 0
        )


async def test_session_actor_cannot_be_downgraded_or_used_without_session_policy(callback_db_case):
    d, org = callback_db_case, callback_db_case.c.orgs[0]
    token, _auth = await staff_session(d, org)
    checked = await d.member_sessions.verify(token, organization_id=org)
    member = checked.membership
    with pytest.raises(AuthorizationError):
        await d.member_sessions.membership_store().invite(
            MembershipActor(org, member.user_id, member.version),
            email="fictional@example.com",
            role=OrganizationRole.AGENT,
        )
    with pytest.raises(AuthorizationError):
        await OrganizationMembershipStore(d.c.e.c.factory).invite(
            SessionMembershipActor(org, member.user_id, member.version, checked.session_id),
            email="fictional@example.com",
            role=OrganizationRole.AGENT,
        )
