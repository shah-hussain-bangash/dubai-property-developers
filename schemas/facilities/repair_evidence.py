"""Small fictional UTF-8 text evidence; no public upload or photo/PDF claims."""

import base64
from uuid import UUID

from pydantic import Field, field_validator

from core.security.organization_membership import valid_id
from schemas.facilities.repairs import RepairBinding


def text_bytes(value: str) -> bytes:
    data = base64.b64decode(value, validate=True)
    if not 1 <= len(data) <= 4096 or base64.b64encode(data).decode("ascii") != value:
        raise ValueError("Canonical text evidence up to 4096 bytes required")
    text = data.decode("utf-8")
    if any((ord(c) < 32 and c not in "\r\n\t") or 127 <= ord(c) <= 159 for c in text):
        raise ValueError("Unsupported text control character")
    return data


class AttachRepairText(RepairBinding):
    submission_id: UUID
    request_id: UUID
    filename: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,74}\.txt$")
    content_base64: str = Field(min_length=4, max_length=5464, repr=False)

    @field_validator("submission_id", "request_id")
    @classmethod
    def evidence_identifier(cls, value: UUID) -> UUID:
        valid_id(value)
        return value

    @field_validator("content_base64")
    @classmethod
    def readable(cls, value: str) -> str:
        text_bytes(value)
        return value
