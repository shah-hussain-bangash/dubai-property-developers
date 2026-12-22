"""0015 constraints and reversible empty upgrade in an owned disposable schema."""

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


async def test_operator_migration_constraints_and_reversible_empty_upgrade():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    schema = "test_operator_" + uuid4().hex
    migration = importlib.import_module("database.migrations.versions.0015_operator_sessions")
    metadata = sa.MetaData()
    orgs = sa.Table("organizations", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    users = sa.Table(
        "users",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.UniqueConstraint("organization_id", "id"),
    )
    legacy = sa.Table("account_sessions", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    platform, org, operator, sentinel = [uuid4() for _ in range(4)]
    now = datetime.now(UTC)

    def apply(bind, fn):
        with Operations.context(MigrationContext.configure(bind)):
            fn()

    try:
        async with engine.begin() as connection:
            await connection.execute(CreateSchema(schema))
            await connection.execute(
                sa.text("SELECT pg_catalog.set_config('search_path', :schema, true)"),
                {"schema": schema},
            )
            await connection.run_sync(metadata.create_all)
            await connection.execute(orgs.insert(), [{"id": org}, {"id": platform}])
            await connection.execute(users.insert().values(id=operator, organization_id=platform))
            await connection.execute(legacy.insert().values(id=sentinel))
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            table = await connection.run_sync(
                lambda bind: sa.Table("operator_sessions", sa.MetaData(), autoload_with=bind)
            )
            assert await connection.scalar(sa.select(sa.func.count()).select_from(table)) == 0
            row = dict(
                id=uuid4(),
                organization_id=org,
                platform_organization_id=platform,
                operator_id=operator,
                review_id=uuid4(),
                review_fingerprint="a" * 64,
                purpose="operator-inspection-v1",
                token_digest="b" * 64,
                mfa_verified_at=now,
                issued_at=now,
                expires_at=now + timedelta(minutes=5),
                revoked_at=None,
            )
            invalid = [
                {"organization_id": platform},
                {"platform_organization_id": org},
                {"operator_id": uuid4()},
                {"purpose": "member-session"},
                {"token_digest": "raw-value"},
                {"review_fingerprint": "bad"},
                {"mfa_verified_at": now + timedelta(seconds=1)},
                {"expires_at": now},
                {"expires_at": now + timedelta(minutes=6)},
                {"revoked_at": now - timedelta(seconds=1)},
            ]
            for changes in invalid:
                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.execute(table.insert().values(**{**row, **changes}))
            await connection.execute(table.insert().values(**row))
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(table.insert().values(**{**row, "id": uuid4()}))
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(users.delete().where(users.c.id == operator))
            await connection.execute(table.delete())
            await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            assert await connection.scalar(sa.select(legacy.c.id)) == sentinel
            assert await connection.scalar(sa.select(users.c.id)) == operator
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert await connection.scalar(sa.text("SELECT count(*) FROM operator_sessions")) == 0
    finally:
        try:
            async with engine.begin() as connection:
                await connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        finally:
            await engine.dispose()
