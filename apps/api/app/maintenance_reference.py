"""Explicit loopback-only reference receiver; never installed in the application runtime."""

import asyncio
import ipaddress
from collections.abc import Callable, Coroutine, Mapping
from types import MappingProxyType
from typing import Any
from uuid import UUID

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import SecretStr

from apps.api.app.membership_http import parse_mock_json
from core.exceptions.errors import ConflictError, WebhookVerificationError
from core.security.organization_membership import valid_id
from core.security.webhooks import verify_hmac_sha256
from integrations.maintenance.contracts import ReferenceOrder, canonical_document, signed_context
from integrations.maintenance.reference_store import ReferenceMaintenanceStore


class ReferenceRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                if (
                    request.client is None
                    or not ipaddress.ip_address(request.client.host).is_loopback
                ):
                    raise HTTPException(403)
                async with asyncio.timeout(5):
                    response = await original(request)
            except HTTPException as error:
                response = JSONResponse(
                    {"detail": "Reference request unavailable"}, status_code=error.status_code
                )
            except WebhookVerificationError:
                response = JSONResponse(
                    {"detail": "Reference request unavailable"}, status_code=403
                )
            except ConflictError:
                response = JSONResponse({"detail": "Reference source conflict"}, status_code=409)
            except ValueError:
                response = JSONResponse({"detail": "Invalid reference request"}, status_code=422)
            except Exception:
                response = JSONResponse(
                    {"detail": "Reference request unavailable"}, status_code=503
                )
            response.headers.update(
                {
                    "Cache-Control": "no-store",
                    "Referrer-Policy": "no-referrer",
                    "X-Content-Type-Options": "nosniff",
                    "X-DPD-Maintenance-Mode": "reference",
                }
            )
            return response

        return handle


def identifier(value: str) -> UUID:
    parsed = UUID(value)
    valid_id(parsed)
    if str(parsed) != value:
        raise ValueError("Canonical reference ID required")
    return parsed


class ScopedNonces:
    def __init__(self, store: ReferenceMaintenanceStore, org: UUID):
        self.store, self.org = store, org

    async def seen_before(self, nonce: str, ttl_seconds: int) -> bool:
        return await asyncio.to_thread(self.store.seen_before, self.org, nonce, ttl_seconds)


def create_reference_receiver(
    *, store: ReferenceMaintenanceStore, secrets: Mapping[UUID, SecretStr], environment: str
) -> FastAPI:
    if (
        environment not in {"test", "development"}
        or not isinstance(store, ReferenceMaintenanceStore)
        or not secrets
    ):
        raise ValueError("Explicit local reference receiver required")
    checked = {}
    for org, key in secrets.items():
        valid_id(org)
        if not isinstance(key, SecretStr) or len(key.get_secret_value()) < 32:
            raise ValueError("A separate strong reference signing key is required")
        checked[org] = key
    keys = MappingProxyType(checked)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    router = APIRouter(route_class=ReferenceRoute)

    async def authenticate(request: Request, org: UUID, body: bytes) -> None:
        key = keys.get(org)
        if key is None:
            raise HTTPException(403)
        values = []
        for name in ("X-Maintenance-Timestamp", "X-Maintenance-Nonce", "X-Maintenance-Signature"):
            headers = request.headers.getlist(name)
            if len(headers) != 1:
                raise HTTPException(403)
            values.append(headers[0])
        timestamp, nonce, signature = values
        if (
            not timestamp.isascii()
            or not timestamp.isdecimal()
            or not 1 <= len(timestamp) <= 12
            or str(int(timestamp)) != timestamp
            or str(identifier(nonce)) != nonce
        ):
            raise HTTPException(403)
        await verify_hmac_sha256(
            secret=key.get_secret_value(),
            body=signed_context(request.method, request.url.path, nonce, body),
            signature=signature,
            timestamp=timestamp,
            nonce=nonce,
            nonce_store=ScopedNonces(store, org),
            now=store.now(),
        )

    @router.post("/reference/v1/organizations/{organization_id}/orders/{source_reference}")
    async def receive(organization_id: str, source_reference: str, request: Request) -> Response:
        org, ref = identifier(organization_id), identifier(source_reference)
        order = await parse_mock_json(request, ReferenceOrder, max_bytes=8192)
        if order.organization_id != org or order.source_reference != ref:
            raise HTTPException(409)
        if request.headers.getlist("Idempotency-Key") != [str(ref)]:
            raise HTTPException(400)
        await authenticate(request, org, canonical_document(order))
        receipt = await asyncio.to_thread(store.accept, order)
        return JSONResponse(jsonable_encoder(receipt))

    @router.get("/reference/v1/organizations/{organization_id}/orders/{source_reference}")
    async def lookup(organization_id: str, source_reference: str, request: Request) -> Response:
        org, ref = identifier(organization_id), identifier(source_reference)
        if request.query_params:
            raise HTTPException(400)
        async with asyncio.timeout(2):
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400)
        await authenticate(request, org, b"")
        receipt = await asyncio.to_thread(store.lookup, org, ref)
        if receipt is None:
            raise HTTPException(404)
        return JSONResponse(jsonable_encoder(receipt))

    app.include_router(router)
    return app
