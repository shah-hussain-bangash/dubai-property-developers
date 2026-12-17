"""Immutable server-only approval for a local durable operator-session rehearsal."""

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from core.security.organization_membership import valid_id
from core.security.organization_setup import aware


@dataclass(frozen=True, slots=True)
class ReviewedOperatorAccess:
    review_id: UUID
    operator_id: UUID
    platform_organization_id: UUID
    organization_id: UUID
    reviewed_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        for value in (
            self.review_id,
            self.operator_id,
            self.platform_organization_id,
            self.organization_id,
        ):
            valid_id(value)
        if self.platform_organization_id == self.organization_id:
            raise ValueError("Separate reviewed platform and target organizations required")
        object.__setattr__(self, "reviewed_at", aware(self.reviewed_at))
        object.__setattr__(self, "expires_at", aware(self.expires_at))
        if not timedelta(0) < self.expires_at - self.reviewed_at <= timedelta(days=7):
            raise ValueError("Bounded reviewed operator access required")

    def fingerprint(self) -> str:
        return hashlib.sha256(
            json.dumps(asdict(self), sort_keys=True, default=str).encode()
        ).hexdigest()


@dataclass(frozen=True, slots=True)
class IssuedOperatorSession:
    session_id: UUID
    organization_id: UUID
    expires_at: datetime
    token: str = field(repr=False)
