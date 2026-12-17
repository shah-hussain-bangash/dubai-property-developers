"""Local draft preparation; never an assignment approval or dispatch command."""

from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

from core.security.organization_membership import valid_id
from schemas.facilities.models import WaterLeakReport


class PrepareWorkOrder(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    request_id: UUID
    version: StrictInt = Field(ge=1, le=2147483647)
    approval_id: UUID
    assignee_id: UUID
    assignee_membership_version: StrictInt = Field(ge=1)
    work_grant_id: UUID
    work_grant_version: StrictInt = Field(ge=1)

    @field_validator("request_id", "approval_id", "assignee_id", "work_grant_id")
    @classmethod
    def identifier(cls, value: UUID) -> UUID:
        valid_id(value)
        return value


class ReviewAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    work_order_id: UUID
    version: StrictInt = Field(ge=1, le=2147483647)
    draft_proof: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=1, max_length=1000)
    availability_confirmed: StrictBool
    skills_confirmed: StrictBool

    @field_validator("work_order_id")
    @classmethod
    def identifier(cls, value: UUID) -> UUID:
        valid_id(value)
        return value

    @field_validator("reason")
    @classmethod
    def readable(cls, value: str) -> str:
        return WaterLeakReport.readable_text(value)

    @model_validator(mode="after")
    def confirmations(self) -> "ReviewAssignment":
        if self.decision == "approved" and not (
            self.availability_confirmed and self.skills_confirmed
        ):
            raise ValueError("Approval requires both explicit local reviewer confirmations")
        return self
