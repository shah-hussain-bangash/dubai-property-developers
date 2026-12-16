"""Actual local organization-admin setup and distinct explicitly authorized reporter."""

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
import sqlalchemy as sa

from core.exceptions.errors import AuthenticationError, AuthorizationError, ConflictError
from core.security.membership_sessions import VerifiedOrganizationIdentity
from core.security.organization_membership import SessionMembershipActor
from database.models.facilities import FacilitiesAssessment, FacilitiesWorkOrder
from database.models.facilities import FacilitiesGrant as Grant
from database.models.facilities import FacilitiesIncident as Incident
from database.models.facilities import FacilitiesIncidentRevision as Revision
from database.models.facilities import FacilitiesLocation as Location
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.models.identity import User
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.account_registration import identities
from database.repositories.facilities_provisioning import FacilitiesProvisioning
from database.repositories.membership_sessions import sessions
from database.repositories.organization_setup import approval_users
from schemas.facilities.models import WaterLeakReport
from schemas.facilities.provisioning import ChangeGrant, CreateLocation
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


@pytest.fixture
async def provision_case(facilities_case):
    f = facilities_case
    user, link = uuid4(), uuid4()
    subject = "fictional-facilities-agent-" + user.hex
    locations = []
    try:
        async with f.c.factory() as session, session.begin():
            session.add(
                User(
                    id=user,
                    organization_id=f.actor.organization_id,
                    email="facilities-agent@example.com",
                    full_name="Fictional explicitly authorized agent",
                    is_active=True,
                )
            )
            await session.flush()
            await session.execute(
                sa.update(approval_users)
                .where(approval_users.c.id == user)
                .values(
                    approval_status="approved",
                    approval_decided_by=f.c.operator,
                    approval_decided_at=f.c.clock[0],
                )
            )
            session.add(
                Member(
                    id=uuid4(),
                    organization_id=f.actor.organization_id,
                    user_id=user,
                    role="agent",
                    status="active",
                    version=1,
                )
            )
            await session.execute(
                sa.insert(identities).values(
                    id=link,
                    organization_id=f.actor.organization_id,
                    user_id=user,
                    issuer="https://accounts.google.com",
                    subject=subject,
                )
            )
        token = await f.s.store.issue(
            f.actor.organization_id,
            VerifiedOrganizationIdentity(
                "https://accounts.google.com", subject, f.c.clock[0], None
            ),
        )
        reporter = SessionMembershipActor(f.actor.organization_id, user, 1, token.id)
        store = f.s.store.facilities_provisioning(environment="test")
        yield SimpleNamespace(
            f=f, user=user, reporter=reporter, token=token, store=store, locations=locations
        )
    finally:
        async with f.c.factory() as session, session.begin():
            await session.execute(
                sa.delete(FacilitiesWorkOrder).where(
                    FacilitiesWorkOrder.organization_id == f.actor.organization_id
                )
            )
            await session.execute(
                sa.delete(ApprovalRequestRecord).where(
                    ApprovalRequestRecord.organization_id == f.actor.organization_id,
                    ApprovalRequestRecord.tool_name.in_(
                        ["facilities.manual_review", "facilities.assignment_review"]
                    ),
                )
            )
            for model in (FacilitiesAssessment, Revision, Incident, Grant):
                await session.execute(
                    sa.delete(model).where(model.organization_id == f.actor.organization_id)
                )
            for id_ in reversed(locations):
                await session.execute(
                    sa.delete(Location).where(
                        Location.organization_id == f.actor.organization_id, Location.id == id_
                    )
                )
            await session.execute(sa.delete(sessions).where(sessions.c.user_id == user))
            await session.execute(sa.delete(identities).where(identities.c.id == link))
            await session.execute(sa.delete(Member).where(Member.user_id == user))
            await session.execute(sa.delete(User).where(User.id == user))


def command(c, *, location=None, version=0, active=True, membership_version=1):
    return ChangeGrant(
        user_id=c.user,
        location_id=location or c.f.unit,
        permission="report",
        active=active,
        membership_version=membership_version,
        version=version,
    )


async def add_location(c, *, kind="building", parent=None, code=None):
    id_ = uuid4()
    c.locations.append(id_)
    body = CreateLocation(id=id_, kind=kind, code=code or id_.hex, parent_id=parent)
    return await c.store.create_location(c.f.actor, body)


async def test_admin_location_creation_is_idempotent_scoped_and_audited(provision_case):
    c = provision_case
    building = await add_location(c, code="Fictional Tower · مبنى")
    unit = await add_location(c, kind="unit", parent=building.id)
    asset = await add_location(c, kind="asset", parent=unit.id)
    repeat = await c.store.create_location(
        c.f.actor, CreateLocation(id=building.id, kind="building", code=building.code)
    )
    assert repeat == building and asset.parent_id == unit.id
    with pytest.raises(ConflictError):
        await c.store.create_location(
            c.f.actor, CreateLocation(id=building.id, kind="building", code="Different code")
        )
    async with c.f.c.factory() as session:
        logs = (
            await session.scalars(
                sa.select(AuditLog).where(AuditLog.resource_id == str(building.id))
            )
        ).all()
        assert len(logs) == 1 and building.code not in str(logs[0].details)


async def test_distinct_agent_requires_explicit_grant_then_revocation_applies(provision_case):
    c = provision_case
    report = WaterLeakReport(location_id=c.f.unit, description="Fictional pipe leak · تسرب")
    with pytest.raises(AuthorizationError):
        await c.f.store().report(c.reporter, uuid4(), report)
    grant = await c.store.change_grant(c.f.actor, command(c))
    assert grant.version == 1 and grant.active
    receipt = await c.f.store().report(c.reporter, uuid4(), report)
    assert receipt.reporter_id == c.user
    with pytest.raises(AuthorizationError):
        await c.f.store().report(
            c.reporter,
            uuid4(),
            WaterLeakReport(location_id=c.f.second_unit, description="Other unit"),
        )
    revoked = await c.store.change_grant(c.f.actor, command(c, version=1, active=False))
    assert revoked.version == 2 and not revoked.active
    with pytest.raises(AuthorizationError):
        await c.f.store().get(c.reporter, receipt.id)
    with pytest.raises(ConflictError):
        await c.store.change_grant(c.f.actor, command(c, version=1))
    restored = await c.store.change_grant(c.f.actor, command(c, version=2))
    assert restored.version == 3
    assert (await c.f.store().get(c.reporter, receipt.id)).id == receipt.id


async def test_non_admin_cannot_create_location_or_self_grant(provision_case):
    c = provision_case
    with pytest.raises(AuthorizationError):
        await c.store.change_grant(c.reporter, command(c))
    with pytest.raises(AuthorizationError):
        await c.store.create_location(
            c.reporter, CreateLocation(id=uuid4(), kind="building", code="Unauthorized")
        )


@pytest.mark.parametrize(
    "kind",
    [
        "suspended",
        "inactive",
        "unapproved",
        "foreign_user",
        "stale_member",
        "foreign_location",
        "inactive_location",
    ],
)
async def test_invalid_target_or_location_does_not_gain_access(provision_case, kind):
    c = provision_case
    body = command(c)
    async with c.f.c.factory() as session, session.begin():
        if kind == "suspended":
            await session.execute(
                sa.update(Member).where(Member.user_id == c.user).values(status="suspended")
            )
        elif kind == "inactive":
            await session.execute(sa.update(User).where(User.id == c.user).values(is_active=False))
        elif kind == "unapproved":
            await session.execute(
                sa.update(approval_users)
                .where(approval_users.c.id == c.user)
                .values(
                    approval_status="pending", approval_decided_by=None, approval_decided_at=None
                )
            )
        elif kind == "inactive_location":
            await session.execute(
                sa.update(Location).where(Location.id == c.f.unit).values(active=False)
            )
    if kind == "foreign_user":
        body = body.model_copy(update={"user_id": c.f.other.user_id})
    elif kind == "stale_member":
        body = command(c, membership_version=2)
    elif kind == "foreign_location":
        body = command(c, location=uuid4())
    with pytest.raises((AuthorizationError, ConflictError)):
        await c.store.change_grant(c.f.actor, body)
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count()).select_from(Grant).where(Grant.user_id == c.user)
            )
            == 0
        )


async def test_revocation_remains_available_for_suspended_inactive_target(provision_case):
    c = provision_case
    await c.store.change_grant(c.f.actor, command(c))
    async with c.f.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member).where(Member.user_id == c.user).values(status="suspended", version=2)
        )
        await session.execute(sa.update(User).where(User.id == c.user).values(is_active=False))
        await session.execute(
            sa.update(Location).where(Location.id == c.f.unit).values(active=False)
        )
    result = await c.store.change_grant(
        c.f.actor, command(c, active=False, version=1, membership_version=2)
    )
    assert not result.active and result.version == 2


async def test_concurrent_grants_and_stale_versions_have_one_winner(provision_case):
    c = provision_case
    results = await asyncio.gather(
        *(c.store.change_grant(c.f.actor, command(c)) for _ in range(2)), return_exceptions=True
    )
    assert sum(isinstance(item, ConflictError) for item in results) == 1
    results = await asyncio.gather(
        *(c.store.change_grant(c.f.actor, command(c, active=False, version=1)) for _ in range(2)),
        return_exceptions=True,
    )
    assert sum(isinstance(item, ConflictError) for item in results) == 1


async def test_noop_is_stable_and_permission_types_are_independent(provision_case):
    c = provision_case
    first = await c.store.change_grant(c.f.actor, command(c))
    same = await c.store.change_grant(c.f.actor, command(c, version=1))
    assert first == same
    review = await c.store.change_grant(
        c.f.actor, command(c).model_copy(update={"permission": "review"})
    )
    assert review.id != first.id
    with pytest.raises(ConflictError):
        await c.store.change_grant(c.f.actor, command(c, location=c.f.second_unit, active=False))


async def test_audit_or_commit_authority_failure_rolls_back_setup(provision_case):
    c = provision_case
    with (
        patch.object(
            FacilitiesProvisioning,
            "_setup_audit",
            side_effect=RuntimeError("synthetic audit failure"),
        ),
        pytest.raises(RuntimeError),
    ):
        await c.store.change_grant(c.f.actor, command(c))
    calls = 0

    async def authority(session, actor):
        nonlocal calls
        calls += 1
        await c.f.s.store.require_request_actor(session, actor)
        if calls == 2:
            raise AuthenticationError("Synthetic authority lost before commit")

    store = FacilitiesProvisioning(c.f.c.factory, environment="test", session_authority=authority)
    with pytest.raises(AuthenticationError):
        await store.change_grant(c.f.actor, command(c))
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count()).select_from(Grant).where(Grant.user_id == c.user)
            )
            == 0
        )


async def test_parent_boundaries_and_duplicate_codes_cannot_mutate_registry(provision_case):
    c = provision_case
    with pytest.raises(AuthorizationError):
        await add_location(c, kind="unit", parent=c.f.unit)
    with pytest.raises(AuthorizationError):
        await add_location(c, kind="asset", parent=c.f.asset)
    with pytest.raises(AuthorizationError):
        await add_location(c, kind="unit", parent=uuid4())
    with pytest.raises(ConflictError):
        await add_location(c, code="Cedar A")


async def test_revoked_admin_session_cannot_provision(provision_case):
    c = provision_case
    await c.f.s.store.revoke(c.f.issued.token, organization_id=c.f.actor.organization_id)
    with pytest.raises(AuthenticationError):
        await c.store.change_grant(c.f.actor, command(c))
