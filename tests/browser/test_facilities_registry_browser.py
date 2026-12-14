"""Read-only owner registry through actual Chromium, HTTPS and disposable SQL."""

import asyncio
import json
import os
import secrets
import socket

import pytest
import sqlalchemy as sa
import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from apps.api.app.dependencies.membership_browser import create_mock_membership_transport
from apps.api.app.facilities_http import create_mock_facilities_routes
from database.models.facilities import FacilitiesLocation as Location
from database.models.governance import AuditLog
from database.models.organization_membership import OrganizationMembership as Member
from tests.browser.browser_runtime import isolated_chromium, loopback_tls
from tests.browser.test_facilities_browser import cookie, open_workspace
from tests.browser.test_recipient_durable_access import output_directory
from tests.browser.test_recipient_durable_browser import ReadyServer, check_environment
from tests.browser.test_recipient_durable_browser import (
    disposable_environment as disposable_environment,
)
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import add_location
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
REGISTRY = ROOT + "/facilities/setup/workspace"


def registry_journey(p, origin, binary, tmp_path, output, scenario, state, suspend, loop):
    with isolated_chromium(binary, tmp_path) as browser:
        # Preissued synthetic owner session: fresh provider sign-in is tested separately.
        cookie(browser, origin, p.f.actor.organization_id, p.f.issued.token)
        browser.call("Page.navigate", {"url": origin + ROOT + "/facilities/workspace"})
        browser.wait(
            "document.getElementById('admin-registry') && !document.getElementById('admin-registry').hidden"
        )
        browser.evaluate("document.getElementById('admin-registry').click()")
        browser.wait(
            "document.getElementById('registry-title') && document.getElementById('status').textContent.startsWith('Current registry loaded')"
        )
        if scenario == "pagination-revocation":
            assert browser.evaluate("document.querySelectorAll('#locations li').length") == 25
            browser.evaluate("document.documentElement.dataset.leaving='1'")
            browser.call("Page.reload")
            browser.wait(
                "document.documentElement.dataset.leaving!=='1' && document.getElementById('status')?.textContent.startsWith('Current registry loaded')"
            )
            browser.screenshot(output / "owner-registry.png")
            browser.evaluate("document.getElementById('more').click()")
            browser.wait("document.querySelectorAll('#locations li').length===30")
            assert browser.evaluate("document.getElementById('more').hidden")
            assert browser.evaluate("document.querySelectorAll('#locations img').length") == 0
            assert "<img src=x onerror=" in browser.evaluate(
                "document.getElementById('locations').textContent"
            )
            browser.evaluate("document.getElementById('language').click()")
            assert browser.evaluate("document.documentElement.dir") == "rtl"
            browser.call(
                "Emulation.setDeviceMetricsOverride",
                {"width": 320, "height": 900, "deviceScaleFactor": 1, "mobile": True},
            )
            assert browser.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert (
                browser.evaluate(
                    "getComputedStyle(document.querySelector('#locations li')).display"
                )
                == "block"
            )
            browser.screenshot(output / "owner-registry-arabic-mobile.png")
            browser.evaluate("document.getElementById('language').click()")
        else:
            assert not browser.evaluate("document.getElementById('empty').hidden")
            assert browser.evaluate("document.querySelectorAll('#locations li').length") == 0
        state["fail_read"] = True
        browser.evaluate("document.getElementById('refresh').click()")
        browser.wait(
            "document.getElementById('status').textContent.startsWith('The registry could not be confirmed')"
        )
        assert browser.evaluate("document.querySelectorAll('#locations li').length") == 0
        assert browser.evaluate("document.getElementById('empty').hidden")
        browser.evaluate("document.getElementById('refresh').click()")
        browser.wait(
            "document.getElementById('status').textContent.startsWith('Current registry loaded')"
        )
        if scenario == "pagination-revocation":
            asyncio.run_coroutine_threadsafe(suspend(), loop).result(timeout=15)
            browser.evaluate("document.getElementById('refresh').click()")
            browser.wait(
                "document.getElementById('status').textContent.startsWith('Access is unavailable')"
            )
            assert browser.evaluate("document.querySelectorAll('#locations li').length") == 0
            assert browser.evaluate("document.getElementById('empty').hidden")
        assert not browser.errors
        # A distinct commercial agent cannot discover or open the owner registry.
        cookie(browser, origin, p.f.actor.organization_id, p.token.token)
        open_workspace(browser, origin)
        assert browser.evaluate("document.getElementById('admin-registry').hidden")
        assert browser.evaluate("(async()=> (await fetch('" + REGISTRY + "')).status)()") == 403
        return {
            "passed": True,
            "scenario": scenario,
            "preissued_fixture_session": True,
            "read_failure_recovered": True,
            "agent_registry_denied": True,
        }


@pytest.mark.parametrize("scenario", ["pagination-revocation", "empty-recovery"])
async def test_facilities_owner_registry_browser(provision_case, tmp_path, scenario):
    p, binary = provision_case, check_environment()
    factory = p.f.c.factory
    if scenario == "pagination-revocation":
        for i in range(26):
            await add_location(
                p,
                code='<img src=x onerror="throw 1">'
                if i == 0
                else f"Fictional registry building {i}",
            )
    else:
        async with factory() as session, session.begin():
            await session.execute(
                sa.update(Location)
                .where(Location.organization_id == p.f.actor.organization_id)
                .values(active=False)
            )
    async with factory() as session:
        audits_before = await session.scalar(
            sa.select(sa.func.count())
            .select_from(AuditLog)
            .where(AuditLog.organization_id == p.f.actor.organization_id)
        )

    async def suspend():
        async with factory() as session, session.begin():
            await session.execute(
                sa.update(Member)
                .where(
                    Member.organization_id == p.f.actor.organization_id,
                    Member.user_id == p.f.actor.user_id,
                )
                .values(status="suspended", version=2)
            )

    output = output_directory(tmp_path, "facilities-registry-" + scenario)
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
    async def fail_one_read(request, call_next):
        if state["fail_read"] and request.url.path == ROOT + "/facilities/setup/locations":
            state["fail_read"] = False
            return JSONResponse({"detail": "Synthetic interrupted read"}, status_code=503)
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
            registry_journey,
            p,
            origin,
            binary,
            tmp_path,
            output,
            scenario,
            state,
            suspend,
            asyncio.get_running_loop(),
        )
        report["passed"] = False
        async with factory() as session:
            audits_after = await session.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(AuditLog.organization_id == p.f.actor.organization_id)
            )
            assert audits_before == audits_after
        report["read_only_audit_count_unchanged"] = True
        report["passed"] = True
    finally:
        server.should_exit = True
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=10)
        listener.close()
        (output / "registry-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
