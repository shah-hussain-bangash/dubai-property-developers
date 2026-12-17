"""Fictional local repair attestations; no equipment or incident-closure authority."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator

from core.security.organization_membership import valid_id
from schemas.facilities.models import WaterLeakReport


class RepairBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    work_order_id: UUID
    version: StrictInt = Field(ge=1, le=2147483647)
    receipt_id: UUID
    reference_only_confirmed: StrictBool

    @field_validator("work_order_id", "receipt_id")
    @classmethod
    def identifier(cls, value: UUID) -> UUID:
        valid_id(value)
        return value

    @field_validator("reference_only_confirmed")
    @classmethod
    def confirmed(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Explicit fictional-repair confirmation required")
        return value


class SubmitRepair(RepairBinding):
    request_id: UUID
    notes: str = Field(min_length=1, max_length=3000)
    evidence_note: str = Field(min_length=1, max_length=1000)

    @field_validator("request_id")
    @classmethod
    def request_identifier(cls, value: UUID) -> UUID:
        valid_id(value)
        return value

    @field_validator("notes", "evidence_note")
    @classmethod
    def readable(cls, value: str) -> str:
        return WaterLeakReport.readable_text(value)


class VerifyRepair(RepairBinding):
    submission_id: UUID
    decision: Literal["verified", "rejected"]
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("submission_id")
    @classmethod
    def submission_identifier(cls, value: UUID) -> UUID:
        valid_id(value)
        return value

    @field_validator("reason")
    @classmethod
    def readable(cls, value: str) -> str:
        return WaterLeakReport.readable_text(value)
