"""Connected Chromium screen through real PostgreSQL and synthetic durable member sessions."""

import asyncio
import json
import os
import secrets
import socket
from uuid import UUID

import pytest
import sqlalchemy as sa
import uvicorn
from fastapi import FastAPI

from apps.api.app.dependencies.membership_browser import create_mock_membership_transport
from apps.api.app.facilities_entry import entry_page
from apps.api.app.facilities_http import create_mock_facilities_routes
from apps.api.app.membership_http import private
from database.models.facilities import FacilitiesIncident, FacilitiesIncidentRevision
from database.models.governance import AuditLog
from database.repositories.facilities_intake import FacilitiesIntake
from schemas.facilities.models import WaterLeakReport
from schemas.facilities.provisioning import ChangeGrant
from tests.browser.browser_runtime import isolated_chromium, loopback_tls
from tests.browser.test_recipient_durable_access import output_directory
from tests.browser.test_recipient_durable_browser import ReadyServer, check_environment
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import command
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_RECIPIENT_DB_BROWSER_TESTS") != "1",
        reason="Explicit disposable PostgreSQL browser opt-in required",
    ),
]
ROOT = "/api/v1/membership-auth"
PAGE = ROOT + "/facilities/workspace"


def field(browser, id_, value):
    browser.evaluate(
        "(()=>{const node=document.getElementById("
        + json.dumps(id_)
        + ");node.value="
        + json.dumps(value)
        + ";node.dispatchEvent(new Event('input',{bubbles:true}));})()"
    )


def cookie(browser, origin, org, token):
    assert browser.call(
        "Network.setCookie",
        dict(
            name="__Host-dpd_member_" + org.hex,
            value=token,
            url=origin + "/",
            secure=True,
            httpOnly=True,
            sameSite="Lax",
            path="/",
        ),
    )["success"]


def open_workspace(browser, origin):
    browser.evaluate("document.documentElement.dataset.leaving='1'")
    browser.call("Page.navigate", dict(url=origin + PAGE))
    try:
        browser.wait(
            "document.documentElement.dataset.leaving!=='1' && document.getElementById('status')?.textContent.startsWith('Current access refreshed')"
        )
    except AssertionError:
        state = browser.evaluate(
            "({status:document.getElementById('status')?.textContent,scripts:document.scripts.length,title:document.title,body:document.body?.innerText,me:location.pathname})"
        )
        raise AssertionError(
            "Workspace did not become ready: "
            + json.dumps(state)
            + "; errors="
            + str(browser.errors)
        ) from None


def journey(p, origin, binary, tmp_path, output, loop, scenario, calls):
    def execute(operation):
        return asyncio.run_coroutine_threadsafe(operation, loop).result(timeout=15)

    report = {"passed": False, "scenario": scenario, "checks": []}
    with isolated_chromium(binary, tmp_path) as browser:
        cookie(browser, origin, p.f.actor.organization_id, p.token.token)
        browser.call("Page.navigate", dict(url=origin + ROOT + "/facilities/entry"))
        browser.wait(
            "document.getElementById('continue') && !document.getElementById('continue').hidden"
        )
        browser.screenshot(output / "member-entry.png")
        browser.evaluate(
            "document.documentElement.dataset.leaving='1';document.getElementById('continue').click()"
        )
        browser.wait(
            "document.documentElement.dataset.leaving!=='1' && document.getElementById('status')?.textContent.startsWith('Current access refreshed')"
        )
        report["checks"].append(
            "Existing durable member session checked on the entry screen; explicit same-site continuation opened saved reports"
        )
        browser.wait("!document.getElementById('report-fields').disabled")
        field(browser, "location", str(p.f.unit))
        field(browser, "description", "Fictional pipe leak · تسرب مياه")
        browser.evaluate("document.getElementById('report-form').requestSubmit()")
        browser.wait(
            "document.getElementById('status').textContent.includes('could not be confirmed')"
        )
        assert len(calls) == 1
        assert browser.evaluate(
            "document.getElementById('receipt').hidden && document.getElementById('report-fields').disabled && !document.getElementById('retry-report').hidden"
        )
        browser.evaluate("document.getElementById('retry-report').click()")
        browser.wait(
            "!document.getElementById('receipt').hidden && document.getElementById('queue').children.length===1"
        )
        assert len(calls) == 2 and calls[0] == calls[1]
        id_ = UUID(browser.evaluate("document.getElementById('receipt-id').textContent"))
        report["checks"].append(
            "Lost acknowledgement after commit: no automatic retry; explicit same-request retry returned one durable report"
        )
        browser.evaluate("document.documentElement.dataset.leaving='1'")
        browser.call("Page.reload")
        browser.wait(
            "document.documentElement.dataset.leaving!=='1' && document.getElementById('queue')?.children.length===1"
        )
        browser.evaluate("document.querySelector('#queue button').click()")
        browser.wait(
            "document.getElementById('record-version').textContent==='1' && !document.getElementById('record').hidden"
        )
        assert (
            browser.evaluate("document.getElementById('saved-description').textContent")
            == "Fictional pipe leak · تسرب مياه"
        )
        report["checks"].append(
            "Browser reload discovered the same saved report and retained its source reporter"
        )
        cookie(browser, origin, p.f.actor.organization_id, p.f.issued.token)
        open_workspace(browser, origin)
        browser.wait("document.getElementById('queue').children.length===1")
        browser.evaluate("document.querySelector('#queue button').click()")
        browser.wait("!document.getElementById('detail-form').hidden")
        field(browser, "question", "Which fictional fixture? أي أنبوب؟")
        browser.evaluate("document.getElementById('detail-form').requestSubmit()")
        browser.wait("document.getElementById('record-version').textContent==='2'")
        browser.evaluate("document.getElementById('load-history').click()")
        browser.wait("document.getElementById('history').children.length===2")
        assert browser.evaluate(
            "document.querySelector('#history li').dataset.version==='2' && document.getElementById('history').textContent.includes('Which fictional fixture?')"
        )
        cookie(browser, origin, p.f.actor.organization_id, p.token.token)
        open_workspace(browser, origin)
        browser.wait("document.getElementById('queue').children.length===1")
        browser.evaluate("document.querySelector('#queue button').click()")
        browser.wait(
            "document.getElementById('record-version').textContent==='2' && !document.getElementById('edit-form').hidden"
        )
        assert (
            browser.evaluate("document.getElementById('saved-question').textContent")
            == "Which fictional fixture? أي أنبوب؟"
        )
        field(browser, "edit-description", "Fictional unit 101 pipe · <img src=x> · أنبوب الوحدة")
        browser.evaluate("document.getElementById('edit-form').requestSubmit()")
        browser.wait(
            "document.getElementById('record-version').textContent==='3' && document.getElementById('record-status').textContent.includes('new version is saved')"
        )
        assert browser.evaluate(
            "document.querySelector('#saved-description img')===null && document.getElementById('saved-question').hidden"
        )
        report["checks"].append(
            "Distinct reviewer requested missing details; original reporter saved version 3; supplied markup remained literal text"
        )
        browser.evaluate("document.getElementById('load-history').click()")
        browser.wait("document.getElementById('history').children.length===3")
        assert browser.evaluate(
            "Array.from(document.querySelectorAll('#history li')).map(node=>node.dataset.version).join(',')==='3,2,1' && document.querySelector('#history img')===null && document.getElementById('more-history').hidden"
        )
        assert str(p.reporter.user_id) in browser.evaluate(
            "document.getElementById('history').textContent"
        )
        assert str(p.f.actor.user_id) in browser.evaluate(
            "document.getElementById('history').textContent"
        )
        browser.evaluate("document.getElementById('history-title').scrollIntoView()")
        browser.screenshot(output / "connected-history-desktop.png")
        browser.evaluate("window.scrollTo(0,0)")
        report["checks"].append(
            "Reviewer and reporter read saved history; versions 3,2,1 preserve both actor references and literal text without a write"
        )
        assert browser.evaluate("document.getElementById('assessment-form').hidden")
        cookie(browser, origin, p.f.actor.organization_id, p.f.issued.token)
        open_workspace(browser, origin)
        browser.wait("document.getElementById('queue').children.length===1")
        browser.evaluate("document.querySelector('#queue button').click()")
        browser.wait("!document.getElementById('assessment-form').hidden")
        field(browser, "findings", "Fictional manual findings · <img src=x> · مراجعة")
        field(browser, "proposed-action", "Inspect the fictional pipe; approval still required")
        if scenario == "saved-journey":
            browser.evaluate(
                "window.assessmentFetch=window.fetch;window.fetch=async(url,options)=>{const response=await window.assessmentFetch(url,options);if(String(url).endsWith('/assessment')&&options?.method==='POST')throw Error('Synthetic lost assessment response');return response;}"
            )
        browser.evaluate(
            "document.getElementById('assessed-urgency').value='urgent';document.getElementById('assessment-form').requestSubmit()"
        )
        if scenario == "saved-journey":
            browser.wait(
                "document.getElementById('assessment-status').textContent.includes('save is unconfirmed')"
            )
            assert browser.evaluate(
                "document.getElementById('findings').value.includes('Fictional manual findings') && document.getElementById('assessment-fields').disabled && document.getElementById('saved-assessment').hidden"
            )
            browser.evaluate(
                "window.fetch=window.assessmentFetch;window.confirm=()=>true;document.getElementById('record-status').textContent='Waiting for this fixture reload';document.getElementById('reload-record').click()"
            )
            browser.wait(
                "document.getElementById('record-status').textContent.startsWith('Saved version loaded')"
            )
            browser.evaluate("document.getElementById('load-assessment').click()")
            report["checks"].append(
                "Lost assessment response retained and disabled the draft; explicit reload/read found the single saved assessment without another submission"
            )
        browser.wait("!document.getElementById('saved-assessment').hidden")
        assert browser.evaluate(
            "document.getElementById('record-version').textContent==='3' && document.getElementById('assessment-fields').disabled && document.querySelector('#saved-assessment img')===null && document.getElementById('assessment-urgency').textContent.includes('no alert sent')"
        )
        browser.evaluate("document.getElementById('assessment-title').scrollIntoView()")
        browser.screenshot(output / "connected-assessment-desktop.png")
        browser.evaluate("document.getElementById('load-decision').click()")
        browser.wait("!document.getElementById('decision-form').hidden")
        outcome = "approved" if scenario == "saved-journey" else "rejected"
        field(browser, "decision-note", "Fictional reviewed decision · <img src=x> · قرار")
        if scenario == "saved-journey":
            browser.evaluate(
                "window.decisionFetch=window.fetch;window.fetch=async(url,options)=>{const response=await window.decisionFetch(url,options);if(String(url).endsWith('/decision')&&options?.method==='POST')throw Error('Synthetic lost decision response');return response;}"
            )
        browser.evaluate(
            "document.getElementById('decision-choice').value="
            + json.dumps(outcome)
            + ";document.getElementById('decision-form').requestSubmit()"
        )
        if scenario == "saved-journey":
            browser.wait(
                "document.getElementById('decision-status').textContent.startsWith('Decision save is unconfirmed')"
            )
            assert browser.evaluate(
                "document.getElementById('decision-note').value.includes('Fictional reviewed decision') && document.getElementById('decision-fields').disabled"
            )
            browser.evaluate(
                "window.fetch=window.decisionFetch;window.confirm=()=>true;document.getElementById('record-status').textContent='Waiting for decision fixture reload';document.getElementById('reload-record').click()"
            )
            browser.wait(
                "document.getElementById('record-status').textContent.startsWith('Saved version loaded')"
            )
            browser.evaluate("document.getElementById('load-decision').click()")
        browser.wait("!document.getElementById('saved-decision').hidden")
        if outcome == "rejected":
            assert browser.evaluate(
                "!document.getElementById('decision-expiry').textContent.includes('approval expiry')"
            )
        assert browser.evaluate(
            "document.getElementById('decision-form').hidden && document.getElementById('record-version').textContent==='3' && document.querySelector('#saved-decision img')===null && document.getElementById('decision-status').textContent.includes('No dispatch is authorized')"
        )
        browser.evaluate("document.getElementById('decision-title').scrollIntoView()")
        browser.screenshot(output / "connected-decision-desktop.png")
        if outcome == "approved":
            browser.evaluate(
                "document.getElementById('load-draft').click();document.getElementById('load-workers').click()"
            )
            browser.wait(
                "document.getElementById('draft-assignee').options.length===2 && !document.getElementById('draft-form').hidden"
            )
            browser.evaluate(
                "document.getElementById('draft-assignee').value="
                + json.dumps(str(p.user))
                + ";document.getElementById('draft-assignee').dispatchEvent(new Event('input',{bubbles:true}));"
            )
            browser.evaluate(
                "window.draftFetch=window.fetch;window.fetch=async(url,options)=>{const response=await window.draftFetch(url,options);if(String(url).endsWith('/work-order')&&options?.method==='POST')throw Error('Synthetic lost draft response');return response;};document.getElementById('draft-form').requestSubmit()"
            )
            browser.wait(
                "document.getElementById('draft-status').textContent.startsWith('Draft save is unconfirmed')"
            )
            assert browser.evaluate(
                "document.getElementById('draft-fields').disabled && !document.getElementById('saved-draft').hidden===false"
            )
            browser.evaluate(
                "window.fetch=window.draftFetch;window.confirm=()=>true;document.getElementById('record-status').textContent='Waiting for draft fixture reload';document.getElementById('reload-record').click()"
            )
            browser.wait(
                "document.getElementById('record-status').textContent.startsWith('Saved version loaded')"
            )
            browser.evaluate("document.getElementById('load-draft').click()")
            browser.wait("!document.getElementById('saved-draft').hidden")
            assert browser.evaluate(
                "document.getElementById('draft-form').hidden && document.getElementById('draft-status').textContent.includes('Nothing was dispatched')"
            )
            browser.evaluate("document.getElementById('draft-title').scrollIntoView()")
            browser.screenshot(output / "connected-work-draft-desktop.png")
            browser.evaluate("document.getElementById('load-assignment').click()")
            browser.wait("!document.getElementById('assignment-form').hidden")
            field(
                browser,
                "assignment-note",
                "Fictional assignment review · <img src=x> · مراجعة التكليف",
            )
            browser.evaluate("document.getElementById('assignment-form').requestSubmit()")
            browser.wait(
                "document.getElementById('assignment-status').textContent.startsWith('Approval needs both explicit fictional checks')"
            )
            assert browser.evaluate(
                "!document.getElementById('assignment-fields').disabled && document.getElementById('saved-assignment').hidden"
            )
            browser.evaluate(
                "for(const id of ['assignment-availability','assignment-skills']){document.getElementById(id).checked=true;document.getElementById(id).dispatchEvent(new Event('input',{bubbles:true}));}window.assignmentFetch=window.fetch;window.fetch=async(url,options)=>{const response=await window.assignmentFetch(url,options);if(String(url).endsWith('/assignment-review')&&options?.method==='POST')throw Error('Synthetic lost assignment response');return response;};document.getElementById('assignment-form').requestSubmit()"
            )
            browser.wait(
                "document.getElementById('assignment-status').textContent.startsWith('Assignment review save is unconfirmed')"
            )
            assert browser.evaluate(
                "document.getElementById('assignment-fields').disabled && document.getElementById('assignment-note').value.includes('Fictional assignment review')"
            )
            browser.evaluate(
                "window.fetch=window.assignmentFetch;window.confirm=()=>true;document.getElementById('record-status').textContent='Waiting for assignment fixture reload';document.getElementById('reload-record').click()"
            )
            browser.wait(
                "document.getElementById('record-status').textContent.startsWith('Saved version loaded')"
            )
            browser.evaluate("document.getElementById('load-draft').click()")
            browser.wait("!document.getElementById('saved-draft').hidden")
            browser.evaluate("document.getElementById('load-assignment').click()")
            browser.wait("!document.getElementById('saved-assignment').hidden")
            assert browser.evaluate(
                "document.getElementById('assignment-outcome').textContent==='Local assignment review approved' && document.getElementById('assignment-form').hidden && document.querySelector('#saved-assignment img')===null && document.getElementById('assignment-status').textContent.includes('Nothing was dispatched')"
            )
            browser.evaluate("document.getElementById('assignment-title').scrollIntoView()")
            browser.screenshot(output / "connected-assignment-desktop.png")
        cookie(browser, origin, p.f.actor.organization_id, p.token.token)
        open_workspace(browser, origin)
        browser.wait("document.getElementById('queue').children.length===1")
        browser.evaluate("document.querySelector('#queue button').click()")
        browser.wait("document.getElementById('record-version').textContent==='3'")
        browser.evaluate("document.getElementById('load-assessment').click()")
        browser.wait("!document.getElementById('saved-assessment').hidden")
        assert browser.evaluate(
            "document.getElementById('assessment-form').hidden && document.getElementById('assessment-action').textContent==='Inspect the fictional pipe; approval still required'"
        )
        browser.evaluate("document.getElementById('load-decision').click()")
        browser.wait("!document.getElementById('saved-decision').hidden")
        browser.evaluate("document.getElementById('load-draft').click()")
        if outcome == "approved":
            browser.wait("!document.getElementById('saved-draft').hidden")
            assert browser.evaluate(
                "document.getElementById('candidate-tools').hidden && document.getElementById('draft-form').hidden"
            )
            report["checks"].append(
                "Current review prepared one durable work-order draft for an explicitly work-permitted candidate; lost acknowledgement reconciled by read; original reporter read it without candidate-directory access; assignment approval and dispatch remain pending"
            )
            browser.evaluate("document.getElementById('load-assignment').click()")
            browser.wait("!document.getElementById('saved-assignment').hidden")
            assert browser.evaluate(
                "document.getElementById('assignment-form').hidden && document.getElementById('assignment-outcome').textContent==='Local assignment review approved'"
            )
            report["checks"].append(
                "Local assignment approval required both explicit fictional checks; lost response reconciled by reload/read; original reporter read the exact assignment review; no dispatch or technician access was authorized"
            )
        assert browser.evaluate(
            "document.getElementById('decision-form').hidden && document.getElementById('decision-outcome').textContent.includes("
            + json.dumps(
                "Recorded local approval" if outcome == "approved" else "Rejected with reason"
            )
            + ")"
        )
        report["checks"].append(
            "Reviewer recorded "
            + outcome
            + " for assessed version 3; reporter read it after reload; markup stayed literal and no dispatch authorization was issued"
            + (
                "; lost response reconciled by explicit read without resubmission"
                if scenario == "saved-journey"
                else ""
            )
        )
        browser.evaluate("document.getElementById('load-history').click()")
        browser.wait("document.getElementById('history').children.length===3")
        report["checks"].append(
            "Only the explicitly authorized reviewer saved an immutable version-3 manual assessment; the original reporter read it after reload; report version and approval state were unchanged"
        )
        browser.screenshot(output / "connected-intake-desktop.png")
        browser.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=320, height=900, deviceScaleFactor=1, mobile=True),
        )
        browser.wait("document.documentElement.scrollWidth<=window.innerWidth")
        browser.screenshot(output / "connected-intake-mobile.png")
        browser.evaluate("document.getElementById('language').click()")
        assert browser.evaluate("document.getElementById('history').children.length===0")
        browser.evaluate("document.getElementById('load-history').click()")
        browser.wait("document.getElementById('history').children.length===3")
        assert browser.evaluate(
            "document.documentElement.dir==='rtl' && document.documentElement.lang==='ar'"
        )
        assert browser.evaluate(
            "document.documentElement.scrollWidth<=window.innerWidth && document.getElementById('location').options[0].textContent.includes('اختر')"
        )
        browser.screenshot(output / "connected-intake-arabic.png")
        browser.evaluate("document.getElementById('history-title').scrollIntoView()")
        browser.screenshot(output / "connected-history-arabic.png")
        browser.evaluate("document.getElementById('assessment-title').scrollIntoView()")
        browser.screenshot(output / "connected-assessment-arabic.png")
        browser.evaluate("document.getElementById('decision-title').scrollIntoView()")
        browser.screenshot(output / "connected-decision-arabic.png")
        if outcome == "approved":
            browser.evaluate("document.getElementById('draft-title').scrollIntoView()")
            browser.screenshot(output / "connected-work-draft-arabic.png")
            browser.evaluate("document.getElementById('assignment-title').scrollIntoView()")
            browser.screenshot(output / "connected-assignment-arabic.png")
        browser.evaluate("window.scrollTo(0,0)")
        browser.evaluate("document.getElementById('language').click()")
        browser.call(
            "Emulation.setDeviceMetricsOverride",
            dict(width=1200, height=1000, deviceScaleFactor=1, mobile=False),
        )
        browser.evaluate(
            "window.historyFetch=window.fetch;window.fetch=(url,options)=>String(url).includes('/history?')?Promise.reject(new Error('Synthetic history outage')):window.historyFetch(url,options);document.getElementById('load-history').click()"
        )
        browser.wait(
            "document.getElementById('history-status').textContent.startsWith('History is unavailable')"
        )
        assert browser.evaluate(
            "document.getElementById('history').children.length===0 && document.getElementById('record-version').textContent==='3' && !document.getElementById('load-history').disabled"
        )
        browser.evaluate(
            "window.fetch=window.historyFetch;document.getElementById('load-history').click()"
        )
        browser.wait("document.getElementById('history').children.length===3")
        report["checks"].append(
            "History read failure cleared its display without altering the saved report; explicit read retry recovered"
        )
        report["checks"].append(
            "Desktop and 320px layout inspected without horizontal overflow; Arabic RTL shell retained supplied Arabic text"
        )
        if scenario == "stale-draft":
            field(browser, "edit-description", "Fictional unsaved draft kept after conflict")
            execute(
                p.f.store().revise(
                    p.reporter,
                    id_,
                    3,
                    WaterLeakReport(
                        location_id=p.f.unit, description="Fictional independent saved correction"
                    ),
                )
            )
            browser.evaluate("document.getElementById('edit-form').requestSubmit()")
            browser.wait(
                "document.getElementById('record-status').textContent.includes('Your draft is kept')"
            )
            assert browser.evaluate(
                "document.getElementById('edit-fields').disabled && document.getElementById('edit-description').value==='Fictional unsaved draft kept after conflict'"
            )
            saved = execute(p.f.store().get(p.reporter, id_))
            assert (
                saved.version == 4 and saved.description == "Fictional independent saved correction"
            )
            assert execute(p.f.store().assessment(p.reporter, id_)).assessment is None
            assert execute(p.f.store().decision(p.reporter, id_)).decision is None
            browser.screenshot(output / "connected-intake-stale.png")
            report["checks"].append(
                "Stale version 3 submission could not overwrite version 4; local draft retained and further writes disabled"
            )
        else:
            execute(p.store.change_grant(p.f.actor, command(p, active=False, version=1)))
            browser.evaluate("document.getElementById('refresh').click()")
            browser.wait(
                "document.getElementById('report-fields').disabled && document.getElementById('record').hidden && document.getElementById('queue').children.length===0"
            )
            execute(p.f.s.store.revoke(p.token.token, organization_id=p.f.actor.organization_id))
            browser.evaluate("document.getElementById('refresh').click()")
            browser.wait(
                "document.getElementById('status').textContent.startsWith('Access is unavailable')"
            )
            assert browser.evaluate(
                "document.getElementById('saved-description').textContent==='' && document.getElementById('receipt').hidden && document.getElementById('history').children.length===0 && document.getElementById('saved-assessment').hidden && document.getElementById('assessment-findings').textContent==='' && document.getElementById('saved-decision').hidden && document.getElementById('decision-reason').textContent===''"
            )
            browser.screenshot(output / "connected-intake-denied.png")
            report["checks"].append(
                "Grant revocation hid saved reports; durable session revocation cleared private details and disabled reporting"
            )
        report.update(
            passed=True,
            incident_id=str(id_),
            organization_id=str(p.reporter.organization_id),
            reporter_id=str(p.reporter.user_id),
            expected_version=4 if scenario == "stale-draft" else 3,
            submission_calls=2,
            unique_request_ids=1,
            limits="Durable sessions are issued by the isolated test harness; provider identity assertions are synthetic. This does not verify interactive provider sign-in or all five workspaces.",
        )
    return report


@pytest.mark.parametrize("scenario", ["saved-journey", "stale-draft"])
async def test_facilities_browser_saved_intake_and_stale_draft(
    provision_case, tmp_path, monkeypatch, scenario
):
    binary = check_environment()
    p = provision_case
    await p.store.change_grant(p.f.actor, command(p))
    await p.store.change_grant(
        p.f.actor, ChangeGrant(**{**command(p).model_dump(), "permission": "work"})
    )
    output = output_directory(tmp_path, "facilities-" + scenario)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    listener.setblocking(False)
    origin = "https://127.0.0.1:" + str(listener.getsockname()[1])
    key, cert = loopback_tls(tmp_path)

    async def org():
        return p.f.actor.organization_id

    async def guard():
        return None

    transport = create_mock_membership_transport(
        sessions=p.f.s.store,
        trusted_origins={p.f.actor.organization_id: origin},
        csrf_secret=secrets.token_bytes(32),
        get_organization=org,
        rate_guard=guard,
        clock=lambda: p.f.c.clock[0],
        workspace_navigation_enabled=True,
    )
    app = FastAPI()

    @app.get(ROOT + "/facilities/entry")
    async def fixture_entry():
        # Visual continuation fixture only; production-composition origin/start/callback
        # behavior is exercised separately by test_facilities_entry.py.
        return private(entry_page("https://mock.example.com/authorize"))

    app.include_router(transport["router"], prefix=ROOT)
    app.include_router(
        create_mock_facilities_routes(
            store=p.f.s.store.facilities_intake(environment="test"),
            directory=p.f.s.store.facilities_directory(environment="test"),
            workspace_enabled=True,
            get_actor=transport["get_actor"],
        ),
        prefix=ROOT,
    )
    calls = []
    original = FacilitiesIntake.report

    async def lost_once(self, actor, request_id, report):
        calls.append(str(request_id))
        saved = await original(self, actor, request_id, report)
        if len(calls) == 1:
            raise RuntimeError("Synthetic lost acknowledgement after commit")
        return saved

    monkeypatch.setattr(FacilitiesIntake, "report", lost_once)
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
    report = {"passed": False}
    try:
        async with asyncio.timeout(10):
            await server.ready.wait()
        report = await asyncio.to_thread(
            journey,
            p,
            origin,
            binary,
            tmp_path,
            output,
            asyncio.get_running_loop(),
            scenario,
            calls,
        )
        async with p.f.c.factory() as session:
            incident = await session.get(FacilitiesIncident, UUID(report["incident_id"]))
            assert (
                incident.reporter_id == p.reporter.user_id
                and incident.version == report["expected_version"]
            )
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(FacilitiesIncident)
                    .where(FacilitiesIncident.organization_id == p.reporter.organization_id)
                )
                == 1
            )
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(FacilitiesIncidentRevision)
                    .where(FacilitiesIncidentRevision.incident_id == incident.id)
                )
                == report["expected_version"]
            )
            actions = list(
                (
                    await session.scalars(
                        sa.select(AuditLog.action).where(AuditLog.resource_id == str(incident.id))
                    )
                ).all()
            )
            assert (
                actions.count("facilities.reported") == 1
                and actions.count("facilities.details_requested") == 1
                and actions.count("facilities.decision_recorded") == 1
                and actions.count("facilities.assignment_reviewed")
                == (1 if scenario == "saved-journey" else 0)
            )
        report["checks"].append(
            "Independent SQL read confirmed one report, original reporter, exact revision count and atomic report/detail-request audits"
        )
    finally:
        server.should_exit = True
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=10)
        listener.close()
        (output / "facilities-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
