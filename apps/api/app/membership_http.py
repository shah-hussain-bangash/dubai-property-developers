"""Private responses shared by explicitly installed mock membership HTTP routes."""

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute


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
