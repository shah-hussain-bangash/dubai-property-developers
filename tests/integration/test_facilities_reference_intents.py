"""Real disposable PostgreSQL: held reference reservation and atomic authorization/audit."""

import asyncio
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from core.exceptions.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
)
from core.security.job_encryption import JobEnvelopeCipher
from database.models.background_job import BackgroundJob
from database.models.facilities import FacilitiesGrant
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.models.job_outbox import JobOutbox
from database.repositories.facilities_reference_intents import FacilitiesReferenceIntents
from database.repositories.postgres_outbox_dispatch_store import PostgresOutboxDispatchStore
from schemas.facilities.reference_delivery import PrepareReferenceIntent
from tests.integration.test_facilities_assignment import assignment_case as assignment_case
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_work_orders import draft_case as draft_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Disposable PostgreSQL opt-in required",
    ),
]


@pytest.fixture
async def intent_case(assignment_case):
    a = assignment_case
    f = a.c.f
    key = os.urandom(32)
    cipher = JobEnvelopeCipher({"ephemeral": key}, "ephemeral")

    def store(authority=None, cipher_override=None):
        return FacilitiesReferenceIntents(
            f.c.factory,
            environment="test",
            session_authority=authority or f.s.store.require_request_actor,
            cipher=cipher_override or cipher,
        )

    response = await a.c.client.post(a.url, headers=a.c.headers, json=a.body)
    assert response.status_code == 200, response.text
    review = response.json()["assignment_view"]["assignment_review"]
    command = PrepareReferenceIntent(
        work_order_id=UUID(a.draft["id"]),
        assignment_review_id=UUID(review["id"]),
        version=1,
        draft_proof=a.draft["draft_proof"],
        reference_only_confirmed=True,
    )
    try:
        yield SimpleNamespace(
            a=a, f=f, cipher=cipher, store=store, command=command, incident=UUID(a.d.row["id"])
        )
    finally:
        async with f.c.factory() as session, session.begin():
            for model in (JobOutbox, BackgroundJob):
                await session.execute(sa.delete(model).where(model.organization_id.in_(f.c.orgs)))


async def counts(c):
    async with c.f.c.factory() as session:
        return tuple(
            [
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(model)
                    .where(
                        model.organization_id == c.f.actor.organization_id,
                    )
                )
                for model in (BackgroundJob, JobOutbox)
            ]
        )


async def test_intent_concurrent_retry_reopen_ciphertext_and_dispatcher_exclusion(intent_case):
    c = intent_case
    values = await asyncio.gather(
        *[c.store().prepare_reference(c.f.actor, c.incident, c.command) for _ in range(3)]
    )
    assert values[0] == values[1] == values[2]
    assert values[0].status == "held_reference" and values[0].operational_dispatch is False
    assert await counts(c) == (1, 1)
    assert await c.store().prepare_reference(c.f.actor, c.incident, c.command) == values[0]
    async with c.f.c.factory() as session:
        saved = await session.scalar(
            sa.select(JobOutbox).where(JobOutbox.organization_id == c.f.actor.organization_id)
        )
        assert saved.status == "held_reference" and saved.publish_attempts == 0
        assert c.a.draft["proposed_action"].encode() not in saved.payload_ciphertext
        envelope = c.cipher.decrypt(
            saved.payload_ciphertext,
            saved.encryption_key_id,
            tenant_id=c.f.c.new.slug,
            job_id=str(values[0].source_reference),
        )
        assert envelope.payload["assignment_review_id"] == str(c.command.assignment_review_id)
        assert envelope.payload["operational_dispatch"] is False
        events = list(
            (
                await session.scalars(
                    sa.select(AuditLog).where(
                        AuditLog.organization_id == c.f.actor.organization_id,
                        AuditLog.action == "facilities.reference_intent_prepared",
                    )
                )
            ).all()
        )
        assert len(events) == 1 and "proposed_action" not in events[0].details
        assignment = await session.get(ApprovalRequestRecord, c.command.assignment_review_id)
        assert (
            assignment.status == "approved"
        )  # Immutable review is preserved, not consumed as dispatch authority.
    assert (
        await PostgresOutboxDispatchStore(c.f.c.factory).claim_next("fictional-dispatcher") is None
    )


@pytest.mark.parametrize(
    "kind",
    [
        "source_expired",
        "assignment_expired",
        "work_revoked",
        "review_revoked",
        "wrong_proof",
        "wrong_review",
        "wrong_version",
        "wrong_order",
        "other_org",
        "revoked_session",
    ],
)
async def test_reference_intent_denies_stale_or_unowned_requests_without_records(intent_case, kind):
    c = intent_case
    command = c.command
    actor = c.f.actor
    async with c.f.c.factory() as session, session.begin():
        if kind in {"source_expired", "assignment_expired"}:
            id_ = (
                UUID(c.a.draft["approval_id"])
                if kind == "source_expired"
                else command.assignment_review_id
            )
            row = await session.get(ApprovalRequestRecord, id_)
            row.expires_at = row.decided_at - timedelta(seconds=1)
        elif kind in {"work_revoked", "review_revoked"}:
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(
                    FacilitiesGrant.organization_id == actor.organization_id,
                    FacilitiesGrant.permission == ("work" if kind == "work_revoked" else "review"),
                )
                .values(active=False, version=2)
            )
    changes = {
        "wrong_proof": {"draft_proof": "2" * 64},
        "wrong_review": {"assignment_review_id": uuid4()},
        "wrong_order": {"work_order_id": uuid4()},
        "wrong_version": {"version": 2},
    }
    command = command.model_copy(update=changes.get(kind, {}))
    if kind == "other_org":
        actor = c.f.other
    if kind == "revoked_session":
        await c.f.s.store.revoke(c.f.issued.token, organization_id=actor.organization_id)
    expected = (
        NotFoundError
        if kind == "other_org"
        else AuthenticationError
        if kind == "revoked_session"
        else (ConflictError, AuthorizationError)
    )
    with pytest.raises(expected):
        await c.store().prepare_reference(actor, c.incident, command)
    assert await counts(c) == (0, 0)


@pytest.mark.parametrize(
    "kind", ["failure_after_outbox", "authority_before_commit", "wrong_key", "tampered_ciphertext"]
)
async def test_reference_intent_failure_rolls_back_or_preserves_original(intent_case, kind):
    c = intent_case
    store = c.store()
    if kind in {"wrong_key", "tampered_ciphertext"}:
        original = await store.prepare_reference(c.f.actor, c.incident, c.command)
        if kind == "wrong_key":
            store = c.store(
                cipher_override=JobEnvelopeCipher({"ephemeral": os.urandom(32)}, "ephemeral")
            )
        else:
            async with c.f.c.factory() as session, session.begin():
                await session.execute(
                    sa.update(JobOutbox)
                    .where(
                        JobOutbox.organization_id == c.f.actor.organization_id,
                    )
                    .values(payload_ciphertext=b"corrupt")
                )
        with pytest.raises(ValueError):
            await store.prepare_reference(c.f.actor, c.incident, c.command)
        assert await counts(c) == (1, 1)
        assert original.operational_dispatch is False
        return
    hold = store._publisher.hold_reference

    async def fail(session, job):
        await hold(session, job)
        raise RuntimeError("Synthetic failure after staging")

    if kind == "authority_before_commit":
        authority = c.f.s.store.require_request_actor
        calls = []

        async def changed(session, actor):
            await authority(session, actor)
            calls.append(True)
            if len(calls) == 2:
                raise AuthorizationError("Synthetic authority expired before commit")

        store = c.store(authority=changed)
        with pytest.raises(AuthorizationError):
            await store.prepare_reference(c.f.actor, c.incident, c.command)
    else:
        with (
            patch.object(store._publisher, "hold_reference", side_effect=fail),
            pytest.raises(RuntimeError),
        ):
            await store.prepare_reference(c.f.actor, c.incident, c.command)
    assert await counts(c) == (0, 0)
    async with c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.organization_id == c.f.actor.organization_id,
                    AuditLog.action == "facilities.reference_intent_prepared",
                )
            )
            == 0
        )
