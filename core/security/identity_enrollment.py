"""Immutable server-held enrollment reviews; not request or verifier models."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from core.security.membership_sessions import identity_text
from core.security.organization_membership import valid_id, valid_version
from core.security.organization_setup import aware

# The existing 0010 database check remains unchanged. Supporting another issuer
# requires an independently reviewed schema and verifier/enrollment policy.
ENROLLMENT_ISSUER = "https://accounts.google.com"


@dataclass(frozen=True, slots=True)
class ReviewedIdentityEnrollment:
    review_id: UUID
    operator_id: UUID
    organization_id: UUID
    user_id: UUID
    membership_version: int
    issuer: str = field(repr=False)
    subject: str = field(repr=False)
    reviewed_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        for value in (self.review_id, self.operator_id, self.organization_id, self.user_id):
            valid_id(value)
        valid_version(self.membership_version)
        if self.operator_id == self.user_id:
            raise ValueError("Separate reviewed platform operator required")
        if self.issuer != ENROLLMENT_ISSUER:
            raise ValueError("Enrollment issuer is not supported by the reviewed schema")
        identity_text(self.subject)
        for key in ("reviewed_at", "expires_at"):
            object.__setattr__(self, key, aware(getattr(self, key)))
        if not timedelta(0) < self.expires_at - self.reviewed_at <= timedelta(days=7):
            raise ValueError("Review must expire within seven days")

    def fingerprint(self) -> str:
        value = json.dumps(asdict(self), sort_keys=True, default=str, ensure_ascii=False)
        return hashlib.sha256(value.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class EnrolledOrganizationIdentity:
    identity_id: UUID
    organization_id: UUID
    user_id: UUID
    membership_version: int
