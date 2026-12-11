"""Explicit local durable composition guards; no storage or provider calls."""

from dataclasses import replace
from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api.app.membership_application import install_mock_membership_auth
from apps.api.app.operator_application import PAGE, PREFIX
from apps.api.app.operator_composition import install_local_durable_operator_review
from apps.api.app.recipient_application import install_mock_recipient_auth
from core.exceptions.errors import AuthorizationError
from core.security.operator_session_review import ReviewedOperatorAccess
from database.repositories.operator_sessions import ReviewedOperatorSessions
from tests.test_oidc_callback import callback_case as callback_case
from tests.test_oidc_callback import route_case as route_case
from tests.unit.test_recipient_flow import ORIGIN
from tests.unit.test_recipient_flow import recipient_case as recipient_case


@pytest.fixture
def composition_case(recipient_case):
    c = recipient_case
    c.access = ReviewedOperatorAccess(
        c.plan.enrollment.review_id,
        c.operator.user_id,
        uuid4(),
        c.org,
        c.plan.enrollment.reviewed_at,
        c.plan.enrollment.expires_at,
    )
    c.factory = Mock()
    c.app = FastAPI()
    install_mock_membership_auth(c.app, **c.normal.options)
    install_mock_recipient_auth(c.app, **c.options)
    c.composition_options = dict(
        enabled=True,
        environment="test",
        factory=c.factory,
        flow=c.flow,
        plans=[c.access],
        trusted_origins={c.org: ORIGIN},
        get_organization=lambda: c.org,
        rate_guard=lambda: None,
        csrf_secret=b"x" * 32,
        clock=lambda: c.now,
        page_enabled=True,
    )
    return c


def test_default_is_absent_and_explicit_composition_has_no_credential_issuance_route(
    composition_case,
):
    c = composition_case
    before = tuple(c.app.routes)
    assert install_local_durable_operator_review(c.app) is None and tuple(c.app.routes) == before
    result = install_local_durable_operator_review(c.app, **c.composition_options)
    assert isinstance(result.authentication, ReviewedOperatorSessions)
    assert result.outcomes.flow is c.flow
    paths = set(c.app.openapi()["paths"])
    assert PREFIX + "/reviews/{review_id}/inspect" in paths
    assert not any(
        path.startswith(PREFIX) and path != PREFIX + "/reviews/{review_id}/inspect"
        for path in paths
    )
    with TestClient(c.app, base_url=ORIGIN) as client:
        assert client.get(PAGE.replace("{review_id}", str(c.access.review_id))).status_code == 401
    c.factory.assert_not_called()


@pytest.mark.parametrize(
    "mismatch", ["operator", "review", "organization", "reviewed_at", "expires_at"]
)
def test_review_must_match_exact_recipient_authority_without_partial_install(
    composition_case, mismatch
):
    c = composition_case
    changes = {
        "operator": {"operator_id": uuid4()},
        "review": {"review_id": uuid4()},
        "organization": {"organization_id": uuid4()},
        "reviewed_at": {"reviewed_at": c.access.reviewed_at - timedelta(seconds=1)},
        "expires_at": {"expires_at": c.access.expires_at + timedelta(seconds=1)},
    }
    before = tuple(c.app.routes)
    with pytest.raises((ValueError, AuthorizationError)):
        install_local_durable_operator_review(
            c.app, **{**c.composition_options, "plans": [replace(c.access, **changes[mismatch])]}
        )
    assert tuple(c.app.routes) == before
    c.factory.assert_not_called()


@pytest.mark.parametrize(
    "setting",
    [
        "production",
        "missing_flow",
        "missing_factory",
        "missing_origin",
        "missing_routing",
        "missing_rate",
        "missing_csrf",
        "wrong_flow",
        "duplicate",
    ],
)
def test_incomplete_or_unsafe_composition_never_mounts_routes(composition_case, setting):
    c = composition_case
    options = dict(c.composition_options)
    if setting == "production":
        options["environment"] = "production"
    elif setting == "missing_flow":
        options["flow"] = None
    elif setting == "missing_factory":
        options["factory"] = None
    elif setting == "missing_origin":
        options["trusted_origins"] = {}
    elif setting == "missing_routing":
        options["get_organization"] = None
    elif setting == "missing_rate":
        options["rate_guard"] = None
    elif setting == "missing_csrf":
        options["csrf_secret"] = None
    elif setting == "wrong_flow":
        c.app.state.recipient_mock_flow = None
    else:
        options["plans"] = [c.access, c.access]
    before = tuple(c.app.routes)
    with pytest.raises(ValueError):
        install_local_durable_operator_review(c.app, **options)
    assert tuple(c.app.routes) == before
    c.factory.assert_not_called()


def test_page_remains_opt_in_and_reinstallation_is_rejected(composition_case):
    c = composition_case
    install_local_durable_operator_review(c.app, **{**c.composition_options, "page_enabled": False})
    with TestClient(c.app, base_url=ORIGIN) as client:
        assert client.get(PAGE.replace("{review_id}", str(c.access.review_id))).status_code == 404
    before = tuple(c.app.routes)
    with pytest.raises(ValueError):
        install_local_durable_operator_review(c.app, **c.composition_options)
    assert tuple(c.app.routes) == before


@pytest.mark.parametrize("enabled,page", [(False, True), (1, False), (True, 1)])
def test_boolean_opt_in_is_required(enabled, page):
    with pytest.raises(ValueError):
        install_local_durable_operator_review(FastAPI(), enabled=enabled, page_enabled=page)
