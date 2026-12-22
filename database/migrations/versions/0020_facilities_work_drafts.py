"""Empty work-order drafts and explicit work permission; no assignments or dispatch."""

import sqlalchemy as sa
from alembic import op

revision = "0020_facilities_work_drafts"
down_revision = "0019_facilities_assessments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_facilities_grants_permission"), "facilities_grants", type_="check")
    op.create_check_constraint(
        op.f("ck_facilities_grants_permission"),
        "facilities_grants",
        "permission IN ('report','review','work')",
    )
    op.create_table(
        "facilities_work_orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("incident_version", sa.Integer(), nullable=False),
        sa.Column(
            "approval_id",
            sa.Uuid(),
            sa.ForeignKey("approval_requests.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("assignee_id", sa.Uuid(), nullable=False),
        sa.Column("assignee_membership_version", sa.Integer(), nullable=False),
        sa.Column(
            "work_grant_id",
            sa.Uuid(),
            sa.ForeignKey("facilities_grants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("work_grant_version", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("input_digest", sa.String(64), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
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
        sa.CheckConstraint(
            "status = 'draft_requires_assignment_review'",
            name=op.f("ck_facilities_work_orders_status"),
        ),
        sa.CheckConstraint(
            "incident_version > 0 AND assignee_membership_version > 0 AND work_grant_version > 0",
            name=op.f("ck_facilities_work_orders_versions"),
        ),
        sa.CheckConstraint(
            "input_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_facilities_work_orders_digest")
        ),
    )
    op.create_index(
        "ix_facilities_work_orders_organization_id", "facilities_work_orders", ["organization_id"]
    )


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM facilities_work_orders LIMIT 1)
           OR EXISTS (SELECT 1 FROM facilities_grants WHERE permission = 'work' LIMIT 1) THEN
            RAISE EXCEPTION 'Facilities rollback requires reviewed data preservation';
        END IF;
    END $$;""")
    op.drop_table("facilities_work_orders")
    op.drop_constraint(op.f("ck_facilities_grants_permission"), "facilities_grants", type_="check")
    op.create_check_constraint(
        op.f("ck_facilities_grants_permission"),
        "facilities_grants",
        "permission IN ('report','review')",
    )
