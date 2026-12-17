"""Real Chromium + PostgreSQL operator review following a lost HTTP acknowledgement."""

import asyncio
import json
import os
import socket

import pytest
import sqlalchemy as sa
import uvicorn

from apps.api.app.operator_application import PAGE
from core.exceptions.errors import AuthenticationError
from database.models.governance import AuditLog
from database.repositories.invitation_outcomes import ACTION
from database.repositories.membership_sessions import sessions
from database.repositories.operator_sessions import ReviewedOperatorSessions
from database.repositories.operator_sessions import sessions as operator_sessions
from tests.browser.browser_runtime import isolated_chromium, loopback_tls
from tests.browser.recipient_durable_support import durable_apps
from tests.browser.test_recipient_durable_access import (
    confirm,
    logout,
    output_directory,
    ready,
    sign_in,
)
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


async def recorded(state, org, expected):
    assert await counts(state.c, org) == (1, 1, "accepted", 1)
    async with state.c.d.c.e.c.factory() as session:
        rows = list(
            (
                await session.scalars(
                    sa.select(AuditLog).where(
                        AuditLog.organization_id == org, AuditLog.action == ACTION
                    )
                )
            ).all()
        )
        assert len(rows) == expected
        assert all(row.details["recorded_outcome"] == "accepted_recorded" for row in rows)
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(sessions)
                .where(
                    sessions.c.organization_id == org, sessions.c.user_id == state.c.targets[org]
                )
            )
            == 0
        )
        operator = (
            (
                await session.execute(
                    sa.select(operator_sessions).where(operator_sessions.c.organization_id == org)
                )
            )
            .mappings()
            .one()
        )
        events = list(
            (
                await session.scalars(
                    sa.select(AuditLog).where(
                        AuditLog.organization_id == org,
                        AuditLog.resource_type == "operator_session",
                    )
                )
            ).all()
        )
        assert operator["id"] == state.operator_issued[org].session_id
        assert sum(e.action == "operator_session.issued" for e in events) == 1
        assert sum(e.action == "operator_session.revoked" for e in events) == (
            1 if state.operator_end == "revoked" else 0
        )
        assert (operator["revoked_at"] is not None) == (state.operator_end == "revoked")
        assert state.operator_tokens[org] not in str(dict(operator)) + str(
            [e.details for e in events]
        )
        state.operator_evidence = {
            "session_id": str(operator["id"]),
            "state": state.operator_end or "active",
            "authentication_audit_ids": [str(e.id) for e in events],
            "verification": "Durable SQL row and separate repository instances; no memory fallback",
        }
        return [str(row.id) for row in rows]


async def end_operator_session(state, org, scenario):
    c = state.c.d.c.e.c
    fresh = ReviewedOperatorSessions(
        c.factory, environment="test", plans=state.operator_access, clock=lambda: c.clock[0]
    )
    assert await fresh.verify(state.operator_tokens[org], organization_id=org) == c.actor
    if scenario == "revoked":
        await fresh.revoke(state.operator_tokens[org], organization_id=org, operator=c.actor)
        await fresh.revoke(state.operator_tokens[org], organization_id=org, operator=c.actor)
    else:
        c.clock[0] = state.operator_issued[org].expires_at
    state.operator_end = scenario
    with pytest.raises(AuthenticationError):
        await fresh.verify(state.operator_tokens[org], organization_id=org)


def journey(state, org, binary, root, output, loop, scenario):
    def call(coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, loop).result(timeout=8)

    origin = state.origins[org]
    page = origin + PAGE.replace("{review_id}", str(state.plans[org].enrollment.review_id))
    with isolated_chromium(binary, root) as recipient:
        ready(recipient, state, org)
        state.truncate_acceptance = True
        confirm(recipient, state.c.tokens[org], uncertain=True)
        call(recorded(state, org, 0))
        with isolated_chromium(binary, root) as operator:
            operator.call("Page.navigate", dict(url=page))
            operator.wait(
                "document.body?.textContent.includes('Mock membership authentication unavailable')"
            )
            call(recorded(state, org, 0))
            other = next(value for value in state.origins if value != org)
            operator.call(
                "Network.setCookie",
                dict(
                    name="__Host-dpd_operator_" + org.hex,
                    value=state.operator_tokens[other],
                    url=origin + "/",
                    secure=True,
                    httpOnly=True,
                    sameSite="Lax",
                    path="/",
                ),
            )
            operator.call("Page.navigate", dict(url=page))
            operator.wait(
                "document.body?.textContent.includes('Mock membership authentication unavailable')"
            )
            call(recorded(state, org, 0))
            operator.call(
                "Network.setCookie",
                dict(
                    name="__Host-dpd_operator_" + org.hex,
                    value=state.operator_tokens[org],
                    url=origin + "/",
                    secure=True,
                    httpOnly=True,
                    sameSite="Lax",
                    path="/",
                ),
            )
            operator.call("Page.navigate", dict(url=page))
            operator.wait(
                "document.getElementById('outcome')?.textContent==='Acceptance recorded' && !document.getElementById('result').hidden"
            )
            assert "active / agent / version 1" in operator.evaluate(
                "document.getElementById('membership').textContent"
            )
            first = operator.evaluate("document.getElementById('reference').textContent")
            assert first in call(recorded(state, org, 1))
            operator.screenshot(output / "operator-acceptance-recorded.png")
            operator.evaluate("document.getElementById('inspect').click()")
            operator.wait(
                "!document.getElementById('result').hidden && document.getElementById('reference').textContent!=="
                + json.dumps(first)
            )
            audit_ids = call(recorded(state, org, 2))
            call(end_operator_session(state, org, scenario))
            operator.evaluate("document.getElementById('inspect').click()")
            operator.wait(
                "document.getElementById('result').hidden && document.getElementById('status').textContent.includes('Outcome review unavailable')"
            )
            assert set(call(recorded(state, org, 2))) == set(audit_ids)
            operator.screenshot(output / ("operator-" + scenario + "-no-outcome.png"))
            operator.call("Page.navigate", dict(url=page))
            operator.wait(
                "document.body?.textContent.includes('Mock membership authentication unavailable')"
            )
            assert set(call(recorded(state, org, 2))) == set(audit_ids)
            assert state.calls == [(org, "recipient")]
            assert not any(
                "member_" in cookie["name"] or "rb_" in cookie["name"]
                for cookie in operator.call("Network.getCookies")["cookies"]
            )
        token, me = sign_in(recipient, state, org)
        assert token and me["user_id"] == str(state.c.targets[org])
        logout(recipient)
        assert not any(
            "operator_" in cookie["name"]
            for cookie in recipient.call("Network.getCookies")["cookies"]
        )
    return dict(
        passed=True,
        review_id=str(state.plans[org].enrollment.review_id),
        organization_id=str(org),
        inspection_audit_ids=audit_ids,
        operator_session=state.operator_evidence,
        scenario=scenario,
        checks=[
            "Missing synthetic operator cookie denied before any inspection audit",
            "A durable credential issued for the other organization cannot open the review page",
            "Separate operator profile inspected committed acceptance after interrupted acknowledgement",
            "Refresh appended a second inspection audit without redemption, exchange or member session",
            "Durable operator session ended ("
            + scenario
            + "); refresh and new page load denied, prior result hidden and inspection audit count unchanged",
            "Recipient required fresh normal sign-in and logout; profiles did not share authority",
        ],
        limits="Actual local durable operator sessions and Chromium; operator identity/MFA assertions and identity provider remain synthetic",
    )


@pytest.mark.parametrize("scenario", ["revoked", "expired"])
async def test_durable_operator_inspects_lost_acknowledgement_without_retry(
    redemption_case,
    disposable_environment,
    tmp_path,
    scenario,
):
    c = redemption_case
    output = output_directory(tmp_path, "durable-operator-" + scenario)
    listeners, servers, tasks = {}, {}, []
    report = {"passed": False}
    try:
        origins = {}
        for org in c.d.c.orgs:
            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            listener.listen(128)
            listener.setblocking(False)
            listeners[org] = listener
            origins[org] = "https://127.0.0.1:" + str(listener.getsockname()[1])
        key, cert = loopback_tls(tmp_path)
        state = durable_apps(c, origins, durable_operator=True)
        state.operator_issued = {
            org: await composition.authentication.issue(
                c.d.c.e.c.actor, state.plans[org].enrollment.review_id
            )
            for org, composition in state.operator_compositions.items()
        }
        state.operator_tokens = {org: issued.token for org, issued in state.operator_issued.items()}
        state.operator_end = None
        for org, app in state.apps.items():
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
            servers[org] = server
            tasks.append(asyncio.create_task(server.serve(sockets=[listeners[org]])))
        async with asyncio.timeout(10):
            await asyncio.gather(*(server.ready.wait() for server in servers.values()))
        org, other = c.d.c.orgs
        report = await asyncio.to_thread(
            journey,
            state,
            org,
            disposable_environment,
            tmp_path,
            output,
            asyncio.get_running_loop(),
            scenario,
        )
        assert await counts(c, other) == (0, 0, "pending", 0)
    finally:
        for server in servers.values():
            server.should_exit = True
        if tasks:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=10)
        for listener in listeners.values():
            listener.close()
        async with c.d.c.e.c.factory() as session, session.begin():
            await session.execute(
                operator_sessions.delete().where(
                    operator_sessions.c.organization_id.in_(c.d.c.orgs)
                )
            )
        (output / "operator-outcome-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
