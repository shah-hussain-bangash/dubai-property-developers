"""Grant version backfill and guarded rollback in an owned disposable schema."""

import importlib
import os
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.schema import CreateSchema, DropSchema

from core.config.settings import Settings
from database.sessions.engine import create_engine

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


async def test_grant_upgrade_preserves_permissions_and_empty_rollback_roundtrip():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    schema = "test_facilities_versions_" + uuid4().hex
    migration = importlib.import_module(
        "database.migrations.versions.0018_facilities_grant_versions"
    )
    metadata = sa.MetaData()
    grants = sa.Table(
        "facilities_grants",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("permission", sa.String(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    members = sa.Table(
        "organization_memberships",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("role", sa.String(), nullable=False),
    )
    ids = [uuid4(), uuid4()]
    sentinel = uuid4()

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
                grants.insert(),
                [
                    {"id": ids[0], "permission": "report", "active": True},
                    {"id": ids[1], "permission": "review", "active": False},
                ],
            )
            await connection.execute(members.insert().values(id=sentinel, role="agent"))
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            table = await connection.run_sync(
                lambda bind: sa.Table("facilities_grants", sa.MetaData(), autoload_with=bind)
            )
            rows = (await connection.execute(sa.select(table))).mappings().all()
            assert {r["id"]: (r["permission"], r["active"], r["version"]) for r in rows} == {
                ids[0]: ("report", True, 1),
                ids[1]: ("review", False, 1),
            }
            assert table.c.version.server_default is None
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(table.update().values(version=0))
            with pytest.raises(
                DBAPIError, match="Facilities rollback requires reviewed data preservation"
            ):
                async with connection.begin_nested():
                    await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            assert (
                await connection.scalar(sa.select(members.c.role).where(members.c.id == sentinel))
                == "agent"
            )
            await connection.execute(table.delete())
            await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            columns = await connection.run_sync(
                lambda bind: sa.inspect(bind).get_columns("facilities_grants")
            )
            assert "version" not in {c["name"] for c in columns}
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert (
                await connection.scalar(sa.select(members.c.role).where(members.c.id == sentinel))
                == "agent"
            )
    finally:
        async with engine.begin() as connection:
            await connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        await engine.dispose()
