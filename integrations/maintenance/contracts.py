"""Versioned non-operational reference contract, not a dispatch authorization."""

import json
from hashlib import sha256
from typing import Any, Literal, NoReturn
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt, field_validator

from core.security.organization_membership import valid_id
from schemas.facilities.models import WaterLeakReport


class ReferenceOrder(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    mode: Literal["reference"]
    operational_dispatch: Literal[False]
    organization_id: UUID
    source_reference: UUID
    work_order_id: UUID
    incident_id: UUID
    incident_version: StrictInt = Field(ge=1, le=2147483647)
    location_id: UUID
    assignee_id: UUID
    assignment_review_id: UUID
    draft_proof: str = Field(pattern=r"^[0-9a-f]{64}$")
    proposed_action: str = Field(min_length=1, max_length=1000, repr=False)

    @field_validator(
        "organization_id",
        "source_reference",
        "work_order_id",
        "incident_id",
        "location_id",
        "assignee_id",
        "assignment_review_id",
    )
    @classmethod
    def identifier(cls, value: UUID) -> UUID:
        valid_id(value)
        return value

    @field_validator("operational_dispatch", mode="before")
    @classmethod
    def reference_only(cls, value: object) -> Literal[False]:
        if value is not False:
            raise ValueError("Only explicitly non-operational reference orders are accepted")
        return False

    @field_validator("proposed_action")
    @classmethod
    def readable(cls, value: str) -> str:
        return WaterLeakReport.readable_text(value)


class ReferenceReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    mode: Literal["reference"]
    operational_dispatch: Literal[False]
    organization_id: UUID
    source_reference: UUID
    work_order_id: UUID
    assignment_review_id: UUID
    draft_proof: str = Field(pattern=r"^[0-9a-f]{64}$")
    request_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    external_order_id: UUID
    status: Literal["received_reference"]
    received_at: AwareDatetime

    @field_validator(
        "organization_id",
        "source_reference",
        "work_order_id",
        "assignment_review_id",
        "external_order_id",
    )
    @classmethod
    def identifier(cls, value: UUID) -> UUID:
        valid_id(value)
        return value

    @field_validator("operational_dispatch", mode="before")
    @classmethod
    def reference_only(cls, value: object) -> Literal[False]:
        return ReferenceOrder.reference_only(value)


class DeliveryOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    state: Literal["confirmed_reference", "uncertain", "conflict"]
    receipt: ReferenceReceipt | None = None


def canonical_document(value: BaseModel) -> bytes:
    return json.dumps(
        value.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def order_digest(order: ReferenceOrder) -> str:
    return sha256(canonical_document(order)).hexdigest()


def signed_context(method: str, path: str, nonce: str, body: bytes) -> bytes:
    return (method + " " + path + "\n" + nonce + "\n").encode() + body


def decode_document(raw: bytes) -> object:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError("Duplicate reference response key")
            data[key] = value
        return data

    def constant(value: str) -> NoReturn:
        raise ValueError("Non-finite reference response value")

    if len(raw) > 16384:
        raise ValueError("Bounded reference response required")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=constant)


def validate_receipt(order: ReferenceOrder, receipt: ReferenceReceipt) -> None:
    if (
        receipt.organization_id,
        receipt.source_reference,
        receipt.work_order_id,
        receipt.assignment_review_id,
        receipt.draft_proof,
        receipt.request_digest,
    ) != (
        order.organization_id,
        order.source_reference,
        order.work_order_id,
        order.assignment_review_id,
        order.draft_proof,
        order_digest(order),
    ):
        raise ValueError("Reference receipt does not match the submitted source")
