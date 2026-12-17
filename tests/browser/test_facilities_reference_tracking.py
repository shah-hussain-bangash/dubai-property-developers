"""Real Chromium/TLS GET-only receipt panel backed by disposable PostgreSQL."""

import asyncio
import json
import os
import socket
from dataclasses import replace
from uuid import uuid4

import pytest
import uvicorn

from apps.api.app.facilities_entry import entry_page
from apps.api.app.membership_http import private
from database.repositories.facilities_reference_tracking import FacilitiesReferenceTracking
from integrations.maintenance.delivery import deliver_reference
from tests.browser.browser_runtime import isolated_chromium, loopback_tls
from tests.browser.test_facilities_browser import cookie
from tests.browser.test_recipient_durable_access import output_directory
from tests.browser.test_recipient_durable_browser import ReadyServer, check_environment
from tests.integration.test_facilities_assignment import assignment_case as assignment_case
from tests.integration.test_facilities_http import PREFIX
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_reference_delivery import delivery_case as delivery_case
from tests.integration.test_facilities_reference_intents import intent_case as intent_case
from tests.integration.test_facilities_reference_tracking import application
from tests.integration.test_facilities_work_orders import draft_case as draft_case
from tests.integration.test_maintenance_reference_http import running
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_RECIPIENT_DB_BROWSER_TESTS") != "1",
        reason="Explicit disposable database/browser opt-in required",
    ),
]


def journey(d, origin, binary, tmp_path, output, loop, mode, started, release, receipt):
    def execute(coro):
        return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout=10)

    with isolated_chromium(binary, tmp_path) as b:
        cookie(b, origin, d.c.f.actor.organization_id, d.c.f.issued.token)
        b.call("Page.navigate", dict(url=origin + PREFIX + "/facilities/entry"))
        b.wait("document.getElementById('continue') && !document.getElementById('continue').hidden")
        b.evaluate("document.getElementById('continue').click()")
        b.wait(
            "document.getElementById('status')?.textContent.startsWith('Current access refreshed')"
        )
        b.evaluate(
            "document.querySelector('[data-incident=\"" + str(d.c.incident) + "\"]').click()"
        )
        b.wait(
            "document.getElementById('load-tracking') && !document.getElementById('load-tracking').disabled"
        )
        b.evaluate("document.getElementById('load-tracking').click()")
        b.wait("!document.getElementById('saved-tracking').hidden")
        assert b.evaluate("document.getElementById('tracking-receipt').textContent") == str(
            receipt.external_order_id
        )
        assert "not repair completion" in b.evaluate(
            "document.getElementById('tracking-state').textContent"
        )
        b.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=1440, height=1000, deviceScaleFactor=1, mobile=False),
        )
        b.evaluate(
            "document.getElementById('reference-tracking-title').scrollIntoView({block:'start'})"
        )
        b.screenshot(output / "reference-receipt-desktop.png")
        b.evaluate("document.getElementById('language').click()")
        b.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=320, height=900, deviceScaleFactor=1, mobile=True),
        )
        b.evaluate(
            "document.getElementById('reference-tracking-title').scrollIntoView({block:'start'})"
        )
        assert b.evaluate(
            "document.documentElement.dir==='rtl' && document.documentElement.scrollWidth<=innerWidth"
        )
        b.screenshot(output / "reference-receipt-arabic-mobile.png")
        b.evaluate("document.getElementById('language').click()")
        mode[0] = "wrong_org"
        b.evaluate("document.getElementById('load-tracking').click()")
        b.wait("document.getElementById('tracking-status').textContent.includes('unavailable')")
        assert b.evaluate(
            "document.getElementById('saved-tracking').hidden && !document.getElementById('tracking-receipt').textContent"
        )
        mode[0] = "hold"
        b.evaluate("document.getElementById('load-tracking').click()")
        execute(asyncio.wait_for(started.wait(), 3))
        b.evaluate("document.getElementById('refresh').click()")
        b.wait(
            "document.getElementById('record').hidden && !document.getElementById('tracking-receipt').textContent"
        )
        loop.call_soon_threadsafe(release.set)
        b.wait(
            "document.getElementById('status').textContent.startsWith('Current access refreshed')"
        )
        b.evaluate("new Promise(resolve=>setTimeout(resolve,200))")
        assert b.evaluate(
            "document.getElementById('record').hidden && document.getElementById('saved-tracking').hidden && !document.getElementById('tracking-receipt').textContent"
        )
        assert not b.errors, b.errors
        report = {
            "passed": True,
            "mode": "local saved read-only reference tracking with synthetic member identity",
            "receipt_id": str(receipt.external_order_id),
            "checks": [
                "Durable member session opened saved report and verified receipt",
                "Desktop and Arabic RTL 320px screenshots; no horizontal overflow",
                "Wrong-organization response rejected and prior receipt cleared",
                "Delayed response after access/report refresh discarded",
                "No browser runtime exceptions",
            ],
            "operational_dispatch": False,
        }
        (output / "reference-tracking-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        return report


async def test_facilities_reference_tracking_browser(delivery_case, tmp_path, monkeypatch):
    d = delivery_case
    binary = check_environment()
    output = output_directory(tmp_path, "reference-tracking")
    sender = d.client()
    try:
        confirmed = await deliver_reference(d.backend(), sender)
    finally:
        await sender.aclose()
    methods = list(d.methods)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    listener.setblocking(False)
    origin = "https://127.0.0.1:" + str(listener.getsockname()[1])
    key, cert = loopback_tls(tmp_path)
    app = application(d, origin, workspace=True)

    @app.get(PREFIX + "/facilities/entry")
    async def entry():
        return private(entry_page("https://mock.example.com/authorize"))

    mode = ["normal"]
    started = asyncio.Event()
    release = asyncio.Event()
    original = FacilitiesReferenceTracking.tracking

    async def observed(self, actor, incident):
        value = await original(self, actor, incident)
        if mode[0] == "wrong_org":
            return replace(value, organization_id=uuid4())
        if mode[0] == "hold":
            started.set()
            await release.wait()
        return value

    monkeypatch.setattr(FacilitiesReferenceTracking, "tracking", observed)
    server = ReadyServer(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=0,
            log_level="critical",
            timeout_graceful_shutdown=2,
            timeout_keep_alive=1,
            ssl_keyfile=str(key),
            ssl_certfile=str(cert),
        )
    )
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(10):
            await server.ready.wait()
        report = await asyncio.to_thread(
            journey,
            d,
            origin,
            binary,
            tmp_path,
            output,
            asyncio.get_running_loop(),
            mode,
            started,
            release,
            confirmed.receipt,
        )
        assert report["passed"] and d.methods == methods
    finally:
        release.set()
        server.should_exit = True
        try:
            await asyncio.wait_for(task, 8)
        finally:
            listener.close()


def reference_action_journey(d, origin, binary, tmp_path, output):
    with isolated_chromium(binary, tmp_path) as b:
        cookie(b, origin, d.c.f.actor.organization_id, d.c.f.issued.token)
        b.call("Page.navigate", dict(url=origin + PREFIX + "/facilities/entry"))
        b.wait("document.getElementById('continue') && !document.getElementById('continue').hidden")
        b.evaluate("document.getElementById('continue').click()")
        b.wait(
            "document.getElementById('status')?.textContent.startsWith('Current access refreshed')"
        )
        b.evaluate(
            "document.querySelector('[data-incident=\"" + str(d.c.incident) + "\"]').click()"
        )
        b.wait("!document.getElementById('record').hidden")
        b.evaluate("document.getElementById('load-draft').click()")
        b.wait("!document.getElementById('saved-draft').hidden")
        b.evaluate("document.getElementById('load-assignment').click()")
        b.wait("!document.getElementById('saved-assignment').hidden")
        b.evaluate("document.getElementById('load-tracking').click()")
        b.wait("!document.getElementById('reference-action-form').hidden")
        assert b.evaluate(
            "!document.getElementById('reference-only').checked && document.getElementById('submit-reference').disabled"
        )
        b.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=1440, height=1000, deviceScaleFactor=1, mobile=False),
        )
        b.evaluate(
            "document.getElementById('reference-tracking-title').scrollIntoView({block:'start'})"
        )
        b.screenshot(output / "reference-action-confirmation.png")
        b.evaluate("document.getElementById('reference-only').click()")
        assert b.evaluate("!document.getElementById('submit-reference').disabled")
        b.evaluate("document.getElementById('reference-action-form').requestSubmit()")
        b.wait(
            "document.getElementById('tracking-status').textContent.startsWith('Fictional reference receipt saved')"
        )
        assert b.evaluate(
            "document.getElementById('reference-action-form').hidden && !document.getElementById('reference-only').checked && !document.getElementById('saved-tracking').hidden"
        )
        receipt = b.evaluate("document.getElementById('tracking-receipt').textContent")
        b.screenshot(output / "reference-action-receipt.png")
        b.evaluate("document.getElementById('load-tracking').click()")
        b.wait(
            "document.getElementById('tracking-status').textContent.startsWith('Saved reference status read')"
        )
        assert b.evaluate("document.getElementById('tracking-receipt').textContent") == receipt
        assert b.evaluate("document.getElementById('reference-action-form').hidden")
        b.evaluate("document.getElementById('language').click()")
        b.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=320, height=900, deviceScaleFactor=1, mobile=True),
        )
        b.evaluate(
            "document.getElementById('reference-tracking-title').scrollIntoView({block:'start'})"
        )
        assert b.evaluate(
            "document.documentElement.dir==='rtl' && document.documentElement.scrollWidth<=innerWidth"
        )
        b.screenshot(output / "reference-action-arabic-mobile.png")
        assert not b.errors, b.errors
        report = {
            "passed": True,
            "mode": "actual browser/TLS API/PostgreSQL and numeric-loopback HTTP fictional receiver",
            "receipt_id": receipt,
            "checks": [
                "Current saved draft and assignment loaded",
                "Unchecked confirmation prevented action",
                "One explicit fictional submission saved its receipt",
                "Confirmation reset; received state hides action",
                "Read refresh retained receipt without another send",
                "Arabic RTL 320px has no horizontal overflow",
            ],
            "operational_dispatch": False,
        }
        (output / "reference-action-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        return report


async def test_facilities_reference_action_browser(delivery_case, tmp_path):
    d = delivery_case
    binary = check_environment()
    output = output_directory(tmp_path, "reference-action")
    async with running(d.app) as receiver_url:
        sender = d.client(receiver_url, real=True)

        async def observe(request):
            d.methods.append(request.method)

        sender._http.event_hooks["request"] = [observe]
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        listener.setblocking(False)
        origin = "https://127.0.0.1:" + str(listener.getsockname()[1])
        key, cert = loopback_tls(tmp_path)
        app = application(d, origin, workspace=True, receiver=sender)

        @app.get(PREFIX + "/facilities/entry")
        async def entry():
            return private(entry_page("https://mock.example.com/authorize"))

        server = ReadyServer(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=0,
                log_level="critical",
                timeout_graceful_shutdown=2,
                timeout_keep_alive=1,
                ssl_keyfile=str(key),
                ssl_certfile=str(cert),
            )
        )
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                await server.ready.wait()
            report = await asyncio.to_thread(
                reference_action_journey, d, origin, binary, tmp_path, output
            )
            assert report["passed"] and d.methods == ["GET", "POST"]
            report["receiver_methods"] = list(d.methods)
            (output / "reference-action-browser-report.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
        finally:
            server.should_exit = True
            try:
                await asyncio.wait_for(task, 8)
            finally:
                listener.close()
                await sender.aclose()
