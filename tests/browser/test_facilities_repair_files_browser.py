"""Private text attachment controls in actual local Chromium/member sessions."""

import asyncio
import json
import os
import socket

import pytest
import sqlalchemy as sa
import uvicorn

from database.models.facilities_repair_evidence import FacilitiesRepairEvidence
from tests.browser.browser_runtime import isolated_chromium, loopback_tls
from tests.browser.test_facilities_browser import cookie
from tests.browser.test_recipient_durable_access import output_directory
from tests.browser.test_recipient_durable_browser import ReadyServer, check_environment
from tests.integration.test_facilities_http import PREFIX
from tests.integration.test_facilities_reference_tracking import application
from tests.integration.test_facilities_repair_evidence import (
    assignment_case as assignment_case,
)
from tests.integration.test_facilities_repair_evidence import (
    delivery_case as delivery_case,
)
from tests.integration.test_facilities_repair_evidence import (
    draft_case as draft_case,
)
from tests.integration.test_facilities_repair_evidence import (
    evidence_case as evidence_case,
)
from tests.integration.test_facilities_repair_evidence import (
    facilities_case as facilities_case,
)
from tests.integration.test_facilities_repair_evidence import (
    http_case as http_case,
)
from tests.integration.test_facilities_repair_evidence import (
    intent_case as intent_case,
)
from tests.integration.test_facilities_repair_evidence import (
    provision_case as provision_case,
)
from tests.integration.test_facilities_repair_evidence import (
    repair_case as repair_case,
)
from tests.integration.test_facilities_repair_evidence import (
    session_case as session_case,
)
from tests.integration.test_facilities_repair_evidence import (
    setup_case as setup_case,
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_RECIPIENT_DB_BROWSER_TESTS") != "1",
        reason="Disposable browser/database opt-in required",
    ),
]


def file_journey(e, origin, binary, tmp_path, output):
    expected = "Fictional repair only - ملاحظة\n<script>window.evidenceXss=true</script>"
    valid = tmp_path / "fictional-repair.txt"
    invalid = tmp_path / "too-large.txt"
    valid.write_bytes(expected.encode())
    invalid.write_bytes(b"x" * 4097)
    with isolated_chromium(binary, tmp_path) as b:
        b.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=1440, height=1100, deviceScaleFactor=1, mobile=False),
        )
        b.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {
                "source": "window.fileErrors=[];addEventListener('error',e=>fileErrors.push(e.message));addEventListener('unhandledrejection',e=>fileErrors.push(String(e.reason)));"
            },
        )
        cookie(b, origin, e.c.worker.organization_id, e.c.d.c.a.d.p.token.token)
        b.call("Page.navigate", dict(url=origin + PREFIX + "/facilities/workspace"))
        b.wait("Boolean(document.getElementById('repair-workspace'))")
        b.evaluate("document.getElementById('repair-workspace').click()")

        def ready():
            b.wait(
                "document.getElementById('repair-session')?.textContent.startsWith('Current member') && !document.getElementById('repair-load').disabled && !document.getElementById('review-queue-load').disabled"
            )

        def open_record():
            b.evaluate(
                "document.getElementById('repair-incident').value="
                + json.dumps(str(e.c.incident))
                + ";document.getElementById('repair-load-form').requestSubmit()"
            )
            b.wait(
                "document.getElementById('repair-status').textContent.startsWith('Saved repair read')"
            )

        def listing():
            b.evaluate("document.getElementById('repair-files-load').click()")
            b.wait(
                "/^(Private list read|No private text files)/.test(document.getElementById('repair-file-status').textContent)"
            )

        def choose(path):
            node = b.call("DOM.getDocument")["root"]["nodeId"]
            node = b.call("DOM.querySelector", dict(nodeId=node, selector="#repair-file-input"))[
                "nodeId"
            ]
            b.call("DOM.setFileInputFiles", dict(nodeId=node, files=[str(path)]))

        def submit():
            b.evaluate(
                "document.getElementById('repair-file-confirm').click();document.getElementById('repair-file-form').requestSubmit()"
            )

        def read_text():
            b.evaluate("document.querySelector('#repair-file-list button').click()")
            b.wait(
                "document.getElementById('repair-file-status').textContent.startsWith('Private text read')"
            )
            assert b.evaluate("document.getElementById('repair-file-text').textContent") == expected
            assert b.evaluate(
                "document.getElementById('repair-file-text').children.length===0 && window.evidenceXss===undefined && document.activeElement.id==='repair-file-text'"
            )

        try:
            ready()
        except AssertionError as error:
            state = b.evaluate(
                "({errors:window.fileErrors,session:document.getElementById('repair-session')?.textContent,body:document.body.innerText.slice(0,500)})"
            )
            raise AssertionError(json.dumps(state)) from error
        open_record()
        assert b.evaluate(
            "!document.getElementById('repair-files').hidden && document.getElementById('repair-file-fields').disabled && !document.getElementById('repair-file-confirm').checked"
        )
        listing()
        b.evaluate(
            "window.filePosts=0;window.fileNativeFetch=fetch;window.loseFileAck=false;window.fetch=async(...a)=>{const r=await fileNativeFetch(...a);if(String(a[0]).endsWith('/files')&&a[1]?.method==='POST'){filePosts++;if(loseFileAck){loseFileAck=false;return new Response('{}',{status:503,headers:{'Content-Type':'application/json'}});}}return r;}"
        )
        choose(invalid)
        submit()
        b.wait(
            "document.getElementById('repair-file-status').textContent.startsWith('Choose a valid')"
        )
        assert b.evaluate(
            "filePosts===0 && !document.getElementById('repair-file-confirm').checked"
        )
        listing()
        choose(valid)
        b.evaluate("window.loseFileAck=true")
        submit()
        b.wait(
            "document.getElementById('repair-file-status').textContent.startsWith('Upload outcome is unconfirmed')"
        )
        assert b.evaluate(
            "filePosts===1 && document.getElementById('repair-file-input').disabled && !document.getElementById('repair-file-confirm').checked"
        )
        listing()
        assert b.evaluate(
            "document.querySelectorAll('#repair-file-list button').length===1 && filePosts===1"
        )
        submit()
        b.wait(
            "document.getElementById('repair-file-status').textContent.startsWith('Private file saved')"
        )
        assert b.evaluate(
            "filePosts===2 && !document.getElementById('repair-file-confirm').checked"
        )
        listing()
        read_text()
        b.evaluate("document.getElementById('repair-files').scrollIntoView({block:'start'})")
        b.screenshot(output / "repair-files-worker-desktop.png")
        # Explicit wrong-actor response control, with a real underlying private GET.
        b.evaluate(
            "window.fetch=async(...a)=>{const r=await fileNativeFetch(...a);if(String(a[0]).endsWith('/files')){const d=await r.json();d.actor_id='11111111-1111-4111-8111-111111111111';return new Response(JSON.stringify(d),{status:200,headers:{'Content-Type':'application/json'}});}return r;}"
        )
        b.evaluate("document.getElementById('repair-files-load').click()")
        b.wait(
            "document.getElementById('repair-session').textContent.startsWith('Access is unavailable')"
        )
        assert b.evaluate(
            "document.getElementById('repair-files').hidden && document.getElementById('repair-file-text').textContent==='' && document.getElementById('repair-notes').textContent==='' && document.getElementById('repair-file-input').files.length===0"
        )
        b.evaluate("window.fetch=window.fileNativeFetch")
        cookie(b, origin, e.c.reviewer.organization_id, e.c.d.c.f.issued.token)
        b.evaluate("document.getElementById('repair-refresh').click()")
        try:
            ready()
        except AssertionError as error:
            state = b.evaluate(
                "({errors:window.fileErrors,session:document.getElementById('repair-session')?.textContent,body:document.body.innerText.slice(0,500)})"
            )
            raise AssertionError(json.dumps(state)) from error
        open_record()
        assert b.evaluate(
            "document.getElementById('repair-file-form').hidden && document.getElementById('repair-review-section').hidden"
        )
        listing()
        read_text()
        b.evaluate("document.getElementById('repair-files').scrollIntoView({block:'start'})")
        b.screenshot(output / "repair-files-supervisor-desktop.png")
        b.evaluate("document.getElementById('repair-language').click()")
        b.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=320, height=1100, deviceScaleFactor=1, mobile=True),
        )
        b.evaluate("document.getElementById('repair-files').scrollIntoView({block:'start'})")
        assert b.evaluate(
            "document.documentElement.dir==='rtl' && document.documentElement.scrollWidth<=innerWidth"
        )
        b.screenshot(output / "repair-files-arabic-mobile.png")
        b.evaluate(
            "document.getElementById('repair-language').click();window.fetch=async(...a)=>String(a[0]).includes('/files/')?new Response('{}',{status:403,headers:{'Content-Type':'application/json'}}):fileNativeFetch(...a)"
        )
        b.evaluate("document.querySelector('#repair-file-list button').click()")
        b.wait(
            "document.getElementById('repair-session').textContent.startsWith('Access is unavailable')"
        )
        assert b.evaluate(
            "document.getElementById('repair-file-text').textContent==='' && document.getElementById('repair-file-list').children.length===0 && document.getElementById('repair-files').hidden"
        )
        report = {
            "passed": True,
            "local_only": True,
            "checks": [
                "Separate opt-in panel and unchecked confirmation",
                "Client 4097-byte rejection without POST",
                "Committed upload acknowledgement loss and exact replay",
                "One saved file, bilingual text and script-shaped content shown as literal text",
                "Focused private text viewer",
                "Wrong-actor response clears private content",
                "Supervisor private read without upload/verdict",
                "Arabic RTL 320px without horizontal overflow",
                "Simulated forbidden file read clears private screen",
            ],
            "submission_id": str(e.saved.id),
            "incident_closed": False,
            "operational_dispatch": False,
        }
        (output / "repair-files-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        return report


async def test_facilities_repair_files_browser(evidence_case, tmp_path):
    e = evidence_case
    binary = check_environment()
    output = output_directory(tmp_path, "repair-files")
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    listener.setblocking(False)
    origin = "https://127.0.0.1:" + str(listener.getsockname()[1])
    key, cert = loopback_tls(tmp_path)
    app = application(e.c.d, origin, workspace=True, repairs=True, evidence=True)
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
        report = await asyncio.to_thread(file_journey, e, origin, binary, tmp_path, output)
        assert report["passed"] and e.c.d.methods == ["GET", "POST"]
        async with e.c.d.c.f.c.factory() as session:
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(FacilitiesRepairEvidence)
                    .where(FacilitiesRepairEvidence.submission_id == e.saved.id)
                )
                == 1
            )
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(task, 8)
        finally:
            listener.close()
