"""Management request contracts through the existing synthetic session/CSRF transport."""

import secrets
from dataclasses import replace
from uuid import uuid4

import pytest

from apps.api.app.membership_application import PREFIX
from apps.api.app.membership_management import create_mock_membership_management
from core.exceptions.errors import AuthorizationError, ConflictError, NotFoundError
from core.security.organization_membership import (
    InvitationSnapshot,
    IssuedInvitation,
    OrganizationRole,
    SessionMembershipActor,
)
from tests.test_oidc_callback import callback_case as callback_case
from tests.test_oidc_callback import route_case as route_case
from tests.unit.test_membership_browser import browser_case as browser_case
from tests.unit.test_membership_browser import headers, login


@pytest.fixture
def management_case(browser_case):
    c = browser_case
    c.checked = replace(
        c.checked,
        membership=replace(c.checked.membership, role=OrganizationRole.OWNER),
        mfa_verified_at=c.now,
    )
    c.management_calls, c.invites = [], {}
    c.management_error = None

    class Store:
        async def require_membership(self, actor):
            assert (
                isinstance(actor, SessionMembershipActor)
                and actor.session_id == c.checked.session_id
            )
            if c.management_error:
                raise c.management_error
            return c.checked.membership

        async def owner(self, actor):
            member = await self.require_membership(actor)
            if member.role is not OrganizationRole.OWNER:
                raise AuthorizationError("private policy detail")

        async def list_invitations(self, actor, *, limit):
            await self.owner(actor)
            return list(c.invites.values())[:limit]

        async def list_memberships(self, actor, *, limit):
            await self.owner(actor)
            return [c.checked.membership][:limit]

        async def invite(self, actor, *, email, role, lifetime):
            await self.owner(actor)
            c.management_calls.append(("invite", actor, email, role))
            if any(row.email == email and row.status == "pending" for row in c.invites.values()):
                raise ConflictError("private email duplication")
            invitation_id = uuid4()
            c.invites[invitation_id] = InvitationSnapshot(
                invitation_id, c.org, email, role, "pending", 1, c.now, c.now + lifetime
            )
            return IssuedInvitation(
                invitation_id, c.org, role, c.now + lifetime, secrets.token_urlsafe(32)
            )

        async def revoke(self, actor, invitation_id, *, version):
            await self.owner(actor)
            row = c.invites.get(invitation_id)
            if row is None:
                raise NotFoundError("private invitation detail")
            if row.status == "revoked":
                return row.version
            if version != row.version:
                raise ConflictError("private stale version")
            c.invites[invitation_id] = replace(row, status="revoked", version=version + 1)
            return version + 1

        async def change(self, actor, user_id, *, version, role, status):
            await self.owner(actor)
            c.management_calls.append(("change", actor, user_id, version))
            return replace(
                c.checked.membership, user_id=user_id, role=role, status=status, version=version + 1
            )

    transport = c.browser_app.state.membership_mock_session_transport
    c.browser_app.include_router(
        create_mock_membership_management(store=Store(), get_actor=transport["get_actor"]),
        prefix=PREFIX,
    )
    return c


def test_owner_can_create_list_and_revoke_without_redisplaying_invitation_token(management_case):
    c = management_case
    csrf = login(c)
    response = c.client.post(
        PREFIX + "/invitations",
        headers=headers(csrf),
        json={"email": "fictional@example.com", "role": "agent"},
    )
    assert response.status_code == 201 and response.json()["delivery"] == "not_sent"
    token, invitation_id = response.json()["token"], response.json()["id"]
    assert len(token) == 43
    listed = c.client.get(PREFIX + "/invitations")
    assert listed.status_code == 200 and token not in listed.text
    assert listed.json()["items"][0]["email"] == "fictional@example.com"
    for _ in range(2):
        revoked = c.client.post(
            PREFIX + "/invitations/" + invitation_id + "/revoke",
            headers=headers(csrf),
            json={"version": 1},
        )
        assert revoked.status_code == 200 and revoked.json()["version"] == 2
    assert c.management_calls[0][1].organization_id == c.org
    assert c.management_calls[0][1].user_id == c.user


@pytest.mark.parametrize(
    "role", [OrganizationRole.MANAGER, OrganizationRole.AGENT, OrganizationRole.AUDITOR]
)
def test_nonowners_cannot_manage_staff_but_can_read_their_onboarding_status(management_case, role):
    c = management_case
    c.checked = replace(c.checked, membership=replace(c.checked.membership, role=role))
    csrf = login(c)
    response = c.client.post(
        PREFIX + "/invitations",
        headers=headers(csrf),
        json={"email": "fictional@example.com", "role": "owner"},
    )
    assert response.status_code == 403 and not c.management_calls
    assert c.client.get(PREFIX + "/invitations").status_code == 403
    onboarding = c.client.get(PREFIX + "/onboarding")
    assert onboarding.status_code == 200 and onboarding.json()["manage_staff"] is False
    assert onboarding.json()["recipient_redemption_enabled"] is False


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "fictional@example.com", "role": "platform_operator"},
        {"email": "fictional@example.com", "role": "agent", "organization_id": "untrusted"},
        {"email": "fictional@example.com", "role": "agent", "actor": {}},
        {"email": "fictional@example.com", "role": "agent", "lifetime_minutes": True},
        {"email": "fictional@example.com", "role": "agent", "lifetime_minutes": 10081},
        {"email": "x" * 255, "role": "agent"},
        {},
        [],
    ],
)
def test_strict_request_contract_refuses_client_authority_and_unbounded_input(
    management_case, payload
):
    c = management_case
    csrf = login(c)
    response = c.client.post(PREFIX + "/invitations", headers=headers(csrf), json=payload)
    assert response.status_code == 422 and not c.management_calls


@pytest.mark.parametrize(
    "raw",
    [
        b'{"email":"fictional@example.com","role":"agent","role":"owner"}',
        b'{"email":"fictional@example.com","role":"agent","extra":NaN}',
        b" " * 4097,
        b"not-json",
    ],
)
def test_ambiguous_or_oversized_json_is_not_processed(management_case, raw):
    c = management_case
    csrf = login(c)
    response = c.client.post(
        PREFIX + "/invitations",
        headers={**headers(csrf), "Content-Type": "application/json"},
        content=raw,
    )
    assert response.status_code == 422 and not c.management_calls


def test_csrf_and_content_type_are_required_before_management_work(management_case):
    c = management_case
    csrf = login(c)
    assert (
        c.client.post(
            PREFIX + "/invitations", json={"email": "fictional@example.com", "role": "agent"}
        ).status_code
        == 403
    )
    assert (
        c.client.post(
            PREFIX + "/invitations", headers=headers(csrf), content="role=owner"
        ).status_code
        == 400
    )
    assert not c.management_calls


@pytest.mark.parametrize(
    "query",
    [
        "?limit=0",
        "?limit=101",
        "?limit=1&limit=2",
        "?organization_id=untrusted",
        "?limit=-1",
        "?limit=abc",
    ],
)
def test_invitation_listing_is_bounded_and_cannot_select_organization(management_case, query):
    c = management_case
    login(c)
    assert c.client.get(PREFIX + "/invitations" + query).status_code in {400, 422}


def test_change_uses_trusted_actor_and_version_but_cannot_change_self(management_case):
    c = management_case
    csrf = login(c)
    body = {"version": 1, "role": "auditor", "status": "suspended"}
    assert (
        c.client.patch(
            PREFIX + "/members/" + str(c.user), headers=headers(csrf), json=body
        ).status_code
        == 403
    )
    target = uuid4()
    response = c.client.patch(PREFIX + "/members/" + str(target), headers=headers(csrf), json=body)
    assert response.status_code == 200 and response.json()["version"] == 2
    assert c.management_calls[-1][1].user_id == c.user and c.management_calls[-1][2] == target


@pytest.mark.parametrize(
    "failure,status",
    [
        (AuthorizationError("private"), 403),
        (ConflictError("private"), 409),
        (NotFoundError("private"), 404),
        (RuntimeError("private"), 503),
    ],
)
def test_store_failures_are_private_and_keep_their_relevant_status(
    management_case, failure, status
):
    c = management_case
    login(c)
    c.management_error = failure
    response = c.client.get(PREFIX + "/onboarding")
    assert response.status_code == status and "private" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_redemption_and_registration_are_not_exposed(management_case):
    c = management_case
    for path in ("/invitations/redeem", "/organizations", "/register"):
        assert c.client.post(PREFIX + path).status_code in {404, 405}


def test_member_roster_is_owner_only_and_returns_no_session_credentials(management_case):
    c = management_case
    login(c)
    response = c.client.get(PREFIX + "/members?limit=1")
    assert response.status_code == 200 and response.json()["items"][0]["user_id"] == str(c.user)
    assert c.session_token not in response.text
    c.checked = replace(
        c.checked, membership=replace(c.checked.membership, role=OrganizationRole.AGENT)
    )
    assert c.client.get(PREFIX + "/members").status_code == 403
