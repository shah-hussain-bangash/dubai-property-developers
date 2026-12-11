"""0016 scope/one-use constraints and empty downgrade/re-upgrade in an owned schema."""

import importlib
import os
from datetime import UTC, datetime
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


async def test_replacement_receipt_migration_preserves_scope_one_use_and_unrelated_rows():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    schema = "test_operator_replacement_" + uuid4().hex
    migration = importlib.import_module("database.migrations.versions.0016_operator_replacements")
    metadata = sa.MetaData()
    sessions = sa.Table(
        "operator_sessions",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    )
    legacy = sa.Table("account_sessions", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    org, other, prior, successor, foreign, sentinel = [uuid4() for _ in range(6)]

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
            await connection.execute(
                sessions.insert(),
                [
                    {"id": prior, "organization_id": org},
                    {"id": successor, "organization_id": org},
                    {"id": foreign, "organization_id": other},
                ],
            )
            await connection.execute(legacy.insert().values(id=sentinel))
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            table = await connection.run_sync(
                lambda bind: sa.Table(
                    "operator_session_replacements", sa.MetaData(), autoload_with=bind
                )
            )
            constraints = await connection.run_sync(
                lambda bind: sa.inspect(bind).get_unique_constraints(
                    "operator_session_replacements"
                )
            )
            assert {tuple(c["column_names"]) for c in constraints} == {
                ("predecessor_id",),
                ("successor_id",),
            }
            assert await connection.scalar(sa.select(sa.func.count()).select_from(table)) == 0
            row = dict(
                review_id=uuid4(),
                organization_id=org,
                predecessor_id=prior,
                successor_id=successor,
                review_fingerprint="a" * 64,
                mode="reauthenticate",
                completed_at=datetime.now(UTC),
            )
            for change in [
                {"mode": "unreviewed"},
                {"review_fingerprint": "bad"},
                {"successor_id": prior},
                {"predecessor_id": foreign},
                {"successor_id": foreign},
                {"organization_id": other},
            ]:
                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.execute(table.insert().values(**{**row, **change}))
            await connection.execute(table.insert().values(**row))
            for change in [{}, {"review_id": uuid4()}]:
                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.execute(table.insert().values(**{**row, **change}))
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(sessions.delete().where(sessions.c.id == prior))
            await connection.execute(table.delete())
            await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            assert await connection.scalar(sa.select(sa.func.count()).select_from(sessions)) == 3
            assert await connection.scalar(sa.select(legacy.c.id)) == sentinel
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert (
                await connection.scalar(
                    sa.text("SELECT count(*) FROM operator_session_replacements")
                )
                == 0
            )
    finally:
        try:
            async with engine.begin() as connection:
                await connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        finally:
            await engine.dispose()
