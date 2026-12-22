"""Actual browser sign-in via a loopback mock provider; no imported member cookie.

Only the disposable PostgreSQL runner may execute these cases. The provider UI,
signed claims and keys are synthetic. This is not external-provider acceptance.
"""

import asyncio
import json
import os
import secrets
import socket
from dataclasses import replace
from datetime import timedelta
from html import escape
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID

import httpx
import pytest
import sqlalchemy as sa
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse

from apps.api.app.membership_application import PREFIX, install_mock_membership_auth
from core.security.oidc_attempts import pkce_challenge
from core.security.oidc_callback import MockOIDCCallbackFlow, MockOIDCCodeExchange, MockOIDCProvider
from core.security.oidc_key_registry import MockOIDCKeyRegistry, MockOIDCKeySource
from database.models.facilities import FacilitiesGrant as Grant
from database.models.facilities import FacilitiesIncident as Incident
from database.models.facilities import FacilitiesIncidentRevision as Revision
from database.models.governance import AuditLog
from database.repositories.membership_sessions import sessions
from database.repositories.oidc_attempts import attempts
from tests.browser.browser_runtime import isolated_chromium, loopback_tls
from tests.browser.test_facilities_browser import field
from tests.browser.test_recipient_durable_access import output_directory
from tests.browser.test_recipient_durable_browser import ReadyServer, check_environment
from tests.browser.test_recipient_durable_browser import (
    disposable_environment as disposable_environment,
)
from tests.integration.test_facilities_entry import entry_case as entry_case
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_oidc_attempts import attempt_case as attempt_case
from tests.integration.test_oidc_callback import callback_db_case as callback_db_case
from tests.integration.test_organization_setup import setup_case as setup_case
from tests.oidc_test_support import sign

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_RECIPIENT_DB_BROWSER_TESTS") != "1",
        reason="Explicit disposable PostgreSQL browser opt-in required",
    ),
]
ENTRY = PREFIX + "/facilities/entry"
WORKSPACE = PREFIX + "/facilities/workspace"


def bound_listener():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    return listener


async def compose(c, org, origin, provider_origin, outcome):
    """Rebind reviewed fixture services to task-owned HTTPS loopback origins."""
    d = c.d
    provider = replace(d.providers[org], redirect_uri=origin + PREFIX + "/callback")
    authorization, calls = {}, []

    def exchange(request):
        form = parse_qs(request.content.decode())
        assert form["redirect_uri"] == [provider.redirect_uri]
        assert pkce_challenge(form["code_verifier"][0]) == authorization["code_challenge"][0]
        assert form["code"] == ["fictional-browser-code"]
        calls.append("signed_mock_exchange")
        now = d.c.e.c.clock[0]
        return httpx.Response(
            200,
            json={
                "id_token": sign(
                    d.signer,
                    d.jwk,
                    {
                        "iss": provider.issuer,
                        "sub": "unlinked-fictional-subject"
                        if outcome == "unknown_identity"
                        else d.c.e.reviews[0].subject,
                        "aud": provider.client_id,
                        "iat": int(now.timestamp()),
                        "exp": int((now + timedelta(minutes=5)).timestamp()),
                        "auth_time": int(now.timestamp()),
                        "nonce": authorization["nonce"][0],
                    },
                )
            },
        )

    registry = MockOIDCKeyRegistry(
        {org: MockOIDCKeySource(provider, provider_origin + "/keys")},
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"keys": [d.jwk]})),
        clock=lambda: d.c.e.c.clock[0],
    )
    await registry.refresh(org, expected_generation=0)
    flow = MockOIDCCallbackFlow(
        attempts=d.c.store(providers={org: provider}),
        sessions=d.member_sessions,
        exchanges={
            org: MockOIDCCodeExchange(
                MockOIDCProvider(
                    provider, provider_origin + "/authorize", provider_origin + "/token"
                ),
                transport=httpx.MockTransport(exchange),
            )
        },
        verifier_factory=registry.bind({org: provider}),
        clock=lambda: d.c.e.c.clock[0],
    )
    member = FastAPI()
    install_mock_membership_auth(
        member,
        enabled=True,
        environment="test",
        flow=flow,
        trusted_origins={org: origin},
        get_organization=lambda: org,
        rate_guard=lambda: None,
        clock=lambda: d.c.e.c.clock[0],
        session_routes_enabled=True,
        facilities_routes_enabled=True,
        facilities_workspace_enabled=True,
        sessions=d.member_sessions,
        csrf_secret=secrets.token_bytes(32),
    )
    mock = FastAPI()

    @mock.get("/authorize")
    async def authorize(request: Request):
        auth = parse_qs(request.url.query)
        if (
            auth.get("redirect_uri") != [provider.redirect_uri]
            or auth.get("client_id") != [provider.client_id]
            or auth.get("code_challenge_method") != ["S256"]
            or any(len(auth.get(key, [])) != 1 for key in ("state", "nonce", "code_challenge"))
        ):
            raise HTTPException(400)
        authorization.clear()
        authorization.update(auth)
        callback = (
            provider.redirect_uri
            + "?"
            + urlencode(
                {
                    "code": "fictional-browser-code",
                    "state": auth["state"][0],
                    "iss": provider.issuer,
                }
            )
        )
        return HTMLResponse(
            '<!doctype html><html lang="en"><title>Local synthetic identity provider</title>'
            "<h1>Local synthetic identity provider</h1><p>Test fixture only. "
            'No password or real account is requested.</p><a id="approve" href="'
            + escape(callback, quote=True)
            + '">Continue as the fictional member</a></html>',
            headers={
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
            },
        )

    return member, mock, calls


def journey(origin, provider_origin, binary, tmp_path, output, outcome, location):
    with isolated_chromium(binary, tmp_path) as browser:
        assert not browser.call("Network.getCookies", {"urls": [origin]})["cookies"]
        browser.call("Page.navigate", {"url": origin + ENTRY})
        browser.wait(
            "document.getElementById('start') && !document.getElementById('start').disabled"
        )
        assert browser.evaluate("document.getElementById('continue').hidden")
        assert browser.evaluate("(async()=> (await fetch('" + WORKSPACE + "')).status)()") == 401
        browser.evaluate("document.getElementById('start').click()")
        browser.wait("document.getElementById('approve')!==null")
        assert browser.evaluate("location.origin") == provider_origin
        assert "Test fixture only" in browser.evaluate("document.body.innerText")
        assert browser.evaluate("document.querySelectorAll('input').length") == 0
        callback_url = browser.evaluate("document.getElementById('approve').href")
        browser.evaluate("document.getElementById('approve').click()")
        if outcome == "unknown_identity":
            browser.wait(
                "location.pathname.endsWith('/callback') && document.contentType==='application/json'"
            )
            assert (
                browser.evaluate("(async()=> (await fetch('" + WORKSPACE + "')).status)()") == 401
            )
            return {"passed": True, "outcome": outcome, "report_id": None}
        browser.wait(
            "document.getElementById('continue') && !document.getElementById('continue').hidden"
        )
        assert browser.evaluate("location.pathname") == ENTRY
        browser.screenshot(output / "fresh-member-entry.png")
        browser.evaluate("document.getElementById('continue').click()")
        browser.wait(
            "document.getElementById('status')?.textContent.startsWith('Current access refreshed')"
        )
        if outcome == "no_grant":
            assert browser.evaluate("document.getElementById('report-fields').disabled")
            assert browser.evaluate("document.getElementById('location').options.length") == 1
            denied = browser.evaluate(
                "(async()=>{const c=await (await fetch('" + PREFIX + "/session/csrf')).json();"
                "return (await fetch('" + PREFIX + "/facilities/incidents',"
                "{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':c.csrf_token},"
                "body:JSON.stringify({request_id:crypto.randomUUID(),report:{location_id:"
                + json.dumps(str(location))
                + ",description:'Fictional denied report'}})})).status;})()"
            )
            assert denied == 403
            return {"passed": True, "outcome": outcome, "report_id": None}
        browser.wait("!document.getElementById('report-fields').disabled")
        field(browser, "location", str(location))
        field(browser, "description", "Fictional leak reported after fresh browser sign-in")
        browser.evaluate("document.getElementById('report-form').requestSubmit()")
        browser.wait("!document.getElementById('receipt').hidden")
        browser.wait("document.getElementById('record-version')?.textContent==='1'")
        reference = browser.evaluate("document.getElementById('record-id').textContent")
        report_id = str(UUID(reference.strip()))
        browser.evaluate("document.documentElement.dataset.leaving='1'")
        browser.call("Page.reload")
        browser.wait(
            "document.documentElement.dataset.leaving!=='1' && document.querySelector('#queue button') && document.getElementById('queue').innerText.includes("
            + json.dumps(report_id)
            + ")"
        )
        browser.evaluate("document.querySelector('#queue button').click()")
        browser.wait(
            "document.getElementById('saved-description').textContent==='Fictional leak reported after fresh browser sign-in'"
        )
        assert (
            browser.evaluate("(async()=> (await fetch(" + json.dumps(callback_url) + ")).status)()")
            == 401
        )
        assert (
            browser.evaluate("(async()=> (await fetch('" + PREFIX + "/session/me')).status)()")
            == 200
        )
        browser.screenshot(output / "fresh-member-saved-report.png")
        # Accept any synthetic unsaved-draft confirmation in this sign-out journey.
        browser.evaluate("window.confirm=()=>true;document.getElementById('signout').click()")
        browser.wait(
            "document.getElementById('start') && !document.getElementById('start').hidden && !document.getElementById('start').disabled"
        )
        assert browser.evaluate("location.pathname") == ENTRY
        assert browser.evaluate("document.getElementById('queue')===null")
        assert (
            browser.evaluate("(async()=> (await fetch('" + PREFIX + "/session/me')).status)()")
            == 401
        )
        assert browser.evaluate("(async()=> (await fetch('" + WORKSPACE + "')).status)()") == 401
        browser.evaluate("window.scrollTo(0,0)")
        browser.screenshot(output / "facilities-signed-out.png")
        assert not browser.errors
        assert all(urlsplit(url).hostname in {"127.0.0.1", "localhost"} for url in browser.urls)
        return {"passed": True, "outcome": outcome, "report_id": report_id}


@pytest.mark.parametrize("outcome", ["approved", "unknown_identity", "no_grant"])
async def test_facilities_fresh_browser_signin(entry_case, tmp_path, outcome):
    binary = check_environment()
    c, org = entry_case, entry_case.d.c.orgs[0]
    factory = c.d.c.e.c.factory
    if outcome == "no_grant":
        async with factory() as session, session.begin():
            await session.execute(sa.delete(Grant).where(Grant.organization_id == org))
    output = output_directory(tmp_path, "facilities-fresh-signin-" + outcome)
    listeners = [bound_listener(), bound_listener()]
    origin = "https://127.0.0.1:" + str(listeners[0].getsockname()[1])
    provider_origin = "https://localhost:" + str(listeners[1].getsockname()[1])
    servers, tasks = [], []
    report = {"passed": False, "outcome": outcome}
    try:
        apps = await compose(c, org, origin, provider_origin, outcome)
        key, cert = loopback_tls(tmp_path)
        for app, listener in zip(apps[:2], listeners, strict=True):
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
            servers.append(server)
            tasks.append(asyncio.create_task(server.serve(sockets=[listener])))
        async with asyncio.timeout(10):
            await asyncio.gather(*(server.ready.wait() for server in servers))
        report = await asyncio.to_thread(
            journey, origin, provider_origin, binary, tmp_path, output, outcome, c.locations[org]
        )
        report["passed"] = False
        assert apps[2] == ["signed_mock_exchange"]
        async with factory() as session:
            count = await session.scalar(
                sa.select(sa.func.count())
                .select_from(sessions)
                .where(sessions.c.organization_id == org)
            )
            assert count == (0 if outcome == "unknown_identity" else 1)
            reports = list(
                (
                    await session.scalars(
                        sa.select(Incident).where(Incident.organization_id == org)
                    )
                ).all()
            )
            assert len(reports) == (1 if outcome == "approved" else 0)
            if reports:
                incident = reports[0]
                assert str(incident.id) == report["report_id"]
                assert incident.reporter_id == c.d.c.e.reviews[0].user_id and incident.version == 1
                durable_session = (
                    (
                        await session.execute(
                            sa.select(sessions).where(sessions.c.organization_id == org)
                        )
                    )
                    .mappings()
                    .one()
                )
                assert durable_session["revoked_at"] is not None
                assert (
                    await session.scalar(
                        sa.select(sa.func.count())
                        .select_from(Revision)
                        .where(Revision.incident_id == incident.id)
                    )
                    == 1
                )
                assert (
                    await session.scalar(
                        sa.select(sa.func.count())
                        .select_from(AuditLog)
                        .where(
                            AuditLog.resource_id == str(incident.id),
                            AuditLog.action == "facilities.reported",
                        )
                    )
                    == 1
                )
            row = (
                (
                    await session.execute(
                        sa.select(attempts).where(attempts.c.organization_id == org)
                    )
                )
                .mappings()
                .one()
            )
            assert row["status"] == "consumed" and row["pkce_ciphertext"] is None
        report["sql_verified"] = True
        report["member_cookie_injected"] = False
        report["external_provider_acceptance"] = False
        report["passed"] = True
    finally:
        for server in servers:
            server.should_exit = True
        if tasks:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=10)
        for listener in listeners:
            listener.close()
        (output / "fresh-signin-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
