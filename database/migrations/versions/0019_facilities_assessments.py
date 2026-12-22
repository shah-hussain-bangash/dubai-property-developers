"""Empty manual assessment records; no roles, grants, approval or dispatch activation."""

import sqlalchemy as sa
from alembic import op

revision = "0019_facilities_assessments"
down_revision = "0018_facilities_grant_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "facilities_assessments",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("findings", sa.Text(), nullable=False),
        sa.Column("proposed_action", sa.Text(), nullable=False),
        sa.Column("urgency", sa.String(16), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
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
        sa.CheckConstraint("version > 0", name=op.f("ck_facilities_assessments_version")),
        sa.CheckConstraint(
            "char_length(findings) BETWEEN 1 AND 3000",
            name=op.f("ck_facilities_assessments_findings"),
        ),
        sa.CheckConstraint(
            "char_length(proposed_action) BETWEEN 1 AND 1000",
            name=op.f("ck_facilities_assessments_proposed_action"),
        ),
        sa.CheckConstraint(
            "urgency IN ('routine','urgent')", name=op.f("ck_facilities_assessments_urgency")
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
    )
    op.create_index(
        "ix_facilities_assessments_organization_id", "facilities_assessments", ["organization_id"]
    )


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM facilities_assessments LIMIT 1) THEN
            RAISE EXCEPTION 'Facilities rollback requires reviewed data preservation';
        END IF;
    END $$;""")
    op.drop_table("facilities_assessments")
