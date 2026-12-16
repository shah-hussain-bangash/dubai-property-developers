"""Inherited location grants remain visible after direct revocation; failed reads clear."""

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
from fastapi.responses import JSONResponse

from apps.api.app.dependencies.membership_browser import create_mock_membership_transport
from apps.api.app.facilities_http import create_mock_facilities_routes
from database.models.facilities import FacilitiesGrant as Grant
from database.models.facilities import FacilitiesIncident as Incident
from database.models.governance import AuditLog
from database.models.organization_membership import OrganizationMembership as Member
from tests.browser.browser_runtime import isolated_chromium, loopback_tls
from tests.browser.test_facilities_browser import cookie, field, open_workspace
from tests.browser.test_facilities_grant_browser import open_permission
from tests.browser.test_recipient_durable_access import output_directory
from tests.browser.test_recipient_durable_browser import ReadyServer, check_environment
from tests.browser.test_recipient_durable_browser import (
    disposable_environment as disposable_environment,
)
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import command
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_RECIPIENT_DB_BROWSER_TESTS") != "1",
        reason="Explicit disposable browser opt-in required",
    ),
]
ROOT = "/api/v1/membership-auth"


def journey(p, origin, binary, tmp_path, output, scenario, state):
    with isolated_chromium(binary, tmp_path) as browser:
        cookie(browser, origin, p.f.actor.organization_id, p.f.issued.token)
        browser.call("Page.navigate", {"url": origin + ROOT + "/facilities/workspace"})
        browser.wait(
            "document.getElementById('status')?.textContent.startsWith('Current access refreshed')"
        )
        open_permission(browser, origin, p)
        browser.wait("document.getElementById('access-state').dataset.allowed==='true'")
        assert str(p.f.building) in browser.evaluate(
            "document.getElementById('access-sources').textContent"
        )
        if scenario == "inherited-retained":
            assert browser.evaluate("document.querySelectorAll('#access-sources li').length") == 2
            browser.evaluate("document.getElementById('reviewed').click()")
            browser.evaluate("document.getElementById('revoke').click()")
            browser.wait(
                "document.getElementById('saved-state').textContent==='Revoked · version 2' && document.getElementById('access-state').dataset.allowed==='true'"
            )
            assert browser.evaluate("document.querySelectorAll('#access-sources li').length") == 1
            browser.evaluate(
                "document.getElementById('access-title').scrollIntoView({block:'center'})"
            )
            browser.screenshot(output / "inherited-access.png")
            cookie(browser, origin, p.f.actor.organization_id, p.token.token)
            open_workspace(browser, origin)
            browser.wait("!document.getElementById('report-fields').disabled")
            field(browser, "location", str(p.f.unit))
            field(browser, "description", "Fictional report under inherited building grant")
            browser.evaluate("document.getElementById('report-form').requestSubmit()")
            browser.wait("!document.getElementById('receipt').hidden")
            incident_id = str(
                UUID(browser.evaluate("document.getElementById('receipt-id').textContent"))
            )
            cookie(browser, origin, p.f.actor.organization_id, p.f.issued.token)
            open_permission(browser, origin, p)
            browser.evaluate("document.querySelector('#access-sources button').click()")
            browser.wait(
                "document.getElementById('location').value==="
                + json.dumps(str(p.f.building))
                + " && document.getElementById('status').textContent.startsWith('Saved state inspected')"
            )
            assert not browser.evaluate("document.getElementById('reviewed').checked")
            browser.evaluate("document.getElementById('reviewed').click()")
            browser.evaluate("document.getElementById('revoke').click()")
            browser.wait(
                "document.getElementById('saved-state').textContent==='Revoked · version 2' && document.getElementById('access-state').dataset.allowed==='false'"
            )
            browser.screenshot(output / "no-location-grant.png")
        else:
            state["fail_read"] = True
            browser.evaluate("document.getElementById('recheck').click()")
            browser.wait(
                "document.getElementById('access-state').dataset.allowed==='unknown' && !document.getElementById('recheck').disabled"
            )
            assert browser.evaluate("document.querySelectorAll('#access-sources li').length") == 0
            assert browser.evaluate(
                "document.getElementById('reviewed').disabled && document.getElementById('allow').disabled && document.getElementById('revoke').disabled"
            )
            browser.screenshot(output / "explanation-unavailable.png")
            browser.evaluate("document.getElementById('recheck').click()")
            browser.wait("document.getElementById('access-state').dataset.allowed==='true'")
            assert browser.evaluate("document.querySelectorAll('#access-sources li').length") == 1
            state["advance_member"] = True
            browser.evaluate("document.getElementById('recheck').click()")
            browser.wait(
                "document.getElementById('access-state').textContent.startsWith('This member changed') && !document.getElementById('recheck').disabled"
            )
            assert browser.evaluate(
                "document.getElementById('reviewed').disabled && document.getElementById('allow').disabled && document.getElementById('revoke').disabled"
            )
            browser.evaluate(
                "document.getElementById('access-title').scrollIntoView({block:'center'})"
            )
            browser.screenshot(output / "membership-changed.png")
            browser.evaluate("document.getElementById('another').click()")
            browser.wait("!document.getElementById('fields').disabled")
            browser.evaluate("document.getElementById('form').requestSubmit()")
            browser.wait("!document.getElementById('reviewed').disabled")
            assert (
                browser.evaluate("document.getElementById('access-state').dataset.allowed")
                == "true"
            )
            incident_id = None
        browser.evaluate("document.getElementById('language').click()")
        browser.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 320, "height": 900, "deviceScaleFactor": 1, "mobile": True},
        )
        assert browser.evaluate("document.documentElement.dir") == "rtl"
        assert browser.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.evaluate("document.getElementById('access-title').scrollIntoView({block:'center'})")
        browser.screenshot(output / "access-arabic-mobile.png")
        assert not browser.errors
        if incident_id:
            cookie(browser, origin, p.f.actor.organization_id, p.token.token)
            open_workspace(browser, origin)
            assert browser.evaluate("document.getElementById('report-fields').disabled")
            assert (
                browser.evaluate(
                    "(async()=> (await fetch('"
                    + ROOT
                    + "/facilities/incidents/"
                    + incident_id
                    + "')).status)()"
                )
                == 403
            )
        return {
            "passed": True,
            "scenario": scenario,
            "incident_id": incident_id,
            "organization_id": str(p.f.actor.organization_id),
            "target_user_id": str(p.user),
            "unit_id": str(p.f.unit),
            "building_id": str(p.f.building),
            "preissued_fixture_sessions": True,
        }


@pytest.mark.parametrize("scenario", ["inherited-retained", "read-failure"])
async def test_facilities_inherited_access_browser(provision_case, tmp_path, scenario):
    p, binary = provision_case, check_environment()
    await p.store.change_grant(p.f.actor, command(p, location=p.f.building))
    if scenario == "inherited-retained":
        await p.store.change_grant(p.f.actor, command(p))
    output = output_directory(tmp_path, "facilities-access-" + scenario)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.setblocking(False)
    origin = "https://127.0.0.1:" + str(listener.getsockname()[1])
    transport = create_mock_membership_transport(
        sessions=p.f.s.store,
        trusted_origins={p.f.actor.organization_id: origin},
        csrf_secret=secrets.token_bytes(32),
        get_organization=lambda: p.f.actor.organization_id,
        rate_guard=lambda: None,
        clock=lambda: p.f.c.clock[0],
        workspace_navigation_enabled=True,
    )
    app = FastAPI()
    state = {"fail_read": False}

    @app.middleware("http")
    async def fail_one_explanation(request, call_next):
        if state.get("advance_member") and "/facilities/setup/access/" in request.url.path:
            state["advance_member"] = False
            async with p.f.c.factory() as session, session.begin():
                await session.execute(
                    sa.update(Member)
                    .where(
                        Member.organization_id == p.f.actor.organization_id,
                        Member.user_id == p.user,
                    )
                    .values(version=2)
                )
        if state["fail_read"] and "/facilities/setup/access/" in request.url.path:
            state["fail_read"] = False
            return JSONResponse({"detail": "Synthetic failed explanation read"}, status_code=503)
        return await call_next(request)

    app.include_router(transport["router"], prefix=ROOT)
    app.include_router(
        create_mock_facilities_routes(
            store=p.f.s.store.facilities_intake(environment="test"),
            directory=p.f.s.store.facilities_directory(environment="test"),
            setup=p.store,
            workspace_enabled=True,
            get_actor=transport["get_actor"],
        ),
        prefix=ROOT,
    )
    key, cert = loopback_tls(tmp_path)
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
            journey, p, origin, binary, tmp_path, output, scenario, state
        )
        report["passed"] = False
        expected = 4 if scenario == "inherited-retained" else 1
        async with p.f.c.factory() as session:
            rows = list(
                (
                    await session.scalars(
                        sa.select(Grant).where(
                            Grant.organization_id == p.f.actor.organization_id,
                            Grant.user_id == p.user,
                        )
                    )
                ).all()
            )
            assert len(rows) == (2 if scenario == "inherited-retained" else 1)
            assert all(row.active == (scenario == "read-failure") for row in rows)
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(AuditLog)
                    .where(
                        AuditLog.organization_id == p.f.actor.organization_id,
                        AuditLog.action == "facilities.setup.grant_changed",
                    )
                )
                == expected
            )
            if report["incident_id"]:
                incident = await session.get(Incident, UUID(report["incident_id"]))
                assert incident.reporter_id == p.user and incident.location_id == p.f.unit
        report["sql_grants_audits_and_report_owner_verified"] = True
        report["passed"] = True
    finally:
        server.should_exit = True
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=10)
        listener.close()
        (output / "access-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
