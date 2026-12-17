"""Opt-in local operator inspection transport; no authentication fallback or access grants."""

import hashlib
import hmac
import math
import re
import secrets
from collections.abc import Mapping
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from apps.api.app.membership_http import PrivateMockAuthRoute, parse_mock_json
from apps.api.app.operator_review import operator_page
from core.security.account_contracts import Dependency
from core.security.oidc_verification import nonce_digest
from core.security.organization_setup import VerifiedSetupOperator
from database.repositories.invitation_outcomes import InvitationOutcomeReview

PREFIX = "/api/v1/membership-operator"
PAGE = "/operator/invitation-review/{review_id}"


class _Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def install_mock_operator_review(
    app: FastAPI,
    *,
    enabled: bool = False,
    environment: str = "production",
    service: InvitationOutcomeReview | None = None,
    trusted_origins: Mapping[UUID, str] | None = None,
    get_organization: Dependency | None = None,
    get_operator: Dependency | None = None,
    rate_guard: Dependency | None = None,
    csrf_secret: bytes | None = None,
    page_enabled: bool = False,
) -> bool:
    if (
        type(enabled) is not bool
        or type(page_enabled) is not bool
        or (page_enabled and not enabled)
    ):
        raise ValueError("Explicit local operator inspection settings required")
    if not enabled:
        return False
    if (
        environment not in {"development", "test"}
        or not isinstance(service, InvitationOutcomeReview)
        or not all(callable(fn) for fn in [get_organization, get_operator, rate_guard])
        or not isinstance(csrf_secret, bytes)
        or not 32 <= len(csrf_secret) <= 64
    ):
        raise ValueError(
            "Reviewed services, trusted operator authentication and dedicated CSRF key required"
        )
    if (
        app.middleware_stack is not None
        or getattr(app.state, "recipient_mock_flow", None) is not service.flow
        or getattr(app.state, "operator_review_installed", False)
        or any(
            getattr(route, "path", "").startswith(
                (PREFIX, "/operator/invitation-review", "/api/v1/auth/", "/api/v1/accounts")
            )
            for route in app.routes
        )
    ):
        raise ValueError(
            "Install once with the exact reviewed recipient flow before startup and legacy cutover"
        )
    origins = dict(trusted_origins or {})
    if set(origins) != service.organizations:
        raise ValueError("Exact reviewed organization origins required")
    for org, origin in origins.items():
        if (
            not isinstance(origin, str)
            or not origin.isascii()
            or service.flow.exchanges[org].config.provider.redirect_uri
            != origin + "/api/v1/membership-recipient/callback"
        ):
            raise ValueError("Exact trusted recipient origin required")
    router = APIRouter(
        prefix=PREFIX, route_class=PrivateMockAuthRoute, dependencies=[Depends(rate_guard)]
    )
    pages = APIRouter(route_class=PrivateMockAuthRoute, dependencies=[Depends(rate_guard)])

    def identifier(value: str) -> UUID:
        result = UUID(value)
        if str(result) != value:
            raise HTTPException(400)
        return result

    def context(request: Request, org: UUID) -> str:
        origin = origins.get(org)
        if (
            origin is None
            or f"{request.url.scheme}://{request.url.netloc}" != origin
            or request.query_params
            or request.headers.getlist("authorization")
        ):
            raise HTTPException(401)
        if request.headers.getlist("sec-fetch-site") not in ([], ["none"], ["same-origin"]):
            raise HTTPException(403)
        headers = request.headers.getlist("cookie")
        if len(headers) > 1:
            raise HTTPException(401)
        forbidden = {
            "__Host-account_session",
            "account_session_local",
            "dubai_portal_session",
            "__Host-dpd_member_" + org.hex,
            "__Host-dpd_rb_" + org.hex,
            "__Host-dpd_ri_" + org.hex,
            "__Host-dpd_rc_" + org.hex,
        }
        if any(
            item.strip().partition("=")[0] in forbidden
            for header in headers
            for item in header.split(";")
        ):
            raise HTTPException(400)
        return origin

    def cookie(request: Request, org: UUID) -> str:
        name = "__Host-dpd_opreview_" + org.hex
        values = [
            item.strip().partition("=")[2]
            for header in request.headers.getlist("cookie")
            for item in header.split(";")
            if item.strip().partition("=")[0] == name
        ]
        if len(values) != 1:
            raise HTTPException(401)
        nonce_digest(values[0])
        return values[0]

    def csrf(org: UUID, review: UUID, actor: VerifiedSetupOperator, binding: str) -> str:
        if not isinstance(actor, VerifiedSetupOperator):
            raise HTTPException(401)
        return hmac.new(
            csrf_secret,
            (
                "operator-review-v1|"
                + origins[org]
                + "|"
                + str(org)
                + "|"
                + str(review)
                + "|"
                + str(actor.user_id)
                + "|"
                + actor.mfa_verified_at.isoformat()
                + "|"
                + binding
            ).encode("ascii"),
            hashlib.sha256,
        ).hexdigest()

    @router.post("/reviews/{review_id}/inspect")
    async def inspect(
        request: Request,
        review_id: str,
        org: UUID = Depends(get_organization),
        actor: VerifiedSetupOperator = Depends(get_operator),
    ) -> Response:
        origin = context(request, org)
        if request.headers.getlist("origin") != [origin] or request.headers.getlist(
            "sec-fetch-site"
        ) not in ([], ["same-origin"]):
            raise HTTPException(403)
        review = identifier(review_id)
        service.plan(org, review, actor)
        binding = cookie(request, org)
        supplied = request.headers.getlist("x-csrf-token")
        if (
            len(supplied) != 1
            or re.fullmatch(r"[0-9a-f]{64}", supplied[0]) is None
            or not hmac.compare_digest(supplied[0], csrf(org, review, actor, binding))
        ):
            raise HTTPException(403)
        await parse_mock_json(request, _Empty)
        return JSONResponse(await service.inspect(org, review, actor))

    if page_enabled:

        @pages.get(PAGE, include_in_schema=False)
        async def page(
            request: Request,
            review_id: str,
            org: UUID = Depends(get_organization),
            actor: VerifiedSetupOperator = Depends(get_operator),
        ) -> Response:
            context(request, org)
            review = identifier(review_id)
            await service.authorize(org, review, actor)
            plan = service.plan(org, review, actor)
            binding = secrets.token_urlsafe(32)
            lifetime = math.floor(
                (
                    min(plan.enrollment.expires_at, actor.mfa_verified_at + timedelta(minutes=5))
                    - service.now()
                ).total_seconds()
            )
            if not 1 <= lifetime <= 300:
                raise HTTPException(401)
            response = operator_page(review, org, csrf(org, review, actor, binding))
            response.set_cookie(
                "__Host-dpd_opreview_" + org.hex,
                binding,
                max_age=lifetime,
                path="/",
                secure=True,
                httponly=True,
                samesite="lax",
            )
            return response

    app.include_router(router)
    if page_enabled:
        app.include_router(pages)
    app.state.operator_review_installed = True
    return True
