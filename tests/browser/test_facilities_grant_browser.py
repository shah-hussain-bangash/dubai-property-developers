"""Explicit owner permission changes, effective reporter scope and uncertain writes."""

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
from apps.api.app.facilities_http import create_mock_facilities_routes
from database.models.facilities import FacilitiesGrant as Grant
from database.models.facilities import FacilitiesIncident as Incident
from database.models.governance import AuditLog
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.facilities_provisioning import FacilitiesProvisioning
from tests.browser.browser_runtime import isolated_chromium, loopback_tls
from tests.browser.test_facilities_browser import cookie, field, open_workspace
from tests.browser.test_recipient_durable_access import output_directory
from tests.browser.test_recipient_durable_browser import ReadyServer, check_environment
from tests.browser.test_recipient_durable_browser import (
    disposable_environment as disposable_environment,
)
from tests.integration.test_facilities_intake import facilities_case as facilities_case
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
PAGE = ROOT + "/facilities/setup/permissions"


def open_permission(browser, origin, p):
    open_workspace(browser, origin)
    browser.wait("!document.getElementById('admin-registry').hidden")
    browser.evaluate("document.getElementById('admin-registry').click()")
    browser.wait("document.getElementById('manage-permissions')!==null")
    browser.evaluate("document.getElementById('manage-permissions').click()")
    browser.wait("document.getElementById('fields') && !document.getElementById('fields').disabled")
    field(browser, "member", str(p.user))
    field(browser, "location", str(p.f.unit))
    browser.evaluate("document.getElementById('form').requestSubmit()")
    browser.wait(
        "document.getElementById('status').textContent.startsWith('Saved state inspected')"
    )


def grant_journey(p, origin, binary, tmp_path, output, scenario, calls):
    with isolated_chromium(binary, tmp_path) as browser:
        # Synthetic preissued sessions. No production account or role is changed.
        cookie(browser, origin, p.f.actor.organization_id, p.f.issued.token)
        browser.call("Page.navigate", {"url": origin + ROOT + "/facilities/workspace"})
        browser.wait(
            "document.getElementById('status')?.textContent.startsWith('Current access refreshed')"
        )
        open_permission(browser, origin, p)
        assert "Parent building or unit grants can still provide access" in browser.evaluate(
            "document.body.textContent"
        )
        assert (
            browser.evaluate("document.getElementById('saved-state').textContent")
            == "No permission recorded · version 0"
        )
        assert browser.evaluate("document.getElementById('allow').disabled")
        browser.screenshot(output / "inspect-permission.png")
        browser.evaluate("document.getElementById('reviewed').click()")
        browser.evaluate("document.getElementById('allow').click()")
        if scenario == "lost-ack":
            browser.wait(
                "document.getElementById('status').textContent.startsWith('The save could not be confirmed')"
            )
            assert len(calls) == 1
            assert browser.evaluate(
                "document.getElementById('allow').disabled && document.getElementById('revoke').disabled"
            )
            browser.evaluate("document.getElementById('recheck').scrollIntoView({block:'center'})")
            browser.screenshot(output / "unconfirmed-permission.png")
            browser.evaluate("document.getElementById('recheck').click()")
            browser.wait(
                "document.getElementById('status').textContent.startsWith('Saved state inspected')"
            )
            assert len(calls) == 1
            assert (
                browser.evaluate("document.getElementById('saved-state').textContent")
                == "Allowed · version 1"
            )
            assert browser.evaluate("document.getElementById('allow').disabled")
            incident_id = None
        else:
            browser.wait(
                "document.getElementById('status').textContent.startsWith('Permission change saved')"
            )
            assert (
                browser.evaluate("document.getElementById('saved-state').textContent")
                == "Allowed · version 1"
            )
            cookie(browser, origin, p.f.actor.organization_id, p.token.token)
            open_workspace(browser, origin)
            browser.wait("!document.getElementById('report-fields').disabled")
            field(browser, "location", str(p.f.unit))
            field(browser, "description", "Fictional report under explicit owner permission")
            browser.evaluate("document.getElementById('report-form').requestSubmit()")
            browser.wait("!document.getElementById('receipt').hidden")
            incident_id = str(
                UUID(browser.evaluate("document.getElementById('receipt-id').textContent"))
            )
            cookie(browser, origin, p.f.actor.organization_id, p.f.issued.token)
            open_permission(browser, origin, p)
            browser.evaluate("document.getElementById('reviewed').click()")
            browser.evaluate("document.getElementById('revoke').click()")
            browser.wait(
                "document.getElementById('status').textContent.startsWith('Permission change saved')"
            )
            assert (
                browser.evaluate("document.getElementById('saved-state').textContent")
                == "Revoked · version 2"
            )
        browser.evaluate("document.getElementById('saved-state').scrollIntoView({block:'center'})")
        browser.screenshot(output / "saved-permission.png")
        browser.evaluate("document.getElementById('language').click()")
        browser.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 320, "height": 900, "deviceScaleFactor": 1, "mobile": True},
        )
        assert browser.evaluate("document.documentElement.dir") == "rtl"
        assert browser.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.evaluate("document.getElementById('saved-state').scrollIntoView({block:'center'})")
        browser.screenshot(output / "permission-arabic-mobile.png")
        assert not browser.errors
        cookie(browser, origin, p.f.actor.organization_id, p.token.token)
        open_workspace(browser, origin)
        assert browser.evaluate("(async()=> (await fetch('" + PAGE + "')).status)()") == 403
        assert (
            browser.evaluate(
                "(async()=> (await fetch('" + ROOT + "/facilities/setup/members')).status)()"
            )
            == 403
        )
        if incident_id:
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
            "preissued_fixture_sessions": True,
            "write_attempts": len(calls),
            "agent_management_denied": True,
        }


@pytest.mark.parametrize("scenario", ["grant-revoke", "lost-ack"])
async def test_facilities_owner_permissions_browser(
    provision_case, tmp_path, monkeypatch, scenario
):
    p, binary = provision_case, check_environment()
    calls = []
    original = FacilitiesProvisioning.change_grant

    async def observed(self, actor, command):
        calls.append(command.model_dump(mode="json"))
        result = await original(self, actor, command)
        if scenario == "lost-ack" and len(calls) == 1:
            raise RuntimeError("Synthetic lost response after grant commit")
        return result

    monkeypatch.setattr(FacilitiesProvisioning, "change_grant", observed)
    output = output_directory(tmp_path, "facilities-permissions-" + scenario)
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
            grant_journey, p, origin, binary, tmp_path, output, scenario, calls
        )
        report["passed"] = False
        expected = 2 if scenario == "grant-revoke" else 1
        assert len(calls) == expected
        async with p.f.c.factory() as session:
            row = await session.scalar(
                sa.select(Grant).where(
                    Grant.organization_id == p.f.actor.organization_id,
                    Grant.user_id == p.user,
                    Grant.location_id == p.f.unit,
                    Grant.permission == "report",
                )
            )
            assert row.version == expected and row.active == (scenario == "lost-ack")
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(AuditLog)
                    .where(
                        AuditLog.resource_id == str(row.id),
                        AuditLog.action == "facilities.setup.grant_changed",
                    )
                )
                == expected
            )
            member = await session.scalar(
                sa.select(Member).where(
                    Member.organization_id == p.f.actor.organization_id, Member.user_id == p.user
                )
            )
            assert member.role == "agent" and member.status == "active" and member.version == 1
            if report["incident_id"]:
                incident = await session.get(Incident, UUID(report["incident_id"]))
                assert (
                    incident.reporter_id == p.user
                    and incident.organization_id == p.f.actor.organization_id
                )
            report["grant_id"] = str(row.id)
        report["sql_versions_audits_and_commercial_membership_verified"] = True
        report["passed"] = True
    finally:
        server.should_exit = True
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=10)
        listener.close()
        (output / "permission-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
