"""Reviewed setup in disposable PostgreSQL; no real identities or outreach."""

import asyncio
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Update

from core.config.settings import Settings
from core.exceptions.errors import AuthorizationError, ConflictError
from core.security.organization_setup import (
    ReviewedOrganizationSetup,
    SetupMode,
    VerifiedSetupOperator,
)
from database.models.governance import AuditLog
from database.models.identity import Organization, User, UserRole
from database.models.organization_membership import OrganizationInvitation, OrganizationMembership
from database.repositories.organization_setup import OrganizationSetupStore, approval_users
from database.sessions.engine import create_engine, create_session_factory

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def setup_case():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    platform, existing, fresh, operator, existing_owner, fresh_owner = [uuid4() for _ in range(6)]
    owned_orgs = [platform, existing, fresh]
    clock = [datetime.now(UTC)]

    def plan(org, owner, mode):
        return ReviewedOrganizationSetup(
            review_id=uuid4(),
            operator_id=operator,
            organization_id=org,
            owner_id=owner,
            name="Fictional setup agency",
            slug="test-setup-" + org.hex,
            owner_email="owner@example.com",
            owner_name="Fictional owner",
            mode=mode,
            reviewed_at=clock[0],
            expires_at=clock[0] + timedelta(hours=1),
        )

    new_plan = plan(fresh, fresh_owner, SetupMode.NEW)
    existing_plan = plan(existing, existing_owner, SetupMode.EXISTING)

    def store(*plans):
        return OrganizationSetupStore(factory, plans=plans, clock=lambda: clock[0])

    try:
        async with factory() as session, session.begin():
            session.add_all(
                [
                    Organization(
                        id=id_,
                        name="Fictional setup agency",
                        slug="test-setup-" + id_.hex,
                        is_active=True,
                    )
                    for id_ in (platform, existing)
                ]
            )
            await session.flush()
            session.add_all(
                [
                    User(id=id_, organization_id=org, email=email, full_name=name, is_active=True)
                    for id_, org, email, name in [
                        (operator, platform, "operator@example.com", "Fictional operator"),
                        (existing_owner, existing, "owner@example.com", "Fictional owner"),
                    ]
                ]
            )
            await session.flush()
            # Test-only prerequisite: a previously approved platform operator.
            # Product setup never grants its own platform authority.
            await session.execute(
                update(approval_users)
                .where(approval_users.c.id.in_([operator, existing_owner]))
                .values(
                    approval_status="approved",
                    approval_decided_by=operator,
                    approval_decided_at=clock[0],
                )
            )
        yield SimpleNamespace(
            factory=factory,
            store=store,
            new=new_plan,
            existing=existing_plan,
            actor=VerifiedSetupOperator(operator, clock[0]),
            clock=clock,
            orgs=owned_orgs,
            plan=plan,
            operator=operator,
            platform=platform,
        )
    finally:
        async with factory() as session, session.begin():
            for model in (AuditLog, OrganizationInvitation, OrganizationMembership):
                await session.execute(delete(model).where(model.organization_id.in_(owned_orgs)))
            ids = select(User.id).where(User.organization_id.in_(owned_orgs))
            await session.execute(delete(UserRole).where(UserRole.user_id.in_(ids)))
            await session.execute(
                update(approval_users)
                .where(approval_users.c.id.in_(ids))
                .values(
                    approval_status="pending", approval_decided_by=None, approval_decided_at=None
                )
            )
            await session.execute(delete(User).where(User.organization_id.in_(owned_orgs)))
            await session.execute(delete(Organization).where(Organization.id.in_(owned_orgs)))
        await engine.dispose()


async def test_two_new_organizations_keep_identical_owner_email_separate(setup_case):
    c = setup_case
    other_org, other_owner = uuid4(), uuid4()
    c.orgs.append(other_org)
    other = c.plan(other_org, other_owner, SetupMode.NEW)
    store = c.store(c.new, other)
    results = await asyncio.gather(
        store.execute(c.actor, c.new.review_id), store.execute(c.actor, other.review_id)
    )
    assert {r.organization_id for r in results} == {c.new.organization_id, other_org}
    assert {r.user_id for r in results} == {c.new.owner_id, other_owner}
    assert all(r.role == "owner" and r.status == "active" and r.version == 1 for r in results)
    async with c.factory() as session:
        owners = (
            await session.scalars(select(User).where(User.id.in_([c.new.owner_id, other_owner])))
        ).all()
        assert len(owners) == 2 and all(u.password_hash is None for u in owners)
        approved = (
            (
                await session.execute(
                    select(approval_users).where(approval_users.c.id.in_([u.id for u in owners]))
                )
            )
            .mappings()
            .all()
        )
        assert all(
            r["approval_status"] == "approved" and r["approval_decided_by"] == c.operator
            for r in approved
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(UserRole)
                .where(UserRole.user_id.in_([u.id for u in owners]))
            )
            == 0
        )
        events = (
            await session.scalars(
                select(AuditLog).where(
                    AuditLog.organization_id.in_([c.new.organization_id, other_org])
                )
            )
        ).all()
        assert len(events) == 2
        assert all(
            e.actor == str(c.operator) and "owner@example.com" not in str(e.details) for e in events
        )


async def test_simultaneous_replay_returns_one_membership_and_audit(setup_case):
    c = setup_case
    store = c.store(c.new)
    first, second = await asyncio.gather(
        store.execute(c.actor, c.new.review_id), store.execute(c.actor, c.new.review_id)
    )
    assert first == second
    async with c.factory() as session:
        for model in (OrganizationMembership, AuditLog):
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(model.organization_id == c.new.organization_id)
                )
                == 1
            )


async def test_existing_approved_account_is_selected_by_exact_id_without_reapproval(setup_case):
    c = setup_case
    async with c.factory() as session:
        before = (
            (
                await session.execute(
                    select(approval_users).where(approval_users.c.id == c.existing.owner_id)
                )
            )
            .mappings()
            .one()
        )
    result = await c.store(c.existing).execute(c.actor, c.existing.review_id)
    assert result.user_id == c.existing.owner_id
    async with c.factory() as session:
        after = (
            (
                await session.execute(
                    select(approval_users).where(approval_users.c.id == c.existing.owner_id)
                )
            )
            .mappings()
            .one()
        )
        assert dict(before) == dict(after)


@pytest.mark.parametrize("status", [None, "pending", "rejected"])
async def test_existing_unapproved_owner_cannot_be_promoted(setup_case, status):
    c = setup_case
    async with c.factory() as session, session.begin():
        await session.execute(
            update(approval_users)
            .where(approval_users.c.id == c.existing.owner_id)
            .values(
                approval_status=status,
                approval_decided_by=c.operator if status == "rejected" else None,
                approval_decided_at=c.clock[0] if status == "rejected" else None,
            )
        )
    with pytest.raises(AuthorizationError):
        await c.store(c.existing).execute(c.actor, c.existing.review_id)
    async with c.factory() as session:
        assert (
            await session.scalar(
                select(OrganizationMembership.id).where(
                    OrganizationMembership.organization_id == c.existing.organization_id
                )
            )
            is None
        )


@pytest.mark.parametrize(
    "change",
    [
        "wrong_owner_id",
        "email",
        "name",
        "inactive_org",
        "inactive_owner",
        "inactive_operator",
        "inactive_platform",
        "unapproved_operator",
    ],
)
async def test_changed_snapshot_or_authority_fails_closed(setup_case, change):
    c, plan = setup_case, setup_case.existing
    if change == "wrong_owner_id":
        plan = replace(plan, owner_id=c.new.owner_id)
    elif change == "email":
        plan = replace(plan, owner_email="different@example.com")
    elif change == "name":
        plan = replace(plan, name="Changed snapshot")
    else:
        async with c.factory() as session, session.begin():
            if change == "unapproved_operator":
                await session.execute(
                    update(approval_users)
                    .where(approval_users.c.id == c.operator)
                    .values(
                        approval_status="pending",
                        approval_decided_by=None,
                        approval_decided_at=None,
                    )
                )
            elif change in ("inactive_org", "inactive_platform"):
                await session.execute(
                    update(Organization)
                    .where(
                        Organization.id
                        == (c.platform if change == "inactive_platform" else plan.organization_id)
                    )
                    .values(is_active=False)
                )
            else:
                await session.execute(
                    update(User)
                    .where(
                        User.id == (c.operator if change == "inactive_operator" else plan.owner_id)
                    )
                    .values(is_active=False)
                )
    with pytest.raises((AuthorizationError, ConflictError)):
        await c.store(plan).execute(c.actor, plan.review_id)


async def test_audit_failure_rolls_back_new_organization_owner_and_membership(setup_case):
    c = setup_case
    store = c.store(c.new)
    with (
        patch.object(store, "_audit", side_effect=RuntimeError("synthetic audit failure")),
        pytest.raises(RuntimeError),
    ):
        await store.execute(c.actor, c.new.review_id)
    async with c.factory() as session:
        assert await session.get(Organization, c.new.organization_id) is None
        assert await session.get(User, c.new.owner_id) is None
    assert (await store.execute(c.actor, c.new.review_id)).role == "owner"


async def test_expiry_during_database_verification_leaves_no_organization(setup_case):
    c = setup_case
    store = c.store(c.new)
    original = store._approved

    async def delayed(*args):
        result = await original(*args)
        c.clock[0] = c.new.expires_at
        return result

    with patch.object(store, "_approved", side_effect=delayed), pytest.raises(AuthorizationError):
        await store.execute(c.actor, c.new.review_id)
    async with c.factory() as session:
        assert await session.get(Organization, c.new.organization_id) is None


@pytest.mark.parametrize(
    "mutation", ["revoked", "demoted", "version", "new_review", "changed_plan"]
)
async def test_replay_never_restores_or_reassigns_authority(setup_case, mutation):
    c = setup_case
    store = c.store(c.new)
    await store.execute(c.actor, c.new.review_id)
    if mutation in ("new_review", "changed_plan"):
        changed = (
            replace(c.new, review_id=uuid4())
            if mutation == "new_review"
            else replace(c.new, owner_id=uuid4())
        )
        store, review_id = c.store(changed), changed.review_id
    else:
        review_id = c.new.review_id
        values = (
            {"status": "revoked"}
            if mutation == "revoked"
            else {"role": "agent"}
            if mutation == "demoted"
            else {"version": 2}
        )
        async with c.factory() as session, session.begin():
            await session.execute(
                update(OrganizationMembership)
                .where(OrganizationMembership.organization_id == c.new.organization_id)
                .values(**values)
            )
    with pytest.raises(ConflictError):
        await store.execute(c.actor, review_id)


async def test_existing_membership_history_blocks_first_owner_reset(setup_case):
    c = setup_case
    async with c.factory() as session, session.begin():
        session.add(
            OrganizationMembership(
                organization_id=c.existing.organization_id,
                user_id=c.existing.owner_id,
                role="agent",
                status="revoked",
                version=2,
            )
        )
    with pytest.raises(ConflictError):
        await c.store(c.existing).execute(c.actor, c.existing.review_id)


async def test_slug_collision_is_sanitized_and_does_not_leave_an_owner(setup_case):
    c = setup_case
    plan = replace(c.new, slug=c.existing.slug)
    with pytest.raises(ConflictError) as error:
        await c.store(plan).execute(c.actor, plan.review_id)
    assert "INSERT" not in str(error.value) and plan.owner_email not in str(error.value)
    async with c.factory() as session:
        assert await session.get(Organization, plan.organization_id) is None
        assert await session.get(User, plan.owner_id) is None


async def test_review_expiry_during_new_account_insert_rolls_back_all_rows(setup_case):
    c = setup_case
    original = AsyncSession.flush
    calls = 0

    async def delayed_flush(session, *args, **kwargs):
        nonlocal calls
        await original(session, *args, **kwargs)
        calls += 1
        if calls == 2:
            c.clock[0] = c.new.expires_at

    with patch.object(AsyncSession, "flush", delayed_flush), pytest.raises(AuthorizationError):
        await c.store(c.new).execute(c.actor, c.new.review_id)
    async with c.factory() as session:
        assert await session.get(Organization, c.new.organization_id) is None
        assert await session.get(User, c.new.owner_id) is None


async def test_other_tenant_approved_owner_with_same_email_cannot_be_selected(setup_case):
    c = setup_case
    await c.store(c.new).execute(c.actor, c.new.review_id)
    changed = replace(c.existing, owner_id=c.new.owner_id)
    with pytest.raises(AuthorizationError):
        await c.store(changed).execute(c.actor, changed.review_id)


async def test_platform_account_cannot_bootstrap_its_own_organization(setup_case):
    c = setup_case
    plan = replace(c.existing, organization_id=c.platform)
    with pytest.raises(AuthorizationError, match="Separate"):
        await c.store(plan).execute(c.actor, plan.review_id)


async def test_review_expiry_during_approval_write_rolls_back_the_grant(setup_case):
    c = setup_case
    original = AsyncSession.execute

    async def delayed_approval(session, statement, *args, **kwargs):
        result = await original(session, statement, *args, **kwargs)
        if isinstance(statement, Update) and statement.table.name == "users":
            c.clock[0] = c.new.expires_at
        return result

    with patch.object(AsyncSession, "execute", delayed_approval), pytest.raises(AuthorizationError):
        await c.store(c.new).execute(c.actor, c.new.review_id)
    async with c.factory() as session:
        assert await session.get(Organization, c.new.organization_id) is None
        assert await session.get(User, c.new.owner_id) is None
