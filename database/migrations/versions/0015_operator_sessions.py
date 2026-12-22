"""Empty reviewed operator-session storage; no login or production activation."""

import sqlalchemy as sa
from alembic import op

revision = "0015_operator_sessions"
down_revision = "0014_recipient_intents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "operator_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("platform_organization_id", sa.Uuid(), nullable=False),
        sa.Column("operator_id", sa.Uuid(), nullable=False),
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("review_fingerprint", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=False),
        sa.Column("token_digest", sa.String(64), nullable=False),
        sa.Column("mfa_verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_operator_sessions"),
        sa.UniqueConstraint("token_digest", name="uq_operator_session_digest"),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_operator_session_target",
        ),
        sa.ForeignKeyConstraint(
            ["platform_organization_id", "operator_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_operator_session_platform_user",
        ),
        sa.CheckConstraint(
            "organization_id != platform_organization_id",
            name="ck_operator_session_separate_platform",
        ),
        sa.CheckConstraint(
            "purpose = 'operator-inspection-v1'", name="ck_operator_session_purpose"
        ),
        sa.CheckConstraint(
            "token_digest ~ '^[0-9a-f]{64}$' AND review_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_operator_session_hashes",
        ),
        sa.CheckConstraint(
            "mfa_verified_at <= issued_at AND issued_at < expires_at AND expires_at <= issued_at + INTERVAL '5 minutes' AND expires_at <= mfa_verified_at + INTERVAL '5 minutes' AND (revoked_at IS NULL OR revoked_at >= issued_at)",
            name="ck_operator_session_times",
        ),
    )
    op.create_index(
        "ix_operator_session_scope_expiry", "operator_sessions", ["organization_id", "expires_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_operator_session_scope_expiry", table_name="operator_sessions")
    op.drop_table("operator_sessions")
