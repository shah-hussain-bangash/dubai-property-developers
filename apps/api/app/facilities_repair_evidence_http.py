"""Explicit local private text attachment transport; no public file serving."""

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from apps.api.app.facilities_http import PrivateFacilitiesRoute, _id
from apps.api.app.facilities_repair_http import read_only
from apps.api.app.membership_http import parse_mock_json
from core.security.account_contracts import Dependency
from core.security.organization_membership import SessionMembershipActor
from database.repositories.facilities_repair_evidence import FacilitiesRepairEvidenceStore
from schemas.facilities.repair_evidence import AttachRepairText


def repair_evidence_routes(
    *, store: FacilitiesRepairEvidenceStore, get_actor: Dependency
) -> APIRouter:
    if not isinstance(store, FacilitiesRepairEvidenceStore) or not callable(get_actor):
        raise ValueError("Durable private repair evidence and member dependency required")
    router = APIRouter(route_class=PrivateFacilitiesRoute)

    def response(
        actor: SessionMembershipActor, incident_id: str, submission_id: str, **payload: object
    ) -> Response:
        return JSONResponse(
            {
                "mode": "mock",
                "reference_only": True,
                "operational_dispatch": False,
                "incident_closed": False,
                "organization_id": str(actor.organization_id),
                "actor_id": str(actor.user_id),
                "incident_id": incident_id,
                "submission_id": submission_id,
                **payload,
            },
            headers={
                "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/incidents/{incident_id}/repair-submissions/{submission_id}/files")
    async def files(
        incident_id: str,
        submission_id: str,
        request: Request,
        actor: SessionMembershipActor = Depends(get_actor),
    ) -> Response:
        await read_only(request)
        saved = await store.list_files(actor, _id(incident_id), _id(submission_id))
        return response(
            actor, incident_id, submission_id, files=jsonable_encoder([asdict(f) for f in saved])
        )

    @router.post("/incidents/{incident_id}/repair-submissions/{submission_id}/files")
    async def attach(
        incident_id: str,
        submission_id: str,
        request: Request,
        actor: SessionMembershipActor = Depends(get_actor),
    ) -> Response:
        incident, submission = _id(incident_id), _id(submission_id)
        command = await parse_mock_json(request, AttachRepairText, max_bytes=8192)
        if command.submission_id != submission:
            raise HTTPException(422)
        saved = await store.attach(actor, incident, command)
        return response(actor, incident_id, submission_id, file=jsonable_encoder(asdict(saved)))

    @router.get("/incidents/{incident_id}/repair-submissions/{submission_id}/files/{evidence_id}")
    async def read(
        incident_id: str,
        submission_id: str,
        evidence_id: str,
        request: Request,
        actor: SessionMembershipActor = Depends(get_actor),
    ) -> Response:
        await read_only(request)
        saved = await store.read(actor, _id(incident_id), _id(submission_id), _id(evidence_id))
        return response(
            actor,
            incident_id,
            submission_id,
            file=jsonable_encoder(asdict(saved.file)),
            text=saved.content.decode("utf-8"),
        )

    return router
