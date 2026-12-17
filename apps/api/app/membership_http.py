"""Private responses shared by explicitly installed mock membership HTTP routes."""

import asyncio
import json
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ValidationError


def private(response: Response) -> Response:
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Pragma": "no-cache",
            "Referrer-Policy": "no-referrer",
            "X-DPD-Auth-Mode": "mock",
        }
    )
    return response


class PrivateMockAuthRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                response = await original(request)
            except HTTPException as error:
                response = JSONResponse(
                    {"detail": "Mock membership authentication unavailable"},
                    status_code=error.status_code,
                )
            except Exception:
                response = JSONResponse(
                    {"detail": "Mock membership authentication unavailable"}, status_code=401
                )
            return private(response)

        return handle


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member")
        result[key] = value
    return result


def _constant(value: str) -> None:
    raise ValueError("Non-finite JSON value")


async def parse_mock_json[B: BaseModel](
    request: Request, model: type[B], *, max_bytes: int = 4096
) -> B:
    if type(max_bytes) is not int or not 1 <= max_bytes <= 16384:
        raise ValueError("Reviewed request size limit required")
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
                if len(raw) > max_bytes:
                    raise ValueError("Bounded request required")
        return model.model_validate(
            json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
        )
    except (ValueError, ValidationError, TimeoutError):
        raise HTTPException(422) from None
