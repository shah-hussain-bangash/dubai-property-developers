"""Local draft preparation; never an assignment approval or dispatch command."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from core.security.organization_membership import valid_id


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
