"""Additive facilities intake foundation, separate from sales inventory and roles."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class FacilitiesLocation(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "facilities_locations"
    __table_args__ = (
        sa.UniqueConstraint("organization_id", "id", name="uq_facilities_location_scope"),
        sa.UniqueConstraint("organization_id", "code", name="uq_facilities_location_code"),
        sa.ForeignKeyConstraint(
            ["organization_id", "parent_id"],
            ["facilities_locations.organization_id", "facilities_locations.id"],
            ondelete="RESTRICT",
            name="fk_facilities_location_parent",
        ),
        sa.CheckConstraint("kind IN ('building','unit','asset')", name="kind"),
        sa.CheckConstraint(
            "(kind = 'building' AND parent_id IS NULL) OR "
            "(kind != 'building' AND parent_id IS NOT NULL AND parent_id != id)",
            name="parent",
        ),
    )
    kind: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    code: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    parent_id: Mapped[UUID | None] = mapped_column(sa.Uuid(), nullable=True)
    active: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=True)


class FacilitiesGrant(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """Explicit location-scoped permission; no grant is inferred from a sales role."""

    __tablename__ = "facilities_grants"
    __table_args__ = (
        sa.UniqueConstraint(
            "organization_id",
            "user_id",
            "location_id",
            "permission",
            name="uq_facilities_grant_scope",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            ondelete="RESTRICT",
            name="fk_facilities_grant_membership",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "location_id"],
            ["facilities_locations.organization_id", "facilities_locations.id"],
            ondelete="RESTRICT",
            name="fk_facilities_grant_location",
        ),
        sa.CheckConstraint("permission IN ('report','review','work')", name="permission"),
        sa.CheckConstraint("version > 0", name="version"),
    )
    user_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    location_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    permission: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    active: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=True)
    version: Mapped[int] = mapped_column(sa.Integer(), nullable=False, default=1)


class FacilitiesIncident(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "facilities_incidents"
    __table_args__ = (
        sa.UniqueConstraint("organization_id", "id", name="uq_facilities_incident_scope"),
        sa.UniqueConstraint(
            "organization_id", "reporter_id", "request_id", name="uq_facilities_intake_request"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "reporter_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_facilities_incident_reporter",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "location_id"],
            ["facilities_locations.organization_id", "facilities_locations.id"],
            ondelete="RESTRICT",
            name="fk_facilities_incident_location",
        ),
        sa.CheckConstraint("version > 0", name="version"),
        sa.CheckConstraint("status IN ('reported','needs_details')", name="status"),
        sa.CheckConstraint("input_digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )
    location_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    reporter_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    request_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    input_digest: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    version: Mapped[int] = mapped_column(sa.Integer(), nullable=False, default=1)
    status: Mapped[str] = mapped_column(sa.String(24), nullable=False, default="reported")


class FacilitiesIncidentRevision(TenantMixin, Base):
    __tablename__ = "facilities_incident_revisions"
    __table_args__ = (
        sa.PrimaryKeyConstraint("organization_id", "incident_id", "version"),
        sa.ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["facilities_incidents.organization_id", "facilities_incidents.id"],
            ondelete="RESTRICT",
            name="fk_facilities_revision_incident",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "actor_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_facilities_revision_actor",
        ),
        sa.CheckConstraint("version > 0", name="version"),
        sa.CheckConstraint("char_length(description) BETWEEN 1 AND 3000", name="description"),
        sa.CheckConstraint("char_length(question) <= 1000", name="question"),
    )
    incident_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    version: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    description: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    reported_urgent: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False)
    question: Mapped[str] = mapped_column(sa.Text(), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


class FacilitiesAssessment(TenantMixin, Base):
    """One immutable manual assessment of an exact saved incident version."""

    __tablename__ = "facilities_assessments"
    __table_args__ = (
        sa.PrimaryKeyConstraint("organization_id", "incident_id", "version"),
        sa.ForeignKeyConstraint(
            ["organization_id", "incident_id", "version"],
            [
                "facilities_incident_revisions.organization_id",
                "facilities_incident_revisions.incident_id",
                "facilities_incident_revisions.version",
            ],
            ondelete="RESTRICT",
            name="fk_facilities_assessment_revision",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "actor_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_facilities_assessment_actor",
        ),
        sa.CheckConstraint("version > 0", name="version"),
        sa.CheckConstraint("char_length(findings) BETWEEN 1 AND 3000", name="findings"),
        sa.CheckConstraint(
            "char_length(proposed_action) BETWEEN 1 AND 1000", name="proposed_action"
        ),
        sa.CheckConstraint("urgency IN ('routine','urgent')", name="urgency"),
    )
    incident_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    version: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    findings: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    proposed_action: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    urgency: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


class FacilitiesWorkOrder(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """Prepared draft only: proposed assignee still requires assignment review."""

    __tablename__ = "facilities_work_orders"
    __table_args__ = (
        sa.UniqueConstraint("organization_id", "id", name="uq_facilities_order_org_id"),
        sa.UniqueConstraint(
            "organization_id", "incident_id", "incident_version", name="uq_facilities_order_version"
        ),
        sa.UniqueConstraint(
            "organization_id", "created_by", "request_id", name="uq_facilities_order_request"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "incident_id", "incident_version"],
            [
                "facilities_assessments.organization_id",
                "facilities_assessments.incident_id",
                "facilities_assessments.version",
            ],
            ondelete="RESTRICT",
            name="fk_facilities_order_assessment",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assignee_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            ondelete="RESTRICT",
            name="fk_facilities_order_assignee",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "created_by"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_facilities_order_creator",
        ),
        sa.CheckConstraint("status = 'draft_requires_assignment_review'", name="status"),
        sa.CheckConstraint(
            "incident_version > 0 AND assignee_membership_version > 0 AND work_grant_version > 0",
            name="versions",
        ),
        sa.CheckConstraint("input_digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )
    incident_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    incident_version: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    approval_id: Mapped[UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("approval_requests.id", ondelete="RESTRICT"), nullable=False
    )
    assignee_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    assignee_membership_version: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    work_grant_id: Mapped[UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("facilities_grants.id", ondelete="RESTRICT"), nullable=False
    )
    work_grant_version: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    created_by: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    request_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    input_digest: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        sa.String(40), nullable=False, default="draft_requires_assignment_review"
    )
