"""Actual PostgreSQL private text evidence, access gates and guarded migration."""

import asyncio
import base64
import importlib
import os
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import DBAPIError

from core.exceptions.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
)
from database.models.facilities import FacilitiesGrant
from database.models.facilities_repair_evidence import FacilitiesRepairEvidence
from database.models.governance import AuditLog
from database.repositories.facilities_repair_evidence import FacilitiesRepairEvidenceStore
from schemas.facilities.repair_evidence import AttachRepairText, text_bytes
from tests.integration.test_facilities_assignment import assignment_case as assignment_case
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_reference_delivery import delivery_case as delivery_case
from tests.integration.test_facilities_reference_intents import intent_case as intent_case
from tests.integration.test_facilities_repairs import repair_case as repair_case
from tests.integration.test_facilities_repairs import verdict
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
async def evidence_case(repair_case):
    c = repair_case
    saved = await c.repository().submit(c.worker, c.incident, c.command)

    def repository(cipher=None):
        return FacilitiesRepairEvidenceStore(
            c.d.c.f.c.factory,
            environment="test",
            session_authority=c.d.c.f.s.store.require_request_actor,
            cipher=cipher or c.d.c.cipher,
        )

    item = AttachRepairText(
        **{
            **c.command.model_dump(exclude={"notes", "evidence_note"}),
            "submission_id": saved.id,
            "request_id": uuid4(),
            "filename": "fictional-inspection.txt",
            "content_base64": base64.b64encode("Fictional fixture only · ملاحظة".encode()).decode(),
        }
    )
    try:
        yield SimpleNamespace(c=c, saved=saved, repository=repository, item=item)
    finally:
        async with c.d.c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.delete(FacilitiesRepairEvidence).where(
                    FacilitiesRepairEvidence.organization_id == c.worker.organization_id
                )
            )


async def test_private_evidence_persists_and_no_unseen_file_verdict_is_allowed(evidence_case):
    e = evidence_case
    file = await e.repository().attach(e.c.worker, e.c.incident, e.item)
    assert await e.repository().attach(e.c.worker, e.c.incident, e.item) == file
    assert await e.repository().list_files(e.c.reviewer, e.c.incident, e.saved.id) == [file]
    assert (
        await e.repository().read(e.c.worker, e.c.incident, e.saved.id, file.id)
    ).content == text_bytes(e.item.content_base64)
    assert (
        await e.repository().read(e.c.reviewer, e.c.incident, e.saved.id, file.id)
    ).content == text_bytes(e.item.content_base64)
    assert (await e.c.repository().workspace_view(e.c.reviewer, e.c.incident)).may_verify is False
    assert (await e.c.repository().pending_reviews(e.c.reviewer)).items == []
    with pytest.raises(ConflictError, match="not connected"):
        await e.c.repository().verify(e.c.reviewer, e.c.incident, verdict(e.c, e.saved))
    async with e.c.d.c.f.c.factory() as session:
        row = await session.get(FacilitiesRepairEvidence, file.id)
        assert (
            row.ciphertext != text_bytes(e.item.content_base64)
            and text_bytes(e.item.content_base64) not in row.ciphertext
        )
        audit = await session.scalar(
            sa.select(AuditLog).where(
                AuditLog.organization_id == e.c.worker.organization_id,
                AuditLog.action == "facilities.reference_repair_evidence_added",
            )
        )
        assert "filename" not in audit.details and "content_base64" not in audit.details
    assert e.c.d.methods == ["GET", "POST"]


async def test_concurrent_file_requests_replay_once_and_cap_at_five(evidence_case):
    e = evidence_case
    values = await asyncio.gather(
        *(e.repository().attach(e.c.worker, e.c.incident, e.item) for _ in range(3))
    )
    assert values[0] == values[1] == values[2]
    with pytest.raises(ConflictError):
        await e.repository().attach(
            e.c.worker,
            e.c.incident,
            AttachRepairText(**{**e.item.model_dump(), "filename": "changed.txt"}),
        )
    for _ in range(4):
        await e.repository().attach(
            e.c.worker,
            e.c.incident,
            AttachRepairText(**{**e.item.model_dump(), "request_id": uuid4()}),
        )
    assert len(await e.repository().list_files(e.c.reviewer, e.c.incident, e.saved.id)) == 5
    with pytest.raises(ConflictError):
        await e.repository().attach(
            e.c.worker,
            e.c.incident,
            AttachRepairText(**{**e.item.model_dump(), "request_id": uuid4()}),
        )


@pytest.mark.parametrize(
    "kind",
    [
        "other_org",
        "reviewer_upload",
        "wrong_submission",
        "wrong_receipt",
        "revoked_work",
        "revoked_session",
    ],
)
async def test_private_file_access_and_write_gates(evidence_case, kind):
    e = evidence_case
    actor, item = e.c.worker, e.item
    if kind == "other_org":
        actor = e.c.d.c.f.other
    elif kind == "reviewer_upload":
        actor = e.c.reviewer
    elif kind == "wrong_submission":
        item = AttachRepairText(**{**item.model_dump(), "submission_id": uuid4()})
    elif kind == "wrong_receipt":
        item = AttachRepairText(**{**item.model_dump(), "receipt_id": uuid4()})
    elif kind == "revoked_session":
        token = e.c.d.c.a.d.p.token.token
        org = actor.organization_id
        await e.c.d.c.f.s.store.revoke(token, organization_id=org)
    else:
        async with e.c.d.c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(
                    FacilitiesGrant.organization_id == actor.organization_id,
                    FacilitiesGrant.permission == "work",
                )
                .values(active=False, version=2)
            )
    with pytest.raises((AuthenticationError, AuthorizationError, ConflictError, NotFoundError)):
        await e.repository().attach(actor, e.c.incident, item)


@pytest.mark.parametrize(
    "kind", ["other_org", "revoked_review", "revoked_worker", "ciphertext", "metadata"]
)
async def test_private_file_download_rechecks_scope_and_storage_binding(evidence_case, kind):
    e = evidence_case
    file = await e.repository().attach(e.c.worker, e.c.incident, e.item)
    actor = e.c.reviewer
    if kind == "other_org":
        actor = e.c.d.c.f.other
    elif kind in {"revoked_review", "revoked_worker"}:
        actor = e.c.reviewer if kind == "revoked_review" else e.c.worker
        async with e.c.d.c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(
                    FacilitiesGrant.organization_id == actor.organization_id,
                    FacilitiesGrant.user_id == actor.user_id,
                    FacilitiesGrant.permission
                    == ("review" if kind == "revoked_review" else "work"),
                )
                .values(active=False, version=2)
            )
    else:
        async with e.c.d.c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.update(FacilitiesRepairEvidence)
                .where(FacilitiesRepairEvidence.id == file.id)
                .values(
                    **(
                        {"ciphertext": b"x" * 64}
                        if kind == "ciphertext"
                        else {"filename": "changed.txt"}
                    )
                )
            )
    with pytest.raises(
        (AuthenticationError, AuthorizationError, ConflictError, NotFoundError, ValueError)
    ):
        await e.repository().read(actor, e.c.incident, e.saved.id, file.id)


async def test_file_audit_failure_rolls_back_and_populated_downgrade_preserves_data(evidence_case):
    e = evidence_case
    repo = e.repository()
    with (
        patch.object(repo, "_file_audit", side_effect=RuntimeError("Synthetic audit failure")),
        pytest.raises(RuntimeError),
    ):
        await repo.attach(e.c.worker, e.c.incident, e.item)
    assert await e.repository().list_files(e.c.reviewer, e.c.incident, e.saved.id) == []
    file = await e.repository().attach(e.c.worker, e.c.incident, e.item)
    migration = importlib.import_module(
        "database.migrations.versions.0022_facilities_repair_evidence"
    )

    def downgrade(bind):
        with Operations.context(MigrationContext.configure(bind)):
            migration.downgrade()

    async with e.c.d.c.f.c.factory() as session, session.begin():
        with pytest.raises(DBAPIError, match="Private repair evidence rollback requires"):
            async with session.begin_nested():
                await (await session.connection()).run_sync(downgrade)
    assert (
        await e.repository().read(e.c.reviewer, e.c.incident, e.saved.id, file.id)
    ).content == text_bytes(e.item.content_base64)
