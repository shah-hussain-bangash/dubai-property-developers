"""HTTP/security checks for the explicitly enabled local review UI."""

import base64
import hashlib
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api.app.membership_application import install_mock_membership_auth
from apps.api.app.recipient_application import PREFIX, install_mock_recipient_auth
from tests.test_oidc_callback import callback_case as callback_case
from tests.test_oidc_callback import private
from tests.test_oidc_callback import route_case as route_case
from tests.unit.test_recipient_flow import recipient_case as recipient_case


def page_app(c, **overrides):
    app = FastAPI()
    install_mock_membership_auth(app, **c.normal.options)
    install_mock_recipient_auth(app, **{**c.options, "review_page_enabled": True, **overrides})
    return app


def test_page_is_absent_by_default_and_does_not_start_or_accept_an_intent(recipient_case):
    c = recipient_case
    assert c.client.get("/recipient-review").status_code == 404
    with TestClient(page_app(c), base_url="https://portal.example.com") as client:
        response = client.get("/recipient-review")
    assert response.status_code == 200 and "Local mock only" in response.text
    assert "text/html" in response.headers["content-type"]
    private(response)
    assert not c.store.rows and not c.calls
    c.redemption.redeem.assert_not_awaited()
    assert "set-cookie" not in response.headers and c.token not in response.text


def test_csp_hashes_authenticate_exact_inline_assets_and_forbid_embedding(recipient_case):
    with TestClient(page_app(recipient_case), base_url="https://portal.example.com") as client:
        response = client.get("/recipient-review")
    csp = response.headers["content-security-policy"]
    for tag in ("script", "style"):
        content = re.search("<" + tag + ">(.*?)</" + tag + ">", response.text, re.S).group(1)
        digest = base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()
        assert tag + "-src 'sha256-" + digest + "'" in csp
    for directive in (
        "default-src 'none'",
        "connect-src 'self'",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'none'",
    ):
        assert directive in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


@pytest.mark.parametrize("case", ["query", "bearer", "member", "host"])
def test_page_refuses_ambiguous_or_other_auth_context(recipient_case, case):
    c = recipient_case
    headers = {}
    if case == "bearer":
        headers["Authorization"] = "Bearer fictional"
    elif case == "member":
        headers["Cookie"] = "__Host-dpd_member_" + c.org.hex + "=fictional"
    elif case == "host":
        headers["Host"] = "evil.example.com"
    with TestClient(page_app(c), base_url="https://portal.example.com") as client:
        response = client.get(
            "/recipient-review" + ("?token=fictional" if case == "query" else ""), headers=headers
        )
    assert response.status_code in {400, 401}
    private(response)
    assert "fictional" not in response.text and "set-cookie" not in response.headers
    assert not c.calls


@pytest.mark.parametrize("path", ["/", "/api/test", "/occupied"])
def test_page_collision_fails_before_any_partial_installation(recipient_case, path):
    c, app = recipient_case, FastAPI()
    install_mock_membership_auth(app, **c.normal.options)
    if path == "/occupied":
        app.get(path)(lambda: {})
    before = tuple(app.routes)
    with pytest.raises(ValueError):
        install_mock_recipient_auth(app, **c.options, review_page_enabled=True, landing_path=path)
    assert tuple(app.routes) == before
    assert not any(getattr(route, "path", "").startswith(PREFIX) for route in app.routes)


@pytest.mark.parametrize("enabled,page", [(False, True), (True, "yes"), (True, 1)])
def test_page_requires_boolean_opt_in_and_enabled_transport(enabled, page):
    with pytest.raises(ValueError):
        install_mock_recipient_auth(FastAPI(), enabled=enabled, review_page_enabled=page)
