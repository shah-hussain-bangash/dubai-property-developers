"""Commercial membership contracts; callers must supply verified server identities.

These values are not HTTP request models or an identity/token verifier.
Legacy portal roles and account approval are deliberately not changed here.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from email_validator import EmailNotValidError, validate_email


class OrganizationRole(StrEnum):
    OWNER = "owner"
    MANAGER = "manager"
    AGENT = "agent"
    AUDITOR = "auditor"


class MembershipStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    REVOKED = "revoked"


def valid_id(value: UUID) -> None:
    if not isinstance(value, UUID) or value.int == 0:
        raise ValueError("Nonzero trusted UUID required")


def valid_version(value: int) -> None:
    if type(value) is not int or value < 1:
        raise ValueError("Positive membership/invitation version required")


def normalize_invitation_email(value: str) -> str:
    if not isinstance(value, str) or len(value) > 254:
        raise ValueError("Valid invitation email required")
    try:
        # Canonicalize the domain, but do not case-fold the local part: that
        # would equate distinct verified addresses (including Unicode forms).
        normalized = validate_email(value, check_deliverability=False).normalized
    except EmailNotValidError:
        raise ValueError("Valid invitation email required") from None
    if len(normalized) > 254:
        raise ValueError("Invitation email exceeds storage limit")
    return normalized


def invitation_digest(token: str) -> str:
    if not isinstance(token, str) or re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is None:
        raise ValueError("Invalid invitation token")
    return hashlib.sha256(token.encode("ascii")).hexdigest()


@dataclass(frozen=True, slots=True)
class MembershipActor:
    organization_id: UUID
    user_id: UUID
    membership_version: int

    def __post_init__(self) -> None:
        valid_id(self.organization_id)
        valid_id(self.user_id)
        valid_version(self.membership_version)


@dataclass(frozen=True, slots=True)
class SessionMembershipActor(MembershipActor):
    """Internal request identity; never accepted from a client payload."""

    session_id: UUID

    def __post_init__(self) -> None:
        MembershipActor.__post_init__(self)
        valid_id(self.session_id)


@dataclass(frozen=True, slots=True)
class InvitationSnapshot:
    id: UUID
    organization_id: UUID
    email: str = field(repr=False)
    role: OrganizationRole
    status: str
    version: int
    created_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class VerifiedInvitationRecipient:
    """Only an authenticated identity adapter may construct this assertion.

    user_id is an existing app account, not an account selected by email.
    The adapter must verify issuer, subject, email ownership and account mapping.
    No HTTP route accepts this assertion in the current foundation.
    """

    organization_id: UUID
    user_id: UUID
    email: str = field(repr=False)
    email_verified: bool = False

    def __post_init__(self) -> None:
        valid_id(self.organization_id)
        valid_id(self.user_id)
        if self.email_verified is not True:
            raise ValueError("Verified email ownership required")
        object.__setattr__(self, "email", normalize_invitation_email(self.email))


@dataclass(frozen=True, slots=True)
class MembershipSnapshot:
    organization_id: UUID
    user_id: UUID
    role: OrganizationRole
    status: MembershipStatus
    version: int


@dataclass(frozen=True, slots=True)
class IssuedInvitation:
    id: UUID
    organization_id: UUID
    role: OrganizationRole
    expires_at: datetime
    token: str = field(repr=False)
