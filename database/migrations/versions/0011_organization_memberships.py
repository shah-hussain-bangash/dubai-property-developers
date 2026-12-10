"""Add tenant-qualified memberships and single-use invitation storage.

Additive foundation only. No users, owners, memberships or invitations are
backfilled or activated. Apply to primary data only after reviewed migration
and explicit owner/bootstrap mapping. Downgrade deletes these new records.
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_organization_memberships"
down_revision = "0010_account_auth_storage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organization_memberships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(24), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_organization_memberships"),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_membership_tenant_user"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT",
                                name="fk_organization_memberships_organization_id_organizations"),
        sa.ForeignKeyConstraint(["organization_id", "user_id"], ["users.organization_id", "users.id"],
                                ondelete="RESTRICT", name="fk_membership_tenant_user"),
        sa.CheckConstraint("role IN ('owner', 'manager', 'agent', 'auditor')",
                           name=op.f("ck_organization_memberships_membership_role")),
        sa.CheckConstraint("status IN ('active', 'suspended', 'revoked')",
                           name=op.f("ck_organization_memberships_membership_status")),
        sa.CheckConstraint("version > 0", name=op.f("ck_organization_memberships_membership_version")),
    )
    op.create_index("ix_organization_memberships_organization_id", "organization_memberships", ["organization_id"])
    op.create_index("ix_membership_tenant_status_role", "organization_memberships", ["organization_id", "status", "role"])
    op.create_table(
        "organization_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("role", sa.String(24), nullable=False),
        sa.Column("token_digest", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("inviter_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_by", sa.Uuid(), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_organization_invitations"),
        sa.UniqueConstraint("token_digest", name="uq_org_invitation_digest"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT",
                                name="fk_organization_invitations_organization_id_organizations"),
        sa.ForeignKeyConstraint(["organization_id", "created_by"], ["users.organization_id", "users.id"],
                                ondelete="RESTRICT", name="fk_org_invitation_creator"),
        sa.ForeignKeyConstraint(["organization_id", "accepted_by"], ["users.organization_id", "users.id"],
                                ondelete="RESTRICT", name="fk_org_invitation_recipient"),
        sa.CheckConstraint("role IN ('owner', 'manager', 'agent', 'auditor')",
                           name=op.f("ck_organization_invitations_org_invitation_role")),
        sa.CheckConstraint("token_digest ~ '^[0-9a-f]{64}$'",
                           name=op.f("ck_organization_invitations_org_invitation_digest")),
        sa.CheckConstraint("version > 0 AND inviter_version > 0",
                           name=op.f("ck_organization_invitations_org_invitation_versions")),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_organization_invitations_org_invitation_expiry")),
        sa.CheckConstraint(
            "(status = 'pending' AND accepted_by IS NULL AND accepted_at IS NULL AND revoked_at IS NULL) OR "
            "(status = 'accepted' AND accepted_by IS NOT NULL AND accepted_at IS NOT NULL AND accepted_at >= created_at AND accepted_at < expires_at AND revoked_at IS NULL) OR "
            "(status = 'revoked' AND accepted_by IS NULL AND accepted_at IS NULL AND revoked_at IS NOT NULL AND revoked_at >= created_at)",
            name=op.f("ck_organization_invitations_org_invitation_lifecycle"),
        ),
    )
    op.create_index("ix_organization_invitations_organization_id", "organization_invitations", ["organization_id"])
    op.create_index("ix_org_invitation_pending_email", "organization_invitations", ["organization_id", "email"],
                    unique=True, postgresql_where=sa.text("status = 'pending'"))


def downgrade() -> None:
    op.drop_index("ix_org_invitation_pending_email", table_name="organization_invitations")
    op.drop_index("ix_organization_invitations_organization_id", table_name="organization_invitations")
    op.drop_table("organization_invitations")
    op.drop_index("ix_membership_tenant_status_role", table_name="organization_memberships")
    op.drop_index("ix_organization_memberships_organization_id", table_name="organization_memberships")
    op.drop_table("organization_memberships")
