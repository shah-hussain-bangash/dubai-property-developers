"""Local operator classification and HTTP boundaries; no provider acceptance claims."""

import base64
import hashlib
import re
import secrets
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from apps.api.app.membership_application import install_mock_membership_auth
from apps.api.app.operator_application import PAGE, PREFIX, install_mock_operator_review
from apps.api.app.recipient_application import install_mock_recipient_auth
from core.exceptions.errors import AuthorizationError
from database.repositories.invitation_outcomes import InvitationOutcomeReview, summarize
from database.repositories.recipient_intents import PURPOSE
from tests.test_oidc_callback import callback_case as callback_case
from tests.test_oidc_callback import private
from tests.test_oidc_callback import route_case as route_case
from tests.unit.test_recipient_flow import ORIGIN
from tests.unit.test_recipient_flow import recipient_case as recipient_case


def records(c):
    identity = uuid4()
    return dict(
        plan=c.plan,
        provider_fingerprint=c.config.provider.fingerprint(),
        invitation=dict(
            status="accepted",
            accepted_by=c.plan.enrollment.user_id,
            expires_at=c.now + timedelta(hours=1),
        ),
        member=dict(status="active", role="agent", version=1),
        link=dict(id=identity, user_id=c.plan.enrollment.user_id),
        receipts=[
            dict(
                id=uuid4(),
                details=dict(
                    fingerprint=c.plan.fingerprint(),
                    user_id=str(c.plan.enrollment.user_id),
                    invitation_id=str(c.plan.invitation_id),
                    identity_id=str(identity),
                ),
            )
        ],
        rows=[
            dict(
                purpose=PURPOSE,
                review_fingerprint=c.plan.fingerprint(),
                provider_fingerprint=c.config.provider.fingerprint(),
                invitation_id=c.plan.invitation_id,
                status="failed",
            )
        ],
        now=c.now,
    )


def test_matching_committed_records_override_failed_acknowledgement(recipient_case):
    c = recipient_case
    data = records(c)
    result = summarize(**data)
    assert result["outcome"] == "accepted_recorded"
    assert result["redemption_audit_id"] == str(data["receipts"][0]["id"])
    assert not result["acceptance_retry_allowed"] and not result["member_session_created"]
    assert c.token not in str(result) and c.plan.enrollment.subject not in str(result)
    data["member"].update(status="suspended", version=2)
    assert summarize(**data)["membership_status"] == "suspended"


@pytest.mark.parametrize(
    "conflict",
    [
        "member",
        "identity",
        "audit",
        "duplicate_audit",
        "audit_fingerprint",
        "audit_identity",
        "foreign_identity",
        "accepted_by",
        "purpose",
        "review",
        "provider",
        "invitation",
        "status",
        "limited",
    ],
)
def test_conflicting_records_never_authorize_acceptance(recipient_case, conflict):
    data = records(recipient_case)
    if conflict == "member":
        data["member"] = None
    elif conflict == "identity":
        data["link"] = None
    elif conflict == "audit":
        data["receipts"] = []
    elif conflict == "duplicate_audit":
        data["receipts"] *= 2
    elif conflict.startswith("audit_"):
        data["receipts"][0]["details"][
            "fingerprint" if conflict == "audit_fingerprint" else "identity_id"
        ] = "wrong"
    elif conflict == "foreign_identity":
        data["link"]["user_id"] = uuid4()
    elif conflict == "accepted_by":
        data["invitation"]["accepted_by"] = uuid4()
    elif conflict == "limited":
        data["rows"] *= 51
    else:
        key = {
            "review": "review_fingerprint",
            "provider": "provider_fingerprint",
            "invitation": "invitation_id",
        }.get(conflict, conflict)
        data["rows"][0][key] = "wrong"
    result = summarize(**data)
    assert result["outcome"] == "unconfirmed" and result["redemption_audit_id"] is None
    assert result["observed_intents"] <= 50
    if conflict == "foreign_identity":
        assert result["identity_id"] is None


@pytest.mark.parametrize(
    "status,expired,intent,expected",
    [
        ("pending", False, "ready", "pending"),
        ("revoked", False, "failed", "revoked"),
        ("pending", True, "failed", "expired"),
        ("revoked", False, "accepting", "unconfirmed"),
        ("pending", False, "accepted", "unconfirmed"),
        ("accepted", False, "failed", "unconfirmed"),
    ],
)
def test_nonacceptance_is_explicit(recipient_case, status, expired, intent, expected):
    data = records(recipient_case)
    data.update(member=None, link=None, receipts=[])
    data["invitation"].update(status=status, accepted_by=None)
    if expired:
        data["invitation"]["expires_at"] = data["now"]
    data["rows"][0]["status"] = intent
    assert summarize(**data)["outcome"] == expected


@pytest.fixture
def operator_case(recipient_case):
    c = recipient_case
    c.factory = Mock()
    c.review = InvitationOutcomeReview(
        c.factory,
        flow=c.flow,
        review_ids={c.org: frozenset({c.plan.enrollment.review_id})},
        clock=lambda: c.now,
    )
    c.review.authorize = AsyncMock()
    c.review.inspect = AsyncMock(
        return_value={**summarize(**records(c)), "inspection_audit_id": str(uuid4())}
    )
    c.operator_token = secrets.token_urlsafe(32)

    def operator(request: Request):
        if request.cookies.get("__Host-test_operator") != c.operator_token:
            raise HTTPException(401)
        return c.operator

    c.operator_options = dict(
        enabled=True,
        environment="test",
        service=c.review,
        trusted_origins={c.org: ORIGIN},
        get_organization=lambda: c.org,
        get_operator=operator,
        rate_guard=lambda: None,
        csrf_secret=secrets.token_bytes(32),
        page_enabled=True,
    )
    app = FastAPI()
    install_mock_membership_auth(app, **c.normal.options)
    install_mock_recipient_auth(app, **c.options)
    install_mock_operator_review(app, **c.operator_options)
    c.opclient = TestClient(app, base_url=ORIGIN)
    c.opclient.cookies.set("__Host-test_operator", c.operator_token)
    c.page = PAGE.replace("{review_id}", str(c.plan.enrollment.review_id))
    c.endpoint = PREFIX + "/reviews/" + str(c.plan.enrollment.review_id) + "/inspect"
    return c


def headers(c):
    page = c.opclient.get(c.page)
    assert page.status_code == 200
    return {
        "Origin": ORIGIN,
        "X-CSRF-Token": re.search('name="review-csrf" content="([a-f0-9]+)"', page.text)[1],
    }


def test_page_and_inspection_are_private_bounded_and_separate_from_acceptance(operator_case):
    c = operator_case
    page = c.opclient.get(c.page)
    private(page)
    for tag in ("script", "style"):
        asset = re.search("<" + tag + ">(.*?)</" + tag + ">", page.text, re.S)[1]
        digest = base64.b64encode(hashlib.sha256(asset.encode()).digest()).decode()
        assert tag + "-src 'sha256-" + digest + "'" in page.headers["content-security-policy"]
    cookie = page.headers["set-cookie"]
    assert all(flag in cookie for flag in ("Secure", "HttpOnly", "SameSite=lax", "Path=/"))
    assert "Domain=" not in cookie and c.token not in page.text
    response = c.opclient.post(c.endpoint, headers=headers(c), json={})
    assert response.status_code == 200 and "set-cookie" not in response.headers
    private(response)
    c.review.inspect.assert_awaited_once_with(c.org, c.plan.enrollment.review_id, c.operator)
    c.redemption.redeem.assert_not_awaited()
    assert not c.calls and not c.store.rows


@pytest.mark.parametrize(
    "attack",
    [
        "origin",
        "csrf",
        "body",
        "query",
        "bearer",
        "member",
        "recipient",
        "no_auth",
        "wrong_review",
        "cross_site",
        "duplicate_nonce",
    ],
)
def test_invalid_inspection_never_reads_records(operator_case, attack):
    c = operator_case
    supplied, body, url = headers(c), {}, c.endpoint
    if attack == "origin":
        supplied["Origin"] = "https://wrong.example.com"
    elif attack == "csrf":
        supplied["X-CSRF-Token"] = "0" * 64
    elif attack == "body":
        body = {"role": "owner"}
    elif attack == "query":
        url += "?token=fictional"
    elif attack == "bearer":
        supplied["Authorization"] = "Bearer fictional"
    elif attack in {"member", "recipient"}:
        c.opclient.cookies.set(
            "__Host-dpd_" + ("member_" if attack == "member" else "rb_") + c.org.hex, "fictional"
        )
    elif attack == "no_auth":
        c.opclient.cookies.delete("__Host-test_operator")
    elif attack == "wrong_review":
        url = PREFIX + "/reviews/" + str(uuid4()) + "/inspect"
    elif attack == "cross_site":
        supplied["Sec-Fetch-Site"] = "cross-site"
    elif attack == "duplicate_nonce":
        supplied["Cookie"] = (
            "__Host-test_operator="
            + c.operator_token
            + "; "
            + "; ".join(["__Host-dpd_opreview_" + c.org.hex + "=" + secrets.token_urlsafe(32)] * 2)
        )
    response = c.opclient.post(url, headers=supplied, json=body)
    assert response.status_code in {400, 401, 403, 422}
    private(response)
    c.review.inspect.assert_not_awaited()


@pytest.mark.parametrize("actor", ["wrong", "stale", "future"])
def test_review_requires_pinned_fresh_operator_before_storage(recipient_case, actor):
    c = recipient_case
    factory = Mock()
    review = InvitationOutcomeReview(
        factory,
        flow=c.flow,
        review_ids={c.org: frozenset({c.plan.enrollment.review_id})},
        clock=lambda: c.now,
    )
    operator = replace(
        c.operator,
        **(
            {"user_id": uuid4()}
            if actor == "wrong"
            else {"mfa_verified_at": c.now + timedelta(minutes=1 if actor == "future" else -6)}
        ),
    )
    with pytest.raises(AuthorizationError):
        review.plan(c.org, c.plan.enrollment.review_id, operator)
    factory.assert_not_called()


def test_operator_install_is_disabled_and_cannot_mount_without_exact_recipient_flow(operator_case):
    c = operator_case
    app = FastAPI()
    before = tuple(app.routes)
    assert not install_mock_operator_review(app)
    with pytest.raises(ValueError):
        install_mock_operator_review(app, **c.operator_options)
    assert tuple(app.routes) == before
