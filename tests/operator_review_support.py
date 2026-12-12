"""Explicit synthetic operator authentication for isolated test compositions only."""

import secrets

from apps.api.app.dependencies.operator_authentication import operator_authentication_dependency
from apps.api.app.operator_application import install_mock_operator_review
from apps.api.app.operator_composition import install_local_durable_operator_review
from core.security.operator_authentication import MockOperatorSessions
from core.security.operator_session_review import ReviewedOperatorAccess
from database.repositories.invitation_outcomes import InvitationOutcomeReview


def install_operator_fixture(apps, flow, plans, factory, origins, actor, clock):
    service = InvitationOutcomeReview(
        factory,
        flow=flow,
        review_ids={org: frozenset({plan.enrollment.review_id}) for org, plan in plans.items()},
        clock=clock,
    )
    authentication = MockOperatorSessions(
        environment="test", organizations=frozenset(apps), clock=clock
    )
    tokens = {org: authentication.seed(org, actor()) for org in apps}

    for org, app in apps.items():
        install_mock_operator_review(
            app,
            enabled=True,
            environment="test",
            service=service,
            trusted_origins=origins,
            get_organization=lambda org=org: org,
            get_operator=operator_authentication_dependency(
                authentication, get_organization=lambda org=org: org, trusted_origins=origins
            ),
            rate_guard=lambda: None,
            csrf_secret=secrets.token_bytes(32),
            page_enabled=True,
        )
        app.state.operator_mock_authentication = authentication
    return service, tokens


def install_durable_operator_fixture(apps, flow, plans, factory, origins, actor, platform, clock):
    access = [
        ReviewedOperatorAccess(
            plan.enrollment.review_id,
            actor.user_id,
            platform,
            org,
            plan.enrollment.reviewed_at,
            plan.enrollment.expires_at,
        )
        for org, plan in plans.items()
    ]
    compositions = {}
    for org, app in apps.items():
        compositions[org] = install_local_durable_operator_review(
            app,
            enabled=True,
            environment="test",
            factory=factory,
            flow=flow,
            plans=access,
            trusted_origins=origins,
            get_organization=lambda org=org: org,
            rate_guard=lambda: None,
            csrf_secret=secrets.token_bytes(32),
            clock=clock,
            page_enabled=True,
        )
    return compositions, access
