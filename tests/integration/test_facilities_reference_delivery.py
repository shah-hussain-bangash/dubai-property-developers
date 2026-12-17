"""Actual PostgreSQL attempt/receipt persistence, plus disposable loopback receiver."""

import asyncio
import json
import os
import secrets
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from pydantic import SecretStr

from apps.api.app.maintenance_reference import create_reference_receiver
from core.exceptions.errors import AuthorizationError, ConflictError
from database.models.facilities import FacilitiesGrant
from database.models.governance import AuditLog
from database.models.job_outbox import JobOutbox
from database.models.tool_execution import ToolExecutionLedger
from database.repositories.facilities_reference_delivery import FacilitiesReferenceDelivery
from integrations.maintenance.client import ReferenceMaintenanceClient
from integrations.maintenance.contracts import DeliveryOutcome
from integrations.maintenance.delivery import deliver_reference
from integrations.maintenance.reference_store import ReferenceMaintenanceStore
from tests.integration.test_facilities_assignment import assignment_case as assignment_case
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_reference_intents import intent_case as intent_case
from tests.integration.test_facilities_work_orders import draft_case as draft_case
from tests.integration.test_maintenance_reference_http import running
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case
from tests.unit.test_maintenance_reference import encryption_key

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


@pytest.fixture
async def delivery_case(intent_case, tmp_path):
    c = intent_case

    def repository():
        return FacilitiesReferenceDelivery(
            c.f.c.factory,
            environment="test",
            session_authority=c.f.s.store.require_request_actor,
            cipher=c.cipher,
        )

    def backend():
        return repository().attempts(c.f.actor, c.incident, c.command)

    key = SecretStr(secrets.token_hex(32))
    store = ReferenceMaintenanceStore(
        tmp_path / "receiver.sqlite", encryption_key(), environment="test"
    )
    app = create_reference_receiver(
        store=store, secrets={c.f.actor.organization_id: key}, environment="test"
    )
    methods = []
    transport = httpx.ASGITransport(app=app)

    async def wire(request):
        methods.append(request.method)
        return await transport.handle_async_request(request)

    def client(url="http://127.0.0.1:9087", real=False):
        return ReferenceMaintenanceClient(
            base_url=url,
            organization_id=c.f.actor.organization_id,
            signing_key=key,
            environment="test",
            transport=None if real else httpx.MockTransport(wire),
        )

    try:
        yield SimpleNamespace(
            c=c, backend=backend, store=store, app=app, methods=methods, client=client
        )
    finally:
        async with c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.delete(ToolExecutionLedger).where(
                    ToolExecutionLedger.organization_id.in_(c.f.c.orgs)
                )
            )


async def saved(d):
    async with d.c.f.c.factory() as session:
        rows = list(
            (
                await session.scalars(
                    sa.select(ToolExecutionLedger).where(
                        ToolExecutionLedger.organization_id == d.c.f.actor.organization_id
                    )
                )
            ).all()
        )
        assert len(rows) == 1
        return rows[0]


async def test_actual_http_receipt_persistence_failure_reconciles_after_repository_restart(
    delivery_case,
):
    d = delivery_case
    first = d.backend()
    methods = []

    async def observe(request):
        methods.append(request.method)

    async with running(d.app) as url:
        sender = d.client(url, real=True)
        sender._http.event_hooks["request"] = [observe]
        try:
            with (
                patch.object(
                    first,
                    "record",
                    AsyncMock(side_effect=RuntimeError("Synthetic persistence failure")),
                ),
                pytest.raises(RuntimeError),
            ):
                await deliver_reference(first, sender)
            assert (await saved(d)).state == "in_progress"
            recovered = await deliver_reference(d.backend(), sender)
            assert (
                recovered.state == "confirmed_reference"
                and recovered.receipt.operational_dispatch is False
            )
            assert await deliver_reference(d.backend(), sender) == recovered
        finally:
            await sender.aclose()
    row = await saved(d)
    assert methods == ["GET", "POST", "GET"]
    assert row.state == "completed" and set(row.result_json) == {"ciphertext", "key_id"}
    assert str(recovered.receipt.external_order_id) not in str(row.result_json)
    assert (
        d.store.lookup(recovered.receipt.organization_id, recovered.receipt.source_reference)
        == recovered.receipt
    )
    async with d.c.f.c.factory() as session:
        outbox = await session.scalar(
            sa.select(JobOutbox).where(JobOutbox.organization_id == row.organization_id)
        )
        assert outbox.status == "held_reference" and outbox.publish_attempts == 0
        audits = list(
            (
                await session.scalars(
                    sa.select(AuditLog).where(
                        AuditLog.organization_id == row.organization_id,
                        AuditLog.action.like("facilities.reference_attempt_%"),
                    )
                )
            ).all()
        )
        assert sorted(a.outcome for a in audits) == ["completed", "in_progress"]
    if output := os.getenv("RECIPIENT_BROWSER_OUTPUT"):
        report = {
            "passed": True,
            "transport": "real numeric-loopback HTTP with disposable PostgreSQL",
            "fault": "receipt persistence fails after receiver acceptance; repository/session recreated",
            "methods": methods,
            "attempt_id": str(row.id),
            "source_reference": str(recovered.receipt.source_reference),
            "receipt_id": str(recovered.receipt.external_order_id),
            "ledger_state": row.state,
            "receipt_encrypted": True,
            "outbox_status": "held_reference",
            "operational_dispatch": False,
            "process_restart_verified": False,
            "external_acceptance": False,
        }
        await asyncio.to_thread(
            (Path(output) / "reference-delivery-http-report.json").write_text,
            json.dumps(report, indent=2) + "\n",
            encoding="utf-8",
        )


async def test_interrupted_claim_only_reads_even_when_reference_does_not_exist(delivery_case):
    d = delivery_case
    await d.backend().begin()
    sender = d.client()
    try:
        assert (await deliver_reference(d.backend(), sender)).state == "uncertain"
        assert (await deliver_reference(d.backend(), sender)).state == "uncertain"
        assert d.methods == ["GET", "GET"] and (await saved(d)).state == "uncertain"
    finally:
        await sender.aclose()


async def test_post_commit_receiver_failure_recovers_with_single_post(delivery_case, monkeypatch):
    d = delivery_case
    original = d.store.accept
    writes = []

    def fail(order):
        receipt = original(order)
        writes.append(receipt.external_order_id)
        raise RuntimeError("Synthetic receiver acknowledgement lost")

    monkeypatch.setattr(d.store, "accept", fail)
    sender = d.client()
    try:
        confirmed = await deliver_reference(d.backend(), sender)
        assert confirmed.state == "confirmed_reference"
        assert len(writes) == 1 and d.methods == ["GET", "POST", "GET"]
        backend = d.backend()
        attempt = await backend.begin()
        assert await backend.authorize(attempt) == confirmed.receipt
        assert await backend.record(attempt, DeliveryOutcome(state="uncertain")) == confirmed
        with pytest.raises(ConflictError):
            await backend.record(
                attempt,
                DeliveryOutcome(
                    state="confirmed_reference",
                    receipt=confirmed.receipt.model_copy(update={"external_order_id": uuid4()}),
                ),
            )
    finally:
        await sender.aclose()


@pytest.mark.parametrize("kind", ["before_io", "after_io"])
async def test_revocation_before_io_blocks_send_and_after_io_preserves_unresolved_claim(
    delivery_case, kind
):
    d = delivery_case
    backend = d.backend()

    async def revoke():
        async with d.c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(
                    FacilitiesGrant.organization_id == d.c.f.actor.organization_id,
                    FacilitiesGrant.permission == "work",
                )
                .values(active=False, version=2)
            )

    if kind == "before_io":
        await backend.begin()
        await revoke()
    else:
        record = backend.record

        async def changed(attempt, outcome):
            await revoke()
            return await record(attempt, outcome)

        backend.record = changed
    sender = d.client()
    try:
        with pytest.raises((AuthorizationError, ConflictError)):
            await deliver_reference(backend, sender)
        assert (await saved(d)).state == "in_progress"
        assert d.methods == ([] if kind == "before_io" else ["GET", "POST"])
    finally:
        await sender.aclose()


async def test_concurrent_reference_attempts_never_repeat_post(delivery_case):
    d = delivery_case
    sender = d.client()
    try:
        await asyncio.gather(*(deliver_reference(d.backend(), sender) for _ in range(3)))
        assert (await deliver_reference(d.backend(), sender)).state == "confirmed_reference"
        assert d.methods.count("POST") == 1 and (await saved(d)).state == "completed"
    finally:
        await sender.aclose()


@pytest.mark.parametrize("kind", ["fingerprint", "ciphertext", "owner"])
async def test_changed_persisted_attempt_or_receipt_fails_without_new_network(delivery_case, kind):
    d = delivery_case
    sender = d.client()
    try:
        backend = d.backend()
        attempt = await backend.begin()
        if kind != "owner":
            assert (
                await deliver_reference(d.backend(), sender)
            ).state == "uncertain"  # existing claim: read only
        if kind == "ciphertext":
            # Persist a genuine receiver receipt through the actual record operation first.
            receipt = d.store.accept(attempt.order)
            await backend.record(
                attempt, DeliveryOutcome(state="confirmed_reference", receipt=receipt)
            )
        async with d.c.f.c.factory() as session, session.begin():
            values = (
                {"request_fingerprint": "2" * 64}
                if kind == "fingerprint"
                else {"result_json": {"ciphertext": "bad", "key_id": "ephemeral"}}
                if kind == "ciphertext"
                else {"owner_token": "1" * 32}
            )
            await session.execute(
                sa.update(ToolExecutionLedger)
                .where(ToolExecutionLedger.id == attempt.id)
                .values(**values)
            )
        before = len(d.methods)
        with pytest.raises((ConflictError, ValueError)):
            if kind == "owner":
                await backend.authorize(attempt)
            else:
                await deliver_reference(d.backend(), sender)
        assert len(d.methods) == before
    finally:
        await sender.aclose()


async def test_claim_and_audit_rollback_prevents_any_provider_call(delivery_case):
    d = delivery_case
    backend = d.backend()
    sender = d.client()
    try:
        with (
            patch.object(backend, "_audit", side_effect=RuntimeError("Synthetic audit failure")),
            pytest.raises(RuntimeError),
        ):
            await deliver_reference(backend, sender)
        assert d.methods == []
        async with d.c.f.c.factory() as session:
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(ToolExecutionLedger)
                    .where(ToolExecutionLedger.organization_id == d.c.f.actor.organization_id)
                )
                == 0
            )
    finally:
        await sender.aclose()
