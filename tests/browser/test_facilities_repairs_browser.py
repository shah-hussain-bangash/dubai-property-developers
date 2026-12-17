"""Two real member sessions through fictional technician/supervisor forms in Chromium."""

import asyncio
import json
import os
import socket

import pytest
import uvicorn

from apps.api.app.facilities_entry import entry_page
from apps.api.app.membership_http import private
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
from tests.integration.test_facilities_repairs import repair_case as repair_case
from tests.integration.test_facilities_work_orders import draft_case as draft_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_RECIPIENT_DB_BROWSER_TESTS") != "1",
        reason="Disposable browser/database opt-in required",
    ),
]


def journey(c, origin, binary, tmp_path, output):
    with isolated_chromium(binary, tmp_path) as b:

        def read():
            b.evaluate(
                "document.getElementById('repair-status').textContent='';document.getElementById('repair-load-form').requestSubmit()"
            )
            b.wait(
                "document.getElementById('repair-status').textContent.startsWith('Saved repair read')"
            )

        def refresh(token):
            cookie(b, origin, c.worker.organization_id, token)
            b.evaluate("document.getElementById('repair-refresh').click()")
            b.wait(
                "document.getElementById('repair-session').textContent.startsWith('Current member') && !document.getElementById('repair-load').disabled"
            )
            if token == c.d.c.f.issued.token:
                b.wait(
                    "document.querySelectorAll('#review-queue-list button').length===1 && !document.getElementById('review-queue-load').disabled"
                )
                b.evaluate(
                    "document.getElementById('review-queue-title').scrollIntoView({block:'start'})"
                )
                b.screenshot(output / "repair-review-list-desktop.png")
                b.evaluate("document.getElementById('repair-language').click()")
                b.call(
                    "Emulation.setDeviceMetricsOverride",
                    dict(width=320, height=900, deviceScaleFactor=1, mobile=True),
                )
                b.evaluate(
                    "document.getElementById('review-queue-title').scrollIntoView({block:'start'})"
                )
                assert b.evaluate(
                    "document.documentElement.dir==='rtl' && document.documentElement.scrollWidth<=innerWidth"
                )
                b.screenshot(output / "repair-review-list-arabic-mobile.png")
                b.evaluate("document.getElementById('repair-language').click()")
                b.call(
                    "Emulation.setDeviceMetricsOverride",
                    dict(width=1440, height=1100, deviceScaleFactor=1, mobile=False),
                )
                b.evaluate("document.querySelector('#review-queue-list button').click()")
                b.wait(
                    "document.getElementById('repair-status').textContent.startsWith('Saved repair read')"
                )
                assert b.evaluate("document.activeElement.id==='repair-record-title'")
            else:
                read()

        def save(review=False, lose_ack=False):
            name = "review" if review else "submit"
            if lose_ack:
                b.evaluate(
                    "window.repairNativeFetch=window.fetch;window.loseRepairAck=true;window.fetch=async(...args)=>{const r=await repairNativeFetch(...args);if(window.loseRepairAck&&String(args[0]).endsWith('/repair-submissions')){window.loseRepairAck=false;return new Response('{}',{status:503,headers:{'Content-Type':'application/json'}});}return r;}"
                )
            b.evaluate(
                "document.getElementById('repair-"
                + name
                + "-confirm').click();document.getElementById('repair-"
                + name
                + "-form').requestSubmit()"
            )
            b.wait(
                "document.getElementById('repair-status').textContent.startsWith("
                + json.dumps("Save outcome is unconfirmed" if lose_ack else "Record saved")
                + ")"
            )
            assert b.evaluate(
                "!document.getElementById('repair-submit-confirm').checked && !document.getElementById('repair-review-confirm').checked"
            )
            if lose_ack:
                assert b.evaluate(
                    "document.getElementById('repair-record').hidden && document.getElementById('repair-submit').disabled"
                )
                b.evaluate("window.fetch=window.repairNativeFetch")
            read()

        cookie(b, origin, c.worker.organization_id, c.d.c.a.d.p.token.token)
        b.call("Page.navigate", dict(url=origin + PREFIX + "/facilities/entry"))
        b.wait("document.getElementById('continue') && !document.getElementById('continue').hidden")
        b.evaluate("document.getElementById('continue').click()")
        b.wait("Boolean(document.getElementById('repair-workspace'))")
        b.evaluate("document.getElementById('repair-workspace').click()")
        b.wait(
            "document.getElementById('repair-session')?.textContent.startsWith('Current member')"
        )
        b.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=1440, height=1100, deviceScaleFactor=1, mobile=False),
        )
        b.wait(
            "document.querySelectorAll('#assigned-list button').length===1 && !document.getElementById('assigned-load').disabled"
        )
        b.evaluate("document.getElementById('assigned-title').scrollIntoView({block:'start'})")
        b.screenshot(output / "repair-assigned-desktop.png")
        b.evaluate("document.querySelector('#assigned-list button').click()")
        b.wait(
            "document.getElementById('repair-status').textContent.startsWith('Saved repair read')"
        )
        assert b.evaluate("document.getElementById('repair-incident').value") == str(c.incident)
        assert b.evaluate(
            "!document.getElementById('repair-submit-section').hidden && document.getElementById('repair-review-section').hidden && document.getElementById('repair-submit').disabled"
        )
        b.evaluate(
            "document.getElementById('repair-note-input').value="
            + json.dumps(c.command.notes)
            + ";document.getElementById('repair-evidence-input').value="
            + json.dumps(c.command.evidence_note)
        )
        b.evaluate("document.getElementById('repair-note-input').focus()")
        b.call(
            "Input.dispatchKeyEvent",
            dict(type="keyDown", key="Tab", code="Tab", windowsVirtualKeyCode=9),
        )
        b.call(
            "Input.dispatchKeyEvent",
            dict(type="keyUp", key="Tab", code="Tab", windowsVirtualKeyCode=9),
        )
        assert b.evaluate("document.activeElement.id==='repair-evidence-input'")
        b.evaluate("document.getElementById('repair-submit-title').scrollIntoView({block:'start'})")
        b.screenshot(output / "repair-technician-desktop.png")
        save(lose_ack=True)
        assert b.evaluate(
            "document.getElementById('repair-state').textContent.startsWith('Submitted') && document.getElementById('repair-submit-section').hidden"
        )
        assert b.evaluate("document.getElementById('repair-notes').textContent") == c.command.notes
        assert b.evaluate("document.getElementById('repair-notes').children.length===0")
        refresh(c.d.c.f.issued.token)
        b.evaluate(
            "window.reviewNativeFetch=window.fetch;window.fetch=async(...args)=>{const r=await reviewNativeFetch(...args);if(String(args[0]).includes('/repairs/pending-reviews?')){const data=await r.json();data.actor_id='11111111-1111-1111-1111-111111111111';return new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}});}return r;};document.getElementById('review-queue-load').click()"
        )
        b.wait(
            "document.getElementById('repair-session').textContent.startsWith('Access is unavailable')"
        )
        assert b.evaluate(
            "document.querySelectorAll('#review-queue-list button').length===0 && document.querySelectorAll('#assigned-list button').length===0 && document.getElementById('repair-notes').textContent===''"
        )
        b.evaluate("window.fetch=window.reviewNativeFetch")
        refresh(c.d.c.f.issued.token)
        assert b.evaluate(
            "!document.getElementById('repair-review-section').hidden && document.getElementById('repair-submit-section').hidden && document.getElementById('repair-review').disabled"
        )
        b.evaluate(
            "document.getElementById('repair-choice').value='rejected';document.getElementById('repair-reason-input').value='Fictional missing detail · تفاصيل ناقصة'"
        )
        b.evaluate("document.getElementById('repair-review-title').scrollIntoView({block:'start'})")
        b.screenshot(output / "repair-supervisor-desktop.png")
        save(True)
        assert b.evaluate(
            "document.getElementById('repair-state').textContent.startsWith('Rejected')"
        )
        refresh(c.d.c.a.d.p.token.token)
        assert b.evaluate("!document.getElementById('repair-submit-section').hidden")
        b.evaluate(
            "document.getElementById('repair-note-input').value='Fictional updated repair';document.getElementById('repair-evidence-input').value='Synthetic extra observation'"
        )
        save()
        refresh(c.d.c.f.issued.token)
        b.evaluate(
            "document.getElementById('repair-choice').value='verified';document.getElementById('repair-reason-input').value='Fictional supervisor review only'"
        )
        save(True)
        assert b.evaluate(
            "document.getElementById('repair-state').textContent.includes('incident remains open') && document.getElementById('repair-review-section').hidden"
        )
        # Adversarial response fixture: reject a response from another signed-in actor.
        b.evaluate(
            "window.repairNativeFetch=window.fetch;window.fetch=async(...args)=>{const r=await repairNativeFetch(...args);if(String(args[0]).endsWith('/repair-view')){const data=await r.json();data.actor_id='11111111-1111-1111-1111-111111111111';return new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}});}return r;};document.getElementById('repair-load-form').requestSubmit()"
        )
        b.wait(
            "document.getElementById('repair-status').textContent.startsWith('Repair is unavailable')"
        )
        assert b.evaluate(
            "document.getElementById('repair-record').hidden && document.getElementById('repair-notes').textContent===''"
        )
        b.evaluate("window.fetch=window.repairNativeFetch")
        read()
        refresh(c.d.c.a.d.p.token.token)
        b.wait("document.querySelectorAll('#assigned-list button').length===1")
        b.evaluate(
            "window.repairNativeFetch=window.fetch;window.fetch=async(...args)=>{const r=await repairNativeFetch(...args);if(String(args[0]).includes('/repairs/assigned?')){const data=await r.json();data.actor_id='11111111-1111-1111-1111-111111111111';return new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}});}return r;};document.getElementById('assigned-load').click()"
        )
        b.wait(
            "document.getElementById('repair-session').textContent.startsWith('Access is unavailable')"
        )
        assert b.evaluate("document.querySelectorAll('#assigned-list button').length===0")
        assert b.evaluate(
            "document.getElementById('repair-record').hidden && document.getElementById('repair-notes').textContent===''"
        )
        b.evaluate(
            "window.fetch=window.repairNativeFetch;document.getElementById('repair-refresh').click()"
        )
        b.wait(
            "document.querySelectorAll('#assigned-list button').length===1 && !document.getElementById('assigned-load').disabled"
        )
        read()
        b.evaluate("document.getElementById('repair-language').click()")
        b.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=320, height=900, deviceScaleFactor=1, mobile=True),
        )
        b.evaluate("document.getElementById('repair-record-title').scrollIntoView({block:'start'})")
        assert b.evaluate(
            "document.documentElement.dir==='rtl' && document.documentElement.scrollWidth<=innerWidth"
        )
        b.screenshot(output / "repair-verified-arabic-mobile.png")
        b.evaluate("document.getElementById('assigned-title').scrollIntoView({block:'start'})")
        b.screenshot(output / "repair-assigned-arabic-mobile.png")
        assert not b.errors, b.errors
        report = {
            "passed": True,
            "mode": "real Chromium/TLS API/PostgreSQL; seeded fictional receiver receipt",
            "incident_id": str(c.incident),
            "work_order_id": str(c.command.work_order_id),
            "receipt_id": str(c.command.receipt_id),
            "checks": [
                "Worker-only form and unchecked confirmation",
                "Assigned repair discovery opens the authorized report",
                "Supervisor list opens the current submission and focuses its heading",
                "Wrong-actor supervisor list clears both lists and private record",
                "Wrong-actor assigned-list response clears cached entries",
                "Native keyboard field order",
                "Private notes rendered as text",
                "Supervisor rejection and worker resubmission",
                "Separate supervisor verification",
                "Wrong-actor response rejected and private screen cleared",
                "Arabic RTL 320px without horizontal overflow",
            ],
            "incident_closed": False,
            "operational_dispatch": False,
        }
        (output / "repair-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        return report


async def test_facilities_repairs_browser(repair_case, tmp_path):
    c = repair_case
    binary = check_environment()
    output = output_directory(tmp_path, "repairs")
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    listener.setblocking(False)
    origin = "https://127.0.0.1:" + str(listener.getsockname()[1])
    key, cert = loopback_tls(tmp_path)
    app = application(c.d, origin, workspace=True, repairs=True)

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
        report = await asyncio.to_thread(journey, c, origin, binary, tmp_path, output)
        assert report["passed"] and c.d.methods == ["GET", "POST"]
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(task, 8)
        finally:
            listener.close()
