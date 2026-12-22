"""Explicit preparation of a held reference intent, never permission to dispatch."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator

from core.security.organization_membership import valid_id


class PrepareReferenceIntent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    work_order_id: UUID
    assignment_review_id: UUID
    version: StrictInt = Field(ge=1, le=2147483647)
    draft_proof: str = Field(pattern=r"^[0-9a-f]{64}$")
    reference_only_confirmed: StrictBool

    @field_validator("work_order_id", "assignment_review_id")
    @classmethod
    def identifier(cls, value: UUID) -> UUID:
        valid_id(value)
        return value

    @field_validator("reference_only_confirmed")
    @classmethod
    def confirmed(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Explicit non-operational reference confirmation required")
        return value
