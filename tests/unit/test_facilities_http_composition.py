"""Explicit Facilities HTTP opt-in; existing mock-auth composition stays unchanged."""

from unittest.mock import Mock

import pytest
from fastapi import FastAPI

from apps.api.app.facilities_http import create_mock_facilities_routes
from apps.api.app.membership_application import install_mock_membership_auth
from database.repositories.membership_sessions import MembershipSessions
from tests.test_oidc_callback import callback_case as callback_case
from tests.test_oidc_callback import route_case as route_case


def test_disabled_does_not_install_routes():
    app = FastAPI()
    assert install_mock_membership_auth(app) is False
    assert not any("facilities" in path for path in app.openapi()["paths"])


def test_facilities_remains_absent_without_additional_opt_in(route_case):
    assert not any("facilities" in path for path in route_case.app.openapi()["paths"])


@pytest.mark.parametrize("flag", [1, "true", None])
def test_non_boolean_opt_in_rejected(route_case, flag):
    with pytest.raises(ValueError, match="Facilities"):
        install_mock_membership_auth(
            FastAPI(), **route_case.options, facilities_routes_enabled=flag
        )


def test_facilities_cannot_use_mock_or_missing_session_store(route_case):
    with pytest.raises(ValueError, match="durable"):
        install_mock_membership_auth(
            FastAPI(), **route_case.options, facilities_routes_enabled=True
        )


def test_explicit_durable_composition_installs_only_intake_routes(route_case):
    c = route_case
    sessions = MembershipSessions(
        Mock(), trusted_issuers={c.org: frozenset({c.flow.exchanges[c.org].config.provider.issuer})}
    )
    c.flow._sessions = sessions
    app = FastAPI()
    assert install_mock_membership_auth(
        app,
        **c.options,
        session_routes_enabled=True,
        facilities_routes_enabled=True,
        sessions=sessions,
        csrf_secret=b"synthetic-test-csrf-secret-32bytes",
    )
    paths = {path for path in app.openapi()["paths"] if "facilities" in path}
    assert paths == {
        "/api/v1/membership-auth/facilities/incidents",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/revision",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/details",
    }
    with pytest.raises(ValueError, match="Install once"):
        install_mock_membership_auth(app, **c.options)


def test_router_requires_durable_repository():
    with pytest.raises(ValueError, match="Durable"):
        create_mock_facilities_routes(store=object(), get_actor=lambda: None)
