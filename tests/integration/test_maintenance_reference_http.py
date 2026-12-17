"""Explicit disposable loopback HTTP/server-restart acceptance, never live dispatch."""

import asyncio
import json
import os
import socket
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn

from apps.api.app.maintenance_reference import create_reference_receiver
from integrations.maintenance.client import ReferenceMaintenanceClient
from integrations.maintenance.contracts import order_digest
from integrations.maintenance.reference_store import ReferenceMaintenanceStore
from tests.unit.test_maintenance_reference import path, signed_headers
from tests.unit.test_maintenance_reference import receiver as receiver

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_MAINTENANCE_REFERENCE_TESTS") != "1"
        and os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Explicit disposable loopback receiver opt-in required",
    ),
]


@asynccontextmanager
async def running(app):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    )
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(5):
            while not server.started:
                if task.done():
                    await task
                    raise AssertionError("Reference receiver did not start")
                await asyncio.sleep(0.01)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(task, 5)
        finally:
            sock.close()


async def test_http_commit_acknowledgement_failure_and_server_store_restart(receiver, monkeypatch):
    c = receiver
    accepted = c.store.accept
    writes = []

    def lose_ack(item):
        receipt = accepted(item)
        writes.append(receipt.external_order_id)
        raise RuntimeError("Synthetic failure after durable reference commit")

    monkeypatch.setattr(c.store, "accept", lose_ack)
    seen = []

    class Observe:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            async def record(message):
                if scope["type"] == "http" and message["type"] == "http.response.start":
                    seen.append({"method": scope["method"], "status": message["status"]})
                await send(message)

            await self.app(scope, receive, record)

    replay = signed_headers(c.now[0], c.key, "GET", path(c.item), b"")
    async with running(Observe(c.app)) as url:
        sender = ReferenceMaintenanceClient(
            base_url=url,
            organization_id=c.item.organization_id,
            signing_key=c.key,
            environment="test",
            clock=lambda: c.now[0],
        )
        try:
            outcome = await sender.deliver(c.item)
            assert outcome.state == "confirmed_reference"
            async with httpx.AsyncClient(base_url=url, trust_env=False) as wire:
                assert (await wire.get(path(c.item), headers=replay)).status_code == 200
        finally:
            await sender.aclose()
    assert seen[:3] == [
        {"method": "GET", "status": 404},
        {"method": "POST", "status": 503},
        {"method": "GET", "status": 200},
    ]
    store = ReferenceMaintenanceStore(
        c.store.path,
        c.encryption,
        environment="test",
        reuse_existing=True,
        clock=lambda: c.now[0],
    )
    app = create_reference_receiver(
        store=store,
        secrets={c.item.organization_id: c.key},
        environment="test",
    )
    async with running(Observe(app)) as url:
        sender = ReferenceMaintenanceClient(
            base_url=url,
            organization_id=c.item.organization_id,
            signing_key=c.key,
            environment="test",
            clock=lambda: c.now[0],
        )
        try:
            again = await sender.deliver(c.item)
            assert again.receipt == outcome.receipt
            assert again.state == "confirmed_reference"
            altered = await sender.deliver(
                c.item.model_copy(update={"proposed_action": "Changed action"})
            )
            assert altered.state == "conflict"
            async with httpx.AsyncClient(base_url=url, trust_env=False) as wire:
                assert (await wire.get(path(c.item), headers=replay)).status_code == 403
        finally:
            await sender.aclose()
    assert len(writes) == 1
    assert sum(item["method"] == "POST" for item in seen) == 1
    assert outcome.receipt.operational_dispatch is False
    output = os.getenv("MAINTENANCE_REFERENCE_OUTPUT")
    if output:
        target = Path(output)
        await asyncio.to_thread(target.mkdir, parents=True, exist_ok=True)
        (target / "reference-http-evidence.json").write_text(
            json.dumps(
                {
                    "passed": True,
                    "transport": "real numeric-loopback HTTP",
                    "restart": "server and store recreated in the same Python process",
                    "failure": "synthetic HTTP 503 after durable commit, not a TCP disconnect",
                    "source_reference": str(c.item.source_reference),
                    "organization_id": str(c.item.organization_id),
                    "work_order_id": str(c.item.work_order_id),
                    "assignment_review_id": str(c.item.assignment_review_id),
                    "request_digest": order_digest(c.item),
                    "receipt_id": str(outcome.receipt.external_order_id),
                    "requests": seen,
                    "writes": len(writes),
                    "replay_after_restart_denied": True,
                    "altered_order_conflict": True,
                    "mode": "reference",
                    "operational_dispatch": False,
                    "real_provider_acceptance": False,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
