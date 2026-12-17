"""Bounded water-leak intake, independent of AI and dispatch."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from core.security.organization_membership import valid_id


class WaterLeakReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    location_id: UUID
    description: str = Field(min_length=1, max_length=3000)
    reported_urgent: StrictBool = False

    @field_validator("location_id")
    @classmethod
    def nonzero_location(cls, value: UUID) -> UUID:
        valid_id(value)
        return value

    @field_validator("description")
    @classmethod
    def readable_text(cls, value: str) -> str:
        if any(ord(char) < 32 and char not in "\n\t" for char in value):
            raise ValueError("Report text contains unsupported control characters")
        return value


class DetailsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=1000)

    @field_validator("question")
    @classmethod
    def readable_text(cls, value: str) -> str:
        return WaterLeakReport.readable_text(value)


class ManualAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    findings: str = Field(min_length=1, max_length=3000)
    proposed_action: str = Field(min_length=1, max_length=1000)
    urgency: Literal["routine", "urgent"]

    @field_validator("findings", "proposed_action")
    @classmethod
    def readable_text(cls, value: str) -> str:
        return WaterLeakReport.readable_text(value)


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def readable_text(cls, value: str) -> str:
        return WaterLeakReport.readable_text(value)
