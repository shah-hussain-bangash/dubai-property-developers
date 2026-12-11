"""Explicit mock staff-management requests; no recipient proof or public registration."""

import asyncio
import json
from collections.abc import Awaitable
from datetime import timedelta
from typing import Any, Literal, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apps.api.app.membership_http import PrivateMockAuthRoute
from core.exceptions.errors import PlatformError
from core.security.account_contracts import Dependency
from core.security.organization_membership import (
    InvitationSnapshot,
    IssuedInvitation,
    MembershipSnapshot,
    MembershipStatus,
    OrganizationRole,
    SessionMembershipActor,
)


class ManagementStore(Protocol):
    async def list_memberships(
        self, actor: SessionMembershipActor, *, limit: int
    ) -> list[MembershipSnapshot]: ...
    async def require_membership(self, actor: SessionMembershipActor) -> MembershipSnapshot: ...
    async def list_invitations(
        self, actor: SessionMembershipActor, *, limit: int
    ) -> list[InvitationSnapshot]: ...
    async def invite(
        self,
        actor: SessionMembershipActor,
        *,
        email: str,
        role: OrganizationRole,
        lifetime: timedelta,
    ) -> IssuedInvitation: ...
    async def revoke(
        self, actor: SessionMembershipActor, invitation_id: UUID, *, version: int
    ) -> int: ...
    async def change(
        self,
        actor: SessionMembershipActor,
        user_id: UUID,
        *,
        version: int,
        role: OrganizationRole,
        status: MembershipStatus,
    ) -> MembershipSnapshot: ...


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class InviteBody(_Body):
    email: str = Field(min_length=1, max_length=254)
    role: Literal["owner", "manager", "agent", "auditor"]
    lifetime_minutes: int = Field(default=2880, ge=1, le=10080)


class RevokeBody(_Body):
    version: int = Field(ge=1)


class ChangeBody(RevokeBody):
    role: Literal["owner", "manager", "agent", "auditor"]
    status: Literal["active", "suspended", "revoked"]


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member")
        result[key] = value
    return result


def _constant(value: str) -> None:
    raise ValueError("Non-finite JSON value")


async def _body[B: _Body](request: Request, model: type[B]) -> B:
    if (
        request.query_params
        or request.headers.getlist("content-type") != ["application/json"]
        or request.headers.get("content-encoding", "identity") != "identity"
    ):
        raise HTTPException(400)
    try:
        raw = bytearray()
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                raw.extend(chunk)
                if len(raw) > 4096:
                    raise ValueError("Bounded request required")
        return model.model_validate(
            json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
        )
    except (ValueError, ValidationError, TimeoutError):
        raise HTTPException(422) from None


async def _call[T](operation: Awaitable[T]) -> T:
    try:
        async with asyncio.timeout(3):
            return await operation
    except PlatformError as error:
        raise HTTPException(
            error.status_code if error.status_code in {401, 403, 404, 409} else 503
        ) from None
    except ValueError:
        raise HTTPException(422) from None
    except Exception:
        raise HTTPException(503) from None


def _id(value: str) -> UUID:
    try:
        parsed = UUID(value)
        if parsed.int == 0 or str(parsed) != value:
            raise ValueError("Canonical UUID required")
        return parsed
    except ValueError:
        raise HTTPException(422) from None


async def _read_limit(request: Request) -> int:
    async with asyncio.timeout(2):
        async for chunk in request.stream():
            if chunk:
                raise HTTPException(400)
    if set(request.query_params) - {"limit"} or len(request.query_params.getlist("limit")) > 1:
        raise HTTPException(400)
    raw_limit = request.query_params.get("limit", "50")
    if (
        not raw_limit.isascii()
        or not raw_limit.isdecimal()
        or not 1 <= len(raw_limit) <= 3
        or not 1 <= int(raw_limit) <= 100
    ):
        raise HTTPException(422)
    return int(raw_limit)


def create_mock_membership_management(
    *, store: ManagementStore, get_actor: Dependency
) -> APIRouter:
    if not callable(get_actor) or not all(
        callable(getattr(store, method, None))
        for method in (
            "require_membership",
            "list_memberships",
            "list_invitations",
            "invite",
            "revoke",
            "change",
        )
    ):
        raise ValueError("Complete session-bound membership management services required")
    router = APIRouter(route_class=PrivateMockAuthRoute)

    async def actor(value: SessionMembershipActor = Depends(get_actor)) -> SessionMembershipActor:
        if not isinstance(value, SessionMembershipActor):
            raise HTTPException(401)
        return value

    @router.get("/onboarding")
    async def onboarding(
        request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        if request.query_params:
            raise HTTPException(400)
        await _read_limit(request)
        member = await _call(store.require_membership(current))
        return JSONResponse(
            {
                "mode": "mock",
                "organization_id": str(member.organization_id),
                "user_id": str(member.user_id),
                "role": member.role.value,
                "membership_version": member.version,
                "manage_staff": member.role is OrganizationRole.OWNER,
                "recipient_redemption_enabled": False,
                "organization_creation_enabled": False,
            }
        )

    @router.get("/members")
    async def members(
        request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        limit = await _read_limit(request)
        rows = await _call(store.list_memberships(current, limit=limit))
        return JSONResponse(
            {
                "mode": "mock",
                "items": [
                    {
                        "user_id": str(row.user_id),
                        "role": row.role.value,
                        "status": row.status.value,
                        "version": row.version,
                    }
                    for row in rows
                ],
            }
        )

    @router.get("/invitations")
    async def invitations(
        request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        limit = await _read_limit(request)
        rows = await _call(store.list_invitations(current, limit=limit))
        return JSONResponse(
            {
                "mode": "mock",
                "items": [
                    {
                        "id": str(row.id),
                        "email": row.email,
                        "role": row.role.value,
                        "status": row.status,
                        "version": row.version,
                        "created_at": row.created_at.isoformat(),
                        "expires_at": row.expires_at.isoformat(),
                    }
                    for row in rows
                ],
            }
        )

    @router.post("/invitations", status_code=201)
    async def invite(
        request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        body = await _body(request, InviteBody)
        issued = await _call(
            store.invite(
                current,
                email=body.email,
                role=OrganizationRole(body.role),
                lifetime=timedelta(minutes=body.lifetime_minutes),
            )
        )
        return JSONResponse(
            {
                "mode": "mock",
                "id": str(issued.id),
                "organization_id": str(issued.organization_id),
                "role": issued.role.value,
                "expires_at": issued.expires_at.isoformat(),
                "version": 1,
                "token": issued.token,
                "delivery": "not_sent",
            },
            status_code=201,
        )

    @router.post("/invitations/{invitation_id}/revoke")
    async def revoke(
        invitation_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        body = await _body(request, RevokeBody)
        version = await _call(store.revoke(current, _id(invitation_id), version=body.version))
        return JSONResponse(
            {"mode": "mock", "id": invitation_id, "version": version, "status": "revoked"}
        )

    @router.patch("/members/{user_id}")
    async def change(
        user_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        body = await _body(request, ChangeBody)
        target = _id(user_id)
        if target == current.user_id:
            raise HTTPException(403)
        member = await _call(
            store.change(
                current,
                target,
                version=body.version,
                role=OrganizationRole(body.role),
                status=MembershipStatus(body.status),
            )
        )
        return JSONResponse(
            {
                "mode": "mock",
                "user_id": str(member.user_id),
                "role": member.role.value,
                "status": member.status.value,
                "version": member.version,
            }
        )

    return router
