"""Staged session boundary; no routes, provider verifier or legacy-role adapter.

Use only existing tenant-qualified issuer/subject links. Migration 0010 still
limits persisted identities to Google; this slice does not enable Keycloak.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthenticationError
from core.security.account_contracts import SessionFactory
from core.security.membership_sessions import (
    AuthenticatedMembershipSession,
    IssuedMembershipSession,
    VerifiedOrganizationIdentity,
    identity_fingerprint,
    valid_issuer,
)
from core.security.organization_membership import (
    MembershipSnapshot,
    MembershipStatus,
    OrganizationRole,
    SessionMembershipActor,
    valid_id,
)
from core.security.organization_setup import aware
from database.models.governance import AuditLog
from database.models.identity import Organization
from database.models.organization_membership import OrganizationMembership
from database.repositories.account_registration import identities
from database.repositories.account_sessions import table, token_digest, users
from database.repositories.facilities_directory import FacilitiesDirectory
from database.repositories.facilities_intake import FacilitiesIntake
from database.repositories.facilities_provisioning import FacilitiesProvisioning
from database.repositories.organization_memberships import OrganizationMembershipStore, snapshot

sessions = table(
    "membership_sessions",
    id=sa.Uuid(),
    organization_id=sa.Uuid(),
    user_id=sa.Uuid(),
    identity_id=sa.Uuid(),
    identity_fingerprint=sa.String(64),
    membership_version=sa.Integer(),
    token_digest=sa.String(64),
    authenticated_at=sa.DateTime(timezone=True),
    mfa_verified_at=sa.DateTime(timezone=True),
    issued_at=sa.DateTime(timezone=True),
    expires_at=sa.DateTime(timezone=True),
    revoked_at=sa.DateTime(timezone=True),
)
PRIVILEGED = frozenset({OrganizationRole.OWNER, OrganizationRole.MANAGER})


def digest(token: str) -> str:
    try:
        return token_digest(token)
    except HTTPException:
        raise AuthenticationError("Membership session unavailable") from None


class MembershipSessions:
    def __init__(
        self,
        factory: SessionFactory,
        *,
        trusted_issuers: Mapping[UUID, frozenset[str]],
        clock: Callable[[], datetime] | None = None,
        ttl_seconds: int = 3600,
        privileged_mfa_seconds: int = 900,
    ):
        if (
            not callable(factory)
            or type(ttl_seconds) is not int
            or not 60 <= ttl_seconds <= 28800
            or type(privileged_mfa_seconds) is not int
            or not 60 <= privileged_mfa_seconds <= 3600
        ):
            raise ValueError("Trusted storage and bounded session/MFA lifetimes required")
        allowed = {}
        for org, issuers in trusted_issuers.items():
            valid_id(org)
            if not isinstance(issuers, frozenset):
                raise ValueError("Immutable issuer sets required")
            for issuer in issuers:
                valid_issuer(issuer)
            allowed[org] = issuers
        self._factory = factory
        self._issuers = MappingProxyType(allowed)
        self._clock = clock or (lambda: datetime.now(UTC))
        self._ttl = timedelta(seconds=ttl_seconds)
        self._mfa_age = timedelta(seconds=privileged_mfa_seconds)

    def _now(self) -> datetime:
        return aware(self._clock())

    def _allowed(self, org: UUID, issuer: str) -> None:
        if issuer not in self._issuers.get(org, frozenset()):
            raise AuthenticationError("Organization identity unavailable")

    @staticmethod
    def _fresh(
        identity: VerifiedOrganizationIdentity, role: OrganizationRole, now: datetime
    ) -> None:
        if not timedelta(0) <= now - identity.authenticated_at < timedelta(minutes=5):
            raise AuthenticationError("Fresh verified authentication required")
        if role in PRIVILEGED and (
            identity.mfa_verified_at is None
            or not timedelta(0) <= now - identity.mfa_verified_at < timedelta(minutes=5)
        ):
            raise AuthenticationError("Fresh verified privileged MFA required")

    @staticmethod
    async def _organization(
        session: AsyncSession, org: UUID, *, read: bool = False, active: bool = True
    ) -> None:
        query = sa.select(Organization.id).where(Organization.id == org)
        if active:
            query = query.where(Organization.is_active.is_(True))
        if await session.scalar(query.with_for_update(read=read)) is None:
            raise AuthenticationError("Organization unavailable")

    @staticmethod
    async def _member(session: AsyncSession, org: UUID, user: UUID) -> MembershipSnapshot:
        member = await session.scalar(
            sa.select(OrganizationMembership)
            .join(
                users,
                sa.and_(
                    users.c.id == OrganizationMembership.user_id,
                    users.c.organization_id == OrganizationMembership.organization_id,
                ),
            )
            .where(
                OrganizationMembership.organization_id == org,
                OrganizationMembership.user_id == user,
                OrganizationMembership.status == MembershipStatus.ACTIVE.value,
                users.c.is_active.is_(True),
                users.c.approval_status == "approved",
            )
            .with_for_update(read=True)
        )
        if member is None:
            raise AuthenticationError("Approved current membership required")
        return snapshot(member)

    @staticmethod
    def _audit(session: AsyncSession, row: Mapping[str, Any], action: str) -> None:
        session.add(
            AuditLog(
                organization_id=row["organization_id"],
                actor=str(row["user_id"]),
                action=action,
                resource_type="membership_session",
                resource_id=str(row["id"]),
                outcome="success",
                details={"membership_version": row["membership_version"]},
            )
        )

    async def issue(
        self, organization_id: UUID, identity: VerifiedOrganizationIdentity
    ) -> IssuedMembershipSession:
        valid_id(organization_id)
        if not isinstance(identity, VerifiedOrganizationIdentity):
            raise ValueError("Trusted verified identity assertion required")
        self._allowed(organization_id, identity.issuer)
        self._fresh(identity, OrganizationRole.AGENT, self._now())
        token = secrets.token_urlsafe(32)
        async with self._factory() as session, session.begin():
            await self._organization(session, organization_id)
            link = (
                (
                    await session.execute(
                        sa.select(identities)
                        .where(
                            identities.c.organization_id == organization_id,
                            identities.c.issuer == identity.issuer,
                            identities.c.subject == identity.subject,
                        )
                        .with_for_update(read=True)
                    )
                )
                .mappings()
                .first()
            )
            if link is None:
                raise AuthenticationError("Reviewed identity link required")
            member = await self._member(session, organization_id, link["user_id"])
            now = self._now()
            self._fresh(identity, member.role, now)
            row = {
                "id": uuid4(),
                "organization_id": organization_id,
                "user_id": member.user_id,
                "identity_id": link["id"],
                "identity_fingerprint": identity_fingerprint(identity.issuer, identity.subject),
                "membership_version": member.version,
                "token_digest": digest(token),
                "authenticated_at": identity.authenticated_at,
                "mfa_verified_at": identity.mfa_verified_at,
                "issued_at": now,
                "expires_at": now + self._ttl,
                "revoked_at": None,
            }
            await session.execute(sa.insert(sessions).values(**row))
            self._fresh(identity, member.role, self._now())
            self._audit(session, row, "membership.session.issued")
        return IssuedMembershipSession(row["id"], row["expires_at"], token)

    async def verify(
        self, token: str, *, organization_id: UUID | None = None
    ) -> AuthenticatedMembershipSession:
        if organization_id is not None:
            valid_id(organization_id)
        hashed = digest(token)
        async with self._factory() as session, session.begin():
            lookup = sa.select(sessions.c.organization_id).where(sessions.c.token_digest == hashed)
            if organization_id is not None:
                lookup = lookup.where(sessions.c.organization_id == organization_id)
            org = await session.scalar(lookup)
            if org is None:
                raise AuthenticationError("Membership session unavailable")
            result = await self._verify_current(session, org, token_hash=hashed)
        return result

    async def _verify_current(
        self,
        session: AsyncSession,
        org: UUID,
        *,
        token_hash: str | None = None,
        session_id: UUID | None = None,
    ) -> AuthenticatedMembershipSession:
        await self._organization(session, org, read=True)
        query = (
            sa.select(sessions, identities.c.issuer, identities.c.subject)
            .select_from(
                sessions.join(
                    identities,
                    sa.and_(
                        sessions.c.identity_id == identities.c.id,
                        sessions.c.organization_id == identities.c.organization_id,
                        sessions.c.user_id == identities.c.user_id,
                    ),
                )
            )
            .where(
                (sessions.c.token_digest == token_hash)
                if token_hash is not None
                else (sessions.c.id == session_id),
                sessions.c.organization_id == org,
                sessions.c.revoked_at.is_(None),
            )
            .with_for_update(read=True)
        )
        row = (await session.execute(query)).mappings().first()
        if row is None:
            raise AuthenticationError("Membership session unavailable")
        self._allowed(org, row["issuer"])
        member = await self._member(session, org, row["user_id"])
        now = self._now()
        if (
            row["membership_version"] != member.version
            or row["identity_fingerprint"] != identity_fingerprint(row["issuer"], row["subject"])
            or not row["issued_at"] <= now < row["expires_at"]
        ):
            raise AuthenticationError("Membership session unavailable")
        if member.role in PRIVILEGED and (
            row["mfa_verified_at"] is None
            or not timedelta(0) <= now - row["mfa_verified_at"] < self._mfa_age
        ):
            raise AuthenticationError("Privileged MFA renewal required")
        result = AuthenticatedMembershipSession(
            row["id"],
            member,
            row["expires_at"],
            row["authenticated_at"],
            row["mfa_verified_at"],
        )
        return result

    async def require_request_actor(
        self, session: AsyncSession, actor: SessionMembershipActor
    ) -> None:
        checked = await self._verify_current(
            session, actor.organization_id, session_id=actor.session_id
        )
        if (
            checked.membership.user_id != actor.user_id
            or checked.membership.version != actor.membership_version
        ):
            raise AuthenticationError("Current scoped request authority required")

    def facilities_intake(self, *, environment: str) -> FacilitiesIntake:
        return FacilitiesIntake(
            self._factory, environment=environment, session_authority=self.require_request_actor
        )

    def facilities_directory(self, *, environment: str) -> FacilitiesDirectory:
        return FacilitiesDirectory(
            self._factory, environment=environment, session_authority=self.require_request_actor
        )

    def membership_store(self) -> OrganizationMembershipStore:
        return OrganizationMembershipStore(
            self._factory, clock=self._clock, session_authority=self.require_request_actor
        )

    def facilities_provisioning(self, *, environment: str) -> FacilitiesProvisioning:
        return FacilitiesProvisioning(
            self._factory, environment=environment, session_authority=self.require_request_actor
        )

    async def revoke(self, token: str, *, organization_id: UUID | None = None) -> bool:
        if organization_id is not None:
            valid_id(organization_id)
        hashed = digest(token)
        async with self._factory() as session, session.begin():
            lookup = sa.select(sessions.c.organization_id).where(sessions.c.token_digest == hashed)
            if organization_id is not None:
                lookup = lookup.where(sessions.c.organization_id == organization_id)
            org = await session.scalar(lookup)
            if org is None:
                return False
            await self._organization(session, org, active=False)
            row = (
                (
                    await session.execute(
                        sa.update(sessions)
                        .where(
                            sessions.c.token_digest == hashed,
                            sessions.c.organization_id == org,
                            sessions.c.revoked_at.is_(None),
                        )
                        .values(revoked_at=sa.func.greatest(self._now(), sessions.c.issued_at))
                        .returning(sessions)
                    )
                )
                .mappings()
                .first()
            )
            if row is not None:
                self._audit(session, dict(row), "membership.session.revoked")
        return row is not None
