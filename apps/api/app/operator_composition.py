"""Explicit local durable operator review composition; no public credential issuance."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi import FastAPI

from apps.api.app.dependencies.operator_authentication import operator_authentication_dependency
from apps.api.app.operator_application import install_mock_operator_review
from core.security.account_contracts import Dependency, SessionFactory
from core.security.operator_session_review import ReviewedOperatorAccess
from core.security.recipient_flow import MockRecipientFlow
from database.repositories.invitation_outcomes import InvitationOutcomeReview
from database.repositories.operator_sessions import ReviewedOperatorSessions


@dataclass(frozen=True, slots=True)
class LocalOperatorReview:
    authentication: ReviewedOperatorSessions
    outcomes: InvitationOutcomeReview


def install_local_durable_operator_review(
    app: FastAPI,
    *,
    enabled: bool = False,
    environment: str = "production",
    factory: SessionFactory | None = None,
    flow: MockRecipientFlow | None = None,
    plans: Sequence[ReviewedOperatorAccess] = (),
    trusted_origins: Mapping[UUID, str] | None = None,
    get_organization: Dependency | None = None,
    rate_guard: Dependency | None = None,
    csrf_secret: bytes | None = None,
    clock: Callable[[], datetime] | None = None,
    page_enabled: bool = False,
) -> LocalOperatorReview | None:
    if (
        type(enabled) is not bool
        or type(page_enabled) is not bool
        or (page_enabled and not enabled)
    ):
        raise ValueError("Explicit local durable review settings required")
    if not enabled:
        return None
    if (
        environment not in {"development", "test"}
        or not callable(factory)
        or not isinstance(flow, MockRecipientFlow)
        or not plans
        or any(not isinstance(plan, ReviewedOperatorAccess) for plan in plans)
    ):
        raise ValueError("Explicit local storage, flow and reviewed access required")
    reviews: dict[UUID, set[UUID]] = {}
    for plan in plans:
        recipient = flow.redemption.review(plan.organization_id, plan.review_id).enrollment
        if (
            recipient.operator_id != plan.operator_id
            or recipient.reviewed_at != plan.reviewed_at
            or recipient.expires_at != plan.expires_at
        ):
            raise ValueError("Operator access must match the exact recipient review")
        reviews.setdefault(plan.organization_id, set()).add(plan.review_id)
    authentication = ReviewedOperatorSessions(
        factory, environment=environment, plans=plans, clock=clock
    )
    outcomes = InvitationOutcomeReview(
        factory,
        flow=flow,
        review_ids={org: frozenset(ids) for org, ids in reviews.items()},
        clock=clock,
    )
    if not callable(get_organization) or not callable(rate_guard):
        raise ValueError("Trusted routing and rate guard required")
    dependency = operator_authentication_dependency(
        authentication, get_organization=get_organization, trusted_origins=trusted_origins or {}
    )
    install_mock_operator_review(
        app,
        enabled=True,
        environment=environment,
        service=outcomes,
        trusted_origins=trusted_origins,
        get_organization=get_organization,
        get_operator=dependency,
        rate_guard=rate_guard,
        csrf_secret=csrf_secret,
        page_enabled=page_enabled,
    )
    return LocalOperatorReview(authentication, outcomes)
