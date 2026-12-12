"""Trusted operator authentication contract and explicitly local, revocable mock sessions.

No identity provider, MFA verification, durable platform session or public login endpoint.
Only trusted fixture composition may seed an already verified synthetic operator.
"""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from core.exceptions.errors import AuthenticationError
from core.security.oidc_verification import nonce_digest
from core.security.organization_membership import valid_id
from core.security.organization_setup import VerifiedSetupOperator, aware


class OperatorAuthentication(Protocol):
    async def verify(self, token: str, *, organization_id: UUID) -> VerifiedSetupOperator:
        """Verify current server-side authority; never construct from request identity claims."""
        ...


@dataclass(frozen=True, slots=True)
class _Session:
    organization_id: UUID
    operator: VerifiedSetupOperator
    issued_at: datetime
    expires_at: datetime


class MockOperatorSessions:
    """Bounded process-local mock. Restart denies all old tokens; no production fallback."""

    def __init__(
        self,
        *,
        environment: str,
        organizations: frozenset[UUID],
        clock: Callable[[], datetime] | None = None,
        lifetime: timedelta = timedelta(minutes=5),
    ):
        if (
            environment not in {"development", "test"}
            or not isinstance(organizations, frozenset)
            or not 1 <= len(organizations) <= 25
            or not isinstance(lifetime, timedelta)
            or not timedelta(0) < lifetime <= timedelta(minutes=5)
            or (clock is not None and not callable(clock))
        ):
            raise ValueError("Explicit bounded local operator session configuration required")
        for org in organizations:
            valid_id(org)
        self._organizations = organizations
        self._clock = clock or (lambda: datetime.now(UTC))
        self._lifetime = lifetime
        self._rows: dict[str, _Session] = {}

    def seed(self, organization_id: UUID, operator: VerifiedSetupOperator) -> str:
        """Trusted local fixture setup only; no route may expose this as authentication."""
        now = aware(self._clock())
        if (
            organization_id not in self._organizations
            or not isinstance(operator, VerifiedSetupOperator)
            or not operator.mfa_verified_at <= now < operator.mfa_verified_at + timedelta(minutes=5)
        ):
            raise AuthenticationError("Local operator authentication unavailable")
        self._rows = {key: row for key, row in self._rows.items() if now < row.expires_at}
        if len(self._rows) >= 128:
            raise AuthenticationError("Local operator authentication unavailable")
        token = secrets.token_urlsafe(32)
        self._rows[nonce_digest(token)] = _Session(
            organization_id,
            operator,
            now,
            min(now + self._lifetime, operator.mfa_verified_at + timedelta(minutes=5)),
        )
        return token

    async def verify(self, token: str, *, organization_id: UUID) -> VerifiedSetupOperator:
        try:
            row = self._rows.get(nonce_digest(token))
        except ValueError:
            row = None
        now = aware(self._clock())
        if (
            row is None
            or row.organization_id != organization_id
            or not row.issued_at <= now < row.expires_at
        ):
            raise AuthenticationError("Local operator authentication unavailable")
        return row.operator

    async def revoke(self, token: str, *, organization_id: UUID) -> None:
        """Trusted local control only. Revocation cannot revive another or expired session."""
        try:
            key = nonce_digest(token)
        except ValueError:
            return
        row = self._rows.get(key)
        if row is not None and row.organization_id == organization_id:
            del self._rows[key]
