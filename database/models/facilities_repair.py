"""Local fictional repair narrative and separate supervisor attestation."""

from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, TenantMixin, UUIDPrimaryKeyMixin


class FacilitiesRepair(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "facilities_repairs"
    __table_args__ = (
        sa.UniqueConstraint("organization_id", "id", name="uq_facilities_repair_org_id"),
        sa.UniqueConstraint(
            "organization_id", "work_order_id", "sequence", name="uq_facilities_repair_sequence"
        ),
        sa.UniqueConstraint(
            "organization_id", "submitted_by", "request_id", name="uq_facilities_repair_request"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["facilities_work_orders.organization_id", "facilities_work_orders.id"],
            ondelete="RESTRICT",
            name="fk_facilities_repair_order",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "submitted_by"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_facilities_repair_worker",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "reviewed_by"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_facilities_repair_reviewer",
        ),
        sa.CheckConstraint("sequence > 0 AND incident_version > 0", name="versions"),
        sa.CheckConstraint(
            "char_length(notes) BETWEEN 1 AND 3000 AND char_length(evidence_note) BETWEEN 1 AND 1000",
            name="notes",
        ),
        sa.CheckConstraint("input_digest ~ '^[0-9a-f]{64}$'", name="digest"),
        sa.CheckConstraint(
            "(status = 'submitted' AND reviewed_by IS NULL AND reviewed_at IS NULL AND reason IS NULL) OR (status IN ('verified','rejected') AND reviewed_by IS NOT NULL AND reviewed_by <> submitted_by AND reviewed_at IS NOT NULL AND reason IS NOT NULL AND char_length(reason) BETWEEN 1 AND 1000)",
            name="review",
        ),
    )
    work_order_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    incident_version: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    receipt_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    sequence: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    submitted_by: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    request_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    input_digest: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    notes: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    evidence_note: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    reviewed_by: Mapped[UUID | None] = mapped_column(sa.Uuid())
    reviewed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(sa.Text())
