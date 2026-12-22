"""Actual browser/SQL revocation, suspension and lost-acknowledgement cases."""

import asyncio
import json
import os
import socket
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
import sqlalchemy as sa
import uvicorn

from apps.api.app.membership_application import PREFIX as MEMBER
from apps.api.app.recipient_application import PREFIX as RECIPIENT
from core.config.settings import Settings
from core.exceptions.errors import AuthenticationError
from core.security.oidc_verification import nonce_digest
from database.models.governance import AuditLog
from database.models.organization_membership import OrganizationInvitation as Invite
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.invitation_redemption import ACTION
from database.repositories.membership_sessions import MembershipSessions, sessions
from database.repositories.recipient_intents import intents
from database.sessions.engine import create_engine, create_session_factory
from tests.browser.browser_runtime import isolated_chromium, loopback_tls
from tests.browser.recipient_durable_support import durable_apps
from tests.browser.test_recipient_durable_browser import ReadyServer
from tests.browser.test_recipient_durable_browser import (
    disposable_environment as disposable_environment,
)
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_invitation_redemption import counts
from tests.integration.test_invitation_redemption import redemption_case as redemption_case
from tests.integration.test_oidc_attempts import attempt_case as attempt_case
from tests.integration.test_oidc_callback import callback_db_case as callback_db_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_RECIPIENT_DB_BROWSER_TESTS") != "1",
        reason="Explicit disposable PostgreSQL browser opt-in required",
    ),
]


def output_directory(tmp_path, scenario):
    base = Path(os.environ.get("RECIPIENT_BROWSER_OUTPUT", str(tmp_path / "evidence"))).resolve()
    output = base / ("scenario-" + scenario)
    output.mkdir(parents=True, exist_ok=False)
    return output


def ready(browser, state, org):
    origin = state.origins[org]
    browser.call("Page.navigate", dict(url=origin + "/recipient-review"))
    browser.wait(
        "document.getElementById('status')?.textContent.includes('No active reviewed invitation')"
    )
    payload = json.dumps(
        dict(review_id=str(state.plans[org].enrollment.review_id), token=state.c.tokens[org])
    )
    url = browser.evaluate(
        "fetch("
        + json.dumps(RECIPIENT + "/start")
        + ",{method:'POST',headers:{'Content-Type':'application/json','X-DPD-Recipient':'1'},body:"
        + json.dumps(payload)
        + "}).then(async r=>{if(!r.ok)throw Error('start');return (await r.json()).authorization_url;})"
    )
    auth = parse_qs(urlsplit(url).query)
    value = auth["state"][0]
    state.authorization[(org, "recipient", value)] = auth
    query = urlencode(
        dict(state=value, code="recipient." + value, iss=state.providers["recipient"][org].issuer)
    )
    browser.call("Page.navigate", dict(url=origin + RECIPIENT + "/callback?" + query))
    browser.wait(
        "document.getElementById('status')?.textContent.includes('identity check is ready')"
    )
    assert not state.calls
    return value


def confirm(browser, token, *, uncertain=False):
    browser.evaluate(
        "(()=>{const t=document.getElementById('token');t.value="
        + json.dumps(token)
        + ";t.dispatchEvent(new Event('input'));document.getElementById('accept-form').requestSubmit();})()"
    )
    browser.wait(
        "document.getElementById('status')?.textContent.includes("
        + json.dumps("Do not submit again" if uncertain else "Invitation accepted.")
        + ")"
    )


def me_status(browser):
    return browser.evaluate("fetch(" + json.dumps(MEMBER + "/session/me") + ").then(r=>r.status)")


def sign_in(browser, state, org):
    url = browser.evaluate(
        "fetch("
        + json.dumps(MEMBER + "/start")
        + ",{method:'POST',headers:{'X-DPD-Login':'1'}}).then(async r=>{if(!r.ok)throw Error('start');return (await r.json()).authorization_url;})"
    )
    auth = parse_qs(urlsplit(url).query)
    value = auth["state"][0]
    state.authorization[(org, "member", value)] = auth
    query = urlencode(
        dict(state=value, code="member." + value, iss=state.providers["member"][org].issuer)
    )
    browser.call("Page.navigate", dict(url=state.origins[org] + MEMBER + "/callback?" + query))
    browser.wait(
        "location.pathname==='/member-test' && document.getElementById('identity')?.textContent.includes("
        + json.dumps(str(state.c.targets[org]))
        + ")"
    )
    me = browser.evaluate("fetch(" + json.dumps(MEMBER + "/session/me") + ").then(r=>r.json())")
    assert me["user_id"] == str(state.c.targets[org]) and me["organization_id"] == str(org)
    cookie = next(
        row
        for row in browser.call("Network.getCookies")["cookies"]
        if row["name"] == "__Host-dpd_member_" + org.hex
    )
    assert cookie["secure"] and cookie["httpOnly"]
    return cookie["value"], me


def logout(browser):
    status = browser.evaluate(
        "(async()=>{const c=await fetch("
        + json.dumps(MEMBER + "/session/csrf")
        + ").then(r=>r.json());return (await fetch("
        + json.dumps(MEMBER + "/session/logout")
        + ",{method:'POST',headers:{'X-CSRF-Token':c.csrf_token}})).status;})()"
    )
    assert status == 204 and me_status(browser) == 401


async def owner_change(state, org, scenario, version):
    c = state.c
    csrf = await c.d.clients[org].get(MEMBER + "/session/csrf")
    assert csrf.status_code == 200
    headers = {"Origin": c.d.origins[org], "X-CSRF-Token": csrf.json()["csrf_token"]}
    if scenario == "revoked-invitation":
        response = await c.d.clients[org].post(
            MEMBER + "/invitations/" + str(state.plans[org].invitation_id) + "/revoke",
            headers=headers,
            json={"version": version},
        )
    else:
        response = await c.d.clients[org].patch(
            MEMBER + "/members/" + str(c.targets[org]),
            headers=headers,
            json={
                "version": version,
                "role": "agent",
                "status": "suspended" if scenario == "suspend" else "active",
            },
        )
    assert response.status_code == 200, response.text
    return response.json()


async def reconcile(state, org):
    assert await counts(state.c, org) == (1, 1, "accepted", 1)
    async with state.c.d.c.e.c.factory() as session:
        intent = (
            (await session.execute(sa.select(intents).where(intents.c.organization_id == org)))
            .mappings()
            .one()
        )
        audit = await session.scalar(
            sa.select(AuditLog).where(AuditLog.organization_id == org, AuditLog.action == ACTION)
        )
        assert intent["status"] == "accepted" and audit is not None
        assert audit.resource_id == str(state.plans[org].enrollment.review_id)
        return {
            "intent_id": str(intent["id"]),
            "redemption_audit_id": str(audit.id),
            "decision": "Committed accepted invitation; require fresh normal member sign-in, never repeat redemption",
        }


def run_scenario(state, org, scenario, binary, root, output, loop):
    def call(coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, loop).result(timeout=8)

    result = {
        "scenario": scenario,
        "organization_id": str(org),
        "user_id": str(state.c.targets[org]),
        "checks": [],
        "passed": False,
    }
    private_tokens = []
    with isolated_chromium(binary, root) as browser:
        result["browser"] = browser.call("Browser.getVersion")["product"]
        intent_state = ready(browser, state, org)
        if scenario == "revoked-invitation":
            mutation = call(owner_change(state, org, scenario, 1))
            assert mutation["status"] == "revoked" and mutation["version"] == 2
            confirm(browser, state.c.tokens[org], uncertain=True)
            browser.evaluate("document.getElementById('accept-form').requestSubmit()")
            assert state.calls == [(org, "recipient")] and me_status(browser) == 401
            assert browser.evaluate(
                "document.getElementById('token').value==='' && document.getElementById('accept-form').hidden"
            )
            browser.screenshot(output / "revoked-no-access.png")
            browser.call("Page.navigate", dict(url=state.origins[org] + "/recipient-review"))
            browser.wait(
                "document.getElementById('status')?.textContent.includes('cannot be submitted')"
            )
            # Force a direct retry as well: the backend must deny, beyond the disabled form.
            retry = browser.evaluate(
                "(async()=>{const c=await fetch("
                + json.dumps(RECIPIENT + "/intent")
                + ").then(r=>r.json());return (await fetch("
                + json.dumps(RECIPIENT + "/accept")
                + ",{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':c.csrf_token},body:"
                + json.dumps(json.dumps({"token": state.c.tokens[org]}))
                + "})).status;})()"
            )
            assert retry == 401 and state.calls == [(org, "recipient")]
            result["checks"].append(
                "Owner revocation after ready state denies membership/identity/session; browser and direct replay cannot repeat exchange"
            )
        elif scenario == "suspended-member":
            confirm(browser, state.c.tokens[org])
            token, first = sign_in(browser, state, org)
            private_tokens.append(token)
            assert first["membership_version"] == 1
            changed = call(owner_change(state, org, "suspend", 1))
            assert changed["version"] == 2 and changed["status"] == "suspended"
            assert me_status(browser) == 401
            browser.call("Page.navigate", dict(url=state.origins[org] + "/member-test"))
            browser.wait(
                "document.getElementById('identity')?.textContent.includes('Fresh member sign-in required')"
            )
            browser.screenshot(output / "suspended-no-access.png")
            resumed = call(owner_change(state, org, "resume", 2))
            assert resumed["version"] == 3 and resumed["status"] == "active"
            assert me_status(browser) == 401
            second_token, second = sign_in(browser, state, org)
            assert (
                second_token != token
                and second["session_id"] != first["session_id"]
                and second["membership_version"] == 3
            )
            private_tokens.append(second_token)
            browser.screenshot(output / "resumed-fresh-session.png")
            logout(browser)
            result["session_ids"] = [first["session_id"], second["session_id"]]
            result["checks"].append(
                "Suspension immediately denies the version-1 session; reactivation at version 3 does not resurrect it; fresh signed sign-in required and then logged out"
            )
        else:
            state.truncate_acceptance = True
            confirm(browser, state.c.tokens[org], uncertain=True)
            assert state.truncated_responses == 1 and state.calls == [(org, "recipient")]
            browser.evaluate("document.getElementById('accept-form').requestSubmit()")
            assert state.calls == [(org, "recipient")] and me_status(browser) == 401
            assert browser.evaluate(
                "document.getElementById('token').value==='' && document.getElementById('accept-form').hidden"
            )
            browser.screenshot(output / "interrupted-unknown-outcome.png")
            result["reconciliation"] = call(reconcile(state, org))
            token, me = sign_in(browser, state, org)
            private_tokens.append(token)
            assert me["membership_version"] == 1
            result["session_ids"] = [me["session_id"]]
            logout(browser)
            assert state.calls == [(org, "recipient"), (org, "member")]
            result["checks"].append(
                "Truncated HTTP success acknowledgement follows real commit; UI fails closed without retry/session, independent audit reconciliation finds one commit, and only fresh normal sign-in recovers access"
            )
        assert not browser.errors
        assert all(url.startswith(state.origins[org] + "/") for url in browser.urls)
        assert all(
            state.c.tokens[org] not in url and all(token not in url for token in private_tokens)
            for url in browser.urls
        )
        assert browser.evaluate("localStorage.length===0 && sessionStorage.length===0")
        accepted_requests = browser.urls.count(state.origins[org] + RECIPIENT + "/accept")
        # Revocation deliberately includes one forced direct replay after the UI locks.
        assert accepted_requests == (2 if scenario == "revoked-invitation" else 1)
        result["acceptance_http_requests"] = accepted_requests
        result["checks"].append(
            "No external browser requests, script exceptions, token-bearing URLs or local/session storage"
        )
        return result, private_tokens, intent_state


@pytest.mark.parametrize(
    "scenario", ["revoked-invitation", "suspended-member", "interrupted-acceptance"]
)
async def test_durable_browser_enforces_revocation_suspension_and_interruption(
    redemption_case, disposable_environment, tmp_path, scenario
):
    c = redemption_case
    output = await asyncio.to_thread(output_directory, tmp_path, scenario)
    servers, tasks, listeners = [], [], {}
    report = {
        "scope": "Actual local Chromium/HTTPS/PostgreSQL with synthetic provider and operator MFA; interruption injected only in test ASGI transport after real commit",
        "scenario": scenario,
        "passed": False,
    }
    try:
        for org in c.d.c.orgs:
            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            listeners[org] = listener
        origins = {
            org: "https://127.0.0.1:" + str(listener.getsockname()[1])
            for org, listener in listeners.items()
        }
        state = durable_apps(c, origins)
        key, cert = await asyncio.to_thread(loopback_tls, tmp_path)
        for org, app in state.apps.items():
            server = ReadyServer(
                uvicorn.Config(
                    app,
                    log_level="critical",
                    access_log=False,
                    lifespan="off",
                    timeout_graceful_shutdown=2,
                    timeout_keep_alive=1,
                    ssl_keyfile=str(key),
                    ssl_certfile=str(cert),
                )
            )
            servers.append(server)
            tasks.append(asyncio.create_task(server.serve(sockets=[listeners[org]])))
        async with asyncio.timeout(10):
            await asyncio.gather(*(server.ready.wait() for server in servers))
        org, other = c.d.c.orgs
        result, tokens, intent_state = await asyncio.to_thread(
            run_scenario,
            state,
            org,
            scenario,
            disposable_environment,
            tmp_path,
            output,
            asyncio.get_running_loop(),
        )
        report.update(result)
        assert await counts(c, other) == (0, 0, "pending", 0)
        assert await counts(c, org) == (
            (0, 0, "revoked", 0) if scenario == "revoked-invitation" else (1, 1, "accepted", 1)
        )
        async with c.d.c.e.c.factory() as session:
            intent = (
                (await session.execute(sa.select(intents).where(intents.c.organization_id == org)))
                .mappings()
                .one()
            )
            assert intent["state_hash"] == nonce_digest(intent_state)
            assert intent["status"] == (
                "failed" if scenario == "revoked-invitation" else "accepted"
            )
            invite = await session.get(Invite, state.plans[org].invitation_id)
            member = await session.scalar(
                sa.select(Member).where(
                    Member.organization_id == org, Member.user_id == c.targets[org]
                )
            )
            target_sessions = (
                (
                    await session.execute(
                        sa.select(sessions).where(
                            sessions.c.organization_id == org, sessions.c.user_id == c.targets[org]
                        )
                    )
                )
                .mappings()
                .all()
            )
            if scenario == "revoked-invitation":
                assert member is None and not target_sessions and invite.version == 2
                revoke_audit = await session.scalar(
                    sa.select(AuditLog).where(
                        AuditLog.organization_id == org,
                        AuditLog.action == "invitation_revoked",
                        AuditLog.resource_id == str(invite.id),
                    )
                )
                assert revoke_audit is not None
                report["revocation_audit_id"] = str(revoke_audit.id)
            else:
                assert member.status == "active" and member.version == (
                    3 if scenario == "suspended-member" else 1
                )
                assert len(target_sessions) == len(tokens)
                assert target_sessions[-1]["revoked_at"] is not None or any(
                    row["revoked_at"] is not None for row in target_sessions
                )
                assert {str(row["id"]) for row in target_sessions} == set(report["session_ids"])
                if scenario == "suspended-member":
                    assert {row["membership_version"] for row in target_sessions} == {1, 3}
            report["records"] = {
                "review_id": str(state.plans[org].enrollment.review_id),
                "invitation_id": str(invite.id),
                "intent_id": str(intent["id"]),
                "intent_status": intent["status"],
                "invitation_status": invite.status,
                "membership_version": member.version if member else None,
                "session_rows": len(target_sessions),
            }
            assert c.tokens[org] not in str(dict(intent))
        engine = create_engine(Settings())
        try:
            fresh = MembershipSessions(
                create_session_factory(engine),
                trusted_issuers=c.d.c.e.allowed,
                clock=lambda: c.d.c.e.c.clock[0],
            )
            for token in tokens:
                with pytest.raises(AuthenticationError):
                    await fresh.verify(token, organization_id=org)
        finally:
            await engine.dispose()
        report["checks"].append(
            "Independent SQL and fresh session store confirm current authority, single redemption/audit, invalid old tokens and unchanged other-tenant recipient"
        )
        report["passed"] = True
    finally:
        for server in servers:
            server.should_exit = True
        if tasks:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=10)
        for listener in listeners.values():
            listener.close()
        (output / "durable-access-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
