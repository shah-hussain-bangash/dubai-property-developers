"""Add empty durable OIDC/PKCE attempt storage; no callback or key activation."""

import sqlalchemy as sa
from alembic import op

revision = "0013_oidc_login_attempts"
down_revision = "0012_membership_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "oidc_login_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("issuer", sa.String(255), nullable=False),
        sa.Column("client_id", sa.String(255), nullable=False),
        sa.Column("redirect_uri", sa.String(2048), nullable=False),
        sa.Column("provider_fingerprint", sa.String(64), nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("browser_hash", sa.String(64), nullable=False),
        sa.Column("nonce_hash", sa.String(64), nullable=False),
        sa.Column("pkce_challenge", sa.String(43), nullable=False),
        sa.Column("pkce_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("pkce_key_id", sa.String(64), nullable=True),
        sa.Column("receipt_hash", sa.String(64), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_oidc_login_attempts")),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT", name=op.f("fk_oidc_attempt_organization")),
        sa.UniqueConstraint("state_hash", name=op.f("uq_oidc_attempt_state")),
        sa.CheckConstraint("provider_fingerprint ~ '^[0-9a-f]{64}$' AND state_hash ~ '^[0-9a-f]{64}$' AND browser_hash ~ '^[0-9a-f]{64}$' AND nonce_hash ~ '^[0-9a-f]{64}$' AND (receipt_hash IS NULL OR receipt_hash ~ '^[0-9a-f]{64}$')", name=op.f("ck_oidc_attempt_hashes")),
        sa.CheckConstraint("pkce_challenge ~ '^[A-Za-z0-9_-]{43}$'", name=op.f("ck_oidc_attempt_challenge")),
        sa.CheckConstraint("expires_at > created_at AND expires_at <= created_at + INTERVAL '5 minutes' AND (claimed_at IS NULL OR (claimed_at >= created_at AND claimed_at < expires_at)) AND (finished_at IS NULL OR (claimed_at IS NOT NULL AND finished_at >= claimed_at))", name=op.f("ck_oidc_attempt_times")),
        sa.CheckConstraint("(status = 'pending' AND pkce_ciphertext IS NOT NULL AND octet_length(pkce_ciphertext) = 75 AND pkce_key_id IS NOT NULL AND length(pkce_key_id) > 0 AND receipt_hash IS NULL AND claimed_at IS NULL AND finished_at IS NULL) OR (status = 'exchanging' AND pkce_ciphertext IS NULL AND pkce_key_id IS NULL AND receipt_hash IS NOT NULL AND claimed_at IS NOT NULL AND finished_at IS NULL) OR (status IN ('consumed', 'failed') AND pkce_ciphertext IS NULL AND pkce_key_id IS NULL AND receipt_hash IS NOT NULL AND claimed_at IS NOT NULL AND finished_at IS NOT NULL AND (status != 'consumed' OR finished_at < expires_at))", name=op.f("ck_oidc_attempt_lifecycle")),
    )
    op.create_index(op.f("ix_oidc_attempt_browser"), "oidc_login_attempts", ["organization_id", "browser_hash", "expires_at"])
    op.create_index(op.f("ix_oidc_attempt_expiry"), "oidc_login_attempts", ["organization_id", "expires_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_oidc_attempt_expiry"), table_name="oidc_login_attempts")
    op.drop_index(op.f("ix_oidc_attempt_browser"), table_name="oidc_login_attempts")
    op.drop_table("oidc_login_attempts")
