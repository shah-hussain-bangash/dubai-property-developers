"""Durable local repair attestations; fictional receipts and no operational closure."""

import asyncio
import importlib
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import DBAPIError, IntegrityError

from core.exceptions.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
)
from database.models.facilities import FacilitiesGrant, FacilitiesIncident, FacilitiesWorkOrder
from database.models.facilities_repair import FacilitiesRepair
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.models.job_outbox import JobOutbox
from database.repositories.facilities_repairs import FacilitiesRepairs
from integrations.maintenance.delivery import deliver_reference
from schemas.facilities.repairs import SubmitRepair, VerifyRepair
from tests.integration.test_facilities_assignment import assignment_case as assignment_case
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_reference_delivery import delivery_case as delivery_case
from tests.integration.test_facilities_reference_intents import intent_case as intent_case
from tests.integration.test_facilities_work_orders import draft_case as draft_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


@pytest.fixture
async def repair_case(delivery_case):
    d = delivery_case
    sender = d.client()
    try:
        outcome = await deliver_reference(d.backend(), sender)
    finally:
        await sender.aclose()
    worker = d.c.a.d.p.reporter

    def repository(cipher=True):
        return FacilitiesRepairs(
            d.c.f.c.factory,
            environment="test",
            session_authority=d.c.f.s.store.require_request_actor,
            cipher=d.c.cipher if cipher else None,
        )

    command = SubmitRepair(
        work_order_id=d.c.command.work_order_id,
        receipt_id=outcome.receipt.external_order_id,
        version=1,
        request_id=uuid4(),
        notes="Fictional repair notes · <script> · إصلاح",
        evidence_note="Synthetic observation only; no uploaded file",
        reference_only_confirmed=True,
    )
    try:
        yield SimpleNamespace(
            d=d,
            worker=worker,
            reviewer=d.c.f.actor,
            repository=repository,
            command=command,
            incident=d.c.incident,
        )
    finally:
        async with d.c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.delete(FacilitiesRepair).where(
                    FacilitiesRepair.organization_id == worker.organization_id
                )
            )


def verdict(c, saved, decision="verified"):
    return VerifyRepair(
        work_order_id=c.command.work_order_id,
        receipt_id=c.command.receipt_id,
        version=1,
        submission_id=saved.id,
        decision=decision,
        reason="Fictional supervisor observation",
        reference_only_confirmed=True,
    )


async def test_repair_rejection_resubmission_verification_and_recreated_repository(repair_case):
    c = repair_case
    assert await c.repository().latest(c.worker, c.incident) is None
    saved = await c.repository().submit(c.worker, c.incident, c.command)
    assert saved.status == "submitted" and saved.sequence == 1
    assert await c.repository().submit(c.worker, c.incident, c.command) == saved
    assert await c.repository().latest(c.reviewer, c.incident) == saved
    rejected = await c.repository().verify(c.reviewer, c.incident, verdict(c, saved, "rejected"))
    assert rejected.status == "rejected" and rejected.reviewed_by == c.reviewer.user_id
    assert (
        await c.repository().verify(c.reviewer, c.incident, verdict(c, saved, "rejected"))
        == rejected
    )
    resubmit = SubmitRepair(
        **{
            **c.command.model_dump(),
            "request_id": uuid4(),
            "notes": "Fictional missing evidence added",
        }
    )
    latest = await c.repository().submit(c.worker, c.incident, resubmit)
    assert latest.sequence == 2 and latest.id != saved.id
    verified = await c.repository().verify(c.reviewer, c.incident, verdict(c, latest))
    assert verified.status == "verified" and verified.reviewed_at is not None
    assert await c.repository().latest(c.worker, c.incident) == verified
    with pytest.raises(ConflictError):
        await c.repository().verify(c.reviewer, c.incident, verdict(c, latest, "rejected"))
    with pytest.raises(ConflictError):
        await c.repository().submit(
            c.worker, c.incident, SubmitRepair(**{**resubmit.model_dump(), "request_id": uuid4()})
        )
    async with c.d.c.f.c.factory() as session:
        assert (await session.get(FacilitiesIncident, c.incident)).status == "reported"
        assert (
            await session.get(FacilitiesWorkOrder, c.command.work_order_id)
        ).status == "draft_requires_assignment_review"
        outbox = await session.scalar(
            sa.select(JobOutbox).where(JobOutbox.organization_id == c.worker.organization_id)
        )
        assert outbox.status == "held_reference" and outbox.publish_attempts == 0
        audits = list(
            (
                await session.scalars(
                    sa.select(AuditLog).where(
                        AuditLog.organization_id == c.worker.organization_id,
                        AuditLog.action.like("facilities.reference_repair_%"),
                    )
                )
            ).all()
        )
        assert sorted(a.outcome for a in audits) == [
            "rejected",
            "submitted",
            "submitted",
            "verified",
        ]
        assert all("notes" not in a.details and "reason" not in a.details for a in audits)
    assert c.d.methods == ["GET", "POST"]


async def test_concurrent_repair_commands_have_one_submission_and_verdict(repair_case):
    c = repair_case
    values = await asyncio.gather(
        *(c.repository().submit(c.worker, c.incident, c.command) for _ in range(3))
    )
    assert values[0] == values[1] == values[2]
    decisions = await asyncio.gather(
        *(
            c.repository().verify(c.reviewer, c.incident, verdict(c, values[0], decision))
            for decision in ["verified", "rejected"]
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(v, ConflictError) for v in decisions) == 1
    assert (await c.repository().latest(c.worker, c.incident)).status in {"verified", "rejected"}


@pytest.mark.parametrize(
    "kind",
    [
        "wrong_receipt",
        "wrong_order",
        "wrong_version",
        "wrong_worker",
        "other_org",
        "revoked_work",
        "expired_approval",
        "missing_key",
        "revoked_session",
    ],
)
async def test_repair_write_and_read_boundaries(repair_case, kind):
    c = repair_case
    actor, cmd = c.worker, c.command
    repository = c.repository()
    if kind in {"wrong_receipt", "wrong_order", "wrong_version"}:
        key = {
            "wrong_receipt": "receipt_id",
            "wrong_order": "work_order_id",
            "wrong_version": "version",
        }[kind]
        cmd = SubmitRepair(**{**cmd.model_dump(), key: 2 if key == "version" else uuid4()})
    elif kind == "wrong_worker":
        actor = c.reviewer
    elif kind == "other_org":
        actor = c.d.c.f.other
    elif kind == "missing_key":
        repository = c.repository(False)
    elif kind == "revoked_session":
        p = c.d.c.a.d.p
        await c.d.c.f.s.store.revoke(p.token.token, organization_id=c.worker.organization_id)
    else:
        async with c.d.c.f.c.factory() as session, session.begin():
            if kind == "revoked_work":
                await session.execute(
                    sa.update(FacilitiesGrant)
                    .where(
                        FacilitiesGrant.organization_id == c.worker.organization_id,
                        FacilitiesGrant.permission == "work",
                    )
                    .values(active=False, version=2)
                )
            else:
                approval = await session.get(
                    ApprovalRequestRecord, c.d.c.command.assignment_review_id
                )
                approval.expires_at = approval.decided_at - timedelta(seconds=1)
    with pytest.raises((AuthenticationError, AuthorizationError, ConflictError, NotFoundError)):
        await repository.submit(actor, c.incident, cmd)
    async with c.d.c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(FacilitiesRepair)
                .where(FacilitiesRepair.organization_id == c.worker.organization_id)
            )
            == 0
        )


async def test_self_verification_denied_even_with_explicit_review_grant(repair_case):
    c = repair_case
    saved = await c.repository().submit(c.worker, c.incident, c.command)
    async with c.d.c.f.c.factory() as session, session.begin():
        session.add(
            FacilitiesGrant(
                id=uuid4(),
                organization_id=c.worker.organization_id,
                user_id=c.worker.user_id,
                location_id=(await session.get(FacilitiesIncident, c.incident)).location_id,
                permission="review",
                version=1,
                active=True,
            )
        )
    with pytest.raises(AuthorizationError, match="separate supervisor"):
        await c.repository().verify(c.worker, c.incident, verdict(c, saved))


async def test_repair_audit_failure_rolls_back_submission(repair_case):
    c = repair_case
    repository = c.repository()
    with (
        patch.object(
            repository, "_repair_audit", side_effect=RuntimeError("Synthetic audit failure")
        ),
        pytest.raises(RuntimeError),
    ):
        await repository.submit(c.worker, c.incident, c.command)
    assert await c.repository().latest(c.reviewer, c.incident) is None


async def test_saved_repair_is_readable_after_approval_expiry_but_cannot_be_verified(repair_case):
    c = repair_case
    saved = await c.repository().submit(c.worker, c.incident, c.command)
    async with c.d.c.f.c.factory() as session, session.begin():
        approval = await session.get(ApprovalRequestRecord, c.d.c.command.assignment_review_id)
        approval.expires_at = approval.decided_at - timedelta(seconds=1)
    assert await c.repository().latest(c.reviewer, c.incident) == saved
    with pytest.raises(ConflictError):
        await c.repository().verify(c.reviewer, c.incident, verdict(c, saved))
    assert (await c.repository().latest(c.reviewer, c.incident)).status == "submitted"


async def test_saved_repair_notes_deny_other_org_and_revoked_worker(repair_case):
    c = repair_case
    await c.repository().submit(c.worker, c.incident, c.command)
    with pytest.raises(NotFoundError):
        await c.repository().latest(c.d.c.f.other, c.incident)
    async with c.d.c.f.c.factory() as session, session.begin():
        await session.execute(
            sa.update(FacilitiesGrant)
            .where(
                FacilitiesGrant.organization_id == c.worker.organization_id,
                FacilitiesGrant.permission == "work",
            )
            .values(active=False, version=2)
        )
    with pytest.raises(AuthorizationError):
        await c.repository().latest(c.worker, c.incident)


async def test_populated_repair_rollback_is_refused_and_constraints_preserve_scope(repair_case):
    c = repair_case
    saved = await c.repository().submit(c.worker, c.incident, c.command)
    migration = importlib.import_module("database.migrations.versions.0021_facilities_repairs")

    def downgrade(bind):
        with Operations.context(MigrationContext.configure(bind)):
            migration.downgrade()

    async with c.d.c.f.c.factory() as session, session.begin():
        with pytest.raises(DBAPIError, match="repair rollback requires reviewed data preservation"):
            async with session.begin_nested():
                await (await session.connection()).run_sync(downgrade)
        for values in [
            {
                "status": "verified",
                "reviewed_by": c.worker.user_id,
                "reviewed_at": saved.submitted_at,
                "reason": "Self",
            },
            {
                "status": "verified",
                "reviewed_by": c.reviewer.user_id,
                "reviewed_at": saved.submitted_at,
                "reason": None,
            },
            {"work_order_id": uuid4()},
        ]:
            with pytest.raises(IntegrityError):
                async with session.begin_nested():
                    await session.execute(
                        sa.update(FacilitiesRepair)
                        .where(FacilitiesRepair.id == saved.id)
                        .values(**values)
                    )
    assert (await c.repository().latest(c.worker, c.incident)).status == "submitted"
