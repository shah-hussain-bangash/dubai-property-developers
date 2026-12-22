"""Empty facilities intake tables; no roles, accounts, runtime or UI activation."""

import sqlalchemy as sa
from alembic import op

revision = "0017_facilities_intake"
down_revision = "0016_operator_replacements"
branch_labels = None
depends_on = None


def _common():
    return [
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "facilities_locations",
        *_common(),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("organization_id", "id", name="uq_facilities_location_scope"),
        sa.UniqueConstraint("organization_id", "code", name="uq_facilities_location_code"),
        sa.ForeignKeyConstraint(
            ["organization_id", "parent_id"],
            ["facilities_locations.organization_id", "facilities_locations.id"],
            ondelete="RESTRICT",
            name="fk_facilities_location_parent",
        ),
        sa.CheckConstraint(
            "kind IN ('building','unit','asset')", name=op.f("ck_facilities_locations_kind")
        ),
        sa.CheckConstraint(
            "(kind = 'building' AND parent_id IS NULL) OR (kind != 'building' AND parent_id IS NOT NULL AND parent_id != id)",
            name=op.f("ck_facilities_locations_parent"),
        ),
    )
    op.create_table(
        "facilities_grants",
        *_common(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("permission", sa.String(16), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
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
        sa.CheckConstraint(
            "permission IN ('report','review')", name=op.f("ck_facilities_grants_permission")
        ),
    )
    op.create_table(
        "facilities_incidents",
        *_common(),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("reporter_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("input_digest", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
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
        sa.CheckConstraint("version > 0", name=op.f("ck_facilities_incidents_version")),
        sa.CheckConstraint(
            "status IN ('reported','needs_details')", name=op.f("ck_facilities_incidents_status")
        ),
        sa.CheckConstraint(
            "input_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_facilities_incidents_digest")
        ),
    )
    op.create_table(
        "facilities_incident_revisions",
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("reported_urgent", sa.Boolean(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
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
        sa.CheckConstraint("version > 0", name=op.f("ck_facilities_incident_revisions_version")),
        sa.CheckConstraint(
            "char_length(description) BETWEEN 1 AND 3000",
            name=op.f("ck_facilities_incident_revisions_description"),
        ),
        sa.CheckConstraint(
            "char_length(question) <= 1000", name=op.f("ck_facilities_incident_revisions_question")
        ),
    )
    for table in (
        "facilities_locations",
        "facilities_grants",
        "facilities_incidents",
        "facilities_incident_revisions",
    ):
        op.create_index("ix_" + table + "_organization_id", table, ["organization_id"])


def downgrade() -> None:
    # Even local rollback must not silently erase recorded reports or grants.
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM facilities_incidents LIMIT 1)
        OR EXISTS (SELECT 1 FROM facilities_incident_revisions LIMIT 1)
        OR EXISTS (SELECT 1 FROM facilities_grants LIMIT 1)
        OR EXISTS (SELECT 1 FROM facilities_locations LIMIT 1) THEN
            RAISE EXCEPTION 'Facilities rollback requires reviewed data preservation';
        END IF;
    END $$;""")
    for table in (
        "facilities_incident_revisions",
        "facilities_incidents",
        "facilities_grants",
        "facilities_locations",
    ):
        op.drop_table(table)
