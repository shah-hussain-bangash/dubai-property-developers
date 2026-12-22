"""Explicit local mock-auth Facilities API; no runtime activation or grant provisioning."""

import asyncio
from collections.abc import Callable, Coroutine, Mapping
from dataclasses import asdict
from types import MappingProxyType
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from apps.api.app.facilities_grant_form import grant_form_page
from apps.api.app.facilities_location_form import location_form_page
from apps.api.app.facilities_registry import registry_page
from apps.api.app.facilities_workspace import workspace_page
from apps.api.app.membership_http import parse_mock_json, private
from core.exceptions.errors import PlatformError
from core.security.account_contracts import Dependency
from core.security.job_encryption import JobEnvelopeCipher
from core.security.organization_membership import SessionMembershipActor, valid_id
from database.repositories.facilities_directory import FacilitiesDirectory
from database.repositories.facilities_intake import FacilitiesIntake, IncidentSnapshot
from database.repositories.facilities_provisioning import FacilitiesProvisioning
from integrations.maintenance.client import ReferenceMaintenanceClient
from integrations.maintenance.delivery import deliver_reference
from schemas.facilities.models import (
    DetailsRequest,
    ManualAssessment,
    ReviewDecision,
    WaterLeakReport,
)
from schemas.facilities.provisioning import ChangeGrant, CreateLocation
from schemas.facilities.reference_delivery import PrepareReferenceIntent
from schemas.facilities.work_orders import PrepareWorkOrder, ReviewAssignment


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


class AssessmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: StrictInt = Field(ge=1, le=2147483647)
    assessment: ManualAssessment


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: StrictInt = Field(ge=1, le=2147483647)
    decision: ReviewDecision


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


async def _page_query(
    request: Request, *, with_permission: bool = False
) -> tuple[int, UUID | None, str]:
    allowed = {"limit", "after", "permission"} if with_permission else {"limit", "after"}
    if set(request.query_params) - allowed or any(
        len(request.query_params.getlist(key)) != 1 for key in request.query_params
    ):
        raise HTTPException(400)
    async with asyncio.timeout(2):
        async for chunk in request.stream():
            if chunk:
                raise HTTPException(400)
    raw = request.query_params.get("limit", "25")
    if (
        not raw.isascii()
        or not raw.isdecimal()
        or not 1 <= len(raw) <= 2
        or not 1 <= int(raw) <= 50
    ):
        raise HTTPException(422)
    after = _id(request.query_params["after"]) if "after" in request.query_params else None
    permission = request.query_params.get("permission", "report")
    if permission not in {"report", "review"}:
        raise HTTPException(422)
    return int(raw), after, permission


def create_mock_facilities_routes(
    *,
    store: FacilitiesIntake,
    get_actor: Dependency,
    setup: FacilitiesProvisioning | None = None,
    directory: FacilitiesDirectory | None = None,
    workspace_enabled: bool = False,
    reference_cipher: JobEnvelopeCipher | None = None,
    reference_receivers: Mapping[UUID, ReferenceMaintenanceClient] | None = None,
    repairs_enabled: bool = False,
    repair_evidence_enabled: bool = False,
) -> APIRouter:
    if not isinstance(store, FacilitiesIntake) or not callable(get_actor):
        raise ValueError("Durable session-bound Facilities store required")
    if setup is not None and not isinstance(setup, FacilitiesProvisioning):
        raise ValueError("Durable local Facilities setup required")
    if directory is not None and not isinstance(directory, FacilitiesDirectory):
        raise ValueError("Durable local Facilities directory required")
    if type(workspace_enabled) is not bool or (workspace_enabled and directory is None):
        raise ValueError("Workspace requires explicit local directory opt-in")
    if type(repairs_enabled) is not bool or (
        repairs_enabled and not isinstance(reference_cipher, JobEnvelopeCipher)
    ):
        raise ValueError("Repairs require explicit local opt-in and the existing receipt cipher")
    if type(repair_evidence_enabled) is not bool or (
        repair_evidence_enabled and not repairs_enabled
    ):
        raise ValueError("Private evidence requires explicit repair and evidence opt-in")
    router = APIRouter(prefix="/facilities", route_class=PrivateFacilitiesRoute)
    orders = store.work_orders()
    tracking = store.reference_tracking(cipher=reference_cipher)
    if reference_receivers is not None and not isinstance(reference_receivers, Mapping):
        raise ValueError("Explicit local reference receiver map required")
    checked_receivers = dict(reference_receivers or {})
    for org, receiver in checked_receivers.items():
        valid_id(org)
        if not isinstance(receiver, ReferenceMaintenanceClient) or receiver.org != org:
            raise ValueError("Organization-bound local reference client required")
    if checked_receivers and not isinstance(reference_cipher, JobEnvelopeCipher):
        raise ValueError("Reference actions require the existing receipt/outbox cipher")
    receivers = MappingProxyType(checked_receivers)
    delivery = (
        store.reference_delivery(cipher=reference_cipher)
        if receivers and reference_cipher
        else None
    )

    async def actor(current: SessionMembershipActor = Depends(get_actor)) -> SessionMembershipActor:
        if not isinstance(current, SessionMembershipActor):
            raise HTTPException(401)
        return current

    if repairs_enabled:
        from apps.api.app.facilities_repair_http import repair_routes

        assert reference_cipher is not None
        router.include_router(
            repair_routes(
                store=store.repairs(cipher=reference_cipher),
                get_actor=actor,
                evidence_enabled=repair_evidence_enabled,
            )
        )

    if repair_evidence_enabled:
        from apps.api.app.facilities_repair_evidence_http import repair_evidence_routes

        assert reference_cipher is not None
        router.include_router(
            repair_evidence_routes(
                store=store.repair_evidence(cipher=reference_cipher), get_actor=actor
            )
        )

    if workspace_enabled:

        @router.get("/workspace")
        async def workspace(
            request: Request, current: SessionMembershipActor = Depends(actor)
        ) -> Response:
            if request.query_params:
                raise HTTPException(400)
            async with asyncio.timeout(2):
                async for chunk in request.stream():
                    if chunk:
                        raise HTTPException(400)
            # Server-owned session dependency is the same one used by all Facilities reads/writes.
            return workspace_page(setup_enabled=setup is not None, repairs_enabled=repairs_enabled)

        if setup is not None:

            @router.get("/setup/workspace")
            async def registry_workspace(
                request: Request, current: SessionMembershipActor = Depends(actor)
            ) -> Response:
                if request.query_params:
                    raise HTTPException(400)
                async with asyncio.timeout(2):
                    async for chunk in request.stream():
                        if chunk:
                            raise HTTPException(400)
                assert directory is not None
                await directory.admin_locations(current, limit=1)
                return registry_page()

            @router.get("/setup/locations/new")
            async def new_location_workspace(
                request: Request, current: SessionMembershipActor = Depends(actor)
            ) -> Response:
                if request.query_params:
                    raise HTTPException(400)
                async with asyncio.timeout(2):
                    async for chunk in request.stream():
                        if chunk:
                            raise HTTPException(400)
                assert directory is not None
                await directory.admin_locations(current, limit=1)
                return location_form_page()

            @router.get("/setup/permissions")
            async def permissions_workspace(
                request: Request, current: SessionMembershipActor = Depends(actor)
            ) -> Response:
                if request.query_params:
                    raise HTTPException(400)
                async with asyncio.timeout(2):
                    async for chunk in request.stream():
                        if chunk:
                            raise HTTPException(400)
                assert setup is not None
                await setup.members(current, limit=1)
                return grant_form_page()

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

    @router.get("/incidents/{incident_id}/history")
    async def history(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        if set(request.query_params) - {"limit", "before"} or any(
            len(request.query_params.getlist(key)) != 1 for key in request.query_params
        ):
            raise HTTPException(400)
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400)

        def number(key: str, default: str, maximum: int) -> int:
            raw = request.query_params.get(key, default)
            if (
                not raw.isascii()
                or not raw.isdecimal()
                or not 1 <= len(raw) <= 10
                or raw.startswith("0")
                or not 1 <= int(raw) <= maximum
            ):
                raise HTTPException(422)
            return int(raw)

        limit = number("limit", "25", 50)
        before = number("before", "1", 2147483647) if "before" in request.query_params else None
        page = await store.history(current, _id(incident_id), limit=limit, before=before)
        return JSONResponse(
            {"mode": "mock", "dispatch_connected": False, "history": jsonable_encoder(asdict(page))}
        )

    @router.get("/incidents/{incident_id}/assessment")
    async def read_assessment(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        if request.query_params:
            raise HTTPException(400)
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400)
        saved = await store.assessment(current, _id(incident_id))
        return JSONResponse(
            {"mode": "mock", "dispatch_connected": False, "review": jsonable_encoder(asdict(saved))}
        )

    @router.post("/incidents/{incident_id}/assessment")
    async def save_assessment(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        body = await parse_mock_json(request, AssessmentBody, max_bytes=16384)
        saved = await store.assess(current, _id(incident_id), body.version, body.assessment)
        return JSONResponse(
            {
                "mode": "mock",
                "dispatch_connected": False,
                "review": {
                    "incident_id": str(saved.incident_id),
                    "organization_id": str(saved.organization_id),
                    "current_version": saved.version,
                    "assessment": jsonable_encoder(asdict(saved)),
                },
            }
        )

    @router.get("/incidents/{incident_id}/decision")
    async def read_decision(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        if request.query_params:
            raise HTTPException(400)
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400)
        saved = await store.decision(current, _id(incident_id))
        return JSONResponse(
            {
                "mode": "mock",
                "dispatch_connected": False,
                "dispatch_authorized": False,
                "decision_review": jsonable_encoder(asdict(saved)),
            }
        )

    @router.post("/incidents/{incident_id}/decision")
    async def save_decision(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        body = await parse_mock_json(request, DecisionBody, max_bytes=8192)
        saved = await store.decide(current, _id(incident_id), body.version, body.decision)
        return JSONResponse(
            {
                "mode": "mock",
                "dispatch_connected": False,
                "dispatch_authorized": False,
                "decision_review": {
                    "incident_id": str(saved.incident_id),
                    "organization_id": str(saved.organization_id),
                    "current_version": saved.version,
                    "decision": jsonable_encoder(asdict(saved)),
                },
            }
        )

    @router.get("/incidents/{incident_id}/workers")
    async def workers(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        limit, after, _ = await _page_query(request)
        page = await orders.workers(current, _id(incident_id), limit=limit, after=after)
        return JSONResponse(
            {
                "mode": "mock",
                "dispatch_connected": False,
                "dispatch_authorized": False,
                "candidates": jsonable_encoder(asdict(page)),
            }
        )

    @router.get("/incidents/{incident_id}/work-order")
    async def read_work_order(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        if request.query_params:
            raise HTTPException(400)
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400)
        view = await orders.get_draft(current, _id(incident_id))
        return JSONResponse(
            {
                "mode": "mock",
                "dispatch_connected": False,
                "dispatch_authorized": False,
                "draft_review": jsonable_encoder(asdict(view)),
            }
        )

    @router.get("/incidents/{incident_id}/reference-tracking")
    async def reference_tracking(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        if request.query_params:
            raise HTTPException(400)
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400)
        view = await tracking.tracking(current, _id(incident_id))
        return JSONResponse(
            {
                "mode": "mock",
                "reference_mode": "reference",
                "read_only": True,
                "reference_action_available": current.organization_id in receivers,
                "dispatch_connected": False,
                "dispatch_authorized": False,
                "operational_dispatch": False,
                "tracking": jsonable_encoder(asdict(view)),
            }
        )

    if receivers:

        @router.post("/incidents/{incident_id}/reference-delivery")
        async def reference_delivery(
            incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
        ) -> Response:
            receiver = receivers.get(current.organization_id)
            if receiver is None or receiver.org != current.organization_id:
                raise HTTPException(403)
            command = await parse_mock_json(request, PrepareReferenceIntent, max_bytes=4096)
            assert delivery is not None
            outcome = await deliver_reference(
                delivery.attempts(current, _id(incident_id), command), receiver
            )
            view = await tracking.tracking(current, _id(incident_id))
            return JSONResponse(
                {
                    "mode": "mock",
                    "reference_mode": "reference",
                    "read_only": False,
                    "reference_action_available": True,
                    "operational_dispatch": False,
                    "dispatch_connected": False,
                    "dispatch_authorized": False,
                    "outcome": outcome.state,
                    "tracking": jsonable_encoder(asdict(view)),
                }
            )

    @router.post("/incidents/{incident_id}/work-order")
    async def prepare_work_order(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        command = await parse_mock_json(request, PrepareWorkOrder, max_bytes=8192)
        saved = await orders.prepare(current, _id(incident_id), command)
        return JSONResponse(
            {
                "mode": "mock",
                "dispatch_connected": False,
                "dispatch_authorized": False,
                "draft_review": {
                    "incident_id": str(saved.incident_id),
                    "organization_id": str(saved.organization_id),
                    "current_version": saved.incident_version,
                    "work_order": jsonable_encoder(asdict(saved)),
                },
            }
        )

    @router.get("/incidents/{incident_id}/assignment-review")
    async def read_assignment_review(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        if request.query_params:
            raise HTTPException(400)
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400)
        view = await orders.assignment(current, _id(incident_id))
        return JSONResponse(
            {
                "mode": "mock",
                "dispatch_connected": False,
                "dispatch_authorized": False,
                "assignment_view": jsonable_encoder(asdict(view)),
            }
        )

    @router.post("/incidents/{incident_id}/assignment-review")
    async def save_assignment_review(
        incident_id: str, request: Request, current: SessionMembershipActor = Depends(actor)
    ) -> Response:
        command = await parse_mock_json(request, ReviewAssignment, max_bytes=8192)
        saved = await orders.review_assignment(current, _id(incident_id), command)
        return JSONResponse(
            {
                "mode": "mock",
                "dispatch_connected": False,
                "dispatch_authorized": False,
                "assignment_view": {
                    "incident_id": str(saved.incident_id),
                    "organization_id": str(saved.organization_id),
                    "current_version": saved.version,
                    "work_order_id": str(saved.work_order_id),
                    "assignment_review": jsonable_encoder(asdict(saved)),
                },
            }
        )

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

    if directory is not None:

        @router.get("/directory/locations")
        async def locations(
            request: Request, current: SessionMembershipActor = Depends(actor)
        ) -> Response:
            limit, after, permission = await _page_query(request, with_permission=True)
            assert directory is not None
            page = await directory.locations(
                current, permission=permission, limit=limit, after=after
            )
            return JSONResponse(
                {"mode": "mock", "permission": permission, "page": jsonable_encoder(asdict(page))}
            )

        @router.get("/incidents")
        async def queue(
            request: Request, current: SessionMembershipActor = Depends(actor)
        ) -> Response:
            limit, after, _ = await _page_query(request)
            assert directory is not None
            page = await directory.incidents(current, limit=limit, after=after)
            return JSONResponse(
                {
                    "mode": "mock",
                    "dispatch_connected": False,
                    "page": jsonable_encoder(asdict(page)),
                }
            )

        if setup is not None:

            @router.get("/setup/locations")
            async def registry(
                request: Request, current: SessionMembershipActor = Depends(actor)
            ) -> Response:
                limit, after, _ = await _page_query(request)
                assert directory is not None
                page = await directory.admin_locations(current, limit=limit, after=after)
                return JSONResponse({"mode": "mock", "page": jsonable_encoder(asdict(page))})

    if setup is not None:

        @router.get("/setup/access/{user_id}/{location_id}/{permission}")
        async def explain_access(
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
            explanation = await setup.explain_access(
                current, _id(user_id), _id(location_id), permission
            )
            return JSONResponse(
                {
                    "mode": "mock",
                    "requires_current_session": True,
                    "access": jsonable_encoder(asdict(explanation)),
                }
            )

        @router.get("/setup/members")
        async def members(
            request: Request, current: SessionMembershipActor = Depends(actor)
        ) -> Response:
            limit, after, _ = await _page_query(request)
            assert setup is not None
            page = await setup.members(current, limit=limit, after=after)
            return JSONResponse({"mode": "mock", "page": jsonable_encoder(asdict(page))})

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
