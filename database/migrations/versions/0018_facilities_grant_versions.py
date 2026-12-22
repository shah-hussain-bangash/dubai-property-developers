"""Version Facilities grants; no account, membership or permission changes."""

import sqlalchemy as sa
from alembic import op

revision = "0018_facilities_grant_versions"
down_revision = "0017_facilities_intake"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "facilities_grants", sa.Column("version", sa.Integer(), nullable=False, server_default="1")
    )
    op.create_check_constraint(
        op.f("ck_facilities_grants_version"), "facilities_grants", "version > 0"
    )
    op.alter_column("facilities_grants", "version", server_default=None)


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM facilities_grants LIMIT 1) THEN
            RAISE EXCEPTION 'Facilities rollback requires reviewed data preservation';
        END IF;
    END $$;""")
    op.drop_constraint(op.f("ck_facilities_grants_version"), "facilities_grants", type_="check")
    op.drop_column("facilities_grants", "version")
