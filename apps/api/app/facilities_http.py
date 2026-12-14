"""Explicit local mock-auth Facilities API; no runtime activation or grant provisioning."""

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import asdict
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from apps.api.app.membership_http import parse_mock_json, private
from core.exceptions.errors import PlatformError
from core.security.account_contracts import Dependency
from core.security.organization_membership import SessionMembershipActor, valid_id
from database.repositories.facilities_intake import FacilitiesIntake, IncidentSnapshot
from database.repositories.facilities_provisioning import FacilitiesProvisioning
from schemas.facilities.models import DetailsRequest, WaterLeakReport
from schemas.facilities.provisioning import ChangeGrant, CreateLocation


class ReportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    report: WaterLeakReport


class ReviseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: StrictInt = Field(ge=1)
    report: WaterLeakReport


class DetailsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: StrictInt = Field(ge=1)
    request: DetailsRequest


class PrivateFacilitiesRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                async with asyncio.timeout(5):
                    response = await original(request)
            except HTTPException as error:
                response = JSONResponse(
                    {"detail": "Local Facilities request unavailable"},
                    status_code=error.status_code,
                )
            except PlatformError as error:
                status = error.status_code if error.status_code in {401, 403, 404, 409} else 503
                response = JSONResponse(
                    {"detail": "Local Facilities request unavailable"}, status_code=status
                )
            except ValueError:
                response = JSONResponse(
                    {"detail": "Invalid local Facilities request"}, status_code=422
                )
            except Exception:
                response = JSONResponse(
                    {"detail": "Local Facilities request unavailable"}, status_code=503
                )
            return private(response)

        return handle


def _id(value: str) -> UUID:
    parsed = UUID(value)
    valid_id(parsed)
    if str(parsed) != value:
        raise ValueError("Canonical incident ID required")
    return parsed


def _response(snapshot: IncidentSnapshot) -> Response:
    return JSONResponse(
        {
            "mode": "mock",
            "dispatch_connected": False,
            "incident": jsonable_encoder(asdict(snapshot)),
        }
    )


def create_mock_facilities_routes(
    *,
    store: FacilitiesIntake,
    get_actor: Dependency,
    setup: FacilitiesProvisioning | None = None,
) -> APIRouter:
    if not isinstance(store, FacilitiesIntake) or not callable(get_actor):
        raise ValueError("Durable session-bound Facilities store required")
    if setup is not None and not isinstance(setup, FacilitiesProvisioning):
        raise ValueError("Durable local Facilities setup required")
    router = APIRouter(prefix="/facilities", route_class=PrivateFacilitiesRoute)

    async def actor(current: SessionMembershipActor = Depends(get_actor)) -> SessionMembershipActor:
        if not isinstance(current, SessionMembershipActor):
            raise HTTPException(401)
        return current

    @router.post("/incidents")
    async def report(
        request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        body = await parse_mock_json(request, ReportBody, max_bytes=16384)
        return _response(await store.report(current, body.request_id, body.report))

    @router.get("/incidents/{incident_id}")
    async def read(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        if request.query_params:
            raise HTTPException(400)
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400)
        return _response(await store.get(current, _id(incident_id)))

    @router.post("/incidents/{incident_id}/revision")
    async def revise(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        body = await parse_mock_json(request, ReviseBody, max_bytes=16384)
        return _response(await store.revise(current, _id(incident_id), body.version, body.report))

    @router.post("/incidents/{incident_id}/details")
    async def details(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        body = await parse_mock_json(request, DetailsBody, max_bytes=16384)
        return _response(
            await store.request_details(current, _id(incident_id), body.version, body.request)
        )

    if setup is not None:

        @router.get("/setup/grants/{user_id}/{location_id}/{permission}")
        async def inspect_grant(
            user_id: str,
            location_id: str,
            permission: str,
            request: Request,
            current: SessionMembershipActor = Depends(actor),
        ) -> Response:
            if request.query_params:
                raise HTTPException(400)
            async with asyncio.timeout(2):
                async for chunk in request.stream():
                    if chunk:
                        raise HTTPException(400)
            assert setup is not None
            grant = await setup.inspect_grant(current, _id(user_id), _id(location_id), permission)
            return JSONResponse(
                {
                    "mode": "mock",
                    "grant": jsonable_encoder(asdict(grant)) if grant is not None else None,
                }
            )

        @router.post("/setup/locations")
        async def create_location(
            request: Request, current: SessionMembershipActor = Depends(actor)
        ) -> Response:
            body = await parse_mock_json(request, CreateLocation)
            assert setup is not None
            location = await setup.create_location(current, body)
            return JSONResponse({"mode": "mock", "location": jsonable_encoder(asdict(location))})

        @router.post("/setup/grants")
        async def change_grant(
            request: Request, current: SessionMembershipActor = Depends(actor)
        ) -> Response:
            body = await parse_mock_json(request, ChangeGrant)
            assert setup is not None
            grant = await setup.change_grant(current, body)
            return JSONResponse({"mode": "mock", "grant": jsonable_encoder(asdict(grant))})

    return router
