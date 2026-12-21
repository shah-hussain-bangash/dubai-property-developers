"""Actual PostgreSQL facilities intake with existing durable membership sessions."""

import asyncio
import os
import subprocess
import sys
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from core.exceptions.errors import AuthenticationError, AuthorizationError, ConflictError
from core.security.organization_membership import SessionMembershipActor
from database.models.facilities import (
    FacilitiesAssessment,
    FacilitiesWorkOrder,
)
from database.models.facilities import (
    FacilitiesGrant as Grant,
)
from database.models.facilities import (
    FacilitiesIncident as Incident,
)
from database.models.facilities import (
    FacilitiesIncidentRevision as Revision,
)
from database.models.facilities import (
    FacilitiesLocation as Location,
)
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.models.organization_membership import OrganizationMembership
from database.repositories.facilities_intake import FacilitiesIntake
from schemas.facilities.models import DetailsRequest, WaterLeakReport
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


@pytest.fixture
async def facilities_case(session_case):
    s = session_case
    c = s.c
    issued = await s.store.issue(c.new.organization_id, s.identity)
    issued_other = await s.store.issue(c.existing.organization_id, s.identity)
    actor = SessionMembershipActor(c.new.organization_id, c.new.owner_id, 1, issued.id)
    other = SessionMembershipActor(
        c.existing.organization_id, c.existing.owner_id, 1, issued_other.id
    )
    building, unit, second_unit, asset = [uuid4() for _ in range(4)]
    try:
        async with c.factory() as session, session.begin():
            session.add(
                Location(
                    id=building,
                    organization_id=actor.organization_id,
                    kind="building",
                    code="Cedar A",
                    active=True,
                )
            )
            await session.flush()
            session.add_all(
                [
                    Location(
                        id=id_,
                        organization_id=actor.organization_id,
                        kind="unit",
                        code=code,
                        parent_id=building,
                        active=True,
                    )
                    for id_, code in ((unit, "101"), (second_unit, "102"))
                ]
            )
            await session.flush()
            session.add(
                Location(
                    id=asset,
                    organization_id=actor.organization_id,
                    kind="asset",
                    code="PIPE-101",
                    parent_id=unit,
                    active=True,
                )
            )
            await session.flush()
            session.add_all(
                [
                    Grant(
                        organization_id=actor.organization_id,
                        user_id=actor.user_id,
                        location_id=location,
                        permission=permission,
                        active=True,
                    )
                    for location, permission in ((unit, "report"), (building, "review"))
                ]
            )

        def store(authority=None):
            return FacilitiesIntake(
                c.factory,
                environment="test",
                session_authority=authority or s.store.require_request_actor,
            )

        yield SimpleNamespace(
            s=s,
            c=c,
            actor=actor,
            other=other,
            issued=issued,
            building=building,
            unit=unit,
            second_unit=second_unit,
            asset=asset,
            store=store,
        )
    finally:
        async with c.factory() as session, session.begin():
            await session.execute(
                sa.delete(FacilitiesWorkOrder).where(
                    FacilitiesWorkOrder.organization_id.in_(c.orgs)
                )
            )
            await session.execute(
                sa.delete(ApprovalRequestRecord).where(
                    ApprovalRequestRecord.organization_id.in_(c.orgs),
                    ApprovalRequestRecord.tool_name.in_(
                        ["facilities.manual_review", "facilities.assignment_review"]
                    ),
                )
            )
            for model in (FacilitiesAssessment, Revision, Incident, Grant):
                await session.execute(sa.delete(model).where(model.organization_id.in_(c.orgs)))
            for location in (asset, unit, second_unit, building):
                await session.execute(sa.delete(Location).where(Location.id == location))


async def facility_counts(c: SimpleNamespace) -> tuple[int | None, ...]:
    async with c.c.factory() as session:
        return tuple(
            [
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(model)
                    .where(model.organization_id == c.actor.organization_id)
                )
                for model in (Incident, Revision)
            ]
        )


async def test_intake_is_idempotent_durable_and_audited_without_copying_report_text(
    facilities_case,
):
    c = facilities_case
    report = WaterLeakReport(
        location_id=c.asset, description="Fictional water near riser", reported_urgent=True
    )
    request = uuid4()
    one, two = await asyncio.gather(
        c.store().report(c.actor, request, report), c.store().report(c.actor, request, report)
    )
    assert one == two == await c.store().get(c.actor, one.id)
    assert await facility_counts(c) == (1, 1)
    assert report.description not in repr(one)
    async with c.c.factory() as session:
        rows = (
            await session.scalars(sa.select(AuditLog).where(AuditLog.resource_id == str(one.id)))
        ).all()
        assert {row.action for row in rows} == {"facilities.reported", "facilities.urgent_flagged"}
        assert report.description not in str([row.details for row in rows])
        assert (
            next(row for row in rows if row.action.endswith("urgent_flagged")).details[
                "notification"
            ]
            == "not_connected"
        )


async def test_changed_payload_cannot_reuse_an_intake_request(facilities_case):
    c = facilities_case
    request = uuid4()
    await c.store().report(
        c.actor, request, WaterLeakReport(location_id=c.unit, description="First fictional report")
    )
    with pytest.raises(ConflictError):
        await c.store().report(
            c.actor,
            request,
            WaterLeakReport(location_id=c.unit, description="Different fictional report"),
        )
    assert await facility_counts(c) == (1, 1)


async def test_unit_organization_and_forged_identity_are_rejected(facilities_case):
    c = facilities_case
    with pytest.raises(AuthorizationError):
        await c.store().report(
            c.actor, uuid4(), WaterLeakReport(location_id=c.second_unit, description="Other unit")
        )
    with pytest.raises(AuthorizationError):
        await c.store().report(
            c.other, uuid4(), WaterLeakReport(location_id=c.unit, description="Other organization")
        )
    with pytest.raises(AuthenticationError):
        await c.store().report(
            replace(c.actor, user_id=uuid4()),
            uuid4(),
            WaterLeakReport(location_id=c.unit, description="Forged user"),
        )
    assert await facility_counts(c) == (0, 0)


async def test_owner_membership_has_no_implicit_facilities_permission(facilities_case):
    c = facilities_case
    async with c.c.factory() as session, session.begin():
        await session.execute(
            sa.delete(Grant).where(Grant.organization_id == c.actor.organization_id)
        )
    with pytest.raises(AuthorizationError):
        await c.store().report(
            c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="No facilities grant")
        )


async def test_details_request_and_reporter_revision_preserve_each_version(facilities_case):
    c = facilities_case
    original = WaterLeakReport(location_id=c.unit, description="Fictional water report")
    first = await c.store().report(c.actor, uuid4(), original)
    second = await c.store().request_details(
        c.actor, first.id, 1, DetailsRequest(question="Which riser is affected?")
    )
    assert second.status == "needs_details" and second.question
    third = await c.store().revise(
        c.actor,
        first.id,
        2,
        WaterLeakReport(
            location_id=c.unit,
            description="Fictional riser A, further details",
            reported_urgent=True,
        ),
    )
    assert third.version == 3 and third.status == "reported" and third.question == ""
    async with c.c.factory() as session:
        versions = (
            await session.scalars(
                sa.select(Revision)
                .where(Revision.incident_id == first.id)
                .order_by(Revision.version)
            )
        ).all()
        assert [v.version for v in versions] == [1, 2, 3]
        assert versions[0].description == original.description


async def test_concurrent_reviews_have_one_winner_and_one_version_conflict(facilities_case):
    c = facilities_case
    first = await c.store().report(
        c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Fictional report")
    )
    results = await asyncio.gather(
        *(
            c.store().request_details(c.actor, first.id, 1, DetailsRequest(question=q))
            for q in ("Which floor?", "Which room?")
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(v, ConflictError) for v in results) == 1
    assert sum(not isinstance(v, Exception) for v in results) == 1
    assert await facility_counts(c) == (1, 2)


async def test_grant_revocation_and_session_revocation_apply_to_saved_records(facilities_case):
    c = facilities_case
    first = await c.store().report(
        c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Fictional report")
    )
    async with c.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Grant)
            .where(Grant.organization_id == c.actor.organization_id)
            .values(active=False)
        )
    with pytest.raises(AuthorizationError):
        await c.store().get(c.actor, first.id)
    await c.s.store.revoke(c.issued.token)
    with pytest.raises(AuthenticationError):
        await c.store().get(c.actor, first.id)


async def test_membership_version_change_invalidates_existing_request_actor(facilities_case):
    c = facilities_case
    async with c.c.factory() as session, session.begin():
        await session.execute(
            sa.update(OrganizationMembership)
            .where(OrganizationMembership.organization_id == c.actor.organization_id)
            .values(version=2)
        )
    with pytest.raises(AuthenticationError):
        await c.store().report(
            c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Stale actor")
        )


async def test_audit_failure_rolls_back_the_incident_and_revision(facilities_case, monkeypatch):
    c = facilities_case
    monkeypatch.setattr(
        FacilitiesIntake, "_audit", Mock(side_effect=RuntimeError("Synthetic audit failure"))
    )
    with pytest.raises(RuntimeError, match="Synthetic audit failure"):
        await c.store().report(
            c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Fictional rollback")
        )
    assert await facility_counts(c) == (0, 0)


async def test_authority_is_rechecked_before_commit_and_failure_rolls_back(facilities_case):
    c = facilities_case
    calls = []

    async def authority(session, actor):
        await c.s.store.require_request_actor(session, actor)
        calls.append(True)
        if len(calls) == 2:
            raise AuthenticationError("Synthetic expiry at commit")

    with pytest.raises(AuthenticationError):
        await c.store(authority).report(
            c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Fictional expiry")
        )
    assert len(calls) == 2
    assert await facility_counts(c) == (0, 0)


async def test_database_rejects_a_cross_organization_location_grant(facilities_case):
    c = facilities_case
    with pytest.raises(IntegrityError):
        async with c.c.factory() as session, session.begin():
            session.add(
                Grant(
                    organization_id=c.other.organization_id,
                    user_id=c.other.user_id,
                    location_id=c.unit,
                    permission="report",
                    active=True,
                )
            )


async def test_invalid_location_hierarchy_is_denied(facilities_case):
    c = facilities_case
    async with c.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Location).where(Location.id == c.unit).values(parent_id=c.second_unit)
        )
    with pytest.raises(AuthorizationError):
        await c.store().report(
            c.actor, uuid4(), WaterLeakReport(location_id=c.unit, description="Invalid hierarchy")
        )


async def test_populated_facilities_migration_refuses_destructive_rollback(facilities_case):
    c = facilities_case
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "alembic", "downgrade", "0016_operator_replacements"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert "Facilities rollback requires reviewed data preservation" in result.stderr
    async with c.c.factory() as session:
        assert (
            await session.scalar(sa.text("SELECT version_num FROM alembic_version"))
            == "0022_facilities_repair_evidence"
        )
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(Location)
                .where(Location.organization_id == c.actor.organization_id)
            )
            == 4
        )
