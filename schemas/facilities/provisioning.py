"""Explicit organization-admin location and grant commands; no role inference."""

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


class CreateLocation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    id: UUID
    kind: Literal["building", "unit", "asset"]
    code: str = Field(min_length=1, max_length=80)
    parent_id: UUID | None = None

    @field_validator("id", "parent_id")
    @classmethod
    def identifier(cls, value: UUID | None) -> UUID | None:
        if value is not None:
            valid_id(value)
        return value

    @field_validator("code")
    @classmethod
    def code_text(cls, value: str) -> str:
        WaterLeakReport.readable_text(value)
        if "\n" in value or "\t" in value:
            raise ValueError("Single-line location code required")
        return value

    @model_validator(mode="after")
    def hierarchy(self) -> "CreateLocation":
        if (self.kind == "building") != (self.parent_id is None) or self.parent_id == self.id:
            raise ValueError("Building root or distinct parent required")
        return self


class ChangeGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    user_id: UUID
    location_id: UUID
    permission: Literal["report", "review", "work"]
    active: StrictBool
    membership_version: StrictInt = Field(ge=1)
    version: StrictInt = Field(ge=0)

    @field_validator("user_id", "location_id")
    @classmethod
    def identifier(cls, value: UUID) -> UUID:
        valid_id(value)
        return value
