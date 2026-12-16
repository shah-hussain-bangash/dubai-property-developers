"""Loopback reference client: fresh signed reads, one write, then reconciliation."""

import asyncio
import ipaddress
import time
from collections.abc import Callable
from uuid import UUID, uuid4

import httpx
from pydantic import SecretStr

from core.exceptions.errors import IntegrationError
from core.resilience.retry import RetryPolicy, retry_async
from core.security.organization_membership import valid_id
from core.security.webhooks import compute_hmac_sha256
from integrations.base import IntegrationRequestRejected
from integrations.maintenance.contracts import (
    DeliveryOutcome,
    ReferenceOrder,
    ReferenceReceipt,
    canonical_document,
    decode_document,
    signed_context,
    validate_receipt,
)


class ReferenceReceiptConflict(ValueError):
    pass


class ReferenceMaintenanceClient:
    def __init__(
        self,
        *,
        base_url: str,
        organization_id: UUID,
        signing_key: SecretStr,
        environment: str,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ):
        valid_id(organization_id)
        url = httpx.URL(base_url)
        if (
            environment not in {"test", "development"}
            or url.scheme not in {"http", "https"}
            or not url.host
            or url.port is None
            or not ipaddress.ip_address(url.host).is_loopback
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path != "/"
            or not isinstance(signing_key, SecretStr)
            or len(signing_key.get_secret_value()) < 32
            or not callable(clock)
        ):
            raise ValueError("Explicit numeric-loopback reference configuration required")
        self.org, self._key, self._clock = organization_id, signing_key, clock
        self._http = httpx.AsyncClient(
            base_url=url, transport=transport, follow_redirects=False, trust_env=False, timeout=2
        )
        self._reads = RetryPolicy(
            max_attempts=2,
            base_delay_seconds=0.05,
            max_delay_seconds=0.1,
            timeout_seconds=3,
            jitter=False,
        )

    def _order(self, order: ReferenceOrder) -> ReferenceOrder:
        if not isinstance(order, ReferenceOrder):
            raise ValueError("Validated reference order required")
        order = ReferenceOrder.model_validate(order.model_dump())
        if order.organization_id != self.org:
            raise ValueError("Reference client organization mismatch")
        return order

    async def _once(self, method: str, order: ReferenceOrder) -> ReferenceReceipt | None:
        path = f"/reference/v1/organizations/{self.org}/orders/{order.source_reference}"
        nonce = str(uuid4())
        timestamp = str(int(self._clock()))
        body = canonical_document(order) if method == "POST" else b""
        signature = compute_hmac_sha256(
            self._key.get_secret_value(), timestamp, signed_context(method, path, nonce, body)
        )
        headers = {
            "Accept": "application/json",
            "X-Maintenance-Timestamp": timestamp,
            "X-Maintenance-Nonce": nonce,
            "X-Maintenance-Signature": signature,
        }
        if method == "POST":
            headers.update(
                {"Content-Type": "application/json", "Idempotency-Key": str(order.source_reference)}
            )
        try:
            async with (
                asyncio.timeout(2),
                self._http.stream(method, path, content=body, headers=headers) as response,
            ):
                if method == "GET" and response.status_code == 404:
                    return None
                if response.status_code == 429 or response.status_code >= 500:
                    raise IntegrationError("Reference receiver unavailable")
                if response.status_code != 200:
                    raise IntegrationRequestRejected(
                        "Reference response rejected", details={"status": response.status_code}
                    )
                if (
                    response.headers.get("content-type") != "application/json"
                    or response.headers.get("content-encoding", "identity") != "identity"
                ):
                    raise ValueError("Invalid reference response format")
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > 16384:
                        raise ValueError("Oversized reference response")
                receipt = ReferenceReceipt.model_validate(decode_document(bytes(raw)))
                try:
                    validate_receipt(order, receipt)
                except ValueError as error:
                    raise ReferenceReceiptConflict("Reference receipt binding conflict") from error
                return receipt
        except (httpx.TransportError, TimeoutError) as error:
            raise IntegrationError("Reference transport outcome unavailable") from error

    async def _lookup(self, order: ReferenceOrder) -> ReferenceReceipt | None:
        async def read() -> ReferenceReceipt | None:
            return await self._once("GET", order)

        return await retry_async(read, self._reads)

    async def reconcile(self, order: ReferenceOrder) -> DeliveryOutcome:
        order = self._order(order)
        try:
            receipt = await self._lookup(order)
            return (
                DeliveryOutcome(state="confirmed_reference", receipt=receipt)
                if receipt
                else DeliveryOutcome(state="uncertain")
            )
        except ReferenceReceiptConflict:
            return DeliveryOutcome(state="conflict")
        except (IntegrationError, ValueError):
            return DeliveryOutcome(state="uncertain")

    async def deliver(self, order: ReferenceOrder) -> DeliveryOutcome:
        order = self._order(order)
        # Read failures cannot authorize a write. A stored receipt avoids a repeated POST.
        try:
            existing = await self._lookup(order)
            if existing:
                return DeliveryOutcome(state="confirmed_reference", receipt=existing)
        except ReferenceReceiptConflict:
            return DeliveryOutcome(state="conflict")
        except (IntegrationError, ValueError):
            return DeliveryOutcome(state="uncertain")
        try:
            receipt = await self._once("POST", order)
            if receipt:
                return DeliveryOutcome(state="confirmed_reference", receipt=receipt)
        except (IntegrationError, ValueError):
            pass
        # No automatic write retry, even when lookup returns 404 after an uncertain POST.
        return await self.reconcile(order)

    async def aclose(self) -> None:
        await self._http.aclose()
