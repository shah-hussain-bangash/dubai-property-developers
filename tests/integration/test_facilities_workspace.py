"""Session-protected local screen, private headers and script/style CSP integrity."""

import base64
import hashlib
import os

import pytest

from apps.api.app.facilities_workspace import SCRIPT, STYLE
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_setup_http import PREFIX
from tests.integration.test_facilities_setup_http import setup_http_case as setup_http_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


async def test_direct_document_navigation_is_allowed_only_for_the_opted_in_workspace(
    setup_http_case,
):
    c = setup_http_case
    headers = {"Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
    assert (await c.agent.client.get(PREFIX + "/workspace", headers=headers)).status_code == 200
    assert (
        await c.agent.client.get("/api/v1/membership-auth/session/me", headers=headers)
    ).status_code == 403
    assert (
        await c.agent.client.get(
            PREFIX + "/workspace", headers={**headers, "Sec-Fetch-Site": "cross-site"}
        )
    ).status_code == 403
    assert (
        await c.agent.client.get(
            PREFIX + "/workspace", headers={**headers, "Sec-Fetch-Mode": "cors"}
        )
    ).status_code == 403


async def test_workspace_has_private_csp_and_no_embedded_identity_credentials(setup_http_case):
    c = setup_http_case
    response = await c.agent.client.get(PREFIX + "/workspace")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert "text/html" in response.headers["content-type"]
    for asset in (SCRIPT, STYLE):
        digest = base64.b64encode(hashlib.sha256(asset.encode()).digest()).decode()
        assert "'sha256-" + digest + "'" in response.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert "unsafe-inline" not in response.headers["content-security-policy"]
    assert "noindex,nofollow" in response.text and 'id="report-fields" disabled' in response.text
    assert c.p.token.token not in response.text and c.p.f.issued.token not in response.text
    assert c.agent.headers["X-CSRF-Token"] not in response.text
    assert (
        "localStorage" not in SCRIPT
        and "sessionStorage" not in SCRIPT
        and ".innerHTML" not in SCRIPT
    )


@pytest.mark.parametrize(
    "kind,expected",
    [("query", 400), ("body", 400), ("missing_session", 401), ("revoked_session", 401)],
)
async def test_workspace_rejects_unsupported_request_or_lost_authority(
    setup_http_case, kind, expected
):
    c = setup_http_case
    url = PREFIX + "/workspace"
    if kind == "query":
        url += "?role=owner"
    elif kind == "missing_session":
        c.agent.client.cookies.clear()
    elif kind == "revoked_session":
        await c.p.f.s.store.revoke(c.p.token.token, organization_id=c.p.reporter.organization_id)
    response = await c.agent.client.request(
        "GET", url, **({"content": b"x"} if kind == "body" else {})
    )
    assert response.status_code == expected and response.headers["cache-control"] == "no-store"
