"""Additive commercial membership/invitation storage; no implicit role backfill."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class OrganizationMembership(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_membership_tenant_user"),
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["users.organization_id", "users.id"],
            name="fk_membership_tenant_user",
            ondelete="RESTRICT",
        ),
        CheckConstraint("role IN ('owner', 'manager', 'agent', 'auditor')", name="membership_role"),
        CheckConstraint("status IN ('active', 'suspended', 'revoked')", name="membership_status"),
        CheckConstraint("version > 0", name="membership_version"),
        Index("ix_membership_tenant_status_role", "organization_id", "status", "role"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class OrganizationInvitation(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "organization_invitations"
    __table_args__ = (
        UniqueConstraint("token_digest", name="uq_org_invitation_digest"),
        ForeignKeyConstraint(
            ["organization_id", "created_by"],
            ["users.organization_id", "users.id"],
            name="fk_org_invitation_creator",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "accepted_by"],
            ["users.organization_id", "users.id"],
            name="fk_org_invitation_recipient",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "role IN ('owner', 'manager', 'agent', 'auditor')", name="org_invitation_role"
        ),
        CheckConstraint("token_digest ~ '^[0-9a-f]{64}$'", name="org_invitation_digest"),
        CheckConstraint("version > 0 AND inviter_version > 0", name="org_invitation_versions"),
        CheckConstraint("expires_at > created_at", name="org_invitation_expiry"),
        CheckConstraint(
            "(status = 'pending' AND accepted_by IS NULL AND accepted_at IS NULL AND revoked_at IS NULL) OR "
            "(status = 'accepted' AND accepted_by IS NOT NULL AND accepted_at IS NOT NULL AND accepted_at >= created_at AND accepted_at < expires_at AND revoked_at IS NULL) OR "
            "(status = 'revoked' AND accepted_by IS NULL AND accepted_at IS NULL AND revoked_at IS NOT NULL AND revoked_at >= created_at)",
            name="org_invitation_lifecycle",
        ),
        Index(
            "ix_org_invitation_pending_email",
            "organization_id",
            "email",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    token_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    inviter_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
