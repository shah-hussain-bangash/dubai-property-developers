"""Empty fictional repair attestations; no routes, grants, closure or dispatch activation."""

import sqlalchemy as sa
from alembic import op

revision = "0021_facilities_repairs"
down_revision = "0020_facilities_work_drafts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_facilities_order_org_id", "facilities_work_orders", ["organization_id", "id"]
    )
    op.create_table(
        "facilities_repairs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("work_order_id", sa.Uuid(), nullable=False),
        sa.Column("incident_version", sa.Integer(), nullable=False),
        sa.Column("receipt_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("submitted_by", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("input_digest", sa.String(64), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("evidence_note", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by", sa.Uuid()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("reason", sa.Text()),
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
        sa.CheckConstraint(
            "sequence > 0 AND incident_version > 0", name=op.f("ck_facilities_repairs_versions")
        ),
        sa.CheckConstraint(
            "char_length(notes) BETWEEN 1 AND 3000 AND char_length(evidence_note) BETWEEN 1 AND 1000",
            name=op.f("ck_facilities_repairs_notes"),
        ),
        sa.CheckConstraint(
            "input_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_facilities_repairs_digest")
        ),
        sa.CheckConstraint(
            "(status = 'submitted' AND reviewed_by IS NULL AND reviewed_at IS NULL AND reason IS NULL) OR (status IN ('verified','rejected') AND reviewed_by IS NOT NULL AND reviewed_by <> submitted_by AND reviewed_at IS NOT NULL AND reason IS NOT NULL AND char_length(reason) BETWEEN 1 AND 1000)",
            name=op.f("ck_facilities_repairs_review"),
        ),
    )
    op.create_index(
        "ix_facilities_repairs_organization_id", "facilities_repairs", ["organization_id"]
    )


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM facilities_repairs LIMIT 1) THEN
            RAISE EXCEPTION 'Facilities repair rollback requires reviewed data preservation';
        END IF;
    END $$;""")
    op.drop_table("facilities_repairs")
    op.drop_constraint("uq_facilities_order_org_id", "facilities_work_orders", type_="unique")
