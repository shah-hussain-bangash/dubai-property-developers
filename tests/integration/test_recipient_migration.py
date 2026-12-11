"""0014 upgrade/downgrade/re-upgrade in a disposable owned PostgreSQL schema."""

import importlib
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateSchema, DropSchema

from core.config.settings import Settings
from database.sessions.engine import create_engine

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


async def test_recipient_schema_enforces_scope_lifecycle_and_reversible_empty_upgrade():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    schema = "test_recipient_" + uuid4().hex
    migration = importlib.import_module("database.migrations.versions.0014_recipient_intents")
    metadata = sa.MetaData()
    parents = sa.Table(
        "oidc_login_attempts",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False, unique=True),
    )
    invitations = sa.Table(
        "organization_invitations",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    )
    legacy = sa.Table("account_sessions", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    org, other, invitation, old, now = uuid4(), uuid4(), uuid4(), uuid4(), datetime.now(UTC)

    def apply(bind, operation):
        with Operations.context(MigrationContext.configure(bind)):
            operation()

    try:
        async with engine.begin() as connection:
            await connection.execute(CreateSchema(schema))
            await connection.execute(
                sa.text("SELECT pg_catalog.set_config('search_path', :schema, true)"),
                {"schema": schema},
            )
            await connection.run_sync(metadata.create_all)
            await connection.execute(
                parents.insert().values(id=uuid4(), organization_id=org, state_hash="a" * 64)
            )
            await connection.execute(
                invitations.insert().values(id=invitation, organization_id=org)
            )
            await connection.execute(legacy.insert().values(id=old))
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert await connection.scalar(sa.text("SELECT count(*) FROM recipient_intents")) == 0
            table = await connection.run_sync(
                lambda bind: sa.Table("recipient_intents", sa.MetaData(), autoload_with=bind)
            )
            row = dict(
                id=uuid4(),
                organization_id=org,
                purpose="invitation-redemption-v1",
                state_hash="a" * 64,
                browser_hash="b" * 64,
                provider_fingerprint="c" * 64,
                review_id=uuid4(),
                review_fingerprint="d" * 64,
                invitation_id=invitation,
                invitation_hash="e" * 64,
                status="pending",
                code_hash=None,
                created_at=now,
                expires_at=now + timedelta(minutes=5),
                finished_at=None,
            )
            for change in (
                {"organization_id": other},
                {"invitation_id": uuid4()},
                {"purpose": "member-login"},
                {"expires_at": now + timedelta(minutes=6)},
                {"browser_hash": "invalid"},
                {"status": "ready"},
                {"code_hash": "f" * 64},
                {"status": "accepted", "finished_at": now + timedelta(minutes=5)},
            ):
                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.execute(table.insert().values(**{**row, **change}))
            await connection.execute(table.insert().values(**row))
            await connection.execute(table.update().values(status="ready", code_hash="f" * 64))
            await connection.execute(table.update().values(status="accepting", code_hash=None))
            await connection.execute(
                table.update().values(status="accepted", finished_at=now + timedelta(seconds=1))
            )
            await connection.execute(parents.delete())
            assert await connection.scalar(sa.select(sa.func.count()).select_from(table)) == 0
            await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            assert await connection.scalar(sa.select(legacy.c.id)) == old
            assert await connection.scalar(sa.select(invitations.c.id)) == invitation
            assert await connection.scalar(sa.select(sa.func.count()).select_from(parents)) == 0
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert await connection.scalar(sa.text("SELECT count(*) FROM recipient_intents")) == 0
    finally:
        try:
            async with engine.begin() as connection:
                await connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        finally:
            await engine.dispose()
