"""Explicit local repair workspace and transport; existing session/CSRF boundary."""

import asyncio
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from apps.api.app.facilities_http import PrivateFacilitiesRoute, _id, _page_query
from apps.api.app.facilities_repair_workspace import repair_workspace_page
from apps.api.app.membership_http import parse_mock_json
from core.security.account_contracts import Dependency
from core.security.organization_membership import SessionMembershipActor
from database.repositories.facilities_repairs import FacilitiesRepairs, RepairSnapshot
from schemas.facilities.repairs import SubmitRepair, VerifyRepair


async def read_only(request: Request) -> None:
    if request.query_params:
        raise HTTPException(400)
    async with asyncio.timeout(2):
        async for chunk in request.stream():
            if chunk:
                raise HTTPException(400)


def repair_routes(
    *, store: FacilitiesRepairs, get_actor: Dependency, evidence_enabled: bool = False
) -> APIRouter:
    if type(evidence_enabled) is not bool:
        raise ValueError("Explicit private evidence page opt-in required")
    router = APIRouter(route_class=PrivateFacilitiesRoute)

    @router.get("/repairs/pending-reviews")
    async def pending_reviews(
        request: Request, actor: SessionMembershipActor = Depends(get_actor)
    ) -> Response:
        limit, after, _ = await _page_query(request)
        if "limit" not in request.query_params:
            limit = 10
        page = await store.pending_reviews(actor, limit=limit, after=after)
        return JSONResponse(
            {
                "mode": "mock",
                "reference_only": True,
                "operational_dispatch": False,
                "incident_closed": False,
                "actor_id": str(actor.user_id),
                "page": jsonable_encoder(asdict(page)),
            }
        )

    @router.get("/repairs/assigned")
    async def assigned(
        request: Request, actor: SessionMembershipActor = Depends(get_actor)
    ) -> Response:
        limit, after, _ = await _page_query(request)
        if "limit" not in request.query_params:
            limit = 10
        page = await store.assigned(actor, limit=limit, after=after)
        return JSONResponse(
            {
                "mode": "mock",
                "reference_only": True,
                "operational_dispatch": False,
                "incident_closed": False,
                "actor_id": str(actor.user_id),
                "page": jsonable_encoder(asdict(page)),
            }
        )

    def saved(actor: SessionMembershipActor, incident_id: str, row: RepairSnapshot) -> Response:
        return JSONResponse(
            {
                "mode": "mock",
                "reference_only": True,
                "operational_dispatch": False,
                "incident_closed": False,
                "organization_id": str(actor.organization_id),
                "actor_id": str(actor.user_id),
                "incident_id": incident_id,
                "submission": jsonable_encoder(asdict(row)),
            }
        )

    @router.get("/repairs/workspace")
    async def workspace(
        request: Request, actor: SessionMembershipActor = Depends(get_actor)
    ) -> Response:
        await read_only(request)
        return repair_workspace_page(evidence_enabled=evidence_enabled)

    @router.get("/incidents/{incident_id}/repair-view")
    async def view(
        incident_id: str, request: Request, actor: SessionMembershipActor = Depends(get_actor)
    ) -> Response:
        await read_only(request)
        row = await store.workspace_view(actor, _id(incident_id))
        return JSONResponse(
            {
                "mode": "mock",
                "reference_only": True,
                "operational_dispatch": False,
                "incident_closed": False,
                "actor_id": str(actor.user_id),
                "view": jsonable_encoder(asdict(row)),
            }
        )

    @router.post("/incidents/{incident_id}/repair-submissions")
    async def submit(
        incident_id: str, request: Request, actor: SessionMembershipActor = Depends(get_actor)
    ) -> Response:
        command = await parse_mock_json(request, SubmitRepair, max_bytes=16384)
        return saved(actor, incident_id, await store.submit(actor, _id(incident_id), command))

    @router.post("/incidents/{incident_id}/repair-verdicts")
    async def verify(
        incident_id: str, request: Request, actor: SessionMembershipActor = Depends(get_actor)
    ) -> Response:
        command = await parse_mock_json(request, VerifyRepair, max_bytes=8192)
        return saved(actor, incident_id, await store.verify(actor, _id(incident_id), command))

    return router
