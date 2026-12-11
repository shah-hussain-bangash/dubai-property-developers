"""Explicit synthetic operator authentication for isolated test compositions only."""

import hmac
import secrets

from fastapi import HTTPException, Request

from apps.api.app.operator_application import install_mock_operator_review
from core.security.oidc_verification import nonce_digest
from database.repositories.invitation_outcomes import InvitationOutcomeReview


def install_operator_fixture(apps, flow, plans, factory, origins, actor, clock):
    service = InvitationOutcomeReview(
        factory,
        flow=flow,
        review_ids={org: frozenset({plan.enrollment.review_id}) for org, plan in plans.items()},
        clock=clock,
    )
    tokens = {org: secrets.token_urlsafe(32) for org in apps}

    def authentication(org):
        def operator(request: Request):
            name = "__Host-dpd_operator_" + org.hex
            values = [
                part.strip().partition("=")[2]
                for header in request.headers.getlist("cookie")
                for part in header.split(";")
                if part.strip().partition("=")[0] == name
            ]
            if len(values) != 1:
                raise HTTPException(401)
            nonce_digest(values[0])
            if not hmac.compare_digest(values[0], tokens[org]):
                raise HTTPException(401)
            return actor()

        return operator

    for org, app in apps.items():
        install_mock_operator_review(
            app,
            enabled=True,
            environment="test",
            service=service,
            trusted_origins=origins,
            get_organization=lambda org=org: org,
            get_operator=authentication(org),
            rate_guard=lambda: None,
            csrf_secret=secrets.token_bytes(32),
            page_enabled=True,
        )
    return service, tokens
