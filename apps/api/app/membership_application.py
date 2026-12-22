"""Explicit development/test-only mock membership callback routes; never auto-mounted."""

from __future__ import annotations

import asyncio
import math
import secrets
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from types import MappingProxyType
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from apps.api.app.dependencies.membership_browser import (
    MembershipBrowserSessions,
    create_mock_membership_transport,
)
from apps.api.app.facilities_entry import entry_page
from apps.api.app.facilities_http import create_mock_facilities_routes
from apps.api.app.membership_http import PrivateMockAuthRoute
from apps.api.app.membership_management import create_mock_membership_management
from core.security.account_contracts import Dependency
from core.security.job_encryption import JobEnvelopeCipher
from core.security.oidc_callback import MockOIDCCallbackFlow, trusted_endpoint
from core.security.oidc_verification import nonce_digest
from core.security.organization_membership import valid_id
from core.security.organization_setup import aware
from database.repositories.membership_sessions import MembershipSessions
from integrations.maintenance.client import ReferenceMaintenanceClient

PREFIX = "/api/v1/membership-auth"


def install_mock_membership_auth(
    app: FastAPI,
    *,
    enabled: bool = False,
    environment: str = "production",
    flow: MockOIDCCallbackFlow | None = None,
    trusted_origins: Mapping[UUID, str] | None = None,
    get_organization: Dependency | None = None,
    rate_guard: Dependency | None = None,
    post_login_path: str = "/",
    session_routes_enabled: bool = False,
    membership_routes_enabled: bool = False,
    facilities_routes_enabled: bool = False,
    facilities_setup_routes_enabled: bool = False,
    facilities_workspace_enabled: bool = False,
    facilities_reference_cipher: JobEnvelopeCipher | None = None,
    facilities_reference_receivers: Mapping[UUID, ReferenceMaintenanceClient] | None = None,
    facilities_repairs_enabled: bool = False,
    sessions: MembershipBrowserSessions | None = None,
    csrf_secret: bytes | None = None,
    clock: Callable[[], datetime] | None = None,
) -> bool:
    if type(enabled) is not bool:
        raise ValueError("Explicit mock authentication setting required")
    if not enabled:
        return False
    if (
        environment not in {"development", "test"}
        or not isinstance(flow, MockOIDCCallbackFlow)
        or not callable(get_organization)
        or not callable(rate_guard)
    ):
        raise ValueError("Reviewed development/test mock services and routing required")
    if (
        app.middleware_stack is not None
        or getattr(app.state, "membership_mock_auth_installed", False)
        or getattr(app.state, "browser_auth_installed", False)
    ):
        raise ValueError("Install once before startup, after reviewing legacy auth cutover")
    if any(
        getattr(route, "path", "").startswith((PREFIX, "/api/v1/auth/", "/api/v1/accounts"))
        for route in app.routes
    ):
        raise ValueError("Conflicting or legacy authentication routes require explicit cutover")
    if (
        not isinstance(post_login_path, str)
        or not post_login_path.startswith("/")
        or post_login_path.startswith("//")
        or any(
            c not in "/abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
            for c in post_login_path
        )
    ):
        raise ValueError("Fixed local landing path required")
    origins = {}
    for org, origin in (trusted_origins or {}).items():
        valid_id(org)
        trusted_endpoint(origin)
        parsed = urlsplit(origin)
        if origin != f"https://{parsed.netloc}":
            raise ValueError("Exact HTTPS origin without path required")
        exchange = flow.exchanges.get(org)
        if (
            exchange is None
            or exchange.config.provider.redirect_uri != origin + PREFIX + "/callback"
        ):
            raise ValueError("Callback URI must match exact trusted origin and route")
        origins[org] = origin
    if not origins or set(origins) != set(flow.exchanges):
        raise ValueError("Every mock organization requires an exact origin")
    if type(session_routes_enabled) is not bool:
        raise ValueError("Explicit membership session setting required")
    transport = None
    if session_routes_enabled:
        if sessions is None or csrf_secret is None or flow.session_issuer is not sessions:
            raise ValueError("Use the callback issuer for membership session services")
        transport = create_mock_membership_transport(
            sessions=sessions,
            trusted_origins=origins,
            csrf_secret=csrf_secret,
            get_organization=get_organization,
            rate_guard=rate_guard,
            clock=clock,
            workspace_navigation_enabled=facilities_workspace_enabled,
        )
    elif sessions is not None or csrf_secret is not None:
        raise ValueError("Session services require explicit transport opt-in")
    if type(membership_routes_enabled) is not bool:
        raise ValueError("Explicit membership management setting required")
    if type(facilities_routes_enabled) is not bool:
        raise ValueError("Explicit local Facilities route setting required")
    if type(facilities_setup_routes_enabled) is not bool:
        raise ValueError("Explicit local Facilities setup setting required")
    if facilities_setup_routes_enabled and not facilities_routes_enabled:
        raise ValueError("Facilities setup requires explicit intake route opt-in")
    if type(facilities_workspace_enabled) is not bool:
        raise ValueError("Explicit local Facilities workspace setting required")
    if facilities_workspace_enabled and not facilities_routes_enabled:
        raise ValueError("Facilities workspace requires explicit intake route opt-in")
    if facilities_reference_cipher is not None and not facilities_routes_enabled:
        raise ValueError("Receipt decryption requires explicit Facilities route opt-in")
    if facilities_reference_receivers is not None and not facilities_routes_enabled:
        raise ValueError("Reference actions require explicit Facilities route opt-in")
    if type(facilities_repairs_enabled) is not bool or (
        facilities_repairs_enabled and not facilities_routes_enabled
    ):
        raise ValueError("Repairs require explicit Facilities route opt-in")
    if facilities_workspace_enabled:
        if post_login_path not in {
            "/",
            PREFIX + "/facilities/workspace",
            PREFIX + "/facilities/entry",
        }:
            raise ValueError("Facilities sign-in requires its fixed entry landing")
        # Provider return navigation lands on the private neutral shell; its explicit
        # same-site continuation keeps protected API navigation rules unchanged.
        post_login_path = PREFIX + "/facilities/entry"
    facilities = None
    if facilities_routes_enabled:
        if transport is None or not isinstance(sessions, MembershipSessions):
            raise ValueError("Facilities requires the durable membership session transport")
        facilities = create_mock_facilities_routes(
            store=sessions.facilities_intake(environment=environment),
            directory=sessions.facilities_directory(environment=environment),
            workspace_enabled=facilities_workspace_enabled,
            reference_cipher=facilities_reference_cipher,
            reference_receivers=facilities_reference_receivers,
            repairs_enabled=facilities_repairs_enabled,
            get_actor=transport["get_actor"],
            setup=sessions.facilities_provisioning(environment=environment)
            if facilities_setup_routes_enabled
            else None,
        )
    management = None
    if membership_routes_enabled:
        if transport is None or not isinstance(sessions, MembershipSessions):
            raise ValueError("Management requires the durable session transport and store")
        management = create_mock_membership_management(
            store=sessions.membership_store(), get_actor=transport["get_actor"]
        )
    allowed = MappingProxyType(origins)
    now = clock or (lambda: datetime.now(UTC))
    router = APIRouter(
        prefix=PREFIX, route_class=PrivateMockAuthRoute, dependencies=[Depends(rate_guard)]
    )

    def context(request: Request, org: UUID) -> tuple[str, str, str]:
        valid_id(org)
        origin = allowed.get(org)
        if origin is None or f"{request.url.scheme}://{request.url.netloc}" != origin:
            raise HTTPException(401)
        return origin, "__Host-dpd_oidc_" + org.hex, "__Host-dpd_member_" + org.hex

    def cookie_binding(request: Request, name: str) -> str | None:
        # Duplicate protected cookie names are ambiguous, not a browser identity.
        matches = [
            part
            for part in request.headers.get("cookie", "").split(";")
            if part.strip().partition("=")[0] == name
        ]
        if len(request.headers.getlist("cookie")) > 1 or len(matches) > 1:
            raise HTTPException(401)
        value = request.cookies.get(name)
        if value is not None:
            nonce_digest(value)
        return value

    if facilities_workspace_enabled:

        @router.get("/facilities/entry")
        async def facilities_entry(
            request: Request, org: UUID = Depends(get_organization)
        ) -> Response:
            context(request, org)
            if request.query_params:
                raise HTTPException(400)
            async with asyncio.timeout(2):
                async for chunk in request.stream():
                    if chunk:
                        raise HTTPException(400)
            return entry_page(flow.exchanges[org].config.authorization_endpoint)

    @router.post("/start")
    async def start(request: Request, org: UUID = Depends(get_organization)) -> Response:
        origin, binding_name, _session_name = context(request, org)
        if (
            request.headers.get("origin") != origin
            or request.headers.get("x-dpd-login") != "1"
            or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
            or request.query_params
        ):
            raise HTTPException(403)
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400)
        binding = cookie_binding(request, binding_name) or secrets.token_urlsafe(32)
        authorization_url = await flow.start(org, binding)
        response = JSONResponse({"mode": "mock", "authorization_url": authorization_url})
        response.set_cookie(
            binding_name, binding, max_age=300, secure=True, httponly=True, samesite="lax", path="/"
        )
        return response

    @router.get("/callback")
    async def callback(request: Request, org: UUID = Depends(get_organization)) -> Response:
        _origin, binding_name, session_name = context(request, org)
        if len(request.scope.get("query_string", b"")) > 8192:
            raise HTTPException(400)
        params = request.query_params
        if (
            any(len(params.getlist(key)) != 1 for key in params)
            or set(params)
            - {"code", "state", "iss", "error", "error_description", "error_uri", "session_state"}
            or "error" in params
            or not {"code", "state", "iss"}.issubset(params)
        ):
            raise HTTPException(401)
        binding = cookie_binding(request, binding_name)
        if binding is None:
            raise HTTPException(401)
        issued = await flow.complete(
            org,
            state=params["state"],
            code=params["code"],
            issuer=params["iss"],
            browser_binding=binding,
        )
        nonce_digest(issued.token)
        lifetime = math.floor((issued.expires_at - aware(now())).total_seconds())
        if not 1 <= lifetime <= 28800:
            raise HTTPException(401)
        response = RedirectResponse(post_login_path, status_code=303)
        response.set_cookie(
            session_name,
            issued.token,
            max_age=lifetime,
            secure=True,
            httponly=True,
            samesite="lax",
            path="/",
        )
        return response

    if transport is not None:
        router.include_router(transport["router"])
    if facilities is not None:
        router.include_router(facilities)
    if management is not None:
        router.include_router(management)
    app.include_router(router)
    if transport is not None:
        app.state.membership_mock_session_transport = transport
    app.state.membership_mock_flow = flow
    app.state.membership_mock_auth_installed = True
    return True
