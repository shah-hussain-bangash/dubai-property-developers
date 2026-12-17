"""Server-only reviewed replacement policy; no identity or MFA verification."""

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from core.security.organization_membership import valid_id
from core.security.organization_setup import aware


class OperatorReplacementMode(StrEnum):
    REAUTHENTICATE = "reauthenticate"
    RECOVER = "recover"


@dataclass(frozen=True, slots=True)
class ReviewedOperatorReplacement:
    review_id: UUID
    access_review_id: UUID
    predecessor_id: UUID
    reviewer_id: UUID
    mode: OperatorReplacementMode
    reviewed_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        for value in (self.review_id, self.access_review_id, self.predecessor_id, self.reviewer_id):
            valid_id(value)
        if not isinstance(self.mode, OperatorReplacementMode):
            raise ValueError("Explicit reviewed replacement mode required")
        object.__setattr__(self, "reviewed_at", aware(self.reviewed_at))
        object.__setattr__(self, "expires_at", aware(self.expires_at))
        if not timedelta(0) < self.expires_at - self.reviewed_at <= timedelta(minutes=10):
            raise ValueError("Replacement review must expire within ten minutes")

    def fingerprint(self) -> str:
        return hashlib.sha256(
            json.dumps(asdict(self), sort_keys=True, default=str).encode()
        ).hexdigest()
