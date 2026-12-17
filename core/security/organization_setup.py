"""Trusted, reviewed setup inputs. No HTTP model or identity/MFA verifier."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from uuid import UUID

from core.security.organization_membership import normalize_invitation_email, valid_id


def aware(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Aware server timestamp required")
    return value.astimezone(UTC)


def label(value: str, limit: int) -> None:
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or len(value) > limit
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise ValueError("Bounded nonempty display text required")


class SetupMode(StrEnum):
    NEW = "new"
    EXISTING = "existing"


@dataclass(frozen=True, slots=True)
class VerifiedSetupOperator:
    """Construct only after trusted identity mapping and fresh MFA verification.

    No caller-supplied role grants access; the reviewed plan pins the operator.
    No production adapter accepts/constructs this assertion yet.
    """

    user_id: UUID
    mfa_verified_at: datetime

    def __post_init__(self) -> None:
        valid_id(self.user_id)
        object.__setattr__(self, "mfa_verified_at", aware(self.mfa_verified_at))


@dataclass(frozen=True, slots=True)
class ReviewedOrganizationSetup:
    """Immutable server configuration, never a public setup request body.

    Each plan selects exact canonical IDs. EXISTING never searches by email or
    changes account approval; NEW explicitly approves a newly allocated owner.
    """

    review_id: UUID
    operator_id: UUID
    organization_id: UUID
    owner_id: UUID
    name: str
    slug: str
    owner_email: str = field(repr=False)
    owner_name: str = field(repr=False)
    mode: SetupMode
    reviewed_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        for value in (self.review_id, self.operator_id, self.organization_id, self.owner_id):
            valid_id(value)
        if self.operator_id == self.owner_id:
            raise ValueError("Operator cannot provision itself as first owner")
        label(self.name, 200)
        label(self.owner_name, 200)
        if (
            not isinstance(self.slug, str)
            or re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", self.slug) is None
            or len(self.slug) > 80
        ):
            raise ValueError("Canonical organization slug required")
        if not isinstance(self.mode, SetupMode):
            raise ValueError("Explicit setup mode required")
        object.__setattr__(self, "owner_email", normalize_invitation_email(self.owner_email))
        for key in ("reviewed_at", "expires_at"):
            object.__setattr__(self, key, aware(getattr(self, key)))
        if not timedelta(0) < self.expires_at - self.reviewed_at <= timedelta(days=7):
            raise ValueError("Review must expire within seven days")

    def fingerprint(self) -> str:
        serialized = json.dumps(asdict(self), sort_keys=True, default=str, ensure_ascii=False)
        return hashlib.sha256(serialized.encode()).hexdigest()
