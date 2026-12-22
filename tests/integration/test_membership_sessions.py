"""Real disposable PostgreSQL with synthetic provider/MFA assertions only."""

import asyncio
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Insert

from core.exceptions.errors import AuthenticationError
from core.security.membership_sessions import VerifiedOrganizationIdentity
from core.security.rbac import Principal
from database.models.governance import AuditLog
from database.models.identity import Organization, User
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.account_registration import identities
from database.repositories.account_sessions import AccountSessions
from database.repositories.account_sessions import sessions as legacy_sessions
from database.repositories.membership_sessions import MembershipSessions, digest, sessions
from database.repositories.organization_setup import approval_users
from tests.integration.test_organization_setup import setup_case as setup_case

ISSUER = "https://accounts.google.com"
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def session_case(setup_case):
    c = setup_case
    setup = c.store(c.new, c.existing)
    await setup.execute(c.actor, c.new.review_id)
    await setup.execute(c.actor, c.existing.review_id)
    links = [uuid4(), uuid4()]
    try:
        async with c.factory() as session, session.begin():
            for plan, link in zip((c.new, c.existing), links, strict=True):
                await session.execute(
                    sa.insert(identities).values(
                        id=link,
                        organization_id=plan.organization_id,
                        user_id=plan.owner_id,
                        issuer=ISSUER,
                        subject="fictional-provider-subject",
                    )
                )
        store = MembershipSessions(
            c.factory,
            trusted_issuers={p.organization_id: frozenset({ISSUER}) for p in (c.new, c.existing)},
            clock=lambda: c.clock[0],
        )
        yield SimpleNamespace(
            c=c,
            store=store,
            links=links,
            identity=VerifiedOrganizationIdentity(
                ISSUER, "fictional-provider-subject", c.clock[0], c.clock[0]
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


async def issue(case, plan=None):
    return await case.store.issue((plan or case.c.new).organization_id, case.identity)


async def test_two_tenants_with_identical_subjects_get_distinct_membership_bound_sessions(
    session_case,
):
    s = session_case
    one, two = await issue(s), await issue(s, s.c.existing)
    a, b = await s.store.verify(one.token), await s.store.verify(two.token)
    assert a.membership.organization_id == s.c.new.organization_id
    assert b.membership.organization_id == s.c.existing.organization_id
    assert a.membership.user_id != b.membership.user_id
    assert a.membership.role == "owner" and a.membership.version == 1
    assert one.token not in repr(one)
    async with s.c.factory() as session:
        row = (
            (await session.execute(sa.select(sessions).where(sessions.c.id == one.id)))
            .mappings()
            .one()
        )
        assert row["token_digest"] == digest(one.token) and row["token_digest"] != one.token
        audit = (
            await session.scalars(sa.select(AuditLog).where(AuditLog.resource_id == str(one.id)))
        ).all()
        assert len(audit) == 1 and one.token not in str(audit[0].details)


async def test_unknown_subject_cannot_choose_or_create_an_account(session_case):
    s = session_case
    wrong = VerifiedOrganizationIdentity(ISSUER, "unmapped", s.c.clock[0], s.c.clock[0])
    with pytest.raises(AuthenticationError):
        await s.store.issue(s.c.new.organization_id, wrong)
    async with s.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(User)
                .where(User.organization_id == s.c.new.organization_id)
            )
            == 1
        )
        assert (
            await session.scalar(
                sa.select(sessions.c.id).where(
                    sessions.c.organization_id == s.c.new.organization_id
                )
            )
            is None
        )


@pytest.mark.parametrize("role", ["owner", "manager"])
async def test_privileged_roles_require_mfa_and_renew_after_assurance_window(session_case, role):
    s = session_case
    async with s.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member).where(Member.user_id == s.c.new.owner_id).values(role=role)
        )
    no_mfa = VerifiedOrganizationIdentity(ISSUER, s.identity.subject, s.c.clock[0])
    with pytest.raises(AuthenticationError, match="MFA"):
        await s.store.issue(s.c.new.organization_id, no_mfa)
    token = await issue(s)
    s.c.clock[0] += timedelta(minutes=15)
    with pytest.raises(AuthenticationError, match="MFA"):
        await s.store.verify(token.token)


async def test_agent_session_does_not_require_privileged_mfa(session_case):
    s = session_case
    async with s.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member).where(Member.user_id == s.c.new.owner_id).values(role="agent")
        )
    identity = VerifiedOrganizationIdentity(ISSUER, s.identity.subject, s.c.clock[0])
    token = await s.store.issue(s.c.new.organization_id, identity)
    assert (await s.store.verify(token.token)).membership.role == "agent"


async def test_old_session_cannot_return_after_membership_suspend_and_reactivate(session_case):
    s = session_case
    token = await issue(s)
    async with s.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member)
            .where(Member.user_id == s.c.new.owner_id)
            .values(status="suspended", version=2)
        )
    with pytest.raises(AuthenticationError):
        await s.store.verify(token.token)
    async with s.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member)
            .where(Member.user_id == s.c.new.owner_id)
            .values(status="active", version=3)
        )
    with pytest.raises(AuthenticationError):
        await s.store.verify(token.token)
    assert (await s.store.verify((await issue(s)).token)).membership.version == 3


@pytest.mark.parametrize(
    "kind", ["organization", "user", "approval", "issuer", "identity", "membership"]
)
async def test_current_authority_and_binding_are_checked_on_each_verification(session_case, kind):
    s = session_case
    token = await issue(s)
    async with s.c.factory() as session, session.begin():
        if kind == "organization":
            await session.execute(
                sa.update(Organization)
                .where(Organization.id == s.c.new.organization_id)
                .values(is_active=False)
            )
        elif kind == "user":
            await session.execute(
                sa.update(User).where(User.id == s.c.new.owner_id).values(is_active=False)
            )
        elif kind == "approval":
            await session.execute(
                sa.update(approval_users)
                .where(approval_users.c.id == s.c.new.owner_id)
                .values(
                    approval_status="pending", approval_decided_by=None, approval_decided_at=None
                )
            )
        elif kind == "identity":
            await session.execute(
                sa.update(identities)
                .where(identities.c.id == s.links[0])
                .values(subject="changed-provider-subject")
            )
        elif kind == "membership":
            await session.execute(
                sa.update(Member)
                .where(Member.user_id == s.c.new.owner_id)
                .values(role="agent", version=2)
            )
    store = (
        MembershipSessions(s.c.factory, trusted_issuers={}, clock=lambda: s.c.clock[0])
        if kind == "issuer"
        else s.store
    )
    with pytest.raises(AuthenticationError):
        await store.verify(token.token)


async def test_identity_unlink_cascades_session_and_never_uses_email(session_case):
    s = session_case
    token = await issue(s)
    async with s.c.factory() as session, session.begin():
        await session.execute(sa.delete(identities).where(identities.c.id == s.links[0]))
    with pytest.raises(AuthenticationError):
        await s.store.verify(token.token)
    async with s.c.factory() as session:
        assert (
            await session.scalar(sa.select(sessions.c.id).where(sessions.c.id == token.id)) is None
        )


async def test_legacy_and_membership_tokens_are_not_interchangeable(session_case):
    s = session_case
    current = await issue(s)
    old = AccountSessions(
        s.c.factory,
        principal_factory=lambda **kw: Principal(subject=kw["subject"], tenant_id=kw["tenant_id"]),
    )
    with pytest.raises(HTTPException) as error:
        await old.verify(current.token)
    assert error.value.status_code == 401
    legacy = await old.issue_authenticated(
        s.c.new.owner_id, s.c.new.organization_id, auth_method="google"
    )
    with pytest.raises(AuthenticationError):
        await s.store.verify(legacy)


async def test_revocation_is_idempotent_and_works_for_inactive_organization(session_case):
    s = session_case
    token = await issue(s)
    async with s.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Organization)
            .where(Organization.id == s.c.new.organization_id)
            .values(is_active=False)
        )
    assert await s.store.revoke(token.token)
    assert not await s.store.revoke(token.token)
    with pytest.raises(AuthenticationError):
        await s.store.verify(token.token)


async def test_concurrent_revocation_has_one_transition_and_one_audit(session_case):
    s = session_case
    token = await issue(s)
    assert sorted(
        await asyncio.gather(s.store.revoke(token.token), s.store.revoke(token.token))
    ) == [False, True]
    async with s.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.resource_id == str(token.id),
                    AuditLog.action == "membership.session.revoked",
                )
            )
            == 1
        )


async def test_audit_failure_rolls_back_issuance_and_revocation(session_case):
    s = session_case
    token = await issue(s)
    with patch.object(s.store, "_audit", side_effect=RuntimeError("synthetic audit failure")):
        with pytest.raises(RuntimeError):
            await issue(s)
        with pytest.raises(RuntimeError):
            await s.store.revoke(token.token)
    assert (await s.store.verify(token.token)).session_id == token.id
    async with s.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(sessions)
                .where(sessions.c.organization_id == s.c.new.organization_id)
            )
            == 1
        )


async def test_session_expiring_during_verification_lock_wait_is_refused(session_case):
    s = session_case
    token = await issue(s)
    original = s.store._member

    async def delayed(*args):
        member = await original(*args)
        s.c.clock[0] = token.expires_at
        return member

    with patch.object(s.store, "_member", side_effect=delayed), pytest.raises(AuthenticationError):
        await s.store.verify(token.token)


async def test_authentication_expiring_during_session_insert_rolls_back(session_case):
    s = session_case
    original = AsyncSession.execute

    async def delayed(session, statement, *args, **kwargs):
        result = await original(session, statement, *args, **kwargs)
        if isinstance(statement, Insert) and statement.table.name == "membership_sessions":
            s.c.clock[0] += timedelta(minutes=5)
        return result

    with patch.object(AsyncSession, "execute", delayed), pytest.raises(AuthenticationError):
        await issue(s)
    async with s.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sessions.c.id).where(
                    sessions.c.organization_id == s.c.new.organization_id
                )
            )
            is None
        )


@pytest.mark.parametrize("kind", ["tenant_user", "tenant_identity", "version", "mfa"])
async def test_database_rejects_cross_tenant_and_invalid_session_rows(session_case, kind):
    s = session_case
    token = await issue(s)
    async with s.c.factory() as session:
        row = dict(
            (await session.execute(sa.select(sessions).where(sessions.c.id == token.id)))
            .mappings()
            .one()
        )
    row.update(id=uuid4(), token_digest="e" * 64)
    if kind == "tenant_user":
        row["user_id"] = s.c.existing.owner_id
    elif kind == "tenant_identity":
        row["identity_id"] = s.links[1]
    elif kind == "version":
        row["membership_version"] = 0
    else:
        row["mfa_verified_at"] = row["authenticated_at"] + timedelta(seconds=1)
    with pytest.raises(sa.exc.IntegrityError):
        async with s.c.factory() as session, session.begin():
            await session.execute(sa.insert(sessions).values(**row))
