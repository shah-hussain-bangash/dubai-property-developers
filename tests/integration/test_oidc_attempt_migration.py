"""0013 upgrade/downgrade/re-upgrade in a disposable owned PostgreSQL schema."""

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


async def test_attempt_migration_preserves_legacy_session_rows():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    schema = "test_oidc_attempts_" + uuid4().hex
    migration = importlib.import_module("database.migrations.versions.0013_oidc_login_attempts")
    metadata = sa.MetaData()
    orgs = sa.Table("organizations", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    legacy = sa.Table("account_sessions", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    memberships = sa.Table(
        "membership_sessions", metadata, sa.Column("id", sa.Uuid(), primary_key=True)
    )
    org, old, member = uuid4(), uuid4(), uuid4()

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
            await connection.execute(legacy.insert().values(id=old))
            await connection.execute(memberships.insert().values(id=member))
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert await connection.scalar(sa.text("SELECT count(*) FROM oidc_login_attempts")) == 0
            checks = await connection.run_sync(
                lambda bind: sa.inspect(bind).get_check_constraints(
                    "oidc_login_attempts", schema=schema
                )
            )
            assert {c["name"] for c in checks} == {
                "ck_oidc_attempt_hashes",
                "ck_oidc_attempt_challenge",
                "ck_oidc_attempt_times",
                "ck_oidc_attempt_lifecycle",
            }
            now = datetime.now(UTC)
            await connection.execute(
                sa.text(
                    "INSERT INTO oidc_login_attempts (id, organization_id, issuer, client_id, redirect_uri, provider_fingerprint, state_hash, browser_hash, nonce_hash, pkce_challenge, pkce_ciphertext, pkce_key_id, status, created_at, expires_at) VALUES (:id, :org, 'https://accounts.google.com', 'fixture', 'https://portal.example.com/callback', :hash, :hash, :hash, :hash, :challenge, :cipher, 'fixture-key', 'pending', :now, :expires)"
                ),
                {
                    "id": uuid4(),
                    "org": org,
                    "hash": "a" * 64,
                    "challenge": "a" * 43,
                    "cipher": b"x" * 75,
                    "now": now,
                    "expires": now + timedelta(minutes=5),
                },
            )
            await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            assert await connection.scalar(sa.select(legacy.c.id)) == old
            assert await connection.scalar(sa.select(memberships.c.id)) == member
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert await connection.scalar(sa.text("SELECT count(*) FROM oidc_login_attempts")) == 0
            assert await connection.scalar(sa.select(sa.func.count()).select_from(orgs)) == 1
    finally:
        try:
            async with engine.begin() as connection:
                await connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        finally:
            await engine.dispose()
