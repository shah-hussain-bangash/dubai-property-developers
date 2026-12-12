"""Trusted provider assertions and commercial session values; no JWT/MFA verifier."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID

from core.security.organization_membership import (
    MembershipSnapshot,
    normalize_invitation_email,
    valid_id,
)
from core.security.organization_setup import aware


def identity_text(value: str) -> None:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > 255
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise ValueError("Exact bounded identity value required")


def valid_issuer(value: str) -> None:
    identity_text(value)
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Exact HTTPS issuer required")


def identity_fingerprint(issuer: str, subject: str) -> str:
    return hashlib.sha256(json.dumps([issuer, subject], ensure_ascii=False).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class VerifiedOrganizationIdentity:
    """Only trusted provider verification may construct this assertion.

    Verify signature, exact issuer/audience, nonce/state, lifetime, subject and
    actual MFA assurance first. No request body or existing dev principal is
    evidence. Email is deliberately absent: it never selects/links an account.
    """

    issuer: str = field(repr=False)
    subject: str = field(repr=False)
    authenticated_at: datetime
    mfa_verified_at: datetime | None = None

    def __post_init__(self) -> None:
        valid_issuer(self.issuer)
        identity_text(self.subject)
        object.__setattr__(self, "authenticated_at", aware(self.authenticated_at))
        if self.mfa_verified_at is not None:
            object.__setattr__(self, "mfa_verified_at", aware(self.mfa_verified_at))
            if self.mfa_verified_at > self.authenticated_at:
                raise ValueError("MFA must be part of the verified authentication event")


@dataclass(frozen=True, slots=True)
class IssuedMembershipSession:
    id: UUID
    expires_at: datetime
    token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class VerifiedInvitationIdentity:
    """Internal verified signed claims, not a request/email-account lookup model."""

    organization_id: UUID
    client_id: str = field(repr=False)
    identity: VerifiedOrganizationIdentity = field(repr=False)
    email: str = field(repr=False)
    expires_at: datetime

    def __post_init__(self) -> None:
        valid_id(self.organization_id)
        identity_text(self.client_id)
        if not isinstance(self.identity, VerifiedOrganizationIdentity):
            raise ValueError("Verified provider identity required")
        object.__setattr__(self, "email", normalize_invitation_email(self.email))
        object.__setattr__(self, "expires_at", aware(self.expires_at))
        if (
            not timedelta(0)
            < self.expires_at - self.identity.authenticated_at
            <= timedelta(minutes=5)
        ):
            raise ValueError("Bounded fresh recipient proof required")


@dataclass(frozen=True, slots=True)
class AuthenticatedMembershipSession:
    session_id: UUID
    membership: MembershipSnapshot
    expires_at: datetime
    authenticated_at: datetime
    mfa_verified_at: datetime | None
