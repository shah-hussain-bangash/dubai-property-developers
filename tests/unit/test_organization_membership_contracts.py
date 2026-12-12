"""Identity assertions are trusted adapter output, never client request models."""

import hashlib
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from core.exceptions.errors import ConflictError
from core.security.organization_membership import (
    IssuedInvitation,
    MembershipActor,
    MembershipStatus,
    OrganizationRole,
    VerifiedInvitationRecipient,
    invitation_digest,
    normalize_invitation_email,
)
from database.models.identity import User
from database.models.organization_membership import OrganizationInvitation, OrganizationMembership
from database.repositories.organization_memberships import OrganizationMembershipStore

ORG, USER = UUID(int=1), UUID(int=2)


@pytest.mark.parametrize("version", [0, -1, True, "1", None])
def test_actor_rejects_invalid_snapshot_versions(version):
    with pytest.raises(ValueError):
        MembershipActor(ORG, USER, version)


@pytest.mark.parametrize("org,user", [(UUID(int=0), USER), (ORG, UUID(int=0)), ("1", USER)])
def test_actor_requires_nonzero_trusted_ids(org, user):
    with pytest.raises(ValueError):
        MembershipActor(org, user, 1)


@pytest.mark.parametrize("verified", [False, 1, "true", None])
def test_recipient_requires_explicit_verified_email_assertion(verified):
    with pytest.raises(ValueError):
        VerifiedInvitationRecipient(ORG, USER, "person@example.com", verified)


def test_normalization_does_not_link_or_create_accounts():
    value = VerifiedInvitationRecipient(ORG, USER, "Person@Example.COM", True)
    assert value.email == "Person@example.com"
    assert value.user_id == USER
    assert value.email not in repr(value)


@pytest.mark.parametrize(
    "first,second",
    [("Person@example.com", "person@example.com"), ("maß@example.com", "mass@example.com")],
)
def test_distinct_local_parts_are_not_folded_into_the_same_invitation(first, second):
    assert normalize_invitation_email(first) != normalize_invitation_email(second)


@pytest.mark.parametrize("email", ["invalid", "a" * 255, None, "a@example.com\nBcc: x@y.com"])
def test_invalid_invitation_addresses_are_refused(email):
    with pytest.raises(ValueError):
        normalize_invitation_email(email)


@pytest.mark.parametrize("token", ["", "a" * 42, "a" * 44, "!" * 43, None])
def test_malformed_tokens_are_refused_without_storage(token):
    with pytest.raises(ValueError):
        invitation_digest(token)


def test_issued_secret_is_not_in_repr_and_only_digest_is_storage_material():
    token = "a" * 43
    issued = IssuedInvitation(UUID(int=3), ORG, OrganizationRole.AGENT, datetime.now(UTC), token)
    assert token not in repr(issued)
    assert invitation_digest(token) == hashlib.sha256(token.encode()).hexdigest()


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["owner", "platform_operator", None])
async def test_unknown_or_untyped_roles_cannot_be_passed_as_request_fields(role):
    factory = MagicMock()
    store = OrganizationMembershipStore(factory)
    with pytest.raises(ValueError):
        await store.invite(MembershipActor(ORG, USER, 1), email="person@example.com", role=role)
    factory.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("lifetime", [timedelta(0), timedelta(days=8), 60, None])
async def test_invitation_lifetimes_are_bounded_before_storage(lifetime):
    factory = MagicMock()
    with pytest.raises(ValueError):
        await OrganizationMembershipStore(factory).invite(
            MembershipActor(ORG, USER, 1),
            email="person@example.com",
            role=OrganizationRole.AGENT,
            lifetime=lifetime,
        )
    factory.assert_not_called()


@pytest.mark.asyncio
async def test_platform_role_and_invalid_status_cannot_enter_membership_changes():
    factory = MagicMock()
    with pytest.raises(ValueError):
        await OrganizationMembershipStore(factory).change(
            MembershipActor(ORG, USER, 1),
            USER,
            version=1,
            role=OrganizationRole.AGENT,
            status="active",
        )
    factory.assert_not_called()
    assert "platform_operator" not in {role.value for role in OrganizationRole}
    assert MembershipStatus.REVOKED != MembershipStatus.ACTIVE


@pytest.mark.asyncio
async def test_expiry_during_account_lock_wait_cannot_grant_membership():
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=1)
    clock = [now]
    recipient_id = UUID(int=4)
    invitation = OrganizationInvitation(
        id=UUID(int=3),
        organization_id=ORG,
        email="person@example.com",
        role="agent",
        token_digest="a" * 64,
        status="pending",
        version=1,
        created_by=USER,
        inviter_version=1,
        created_at=now,
        expires_at=expires,
    )
    owner = OrganizationMembership(
        organization_id=ORG, user_id=USER, role="owner", status="active", version=1
    )
    user = User(id=recipient_id, organization_id=ORG, email="person@example.com", is_active=True)
    replies = iter([ORG, invitation, user, owner, None])

    async def delayed_read(statement):
        reply = next(replies)
        if reply is user:
            clock[0] = expires  # The account row became available after expiry.
        return reply

    session, transaction = MagicMock(), MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    transaction.__aenter__ = AsyncMock()
    transaction.__aexit__ = AsyncMock(return_value=False)
    session.begin.return_value = transaction
    session.scalar = AsyncMock(side_effect=delayed_read)
    store = OrganizationMembershipStore(lambda: session, clock=lambda: clock[0])
    with pytest.raises(ConflictError, match="expired"):
        await store.redeem(
            VerifiedInvitationRecipient(ORG, recipient_id, user.email, True), "a" * 43
        )
    session.add.assert_not_called()
