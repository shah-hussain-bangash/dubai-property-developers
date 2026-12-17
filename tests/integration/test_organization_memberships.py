"""Real PostgreSQL service invariants using owned synthetic organizations only."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from core.config.settings import Settings
from core.exceptions.errors import AuthorizationError, ConflictError, NotFoundError
from core.security.organization_membership import (
    MembershipActor,
    MembershipSnapshot,
    VerifiedInvitationRecipient,
    invitation_digest,
)
from core.security.organization_membership import (
    MembershipStatus as Status,
)
from core.security.organization_membership import (
    OrganizationRole as Role,
)
from database.models.governance import AuditLog
from database.models.identity import Organization, User, UserRole
from database.models.organization_membership import OrganizationInvitation as Invite
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.organization_memberships import OrganizationMembershipStore
from database.sessions.engine import create_engine, create_session_factory

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def case():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    org_a, org_b, owner_a, owner_b, user_a, user_b, spare = [uuid4() for _ in range(7)]
    orgs = [org_a, org_b]
    clock = [datetime.now(UTC)]
    store = OrganizationMembershipStore(factory, clock=lambda: clock[0])
    try:
        async with factory() as session, session.begin():
            session.add_all(
                [
                    Organization(
                        id=org,
                        name="Synthetic membership fixture",
                        slug="test-membership-" + org.hex,
                        is_active=True,
                    )
                    for org in orgs
                ]
            )
            await session.flush()
            session.add_all(
                [
                    User(
                        id=id_,
                        organization_id=org,
                        email=email,
                        full_name="Fictional person",
                        is_active=True,
                    )
                    for id_, org, email in [
                        (owner_a, org_a, "owner-a@example.com"),
                        (owner_b, org_b, "owner-b@example.com"),
                        (user_a, org_a, "person@example.com"),
                        (user_b, org_b, "person@example.com"),
                        (spare, org_a, "spare@example.com"),
                    ]
                ]
            )
            await session.flush()
            session.add_all(
                [
                    Member(
                        organization_id=org, user_id=owner, role="owner", status="active", version=1
                    )
                    for org, owner in [(org_a, owner_a), (org_b, owner_b)]
                ]
            )
        yield SimpleNamespace(
            store=store,
            factory=factory,
            clock=clock,
            a=MembershipActor(org_a, owner_a, 1),
            b=MembershipActor(org_b, owner_b, 1),
            recipient=VerifiedInvitationRecipient(org_a, user_a, "person@example.com", True),
            other=VerifiedInvitationRecipient(org_b, user_b, "person@example.com", True),
            spare=VerifiedInvitationRecipient(org_a, spare, "spare@example.com", True),
        )
    finally:
        async with factory() as session, session.begin():
            for model in (AuditLog, Invite, Member, User, Organization):
                column = model.id if model is Organization else model.organization_id
                await session.execute(delete(model).where(column.in_(orgs)))
        await engine.dispose()


async def issue(case, role=Role.AGENT, recipient=None):
    recipient = recipient or case.recipient
    return await case.store.invite(case.a, email=recipient.email, role=role)


async def grant(case, role=Role.AGENT):
    invitation = await issue(case, role)
    return await case.store.redeem(case.recipient, invitation.token)


async def test_hash_only_atomic_grant_and_no_legacy_role_activation(case):
    invitation = await issue(case)
    async with case.factory() as session:
        row = await session.get(Invite, invitation.id)
        assert row.token_digest == invitation_digest(invitation.token)
        assert invitation.token not in repr(invitation)
    member = await case.store.redeem(case.recipient, invitation.token)
    assert member.role == Role.AGENT
    assert member.organization_id == case.a.organization_id
    async with case.factory() as session:
        events = (
            await session.scalars(
                select(AuditLog).where(AuditLog.organization_id == case.a.organization_id)
            )
        ).all()
        assert len(events) == 2
        assert all(
            invitation.token not in str(event.details)
            and case.recipient.email not in str(event.details)
            for event in events
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(UserRole)
                .where(UserRole.user_id == case.recipient.user_id)
            )
            == 0
        )


async def test_same_email_in_another_tenant_cannot_redeem_token(case):
    invitation = await issue(case)
    with pytest.raises(NotFoundError):
        await case.store.redeem(case.other, invitation.token)
    with pytest.raises(NotFoundError):
        await case.store.revoke(case.b, invitation.id, version=1)
    with pytest.raises(NotFoundError):
        await case.store.change(
            case.a, case.b.user_id, version=1, role=Role.AGENT, status=Status.ACTIVE
        )


async def test_verified_address_is_not_enough_to_select_a_different_account(case):
    invitation = await issue(case)
    wrong = VerifiedInvitationRecipient(
        case.a.organization_id, case.a.user_id, case.recipient.email, True
    )
    with pytest.raises(AuthorizationError):
        await case.store.redeem(wrong, invitation.token)


async def test_expiry_and_revocation_are_enforced(case):
    invitation = await issue(case)
    case.clock[0] = invitation.expires_at
    with pytest.raises(ConflictError):
        await case.store.redeem(case.recipient, invitation.token)
    assert await case.store.revoke(case.a, invitation.id, version=1) == 2
    assert await case.store.revoke(case.a, invitation.id, version=1) == 2
    with pytest.raises(ConflictError):
        await case.store.redeem(case.recipient, invitation.token)


async def test_concurrent_redemption_grants_once(case):
    invitation = await issue(case)
    results = await asyncio.gather(
        *(case.store.redeem(case.recipient, invitation.token) for _ in range(2)),
        return_exceptions=True,
    )
    assert sum(isinstance(result, MembershipSnapshot) for result in results) == 1
    assert sum(isinstance(result, ConflictError) for result in results) == 1
    async with case.factory() as session:
        assert (
            await session.scalar(
                select(func.count())
                .select_from(Member)
                .where(Member.user_id == case.recipient.user_id)
            )
            == 1
        )


@pytest.mark.parametrize(
    "role,status",
    [(Role.AGENT, Status.ACTIVE), (Role.OWNER, Status.SUSPENDED), (Role.OWNER, Status.REVOKED)],
)
async def test_last_owner_is_protected(case, role, status):
    with pytest.raises(ConflictError, match="last active owner"):
        await case.store.change(case.a, case.a.user_id, version=1, role=role, status=status)


async def test_concurrent_owner_demotions_preserve_one_owner(case):
    await grant(case, Role.OWNER)
    other_owner = MembershipActor(case.a.organization_id, case.recipient.user_id, 1)
    results = await asyncio.gather(
        *(
            case.store.change(
                actor, actor.user_id, version=1, role=Role.AGENT, status=Status.ACTIVE
            )
            for actor in [case.a, other_owner]
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(result, MembershipSnapshot) for result in results) == 1
    assert sum(isinstance(result, ConflictError) for result in results) == 1
    async with case.factory() as session:
        assert (
            await session.scalar(
                select(func.count())
                .select_from(Member)
                .where(
                    Member.organization_id == case.a.organization_id,
                    Member.role == "owner",
                    Member.status == "active",
                )
            )
            == 1
        )


async def test_an_inactive_account_is_not_treated_as_the_last_active_owner(case):
    await grant(case, Role.OWNER)
    async with case.factory() as session, session.begin():
        await session.execute(
            update(User).where(User.id == case.recipient.user_id).values(is_active=False)
        )
    result = await case.store.change(
        case.a, case.recipient.user_id, version=1, role=Role.AGENT, status=Status.ACTIVE
    )
    assert result.role == Role.AGENT


async def test_old_versions_stay_invalid_after_suspend_and_reactivate(case):
    await grant(case)
    old = MembershipActor(case.a.organization_id, case.recipient.user_id, 1)
    await case.store.change(
        case.a, old.user_id, version=1, role=Role.AGENT, status=Status.SUSPENDED
    )
    with pytest.raises(AuthorizationError):
        await case.store.require_membership(old)
    current = await case.store.change(
        case.a, old.user_id, version=2, role=Role.AGENT, status=Status.ACTIVE
    )
    with pytest.raises(AuthorizationError):
        await case.store.require_membership(old)
    actor = MembershipActor(old.organization_id, old.user_id, current.version)
    assert (await case.store.require_membership(actor)).version == 3
    with pytest.raises(AuthorizationError):
        await case.store.invite(actor, email="another@example.com", role=Role.OWNER)
    with pytest.raises(ConflictError):
        await case.store.change(
            case.a, old.user_id, version=1, role=Role.AUDITOR, status=Status.ACTIVE
        )


async def test_invitation_cannot_upgrade_an_existing_membership(case):
    await grant(case)
    invite = await issue(case, Role.OWNER)
    with pytest.raises(ConflictError, match="already exists"):
        await case.store.redeem(case.recipient, invite.token)
    assert (
        await case.store.require_membership(
            MembershipActor(case.a.organization_id, case.recipient.user_id, 1)
        )
    ).role == Role.AGENT


async def test_inviter_version_change_invalidates_outstanding_grant(case):
    await grant(case, Role.OWNER)
    invitation = await issue(case, recipient=case.spare)
    other_owner = MembershipActor(case.a.organization_id, case.recipient.user_id, 1)
    await case.store.change(
        other_owner, case.a.user_id, version=1, role=Role.MANAGER, status=Status.ACTIVE
    )
    await case.store.change(
        other_owner, case.a.user_id, version=2, role=Role.OWNER, status=Status.ACTIVE
    )
    with pytest.raises(AuthorizationError):
        await case.store.redeem(case.spare, invitation.token)


@pytest.mark.parametrize("target", ["organization", "inviter", "recipient"])
async def test_current_inactive_state_blocks_redemption(case, target):
    invitation = await issue(case)
    model = Organization if target == "organization" else User
    id_ = (
        case.a.organization_id
        if target == "organization"
        else case.a.user_id
        if target == "inviter"
        else case.recipient.user_id
    )
    async with case.factory() as session, session.begin():
        await session.execute(update(model).where(model.id == id_).values(is_active=False))
    with pytest.raises(AuthorizationError):
        await case.store.redeem(case.recipient, invitation.token)


async def test_audit_failure_rolls_back_redemption(case):
    invitation = await issue(case)
    with (
        patch.object(case.store, "_audit", side_effect=RuntimeError("synthetic audit failure")),
        pytest.raises(RuntimeError),
    ):
        await case.store.redeem(case.recipient, invitation.token)
    async with case.factory() as session:
        assert (await session.get(Invite, invitation.id)).status == "pending"
        assert (
            await session.scalar(select(Member.id).where(Member.user_id == case.recipient.user_id))
            is None
        )
    assert (await case.store.redeem(case.recipient, invitation.token)).role == Role.AGENT


async def test_expiry_during_authority_verification_leaves_no_grant(case):
    invitation = await issue(case)
    original = case.store._member

    async def delayed_authority(*args, **kwargs):
        result = await original(*args, **kwargs)
        case.clock[0] = invitation.expires_at
        return result

    with (
        patch.object(case.store, "_member", side_effect=delayed_authority),
        pytest.raises(ConflictError, match="expired"),
    ):
        await case.store.redeem(case.recipient, invitation.token)
    async with case.factory() as session:
        assert (await session.get(Invite, invitation.id)).status == "pending"
        assert (
            await session.scalar(select(Member.id).where(Member.user_id == case.recipient.user_id))
            is None
        )


async def test_duplicate_pending_invitation_is_not_overwritten(case):
    original = await issue(case)
    with pytest.raises(ConflictError):
        await issue(case, Role.OWNER)
    async with case.factory() as session:
        assert (await session.get(Invite, original.id)).role == "agent"
    case.clock[0] = original.expires_at
    replacement = await issue(case, Role.AUDITOR)
    assert replacement.id != original.id
    with pytest.raises(ConflictError):
        await case.store.redeem(case.recipient, original.token)
    assert (await case.store.redeem(case.recipient, replacement.token)).role == Role.AUDITOR


@pytest.mark.parametrize(
    "invalid", ["cross_tenant_user", "cross_tenant_creator", "missing_acceptance_time"]
)
async def test_database_constraints_reject_invalid_relationships_and_lifecycle(case, invalid):
    with pytest.raises(IntegrityError):
        async with case.factory() as session, session.begin():
            if invalid == "cross_tenant_user":
                session.add(
                    Member(
                        organization_id=case.a.organization_id,
                        user_id=case.other.user_id,
                        role="agent",
                        status="active",
                        version=1,
                    )
                )
            else:
                session.add(
                    Invite(
                        organization_id=case.a.organization_id,
                        email="person@example.com",
                        role="agent",
                        token_digest="a" * 64,
                        status="accepted" if invalid == "missing_acceptance_time" else "pending",
                        version=1,
                        created_by=case.b.user_id
                        if invalid == "cross_tenant_creator"
                        else case.a.user_id,
                        inviter_version=1,
                        created_at=case.clock[0],
                        expires_at=case.clock[0] + timedelta(hours=1),
                        accepted_by=case.recipient.user_id
                        if invalid == "missing_acceptance_time"
                        else None,
                    )
                )
            await session.flush()
