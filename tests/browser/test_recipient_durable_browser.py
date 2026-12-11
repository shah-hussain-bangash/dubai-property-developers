"""Two actual Chromium journeys through PostgreSQL and fresh member sign-in.

Opt-in only. Identity provider and operator MFA are synthetic, not real-provider acceptance.
"""

import asyncio
import json
import os
import socket
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID

import pytest
import sqlalchemy as sa
import uvicorn
from sqlalchemy.engine import make_url

from core.config.settings import Settings
from core.exceptions.errors import AuthenticationError
from core.security.oidc_verification import nonce_digest
from database.models.governance import AuditLog
from database.repositories.account_registration import identities
from database.repositories.invitation_redemption import ACTION
from database.repositories.membership_sessions import MembershipSessions, digest, sessions
from database.repositories.oidc_attempts import attempts
from database.repositories.recipient_intents import intents
from database.sessions.engine import create_engine, create_session_factory
from tests.browser.browser_runtime import isolated_chromium, loopback_tls
from tests.browser.recipient_durable_support import durable_apps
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


def check_environment():
    settings = Settings()
    url = make_url(settings.database_url.get_secret_value())
    allowed = {"dpd_recipient_browser"}
    if os.getenv("GITHUB_ACTIONS") == "true":
        allowed.add("dubai_ai")
    if (
        not settings.is_dev_like
        or os.getenv("RUN_INTEGRATION_TESTS") != "1"
        or os.getenv("RECIPIENT_BROWSER_DISPOSABLE_DB") != "1"
        or url.host not in {"127.0.0.1", "localhost"}
        or url.database not in allowed
    ):
        raise ValueError("Explicit disposable loopback development/test database required")
    binary = Path(os.environ["RECIPIENT_BROWSER_EXECUTABLE"]).resolve(strict=True)
    if not binary.is_file():
        raise ValueError("Existing Chromium executable required")
    return binary


@pytest.fixture(autouse=True)
def disposable_environment():
    return check_environment()


def browser_journey(state, org, other, binary, root, output):
    origin, other_origin = state.origins[org], state.origins[other]
    c, recipient_prefix = state.c, "/api/v1/membership-recipient"
    # The member prefix is the installed constant, not a request-selected route.
    from apps.api.app.membership_application import PREFIX as member_prefix

    with isolated_chromium(binary, root) as browser:
        result = {
            "browser": browser.call("Browser.getVersion")["product"],
            "organization_id": str(org),
            "user_id": str(c.targets[org]),
            "checks": [],
            "passed": False,
        }
        browser.call("Page.navigate", dict(url=origin + "/recipient-review"))
        browser.wait(
            "document.getElementById('status')?.textContent.includes('No active reviewed invitation')"
        )
        payload = json.dumps(
            dict(review_id=str(state.plans[org].enrollment.review_id), token=c.tokens[org])
        )
        auth_url = browser.evaluate(
            "(async()=>{const r=await fetch('"
            + recipient_prefix
            + "/start',{method:'POST',headers:{'Content-Type':'application/json','X-DPD-Recipient':'1'},body:"
            + json.dumps(payload)
            + "});if(!r.ok)throw Error('start');return (await r.json()).authorization_url;})()"
        )
        auth = parse_qs(urlsplit(auth_url).query)
        recipient_state = auth["state"][0]
        state.authorization[(org, "recipient", recipient_state)] = auth
        recipient_query = urlencode(
            dict(
                state=recipient_state,
                code="recipient." + recipient_state,
                iss=state.providers["recipient"][org].issuer,
            )
        )
        browser.call(
            "Page.navigate", dict(url=origin + recipient_prefix + "/callback?" + recipient_query)
        )
        browser.wait(
            "document.getElementById('status')?.textContent.includes('identity check is ready')"
        )
        assert not state.calls
        binding = next(
            cookie["value"]
            for cookie in browser.call("Network.getCookies")["cookies"]
            if cookie["name"] == "__Host-dpd_rb_" + org.hex
        )
        # Supply a matching normal binding deliberately, so refusal tests provider/profile
        # separation rather than merely the absence of a normal cookie.
        browser.call(
            "Network.setCookie",
            dict(
                name="__Host-dpd_oidc_" + org.hex,
                value=binding,
                url=origin + "/",
                secure=True,
                httpOnly=True,
                sameSite="Lax",
                path="/",
            ),
        )
        wrong_profile = browser.evaluate(
            "fetch("
            + json.dumps(member_prefix + "/callback?" + recipient_query)
            + ",{redirect:'error'}).then(r=>r.status)"
        )
        assert wrong_profile == 401 and not state.calls
        before = browser.evaluate(
            "fetch(" + json.dumps(member_prefix + "/session/me") + ").then(r=>r.status)"
        )
        assert before == 401
        browser.screenshot(output / "recipient-ready.png")
        result["checks"].append(
            "Durable ready intent: callback grants no access; recipient state refused by normal profile; member read denied before fresh sign-in"
        )
        browser.evaluate(
            "(()=>{const t=document.getElementById('token');t.value="
            + json.dumps(c.tokens[org])
            + ";t.dispatchEvent(new Event('input'));const f=document.getElementById('accept-form');f.requestSubmit();f.requestSubmit();})()"
        )
        browser.wait(
            "document.getElementById('status')?.textContent.startsWith('Invitation accepted.')"
        )
        assert state.calls == [(org, "recipient")]
        assert not [
            cookie
            for cookie in browser.call("Network.getCookies")["cookies"]
            if cookie["name"].startswith(
                ("__Host-dpd_member_", "__Host-dpd_rb_", "__Host-dpd_ri_", "__Host-dpd_rc_")
            )
        ]
        assert (
            browser.evaluate(
                "fetch(" + json.dumps(member_prefix + "/session/me") + ").then(r=>r.status)"
            )
            == 401
        )
        result["checks"].append(
            "Explicit double-submit: one real signed recipient exchange and controlled database redemption; no member session after acceptance"
        )
        browser.screenshot(output / "recipient-accepted.png")
        member_url = browser.evaluate(
            "fetch("
            + json.dumps(member_prefix + "/start")
            + ",{method:'POST',headers:{'X-DPD-Login':'1'}}).then(async r=>{if(!r.ok)throw Error('member start');return (await r.json()).authorization_url;})"
        )
        member_auth = parse_qs(urlsplit(member_url).query)
        member_state = member_auth["state"][0]
        assert member_state != recipient_state and member_auth["client_id"] != auth["client_id"]
        state.authorization[(org, "member", member_state)] = member_auth
        member_query = urlencode(
            dict(
                state=member_state,
                code="member." + member_state,
                iss=state.providers["member"][org].issuer,
            )
        )
        browser.call(
            "Page.navigate", dict(url=origin + member_prefix + "/callback?" + member_query)
        )
        browser.wait(
            "location.pathname==='/member-test' && document.body.textContent.includes('Fictional member workspace')"
        )
        me = browser.evaluate(
            "fetch("
            + json.dumps(member_prefix + "/session/me")
            + ").then(async r=>{if(!r.ok)throw Error('me');return r.json();})"
        )
        assert (me["organization_id"], me["user_id"]) == (str(org), str(c.targets[org]))
        assert me["role"] == ("agent" if org == c.d.c.orgs[0] else "auditor")
        assert state.calls == [(org, "recipient"), (org, "member")]
        cookie = next(
            cookie
            for cookie in browser.call("Network.getCookies")["cookies"]
            if cookie["name"] == "__Host-dpd_member_" + org.hex
        )
        assert cookie["secure"] and cookie["httpOnly"] and cookie["sameSite"] == "Lax"
        raw_session = cookie["value"]
        browser.wait(
            "document.getElementById('identity')?.textContent.includes("
            + json.dumps(str(c.targets[org]))
            + ")"
        )
        browser.screenshot(output / "fresh-member.png")
        result.update(role=me["role"], session_id=me["session_id"])
        result["checks"].append(
            "Fresh separate member client/state/callback creates a real owned session and opens the protected fixture workspace"
        )
        assert (
            browser.evaluate(
                "fetch("
                + json.dumps(member_prefix + "/callback?" + member_query)
                + ",{redirect:'error'}).then(r=>r.status)"
            )
            == 401
        )
        assert state.calls == [(org, "recipient"), (org, "member")]
        assert (
            browser.evaluate(
                "fetch(" + json.dumps(member_prefix + "/session/me") + ").then(r=>r.status)"
            )
            == 200
        )
        result["checks"].append(
            "Consumed normal callback cannot exchange again or replace the existing member session"
        )
        browser.call(
            "Network.setCookie",
            dict(
                name="__Host-dpd_member_" + other.hex,
                value=raw_session,
                url=other_origin + "/",
                secure=True,
                httpOnly=True,
                sameSite="Lax",
                path="/",
            ),
        )
        browser.call("Page.navigate", dict(url=other_origin + "/member-test"))
        browser.wait(
            "location.origin===" + json.dumps(other_origin) + " && document.readyState==='complete'"
        )
        assert (
            browser.evaluate(
                "fetch(" + json.dumps(member_prefix + "/session/me") + ").then(r=>r.status)"
            )
            == 401
        )
        browser.call(
            "Network.deleteCookies",
            dict(name="__Host-dpd_member_" + other.hex, url=other_origin + "/"),
        )
        browser.call("Page.navigate", dict(url=origin + "/member-test"))
        browser.wait("document.body.textContent.includes('Fictional member workspace')")
        result["checks"].append(
            "Same raw session renamed for the other organization is denied; original scoped session remains valid"
        )
        logged_out = browser.evaluate(
            "(async()=>{const c=await fetch("
            + json.dumps(member_prefix + "/session/csrf")
            + ").then(r=>r.json());return (await fetch("
            + json.dumps(member_prefix + "/session/logout")
            + ",{method:'POST',headers:{'X-CSRF-Token':c.csrf_token}})).status;})()"
        )
        assert logged_out == 204
        assert (
            browser.evaluate(
                "fetch(" + json.dumps(member_prefix + "/session/me") + ").then(r=>r.status)"
            )
            == 401
        )
        assert browser.evaluate("localStorage.length===0 && sessionStorage.length===0")
        assert not [
            cookie
            for cookie in browser.call("Network.getCookies")["cookies"]
            if cookie["name"].startswith("__Host-dpd_member_")
        ]
        assert not browser.errors and all(
            url.startswith((origin + "/", other_origin + "/")) for url in browser.urls
        )
        assert all(c.tokens[org] not in url and raw_session not in url for url in browser.urls)
        result["checks"].append(
            "CSRF-protected logout revokes access; no session cookies, token URLs, browser storage, external requests or script exceptions"
        )
        return result, recipient_state, binding, raw_session


class ReadyServer(uvicorn.Server):
    def __init__(self, config):
        super().__init__(config)
        self.ready = asyncio.Event()

    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started:
            self.ready.set()


def prepare_output(tmp_path, index):
    base = Path(os.environ.get("RECIPIENT_BROWSER_OUTPUT", str(tmp_path / "evidence"))).resolve()
    output = base / ("organization-" + str(index))
    output.mkdir(parents=True, exist_ok=False)
    return output


@pytest.mark.parametrize(
    "organization_index", [0, 1], ids=["agent-organization", "auditor-organization"]
)
async def test_browser_acceptance_requires_fresh_durable_owned_member_session(
    redemption_case, disposable_environment, tmp_path, organization_index
):
    c, sockets, tasks, servers = redemption_case, {}, [], []
    output = await asyncio.to_thread(prepare_output, tmp_path, organization_index)
    report = {
        "scope": "Actual local Chromium + HTTPS + real PostgreSQL recipient redemption and fresh member session; mocked identity provider and direct synthetic operator MFA",
        "passed": False,
    }
    try:
        for org in c.d.c.orgs:
            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            sockets[org] = listener
        origins = {
            org: "https://127.0.0.1:" + str(listener.getsockname()[1])
            for org, listener in sockets.items()
        }
        state = durable_apps(c, origins)
        key_file, cert_file = await asyncio.to_thread(loopback_tls, tmp_path)
        for org, app in state.apps.items():
            server = ReadyServer(
                uvicorn.Config(
                    app,
                    log_level="critical",
                    access_log=False,
                    lifespan="off",
                    timeout_graceful_shutdown=2,
                    timeout_keep_alive=1,
                    ssl_keyfile=str(key_file),
                    ssl_certfile=str(cert_file),
                )
            )
            servers.append(server)
            tasks.append(asyncio.create_task(server.serve(sockets=[sockets[org]])))
        async with asyncio.timeout(10):
            await asyncio.gather(*(server.ready.wait() for server in servers))
        org, other = c.d.c.orgs[organization_index], c.d.c.orgs[1 - organization_index]
        result, state_value, binding, raw_session = await asyncio.to_thread(
            browser_journey, state, org, other, disposable_environment, tmp_path, output
        )
        report.update(result)
        assert await counts(c, org) == (1, 1, "accepted", 1)
        assert await counts(c, other) == (0, 0, "pending", 0)
        async with c.d.c.e.c.factory() as session:
            intent = (
                (await session.execute(sa.select(intents).where(intents.c.organization_id == org)))
                .mappings()
                .one()
            )
            assert intent["status"] == "accepted" and intent["code_hash"] is None
            assert intent["state_hash"] == nonce_digest(state_value) and intent[
                "browser_hash"
            ] == nonce_digest(binding)
            attempt_rows = (
                (
                    await session.execute(
                        sa.select(attempts).where(attempts.c.organization_id == org)
                    )
                )
                .mappings()
                .all()
            )
            assert len(attempt_rows) == 2 and all(
                row["status"] == "consumed" and row["pkce_ciphertext"] is None
                for row in attempt_rows
            )
            link = (
                (
                    await session.execute(
                        sa.select(identities).where(
                            identities.c.organization_id == org,
                            identities.c.user_id == c.targets[org],
                        )
                    )
                )
                .mappings()
                .one()
            )
            stored = (
                (
                    await session.execute(
                        sa.select(sessions).where(sessions.c.token_digest == digest(raw_session))
                    )
                )
                .mappings()
                .one()
            )
            assert (
                stored["id"] == UUID(report["session_id"])
                and stored["identity_id"] == link["id"]
                and stored["revoked_at"] is not None
            )
            assert (
                stored["organization_id"] == org
                and stored["user_id"] == c.targets[org]
                and stored["mfa_verified_at"] is None
            )
            assert raw_session not in str(dict(stored)) and c.tokens[org] not in str(dict(intent))
            audit = await session.scalar(
                sa.select(AuditLog).where(
                    AuditLog.organization_id == org, AuditLog.action == ACTION
                )
            )
            assert audit is not None and audit.resource_id == str(
                state.plans[org].enrollment.review_id
            )
            report["records"] = {
                "review_id": str(state.plans[org].enrollment.review_id),
                "invitation_id": str(state.plans[org].invitation_id),
                "intent_id": str(intent["id"]),
                "identity_id": str(link["id"]),
                "redemption_audit_id": str(audit.id),
                "membership_version": stored["membership_version"],
                "session_revoked": True,
            }
        fresh_engine = create_engine(Settings())
        try:
            fresh = MembershipSessions(
                create_session_factory(fresh_engine),
                trusted_issuers=c.d.c.e.allowed,
                clock=lambda: c.d.c.e.c.clock[0],
            )
            with pytest.raises(AuthenticationError):
                await fresh.verify(raw_session, organization_id=org)
        finally:
            await fresh_engine.dispose()
        report["checks"].append(
            "Independent database reads confirm accepted intent, consumed PKCE attempts, owned identity/audit/session and durable logout revocation through a fresh engine"
        )
        report["passed"] = True
    finally:
        for server in servers:
            server.should_exit = True
        if tasks:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=10)
        for listener in sockets.values():
            listener.close()
        (output / "durable-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
