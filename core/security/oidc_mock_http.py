"""Bounded JSON response reader shared by explicitly mock-only OIDC adapters."""

import json
from typing import Any

import httpx


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate response member")
        result[key] = value
    return result


def _invalid_number(value: str) -> None:
    raise ValueError("Non-finite JSON response")


async def read_mock_oidc_json(response: httpx.Response) -> dict[str, Any]:
    if (
        response.status_code != 200
        or response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        != "application/json"
        or response.headers.get("content-encoding", "identity").lower() != "identity"
    ):
        raise ValueError("JSON endpoint refused")
    length = response.headers.get("content-length")
    if length is not None and not 0 <= int(length) <= 32768:
        raise ValueError("Oversized JSON response")
    raw = bytearray()
    async for chunk in response.aiter_bytes(4096):
        raw.extend(chunk)
        if len(raw) > 32768:
            raise ValueError("Oversized JSON response")
    body = json.loads(bytes(raw), object_pairs_hook=_unique_object, parse_constant=_invalid_number)
    if not isinstance(body, dict):
        raise ValueError("JSON object required")
    return body
