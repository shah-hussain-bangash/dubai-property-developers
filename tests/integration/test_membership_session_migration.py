"""0012 upgrade/downgrade/re-upgrade in an owned disposable schema only."""

import importlib
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.schema import CreateSchema, DropSchema

from core.config.settings import Settings
from database.base import Base
from database.sessions.engine import create_engine

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


async def test_session_migration_preserves_existing_identities_and_legacy_sessions():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    schema = "test_membership_sessions_" + uuid4().hex
    migration = importlib.import_module("database.migrations.versions.0012_membership_sessions")
    metadata = sa.MetaData()
    orgs = sa.Table("organizations", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    users = sa.Table(
        "users",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.UniqueConstraint("organization_id", "id"),
    )
    identities = sa.Table(
        "user_external_identities",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("issuer", sa.String(255)),
        sa.Column("subject", sa.String(255)),
    )
    legacy = sa.Table("account_sessions", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    org, user, identity, old_session = [uuid4() for _ in range(4)]

    def apply(bind, operation):
        with Operations.context(
            MigrationContext.configure(bind, opts={"target_metadata": Base.metadata})
        ):
            operation()

    try:
        async with engine.begin() as connection:
            await connection.execute(CreateSchema(schema))
            await connection.execute(
                sa.text("SELECT pg_catalog.set_config('search_path', :schema, true)"),
                {"schema": schema},
            )
            await connection.run_sync(metadata.create_all)
            await connection.execute(orgs.insert().values(id=org))
            await connection.execute(users.insert().values(id=user, organization_id=org))
            await connection.execute(
                identities.insert().values(
                    id=identity,
                    organization_id=org,
                    user_id=user,
                    issuer="https://accounts.google.com",
                    subject="fictional-subject",
                )
            )
            await connection.execute(legacy.insert().values(id=old_session))
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert await connection.scalar(sa.text("SELECT count(*) FROM membership_sessions")) == 0
            checks = await connection.run_sync(
                lambda bind: sa.inspect(bind).get_check_constraints(
                    "membership_sessions", schema=schema
                )
            )
            assert {c["name"] for c in checks} == {
                "ck_membership_session_version",
                "ck_membership_session_digests",
                "ck_membership_session_times",
                "ck_membership_session_mfa",
                "ck_membership_session_revocation",
            }
            fks = await connection.run_sync(
                lambda bind: sa.inspect(bind).get_foreign_keys("membership_sessions", schema=schema)
            )
            identity_fk = next(fk for fk in fks if fk["name"] == "fk_membership_session_identity")
            assert identity_fk["constrained_columns"] == [
                "organization_id",
                "user_id",
                "identity_id",
            ]
            assert identity_fk["referred_columns"] == ["organization_id", "user_id", "id"]
            now = datetime.now(UTC)
            await connection.execute(
                sa.text(
                    "INSERT INTO membership_sessions (id, organization_id, user_id, identity_id, identity_fingerprint, membership_version, token_digest, authenticated_at, issued_at, expires_at) VALUES (:id, :org, :user, :identity, :fingerprint, 1, :digest, :now, :now, :expires)"
                ),
                {
                    "id": uuid4(),
                    "org": org,
                    "user": user,
                    "identity": identity,
                    "fingerprint": "b" * 64,
                    "digest": "a" * 64,
                    "now": now,
                    "expires": now + timedelta(hours=1),
                },
            )
            await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            for parent in (orgs, users, identities, legacy):
                assert await connection.scalar(sa.select(sa.func.count()).select_from(parent)) == 1
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert await connection.scalar(sa.text("SELECT count(*) FROM membership_sessions")) == 0
            assert await connection.scalar(sa.select(identities.c.subject)) == "fictional-subject"
            assert await connection.scalar(sa.select(legacy.c.id)) == old_session
    finally:
        try:
            async with engine.begin() as connection:
                await connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        finally:
            await engine.dispose()
