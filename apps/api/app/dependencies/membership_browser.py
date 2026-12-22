"""Staged mock membership HTTP transport. No legacy-role adapter or runtime mounting."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Protocol, TypedDict
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from apps.api.app.membership_http import PrivateMockAuthRoute
from core.exceptions.errors import AuthenticationError
from core.security.account_contracts import Dependency
from core.security.membership_sessions import AuthenticatedMembershipSession
from core.security.oidc_callback import CallbackSessionIssuer, trusted_endpoint
from core.security.oidc_verification import nonce_digest
from core.security.organization_membership import (
    MembershipActor,
    MembershipSnapshot,
    MembershipStatus,
    OrganizationRole,
    SessionMembershipActor,
    valid_id,
    valid_version,
)
from core.security.organization_setup import aware


class MembershipBrowserSessions(CallbackSessionIssuer, Protocol):
    async def verify(
        self, token: str, *, organization_id: UUID
    ) -> AuthenticatedMembershipSession: ...
    async def revoke(self, token: str, *, organization_id: UUID) -> bool: ...


class MembershipBrowserTransport(TypedDict):
    router: APIRouter
    get_session: Dependency
    get_actor: Dependency


@dataclass(frozen=True, slots=True)
class _Context:
    organization_id: UUID
    origin: str
    token: str = field(repr=False)


def create_mock_membership_transport(
    *,
    sessions: MembershipBrowserSessions,
    trusted_origins: Mapping[UUID, str],
    csrf_secret: bytes,
    get_organization: Dependency,
    rate_guard: Dependency,
    clock: Callable[[], datetime] | None = None,
    workspace_navigation_enabled: bool = False,
) -> MembershipBrowserTransport:
    if type(workspace_navigation_enabled) is not bool:
        raise ValueError("Explicit workspace navigation setting required")
    if not isinstance(csrf_secret, bytes) or not 32 <= len(csrf_secret) <= 64:
        raise ValueError("Dedicated 32-64 byte membership CSRF secret required")
    if (
        not all(
            callable(getattr(sessions, method, None)) for method in ("issue", "verify", "revoke")
        )
        or not callable(get_organization)
        or not callable(rate_guard)
    ):
        raise ValueError("Complete membership services and trusted dependencies required")
    copied = {}
    for org, origin in trusted_origins.items():
        valid_id(org)
        trusted_endpoint(origin)
        if not origin.isascii() or origin != "https://" + urlsplit(origin).netloc:
            raise ValueError("Exact ASCII HTTPS origin required")
        copied[org] = origin
    if not copied:
        raise ValueError("Explicit organization origins required")
    origins = MappingProxyType(copied)
    now = clock or (lambda: datetime.now(UTC))

    def csrf(context: _Context) -> str:
        message = (
            "dpd-membership-csrf-v1|"
            + context.origin
            + "|"
            + context.organization_id.hex
            + "|"
            + context.token
        )
        return hmac.new(csrf_secret, message.encode("ascii"), hashlib.sha256).hexdigest()

    async def context(
        request: Request,
        org: UUID = Depends(get_organization),
        _guard: object = Depends(rate_guard),
    ) -> _Context:
        valid_id(org)
        origin = origins.get(org)
        if origin is None or f"{request.url.scheme}://{request.url.netloc}" != origin:
            raise HTTPException(401)
        if request.headers.getlist("authorization"):
            raise HTTPException(400)
        cookie_headers = request.headers.getlist("cookie")
        if len(cookie_headers) != 1:
            raise HTTPException(401)
        name = "__Host-dpd_member_" + org.hex
        values = []
        for item in cookie_headers[0].split(";"):
            key, separator, value = item.strip().partition("=")
            if key in {"__Host-account_session", "account_session_local", "dubai_portal_session"}:
                raise HTTPException(400)
            if key == name:
                if not separator:
                    raise HTTPException(401)
                values.append(value)
        if len(values) != 1:
            raise HTTPException(401)
        try:
            nonce_digest(values[0])
        except ValueError:
            raise HTTPException(401) from None
        current = _Context(org, origin, values[0])
        supplied_origins = request.headers.getlist("origin")
        sites = request.headers.getlist("sec-fetch-site")
        workspace_navigation = (
            workspace_navigation_enabled
            and request.method == "GET"
            and request.url.path == "/api/v1/membership-auth/facilities/workspace"
            and sites == ["none"]
            and request.headers.getlist("sec-fetch-mode") == ["navigate"]
            and request.headers.getlist("sec-fetch-dest") == ["document"]
        )
        if (supplied_origins and supplied_origins != [origin]) or (
            sites and sites != ["same-origin"] and not workspace_navigation
        ):
            raise HTTPException(403)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            supplied = request.headers.getlist("x-csrf-token")
            if (
                supplied_origins != [origin]
                or len(supplied) != 1
                or re.fullmatch(r"[0-9a-f]{64}", supplied[0]) is None
                or not hmac.compare_digest(supplied[0], csrf(current))
            ):
                raise HTTPException(403)
        return current

    async def get_session(value: _Context = Depends(context)) -> AuthenticatedMembershipSession:
        try:
            async with asyncio.timeout(3):
                checked = await sessions.verify(value.token, organization_id=value.organization_id)
        except AuthenticationError:
            raise HTTPException(401) from None
        except Exception:
            raise HTTPException(503) from None
        try:
            if not isinstance(checked, AuthenticatedMembershipSession) or not isinstance(
                checked.membership, MembershipSnapshot
            ):
                raise ValueError("Membership session required")
            member = checked.membership
            valid_id(checked.session_id)
            valid_id(member.user_id)
            valid_version(member.version)
            if (
                member.organization_id != value.organization_id
                or member.status is not MembershipStatus.ACTIVE
                or not isinstance(member.role, OrganizationRole)
                or not aware(checked.authenticated_at) <= aware(now()) < aware(checked.expires_at)
            ):
                raise ValueError("Current scoped membership required")
        except (ValueError, AttributeError, TypeError):
            raise HTTPException(401) from None
        return checked

    async def get_actor(
        checked: AuthenticatedMembershipSession = Depends(get_session),
    ) -> MembershipActor:
        member = checked.membership
        return SessionMembershipActor(
            member.organization_id, member.user_id, member.version, checked.session_id
        )

    async def empty_request(request: Request) -> None:
        if request.query_params:
            raise HTTPException(400)
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400)

    router = APIRouter(
        prefix="/session",
        route_class=PrivateMockAuthRoute,
        dependencies=[Depends(rate_guard), Depends(empty_request)],
    )

    @router.get("/me")
    async def me(checked: AuthenticatedMembershipSession = Depends(get_session)) -> Response:
        member = checked.membership
        return JSONResponse(
            {
                "mode": "mock",
                "organization_id": str(member.organization_id),
                "user_id": str(member.user_id),
                "role": member.role.value,
                "membership_version": member.version,
                "session_id": str(checked.session_id),
                "expires_at": checked.expires_at.isoformat(),
            }
        )

    @router.get("/csrf")
    async def csrf_token(
        value: _Context = Depends(context),
        _checked: AuthenticatedMembershipSession = Depends(get_session),
    ) -> Response:
        return JSONResponse({"mode": "mock", "csrf_token": csrf(value)})

    @router.post("/logout", status_code=204)
    async def logout(value: _Context = Depends(context)) -> Response:
        # Scoped idempotent revocation remains available after expiry/suspension.
        # It grants no business authority and still requires session-bound CSRF.
        try:
            async with asyncio.timeout(3):
                revoked = await sessions.revoke(value.token, organization_id=value.organization_id)
            if type(revoked) is not bool:
                raise ValueError("Revocation acknowledgment required")
        except Exception:
            raise HTTPException(503) from None
        response = Response(status_code=204)
        for prefix in ("__Host-dpd_member_", "__Host-dpd_oidc_"):
            response.delete_cookie(
                prefix + value.organization_id.hex,
                path="/",
                secure=True,
                httponly=True,
                samesite="lax",
            )
        return response

    return {"router": router, "get_session": get_session, "get_actor": get_actor}
