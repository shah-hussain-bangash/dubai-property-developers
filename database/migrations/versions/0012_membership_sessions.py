"""Add isolated membership-version-bound sessions; no legacy session cutover."""

import sqlalchemy as sa
from alembic import op

revision = "0012_membership_sessions"
down_revision = "0011_organization_memberships"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(op.f("uq_external_identity_tenant_user_id"), "user_external_identities", ["organization_id", "user_id", "id"])
    op.create_table(
        "membership_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("identity_id", sa.Uuid(), nullable=False),
        sa.Column("identity_fingerprint", sa.String(64), nullable=False),
        sa.Column("membership_version", sa.Integer(), nullable=False),
        sa.Column("token_digest", sa.String(64), nullable=False),
        sa.Column("authenticated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("mfa_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_membership_sessions")),
        sa.UniqueConstraint("token_digest", name=op.f("uq_membership_session_digest")),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT", name=op.f("fk_membership_session_organization")),
        sa.ForeignKeyConstraint(["organization_id", "user_id"], ["users.organization_id", "users.id"], ondelete="RESTRICT", name=op.f("fk_membership_session_user")),
        sa.ForeignKeyConstraint(["organization_id", "user_id", "identity_id"], ["user_external_identities.organization_id", "user_external_identities.user_id", "user_external_identities.id"], ondelete="CASCADE", name=op.f("fk_membership_session_identity")),
        sa.CheckConstraint("membership_version > 0", name=op.f("ck_membership_session_version")),
        sa.CheckConstraint("token_digest ~ '^[0-9a-f]{64}$' AND identity_fingerprint ~ '^[0-9a-f]{64}$'", name=op.f("ck_membership_session_digests")),
        sa.CheckConstraint("authenticated_at <= issued_at AND expires_at > issued_at", name=op.f("ck_membership_session_times")),
        sa.CheckConstraint("mfa_verified_at IS NULL OR mfa_verified_at <= authenticated_at", name=op.f("ck_membership_session_mfa")),
        sa.CheckConstraint("revoked_at IS NULL OR revoked_at >= issued_at", name=op.f("ck_membership_session_revocation")),
    )
    op.create_index(op.f("ix_membership_session_tenant_user"), "membership_sessions", ["organization_id", "user_id"])
    op.create_index(op.f("ix_membership_session_expiry"), "membership_sessions", ["expires_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_membership_session_expiry"), table_name="membership_sessions")
    op.drop_index(op.f("ix_membership_session_tenant_user"), table_name="membership_sessions")
    op.drop_table("membership_sessions")
    op.drop_constraint(op.f("uq_external_identity_tenant_user_id"), "user_external_identities", type_="unique")
