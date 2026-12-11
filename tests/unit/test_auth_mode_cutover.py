"""Mutually exclusive composition, using the existing realistic mock service fixtures."""

import pytest

from apps.api.app.browser_application import install_browser_auth
from apps.api.app.membership_application import PREFIX, install_mock_membership_auth
from tests.test_oidc_callback import callback_case as callback_case
from tests.test_oidc_callback import route_case as route_case
from tests.unit.test_browser_application import setup as legacy_setup


def test_membership_first_rejects_legacy_install_without_partial_mutation(route_case):
    c = route_case
    _app, options, *_ = legacy_setup()
    routes, middleware = list(c.app.routes), list(c.app.user_middleware)
    with pytest.raises(ValueError, match="explicit legacy authentication cutover"):
        install_browser_auth(c.app, **options)
    assert c.app.routes == routes and c.app.user_middleware == middleware
    assert not getattr(c.app.state, "browser_auth_installed", False)


def test_legacy_first_rejects_membership_install_without_partial_mutation(route_case):
    app, options, *_ = legacy_setup()
    install_browser_auth(app, **options)
    routes, middleware = list(app.routes), list(app.user_middleware)
    with pytest.raises(ValueError, match="legacy auth cutover"):
        install_mock_membership_auth(app, **route_case.options)
    assert app.routes == routes and app.user_middleware == middleware
    assert not getattr(app.state, "membership_mock_auth_installed", False)


def test_unmarked_membership_route_also_blocks_legacy_installer():
    app, options, *_ = legacy_setup()
    app.add_api_route(PREFIX + "/callback", lambda: {})
    routes = list(app.routes)
    with pytest.raises(ValueError, match="explicit legacy authentication cutover"):
        install_browser_auth(app, **options)
    assert app.routes == routes and app.user_middleware == []


def test_disabled_installers_preserve_existing_other_mode(route_case):
    c = route_case
    routes = list(c.app.routes)
    assert install_browser_auth(c.app) is False and c.app.routes == routes
    app, options, *_ = legacy_setup()
    install_browser_auth(app, **options)
    routes = list(app.routes)
    assert install_mock_membership_auth(app) is False and app.routes == routes
