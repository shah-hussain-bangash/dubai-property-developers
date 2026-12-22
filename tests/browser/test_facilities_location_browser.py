"""Owner creates a scoped location hierarchy and retries a lost receipt safely."""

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
from database.models.facilities import FacilitiesLocation as Location
from database.models.governance import AuditLog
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
FORM = ROOT + "/facilities/setup/locations/new"


def create_journey(p, origin, binary, tmp_path, output, scenario, calls):
    with isolated_chromium(binary, tmp_path) as browser:
        cookie(browser, origin, p.f.actor.organization_id, p.f.issued.token)
        browser.call("Page.navigate", {"url": origin + ROOT + "/facilities/workspace"})
        browser.wait(
            "document.getElementById('admin-registry') && !document.getElementById('admin-registry').hidden"
        )
        browser.evaluate("document.getElementById('admin-registry').click()")
        browser.wait("document.getElementById('add-location')!==null")
        browser.evaluate("document.getElementById('add-location').click()")
        browser.wait(
            "document.getElementById('fields') && !document.getElementById('fields').disabled"
        )
        browser.screenshot(output / "location-form.png")
        browser.evaluate("document.getElementById('form').requestSubmit()")
        assert calls == []  # Native required-field validation sends nothing.
        created = []
        kinds = ["building", "unit", "asset"] if scenario == "saved-hierarchy" else ["building"]
        for index, kind in enumerate(kinds):
            if index:
                browser.evaluate("document.getElementById('another').click()")
                browser.wait("!document.getElementById('fields').disabled")
            field(browser, "kind", kind)
            browser.evaluate(
                "document.getElementById('kind').dispatchEvent(new Event('change',{bubbles:true}))"
            )
            field(browser, "code", "Fictional created " + kind + " · تجريبي")
            if index:
                field(browser, "parent", created[-1]["id"])
            browser.evaluate("document.getElementById('form').requestSubmit()")
            if scenario == "lost-ack":
                browser.wait("!document.getElementById('retry').hidden")
                assert len(calls) == 1
                assert browser.evaluate("document.getElementById('fields').disabled")
                assert (
                    browser.evaluate("document.getElementById('code').value")
                    == "Fictional created building · تجريبي"
                )
                browser.screenshot(output / "unconfirmed-location.png")
                browser.evaluate("document.getElementById('retry').click()")
            browser.wait("!document.getElementById('receipt').hidden")
            reference = str(
                UUID(browser.evaluate("document.getElementById('saved-reference').textContent"))
            )
            created.append(
                {"id": reference, "kind": kind, "parent_id": created[-1]["id"] if index else None}
            )
            assert browser.evaluate("document.getElementById('fields').disabled")
        browser.evaluate("document.getElementById('receipt').scrollIntoView({block:'center'})")
        browser.screenshot(output / "saved-location.png")
        browser.evaluate("document.getElementById('language').click()")
        browser.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 320, "height": 900, "deviceScaleFactor": 1, "mobile": True},
        )
        assert browser.evaluate("document.documentElement.dir") == "rtl"
        assert browser.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.evaluate("document.getElementById('receipt').scrollIntoView({block:'center'})")
        browser.screenshot(output / "saved-location-arabic-mobile.png")
        browser.evaluate("document.querySelector('nav a').click()")
        browser.wait(
            "document.getElementById('registry-title') && document.getElementById('status').textContent.startsWith('Current registry loaded')"
        )
        assert created[-1]["id"] in browser.evaluate(
            "document.getElementById('locations').textContent"
        )
        browser.evaluate("document.documentElement.dataset.leaving='1'")
        browser.call("Page.reload")
        browser.wait(
            "document.documentElement.dataset.leaving!=='1' && document.getElementById('locations')?.textContent.includes("
            + json.dumps(created[-1]["id"])
            + ")"
        )
        assert not browser.errors
        cookie(browser, origin, p.f.actor.organization_id, p.token.token)
        open_workspace(browser, origin)
        assert browser.evaluate("(async()=> (await fetch('" + FORM + "')).status)()") == 403
        return {
            "passed": True,
            "scenario": scenario,
            "locations": created,
            "preissued_fixture_session": True,
            "agent_form_denied": True,
        }


@pytest.mark.parametrize("scenario", ["saved-hierarchy", "lost-ack"])
async def test_facilities_owner_creates_location_browser(
    provision_case, tmp_path, monkeypatch, scenario
):
    p, binary = provision_case, check_environment()
    factory = p.f.c.factory
    initial = {p.f.building, p.f.unit, p.f.second_unit, p.f.asset}
    async with factory() as session:
        grant_count = await session.scalar(
            sa.select(sa.func.count())
            .select_from(Grant)
            .where(Grant.organization_id == p.f.actor.organization_id)
        )
    calls = []
    original = FacilitiesProvisioning.create_location

    async def observed(self, actor, command):
        calls.append(command.model_dump(mode="json"))
        result = await original(self, actor, command)
        if scenario == "lost-ack" and len(calls) == 1:
            raise RuntimeError("Synthetic lost response after location commit")
        return result

    monkeypatch.setattr(FacilitiesProvisioning, "create_location", observed)
    output = output_directory(tmp_path, "facilities-create-location-" + scenario)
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
            create_journey, p, origin, binary, tmp_path, output, scenario, calls
        )
        report["passed"] = False
        assert len(calls) == (2 if scenario == "lost-ack" else 3)
        if scenario == "lost-ack":
            assert calls[0] == calls[1]
        async with factory() as session:
            for item in report["locations"]:
                row = await session.get(Location, UUID(item["id"]))
                assert row.organization_id == p.f.actor.organization_id and row.kind == item["kind"]
                assert (str(row.parent_id) if row.parent_id else None) == item["parent_id"]
                assert (
                    await session.scalar(
                        sa.select(sa.func.count())
                        .select_from(AuditLog)
                        .where(
                            AuditLog.resource_id == item["id"],
                            AuditLog.action == "facilities.setup.location_created",
                        )
                    )
                    == 1
                )
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(Grant)
                    .where(Grant.organization_id == p.f.actor.organization_id)
                )
                == grant_count
            )
            assert await session.scalar(
                sa.select(sa.func.count())
                .select_from(Location)
                .where(Location.organization_id == p.f.actor.organization_id)
            ) == 4 + len(report["locations"])
        report["sql_scope_parent_and_single_audits_verified"] = True
        report["permissions_unchanged"] = True
        report["save_attempts"] = len(calls)
        report["passed"] = True
    finally:
        server.should_exit = True
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=10)
        listener.close()
        # Keep fixture cleanup parent-safe even if a browser assertion failed after commit.
        async with factory() as session:
            rows = list(
                (
                    await session.scalars(
                        sa.select(Location).where(
                            Location.organization_id == p.f.actor.organization_id,
                            Location.id.not_in(initial),
                        )
                    )
                ).all()
            )
            p.locations.extend(
                row.id
                for row in sorted(
                    rows, key=lambda row: {"building": 0, "unit": 1, "asset": 2}[row.kind]
                )
            )
        (output / "location-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
