"""Empty private fictional text evidence; no upload routes, files or grants created."""

import sqlalchemy as sa
from alembic import op

revision = "0022_facilities_repair_evidence"
down_revision = "0021_facilities_repairs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_facilities_repair_org_id", "facilities_repairs", ["organization_id", "id"]
    )
    op.create_table(
        "facilities_repair_evidence",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(79), nullable=False),
        sa.Column("byte_count", sa.Integer(), nullable=False),
        sa.Column("input_digest", sa.String(64), nullable=False),
        sa.Column("key_id", sa.String(64), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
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
            "ordinal BETWEEN 1 AND 5 AND byte_count BETWEEN 1 AND 4096",
            name=op.f("ck_facilities_repair_evidence_bounds"),
        ),
        sa.CheckConstraint(
            "input_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_facilities_repair_evidence_digest")
        ),
        sa.CheckConstraint(
            "char_length(filename) BETWEEN 5 AND 79 AND char_length(key_id) BETWEEN 1 AND 64 AND octet_length(ciphertext) BETWEEN 32 AND 16384",
            name=op.f("ck_facilities_repair_evidence_payload"),
        ),
    )
    op.create_index(
        "ix_facilities_repair_evidence_organization_id",
        "facilities_repair_evidence",
        ["organization_id"],
    )


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM facilities_repair_evidence LIMIT 1) THEN
            RAISE EXCEPTION 'Private repair evidence rollback requires reviewed data preservation';
        END IF;
    END $$;""")
    op.drop_table("facilities_repair_evidence")
    op.drop_constraint("uq_facilities_repair_org_id", "facilities_repairs", type_="unique")
