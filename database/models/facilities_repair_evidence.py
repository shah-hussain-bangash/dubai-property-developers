"""Private encrypted fictional text evidence, scoped to one repair submission."""

from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, TenantMixin, UUIDPrimaryKeyMixin


class FacilitiesRepairEvidence(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "facilities_repair_evidence"
    __table_args__ = (
        sa.UniqueConstraint(
            "organization_id", "uploaded_by", "request_id", name="uq_facilities_evidence_request"
        ),
        sa.UniqueConstraint(
            "organization_id", "submission_id", "ordinal", name="uq_facilities_evidence_ordinal"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "submission_id"],
            ["facilities_repairs.organization_id", "facilities_repairs.id"],
            ondelete="RESTRICT",
            name="fk_facilities_evidence_submission",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "uploaded_by"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_facilities_evidence_actor",
        ),
        sa.CheckConstraint(
            "ordinal BETWEEN 1 AND 5 AND byte_count BETWEEN 1 AND 4096", name="bounds"
        ),
        sa.CheckConstraint("input_digest ~ '^[0-9a-f]{64}$'", name="digest"),
        sa.CheckConstraint(
            "char_length(filename) BETWEEN 5 AND 79 AND char_length(key_id) BETWEEN 1 AND 64 AND octet_length(ciphertext) BETWEEN 32 AND 16384",
            name="payload",
        ),
    )
    submission_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    uploaded_by: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    request_id: Mapped[UUID] = mapped_column(sa.Uuid(), nullable=False)
    ordinal: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    filename: Mapped[str] = mapped_column(sa.String(79), nullable=False)
    byte_count: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    input_digest: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    key_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    ciphertext: Mapped[bytes] = mapped_column(sa.LargeBinary(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
