"""Opt-in mock recipient HTTP transport. Never installed by main or production profiles."""

import hashlib
import hmac
import math
import re
import secrets
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.api.app.membership_http import PrivateMockAuthRoute, parse_mock_json
from apps.api.app.recipient_review import review_response
from core.security.account_contracts import Dependency
from core.security.oidc_verification import nonce_digest
from core.security.organization_membership import valid_id
from core.security.organization_setup import VerifiedSetupOperator, aware
from core.security.recipient_flow import MockRecipientFlow

PREFIX = "/api/v1/membership-recipient"


class _Start(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    review_id: str = Field(min_length=36, max_length=36)
    token: str = Field(min_length=43, max_length=43)


class _Accept(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    token: str = Field(min_length=43, max_length=43)


def install_mock_recipient_auth(
    app: FastAPI,
    *,
    enabled: bool = False,
    environment: str = "production",
    flow: MockRecipientFlow | None = None,
    trusted_origins: Mapping[UUID, str] | None = None,
    get_organization: Dependency | None = None,
    get_operator: Dependency | None = None,
    rate_guard: Dependency | None = None,
    csrf_secret: bytes | None = None,
    landing_path: str = "/recipient-review",
    review_page_enabled: bool = False,
    clock: Callable[[], datetime] | None = None,
) -> bool:
    if type(review_page_enabled) is not bool or (review_page_enabled and not enabled):
        raise ValueError("Review page requires explicit enabled mock transport")
    if type(enabled) is not bool:
        raise ValueError("Explicit recipient transport setting required")
    if not enabled:
        return False
    if (
        environment not in {"development", "test"}
        or not isinstance(flow, MockRecipientFlow)
        or not all(callable(fn) for fn in (get_organization, get_operator, rate_guard))
        or not isinstance(csrf_secret, bytes)
        or not 32 <= len(csrf_secret) <= 64
    ):
        raise ValueError(
            "Reviewed mock recipient services, routing and dedicated CSRF secret required"
        )
    if (
        app.middleware_stack is not None
        or getattr(app.state, "membership_mock_flow", None) is not flow.normal_flow
        or getattr(app.state, "recipient_mock_installed", False)
        or any(
            getattr(route, "path", "").startswith((PREFIX, "/api/v1/auth/", "/api/v1/accounts"))
            for route in app.routes
        )
    ):
        raise ValueError(
            "Install once with the reviewed member flow before startup and legacy cutover"
        )
    if (
        not isinstance(landing_path, str)
        or not landing_path.startswith("/")
        or landing_path.startswith("//")
        or any(
            c not in "/abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
            for c in landing_path
        )
    ):
        raise ValueError("Fixed local recipient landing path required")
    if review_page_enabled and (
        landing_path == "/"
        or landing_path.startswith("/api/")
        or any(getattr(route, "path", None) == landing_path for route in app.routes)
    ):
        raise ValueError("Separate unoccupied local review page path required")
    origins = dict(trusted_origins or {})
    if set(origins) != set(flow.exchanges):
        raise ValueError("Every recipient organization requires an exact origin")
    for org, origin in origins.items():
        valid_id(org)
        if (
            not isinstance(origin, str)
            or not origin.isascii()
            or origin != "https://" + urlsplit(origin).netloc
            or flow.exchanges[org].config.provider.redirect_uri != origin + PREFIX + "/callback"
        ):
            raise ValueError("Exact HTTPS recipient callback required")
    now = clock or (lambda: datetime.now(UTC))
    router = APIRouter(
        prefix=PREFIX, route_class=PrivateMockAuthRoute, dependencies=[Depends(rate_guard)]
    )

    def names(org: UUID) -> tuple[str, str, str]:
        return ("__Host-dpd_rb_" + org.hex, "__Host-dpd_ri_" + org.hex, "__Host-dpd_rc_" + org.hex)

    def context(request: Request, org: UUID) -> str:
        valid_id(org)
        origin = origins.get(org)
        if (
            origin is None
            or f"{request.url.scheme}://{request.url.netloc}" != origin
            or request.headers.getlist("authorization")
        ):
            raise HTTPException(401)
        for header in request.headers.getlist("cookie"):
            if any(
                part.strip().partition("=")[0]
                in {
                    "__Host-account_session",
                    "account_session_local",
                    "dubai_portal_session",
                    "__Host-dpd_member_" + org.hex,
                }
                for part in header.split(";")
            ):
                raise HTTPException(400)
        return origin

    def cookie(request: Request, name: str, *, opaque: bool = True) -> str | None:
        headers = request.headers.getlist("cookie")
        values = [
            part.strip().partition("=")[2]
            for header in headers
            for part in header.split(";")
            if part.strip().partition("=")[0] == name
        ]
        if len(headers) > 1 or len(values) > 1:
            raise HTTPException(401)
        if not values:
            return None
        if opaque:
            nonce_digest(values[0])
        return values[0]

    def csrf(org: UUID, state: str, browser: str) -> str:
        return hmac.new(
            csrf_secret,
            f"recipient-accept-v1|{origins[org]}|{org}|{state}|{browser}".encode("ascii"),
            hashlib.sha256,
        ).hexdigest()

    def same_origin(request: Request, origin: str) -> None:
        if request.headers.getlist("origin") != [origin] or request.headers.getlist(
            "sec-fetch-site"
        ) not in ([], ["same-origin"]):
            raise HTTPException(403)

    def set_cookie(response: Response, name: str, value: str, lifetime: int) -> None:
        if not 1 <= lifetime <= 300:
            raise HTTPException(401)
        response.set_cookie(
            name, value, max_age=lifetime, path="/", secure=True, httponly=True, samesite="lax"
        )

    @router.post("/start")
    async def start(request: Request, org: UUID = Depends(get_organization)) -> Response:
        origin = context(request, org)
        same_origin(request, origin)
        if request.headers.getlist("x-dpd-recipient") != ["1"]:
            raise HTTPException(403)
        body = await parse_mock_json(request, _Start)
        review_id = UUID(body.review_id)
        if str(review_id) != body.review_id:
            raise HTTPException(422)
        browser_name, state_name, code_name = names(org)
        browser = cookie(request, browser_name) or secrets.token_urlsafe(32)
        url, state = await flow.start(org, browser, review_id, body.token)
        row = await flow.inspect(org, state, browser)
        response = JSONResponse({"mode": "mock", "authorization_url": url})
        lifetime = math.floor((row["expires_at"] - aware(now())).total_seconds())
        set_cookie(response, browser_name, browser, lifetime)
        set_cookie(response, state_name, state, lifetime)
        response.delete_cookie(code_name, path="/", secure=True, httponly=True, samesite="lax")
        return response

    @router.get("/callback")
    async def callback(request: Request, org: UUID = Depends(get_organization)) -> Response:
        context(request, org)
        if len(request.scope.get("query_string", b"")) > 8192:
            raise HTTPException(400)
        params = request.query_params
        if set(params) != {"state", "code", "iss"} or any(
            len(params.getlist(key)) != 1 for key in params
        ):
            raise HTTPException(401)
        browser_name, state_name, code_name = names(org)
        browser = cookie(request, browser_name)
        if browser is None:
            raise HTTPException(401)
        sealed, row = await flow.receive(
            org, params["state"], browser, params["iss"], params["code"]
        )
        response = RedirectResponse(landing_path, status_code=303)
        lifetime = math.floor((row["expires_at"] - aware(now())).total_seconds())
        set_cookie(response, state_name, params["state"], lifetime)
        set_cookie(response, code_name, sealed, lifetime)
        return response

    async def current(request: Request, org: UUID) -> tuple[str, str]:
        origin = context(request, org)
        if request.headers.getlist("origin") not in ([], [origin]) or request.headers.getlist(
            "sec-fetch-site"
        ) not in ([], ["same-origin"]):
            raise HTTPException(403)
        browser_name, state_name, _code = names(org)
        browser, state = cookie(request, browser_name), cookie(request, state_name)
        if browser is None or state is None:
            raise HTTPException(401)
        return state, browser

    @router.get("/intent")
    async def intent(request: Request, org: UUID = Depends(get_organization)) -> Response:
        if request.query_params:
            raise HTTPException(400)
        state, browser = await current(request, org)
        row = await flow.inspect(org, state, browser)
        return JSONResponse(
            {
                "mode": "mock",
                "status": row["status"],
                "expires_at": row["expires_at"].isoformat(),
                "csrf_token": csrf(org, state, browser),
            }
        )

    @router.post("/accept")
    async def accept(
        request: Request,
        org: UUID = Depends(get_organization),
        operator: VerifiedSetupOperator = Depends(get_operator),
    ) -> Response:
        origin = context(request, org)
        same_origin(request, origin)
        state, browser = await current(request, org)
        supplied = request.headers.getlist("x-csrf-token")
        if (
            len(supplied) != 1
            or re.fullmatch(r"[0-9a-f]{64}", supplied[0]) is None
            or not hmac.compare_digest(supplied[0], csrf(org, state, browser))
        ):
            raise HTTPException(403)
        body = await parse_mock_json(request, _Accept)
        sealed = cookie(request, names(org)[2], opaque=False)
        if sealed is None:
            raise HTTPException(401)
        await flow.accept(org, state, browser, sealed, body.token, operator)
        response = JSONResponse(
            {"mode": "mock", "status": "accepted", "next": "fresh_member_sign_in"}
        )
        for name in names(org):
            response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")
        return response

    if review_page_enabled:
        page_router = APIRouter(
            route_class=PrivateMockAuthRoute, dependencies=[Depends(rate_guard)]
        )

        @page_router.get(landing_path, include_in_schema=False)
        async def review_page(request: Request, org: UUID = Depends(get_organization)) -> Response:
            context(request, org)
            if request.query_params:
                raise HTTPException(400)
            return review_response()

        app.include_router(page_router)

    app.include_router(router)
    app.state.recipient_mock_flow = flow
    app.state.recipient_mock_installed = True
    return True
