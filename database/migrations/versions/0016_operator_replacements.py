"""Empty single-use operator replacement receipts; no recovery endpoint activation."""

import sqlalchemy as sa
from alembic import op

revision = "0016_operator_replacements"
down_revision = "0015_operator_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_operator_session_scope_id", "operator_sessions", ["organization_id", "id"]
    )
    op.create_table(
        "operator_session_replacements",
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("predecessor_id", sa.Uuid(), nullable=False),
        sa.Column("successor_id", sa.Uuid(), nullable=False),
        sa.Column("review_fingerprint", sa.String(64), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("review_id", name="pk_operator_replacement_review"),
        sa.UniqueConstraint("predecessor_id", name="uq_operator_replacement_predecessor"),
        sa.UniqueConstraint("successor_id", name="uq_operator_replacement_successor"),
        sa.ForeignKeyConstraint(
            ["organization_id", "predecessor_id"],
            ["operator_sessions.organization_id", "operator_sessions.id"],
            ondelete="RESTRICT",
            name="fk_operator_replacement_predecessor_scope",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "successor_id"],
            ["operator_sessions.organization_id", "operator_sessions.id"],
            ondelete="RESTRICT",
            name="fk_operator_replacement_successor_scope",
        ),
        sa.CheckConstraint(
            "predecessor_id != successor_id", name="ck_operator_replacement_distinct"
        ),
        sa.CheckConstraint(
            "mode IN ('reauthenticate','recover')", name="ck_operator_replacement_mode"
        ),
        sa.CheckConstraint(
            "review_fingerprint ~ '^[0-9a-f]{64}$'", name="ck_operator_replacement_fingerprint"
        ),
    )


def downgrade() -> None:
    op.drop_table("operator_session_replacements")
    op.drop_constraint("uq_operator_session_scope_id", "operator_sessions", type_="unique")
