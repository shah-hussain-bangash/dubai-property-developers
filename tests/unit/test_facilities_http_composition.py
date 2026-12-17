"""Explicit Facilities HTTP opt-in; existing mock-auth composition stays unchanged."""

import os
from unittest.mock import Mock

import pytest
from fastapi import FastAPI

from apps.api.app.facilities_http import create_mock_facilities_routes
from apps.api.app.membership_application import install_mock_membership_auth
from core.security.job_encryption import JobEnvelopeCipher
from database.repositories.membership_sessions import MembershipSessions
from tests.test_oidc_callback import callback_case as callback_case
from tests.test_oidc_callback import route_case as route_case


@pytest.mark.parametrize("flag", [True, 1, "true", None])
def test_repairs_cannot_be_enabled_without_explicit_facilities_composition(route_case, flag):
    with pytest.raises(ValueError, match="Repairs"):
        install_mock_membership_auth(
            FastAPI(), **route_case.options, facilities_repairs_enabled=flag
        )


def test_explicit_repair_composition_forwards_existing_cipher_and_registers_only_local_forms(
    route_case,
):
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
        facilities_workspace_enabled=True,
        facilities_repairs_enabled=True,
        facilities_reference_cipher=JobEnvelopeCipher({"test": os.urandom(32)}, "test"),
        sessions=sessions,
        csrf_secret=b"synthetic-test-csrf-secret-32bytes",
    )
    paths = app.openapi()["paths"]
    prefix = "/api/v1/membership-auth/facilities"
    assert paths[prefix + "/repairs/workspace"].keys() == {"get"}
    assert paths[prefix + "/incidents/{incident_id}/repair-view"].keys() == {"get"}
    assert paths[prefix + "/incidents/{incident_id}/repair-submissions"].keys() == {"post"}
    assert paths[prefix + "/incidents/{incident_id}/repair-verdicts"].keys() == {"post"}
    assert prefix + "/incidents/{incident_id}/reference-delivery" not in paths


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


@pytest.mark.parametrize("setup_enabled", [False, True])
def test_explicit_durable_composition_installs_only_intake_routes(route_case, setup_enabled):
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
        facilities_setup_routes_enabled=setup_enabled,
        facilities_workspace_enabled=setup_enabled,
        sessions=sessions,
        csrf_secret=b"synthetic-test-csrf-secret-32bytes",
    )
    paths = {path for path in app.openapi()["paths"] if "facilities" in path}
    expected = {
        "/api/v1/membership-auth/facilities/incidents",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/revision",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/history",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/assessment",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/decision",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/workers",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/work-order",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/assignment-review",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/reference-tracking",
        "/api/v1/membership-auth/facilities/incidents/{incident_id}/details",
        "/api/v1/membership-auth/facilities/directory/locations",
    }
    if setup_enabled:
        expected |= {
            "/api/v1/membership-auth/facilities/workspace",
            "/api/v1/membership-auth/facilities/entry",
            "/api/v1/membership-auth/facilities/setup/locations",
            "/api/v1/membership-auth/facilities/setup/workspace",
            "/api/v1/membership-auth/facilities/setup/locations/new",
            "/api/v1/membership-auth/facilities/setup/permissions",
            "/api/v1/membership-auth/facilities/setup/grants",
            "/api/v1/membership-auth/facilities/setup/members",
            "/api/v1/membership-auth/facilities/setup/access/{user_id}/{location_id}/{permission}",
            "/api/v1/membership-auth/facilities/setup/grants/{user_id}/{location_id}/{permission}",
        }
    assert paths == expected
    assert set(
        app.openapi()["paths"][
            "/api/v1/membership-auth/facilities/incidents/{incident_id}/reference-tracking"
        ]
    ) == {"get"}
    with pytest.raises(ValueError, match="Install once"):
        install_mock_membership_auth(app, **c.options)


def test_router_requires_durable_repository():
    with pytest.raises(ValueError, match="Durable"):
        create_mock_facilities_routes(store=object(), get_actor=lambda: None)


@pytest.mark.parametrize("flag", [1, "true", None])
def test_setup_requires_boolean_opt_in(route_case, flag):
    with pytest.raises(ValueError, match="setup"):
        install_mock_membership_auth(
            FastAPI(), **route_case.options, facilities_setup_routes_enabled=flag
        )


def test_setup_cannot_be_enabled_without_intake(route_case):
    with pytest.raises(ValueError, match="explicit intake"):
        install_mock_membership_auth(
            FastAPI(), **route_case.options, facilities_setup_routes_enabled=True
        )


@pytest.mark.parametrize("flag", [1, "true", None])
def test_workspace_requires_boolean_opt_in(route_case, flag):
    with pytest.raises(ValueError, match="workspace"):
        install_mock_membership_auth(
            FastAPI(), **route_case.options, facilities_workspace_enabled=flag
        )


def test_workspace_cannot_be_enabled_without_intake(route_case):
    with pytest.raises(ValueError, match="explicit intake"):
        install_mock_membership_auth(
            FastAPI(), **route_case.options, facilities_workspace_enabled=True
        )
