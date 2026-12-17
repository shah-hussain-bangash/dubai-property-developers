"""Empty recipient-purpose intent storage; no runtime or primary activation."""

import sqlalchemy as sa
from alembic import op

revision = "0014_recipient_intents"
down_revision = "0013_oidc_login_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("uq_oidc_attempt_tenant_state", "oidc_login_attempts", ["organization_id", "state_hash"])
    op.create_unique_constraint("uq_invitation_tenant_id", "organization_invitations", ["organization_id", "id"])
    op.create_table(
        "recipient_intents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("browser_hash", sa.String(64), nullable=False),
        sa.Column("provider_fingerprint", sa.String(64), nullable=False),
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("review_fingerprint", sa.String(64), nullable=False),
        sa.Column("invitation_id", sa.Uuid(), nullable=False),
        sa.Column("invitation_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_recipient_intents"),
        sa.UniqueConstraint("state_hash", name="uq_recipient_intent_state"),
        sa.ForeignKeyConstraint(["organization_id", "state_hash"], ["oidc_login_attempts.organization_id", "oidc_login_attempts.state_hash"], ondelete="CASCADE", name="fk_recipient_attempt_scope"),
        sa.ForeignKeyConstraint(["organization_id", "invitation_id"], ["organization_invitations.organization_id", "organization_invitations.id"], ondelete="RESTRICT", name="fk_recipient_invitation_scope"),
        sa.CheckConstraint("purpose = 'invitation-redemption-v1'", name="ck_recipient_purpose"),
        sa.CheckConstraint("state_hash ~ '^[0-9a-f]{64}$' AND browser_hash ~ '^[0-9a-f]{64}$' AND provider_fingerprint ~ '^[0-9a-f]{64}$' AND review_fingerprint ~ '^[0-9a-f]{64}$' AND invitation_hash ~ '^[0-9a-f]{64}$' AND (code_hash IS NULL OR code_hash ~ '^[0-9a-f]{64}$')", name="ck_recipient_hashes"),
        sa.CheckConstraint("expires_at > created_at AND expires_at <= created_at + INTERVAL '5 minutes' AND (finished_at IS NULL OR finished_at >= created_at)", name="ck_recipient_times"),
        sa.CheckConstraint("(status = 'pending' AND code_hash IS NULL AND finished_at IS NULL) OR (status = 'ready' AND code_hash IS NOT NULL AND finished_at IS NULL) OR (status = 'accepting' AND code_hash IS NULL AND finished_at IS NULL) OR (status IN ('accepted', 'failed') AND code_hash IS NULL AND finished_at IS NOT NULL AND (status != 'accepted' OR finished_at < expires_at))", name="ck_recipient_lifecycle"),
    )
    op.create_index("ix_recipient_expiry", "recipient_intents", ["organization_id", "expires_at"])


def downgrade() -> None:
    op.drop_index("ix_recipient_expiry", table_name="recipient_intents")
    op.drop_table("recipient_intents")
    op.drop_constraint("uq_invitation_tenant_id", "organization_invitations", type_="unique")
    op.drop_constraint("uq_oidc_attempt_tenant_state", "oidc_login_attempts", type_="unique")
