"""Mock callback → protected membership HTTP journey with synthetic sessions."""

import secrets
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from apps.api.app.membership_application import PREFIX, install_mock_membership_auth
from apps.api.app.membership_http import PrivateMockAuthRoute
from core.exceptions.errors import AuthenticationError
from core.security.membership_sessions import AuthenticatedMembershipSession
from core.security.organization_membership import (
    MembershipActor,
    MembershipSnapshot,
    MembershipStatus,
    OrganizationRole,
)
from core.security.rbac import Principal
from tests.test_oidc_callback import begin, callback, private
from tests.test_oidc_callback import callback_case as callback_case
from tests.test_oidc_callback import route_case as route_case

SESSION = PREFIX + "/session"


@pytest.fixture
def browser_case(route_case):
    c = route_case
    c.clock, c.verify_calls, c.revoke_calls, c.writes = [c.now], [], [], []
    c.verify_error, c.revoke_error, c.revoked = None, None, set()
    c.revoke_after_commit = False
    c.user = uuid4()
    c.checked = AuthenticatedMembershipSession(
        uuid4(),
        MembershipSnapshot(c.org, c.user, OrganizationRole.AGENT, MembershipStatus.ACTIVE, 1),
        c.now + timedelta(hours=8),
        c.now,
        None,
    )
    issuer = c.flow.session_issuer
    c.issued = set()

    class Sessions:
        async def issue(self, org, identity):
            result = await issuer.issue(org, identity)
            c.issued.add(result.token)
            return result

        async def verify(self, token, *, organization_id):
            c.verify_calls.append((token, organization_id))
            if c.verify_error:
                raise c.verify_error
            if token not in c.issued or token in c.revoked:
                raise AuthenticationError("private session detail")
            return c.checked

        async def revoke(self, token, *, organization_id):
            c.revoke_calls.append((token, organization_id))
            if c.revoke_error:
                raise c.revoke_error
            was_live = token in c.issued and token not in c.revoked
            c.revoked.add(token)
            if c.revoke_after_commit:
                c.revoke_after_commit = False
                raise RuntimeError("private response lost after commit")
            return was_live

    c.sessions = Sessions()
    c.flow._sessions = c.sessions  # Test-only composition; production uses constructor injection.
    c.secret = secrets.token_bytes(32)
    c.browser_options = {
        **c.options,
        "session_routes_enabled": True,
        "sessions": c.sessions,
        "csrf_secret": c.secret,
        "clock": lambda: c.clock[0],
    }
    app = FastAPI()
    install_mock_membership_auth(app, **c.browser_options)
    transport = app.state.membership_mock_session_transport
    router = APIRouter(route_class=PrivateMockAuthRoute)

    @router.post("/protected-test")
    async def protected(actor: MembershipActor = Depends(transport["get_actor"])):
        c.writes.append(actor)
        return {
            "organization_id": str(actor.organization_id),
            "user_id": str(actor.user_id),
            "version": actor.membership_version,
        }

    app.include_router(router)
    original_client = c.client
    c.client = TestClient(app, base_url="https://portal.example.com", follow_redirects=False)
    c.browser_app = app
    try:
        yield c
    finally:
        c.client.close()
        c.client = original_client


def login(c):
    assert callback(c, begin(c)).status_code == 303
    response = c.client.get(SESSION + "/csrf")
    assert response.status_code == 200
    private(response)
    return response.json()["csrf_token"]


def headers(csrf):
    return {"Origin": "https://portal.example.com", "X-CSRF-Token": csrf}


def test_callback_to_current_member_csrf_protected_actor_and_logout(browser_case):
    c = browser_case
    csrf = login(c)
    me = c.client.get(SESSION + "/me")
    assert me.status_code == 200
    private(me)
    assert me.json()["user_id"] == str(c.user) and me.json()["role"] == "agent"
    assert c.session_token not in me.text + csrf and len(csrf) == 64
    response = c.client.post(
        "/protected-test",
        headers=headers(csrf),
        json={"organization_id": str(uuid4()), "role": "owner"},
    )
    assert response.status_code == 200 and response.json() == {
        "organization_id": str(c.org),
        "user_id": str(c.user),
        "version": 1,
    }
    assert len(c.writes) == 1 and all(org == c.org for _token, org in c.verify_calls)
    logout = c.client.post(SESSION + "/logout", headers=headers(csrf))
    assert logout.status_code == 204 and not logout.content
    private(logout)
    cookies = logout.headers.get_list("set-cookie")
    assert len(cookies) == 2
    for cookie in cookies:
        assert (
            "Max-Age=0" in cookie
            and "Secure" in cookie
            and "HttpOnly" in cookie
            and "SameSite=lax" in cookie
            and "Domain=" not in cookie
        )
    assert c.revoke_calls == [(c.session_token, c.org)]
    assert c.client.get(SESSION + "/me").status_code == 401
    c.client.cookies.set("__Host-dpd_member_" + c.org.hex, c.session_token)
    assert c.client.get(SESSION + "/me").status_code == 401


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"Origin": "https://portal.example.com"},
        {"Origin": "https://evil.example.com", "X-CSRF-Token": "correct"},
        {"Origin": "https://portal.example.com", "X-CSRF-Token": "0" * 64},
        {"Origin": "https://portal.example.com", "X-CSRF-Token": "short"},
        {
            "Origin": "https://portal.example.com",
            "X-CSRF-Token": "correct",
            "Sec-Fetch-Site": "cross-site",
        },
    ],
)
def test_csrf_failures_do_not_verify_mutate_or_revoke(browser_case, changes):
    c = browser_case
    csrf = login(c)
    changes = {key: csrf if value == "correct" else value for key, value in changes.items()}
    c.verify_calls.clear()
    for path in ("/protected-test", SESSION + "/logout"):
        response = c.client.post(path, headers=changes)
        assert response.status_code == 403
        private(response)
    assert not c.verify_calls and not c.revoke_calls and not c.writes


@pytest.mark.parametrize("kind", ["origin", "x-csrf-token", "sec-fetch-site"])
def test_duplicate_security_headers_are_refused(browser_case, kind):
    c = browser_case
    csrf = login(c)
    values = list(headers(csrf).items())
    values.extend(
        [
            (
                kind,
                "same-origin"
                if kind == "sec-fetch-site"
                else headers(csrf).get(kind.title(), csrf),
            )
        ]
        * (2 if kind == "sec-fetch-site" else 1)
    )
    response = c.client.post(SESSION + "/logout", headers=values)
    assert response.status_code == 403 and not c.revoke_calls


@pytest.mark.parametrize(
    "cookie", ["", "garbage", "legacy-token", "A" * 42, "A" * 42 + "B", '"' + "A" * 43 + '"']
)
def test_missing_or_noncanonical_session_never_reaches_service(browser_case, cookie):
    c = browser_case
    c.client.cookies.clear()
    c.client.headers["cookie"] = "__Host-dpd_member_" + c.org.hex + "=" + cookie
    response = c.client.get(SESSION + "/me")
    assert response.status_code == 401 and not c.verify_calls
    private(response)


def test_duplicate_cookie_fields_and_bearer_transport_are_refused(browser_case):
    c = browser_case
    login(c)
    name = "__Host-dpd_member_" + c.org.hex
    c.client.cookies.clear()
    assert (
        c.client.get(
            SESSION + "/me", headers={"cookie": f"{name}; {name}={c.session_token}"}
        ).status_code
        == 401
    )
    for values in (
        [("cookie", f"{name}={c.session_token}; {name}={c.session_token}")],
        [("cookie", f"{name}={c.session_token}"), ("cookie", f"{name}={c.session_token}")],
    ):
        assert c.client.get(SESSION + "/me", headers=values).status_code == 401
    c.client.headers["cookie"] = f"{name}={c.session_token}"
    assert (
        c.client.get(SESSION + "/me", headers={"Authorization": "Bearer private-token"}).status_code
        == 400
    )


@pytest.mark.parametrize(
    "name", ["__Host-account_session", "account_session_local", "dubai_portal_session"]
)
def test_mixed_legacy_cookies_are_not_adapted(browser_case, name):
    c = browser_case
    login(c)
    c.client.cookies.set(name, "fictional-legacy-session")
    response = c.client.get(SESSION + "/me")
    assert response.status_code == 400
    private(response)


@pytest.mark.parametrize(
    "shape", ["wrong_org", "legacy_principal", "suspended", "string_role", "bad_version", "expired"]
)
def test_untrusted_or_stale_membership_results_never_become_actors(browser_case, shape):
    c = browser_case
    csrf = login(c)
    if shape == "wrong_org":
        c.checked = replace(
            c.checked, membership=replace(c.checked.membership, organization_id=uuid4())
        )
    elif shape == "legacy_principal":
        c.checked = Principal(str(c.user), str(c.org), frozenset({"owner"}))
    elif shape == "suspended":
        c.checked = replace(
            c.checked, membership=replace(c.checked.membership, status=MembershipStatus.SUSPENDED)
        )
    elif shape == "string_role":
        c.checked = replace(c.checked, membership=replace(c.checked.membership, role="owner"))
    elif shape == "bad_version":
        c.checked = replace(c.checked, membership=replace(c.checked.membership, version=0))
    else:
        c.clock[0] += timedelta(hours=8)
    assert c.client.post("/protected-test", headers=headers(csrf)).status_code == 401
    assert not c.writes


def test_revocation_failure_is_not_acknowledged_or_cookie_cleared(browser_case):
    c = browser_case
    csrf = login(c)
    c.revoke_error = RuntimeError("private database detail")
    response = c.client.post(SESSION + "/logout", headers=headers(csrf))
    assert response.status_code == 503 and "set-cookie" not in response.headers
    assert "private database" not in response.text
    private(response)
    assert c.client.cookies.get("__Host-dpd_member_" + c.org.hex) == c.session_token


def test_logout_is_idempotent_and_available_after_membership_becomes_invalid(browser_case):
    c = browser_case
    csrf = login(c)
    c.verify_error = AuthenticationError("suspended")
    for _ in range(2):
        c.client.cookies.clear()
        c.client.headers["cookie"] = "__Host-dpd_member_" + c.org.hex + "=" + c.session_token
        assert c.client.post(SESSION + "/logout", headers=headers(csrf)).status_code == 204
    assert c.revoke_calls == [(c.session_token, c.org)] * 2


def test_session_service_outage_is_redacted(browser_case):
    c = browser_case
    login(c)
    c.verify_error = RuntimeError("private database password")
    response = c.client.get(SESSION + "/me")
    assert response.status_code == 503 and "private database" not in response.text
    private(response)


def test_csrf_cannot_be_reused_with_different_session(browser_case):
    c = browser_case
    csrf = login(c)
    c.client.cookies.clear()
    c.client.headers["cookie"] = "__Host-dpd_member_" + c.org.hex + "=" + secrets.token_urlsafe(32)
    assert c.client.post(SESSION + "/logout", headers=headers(csrf)).status_code == 403
    assert not c.revoke_calls


@pytest.mark.parametrize("path", ["/me", "/csrf", "/logout"])
def test_session_routes_reject_query_and_body_payloads(browser_case, path):
    c = browser_case
    csrf = login(c)
    method = "POST" if path == "/logout" else "GET"
    for suffix, body in (("?organization_id=untrusted", b""), ("", b"{}")):
        response = c.client.request(
            method, SESSION + path + suffix, headers=headers(csrf), content=body
        )
        assert response.status_code == 400
        private(response)
    assert not c.revoke_calls


def test_unsafe_host_and_cross_site_reads_are_refused(browser_case):
    c = browser_case
    login(c)
    for extra in (
        {"Host": "other.example.com"},
        {"Origin": "https://evil.example.com"},
        {"Sec-Fetch-Site": "cross-site"},
    ):
        assert c.client.get(SESSION + "/csrf", headers=extra).status_code in {401, 403}


@pytest.mark.parametrize(
    "changes",
    [
        {"csrf_secret": b"short"},
        {"csrf_secret": "invalid"},
        {"session_routes_enabled": "true"},
        {"sessions": SimpleNamespace()},
        {"session_routes_enabled": False},
    ],
)
def test_invalid_transport_configuration_does_not_mutate_application(browser_case, changes):
    c = browser_case
    app = FastAPI()
    before = list(app.routes)
    with pytest.raises(ValueError):
        install_mock_membership_auth(app, **{**c.browser_options, **changes})
    assert app.routes == before and not hasattr(app.state, "membership_mock_session_transport")


def test_callback_only_installation_keeps_session_routes_disabled(route_case):
    assert route_case.client.get(SESSION + "/me").status_code == 404


def test_uncertain_logout_keeps_cookie_and_retry_is_idempotent(browser_case):
    c = browser_case
    csrf = login(c)
    c.revoke_after_commit = True
    response = c.client.post(SESSION + "/logout", headers=headers(csrf))
    assert response.status_code == 503 and "set-cookie" not in response.headers
    assert c.client.get(SESSION + "/me").status_code == 401
    assert c.client.post(SESSION + "/logout", headers=headers(csrf)).status_code == 204
    assert len(c.revoke_calls) == 2 and c.revoked == {c.session_token}


def test_rate_limit_errors_are_private_before_session_access(browser_case):
    from fastapi import HTTPException

    def limited():
        raise HTTPException(429, "private rate details")

    c = browser_case
    app = FastAPI()
    install_mock_membership_auth(app, **{**c.browser_options, "rate_guard": limited})
    with TestClient(app, base_url="https://portal.example.com") as client:
        response = client.get(SESSION + "/me")
    assert response.status_code == 429 and "private rate" not in response.text
    private(response)
    assert not c.verify_calls
